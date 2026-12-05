"""A minimal offline LV2 host (ctypes, no lilv): load a plugin's .so, run blocks of audio through
it, change control ports between blocks. Enough for the pitch-shifter bench (experiments D39).

Features offered: urid:map, worker:schedule (run synchronously, responses delivered after each
run, as a host's worker thread would between cycles), bufsz:boundedBlockLength. Atom input ports
get an empty sequence. Ports are described by the caller, from the plugin's .ttl:

  p = Plugin("/usr/lib/lv2/gx_detune.lv2/gx_detune.so", "http://...#_detune_",
             audio_in=[1], audio_out=[0], controls={2: 0.0, ...}, control_out=[12])
  y = p.process(x, block=512, schedule=lambda i, p: p.set(2, -12.0))
"""

import ctypes as C
import time

import numpy as np

LV2_Handle = C.c_void_p


class LV2_Feature(C.Structure):
    _fields_ = [("URI", C.c_char_p), ("data", C.c_void_p)]


INSTANTIATE = C.CFUNCTYPE(LV2_Handle, C.c_void_p, C.c_double, C.c_char_p, C.POINTER(C.POINTER(LV2_Feature)))
CONNECT = C.CFUNCTYPE(None, LV2_Handle, C.c_uint32, C.c_void_p)
SIMPLE = C.CFUNCTYPE(None, LV2_Handle)
RUN = C.CFUNCTYPE(None, LV2_Handle, C.c_uint32)
EXT = C.CFUNCTYPE(C.c_void_p, C.c_char_p)


class LV2_Descriptor(C.Structure):
    _fields_ = [("URI", C.c_char_p), ("instantiate", INSTANTIATE), ("connect_port", CONNECT),
                ("activate", SIMPLE), ("run", RUN), ("deactivate", SIMPLE), ("cleanup", SIMPLE),
                ("extension_data", EXT)]


MAP_FN = C.CFUNCTYPE(C.c_uint32, C.c_void_p, C.c_char_p)


class LV2_URID_Map(C.Structure):
    _fields_ = [("handle", C.c_void_p), ("map", MAP_FN)]


RESPOND = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_uint32, C.c_void_p)
SCHEDULE = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_uint32, C.c_void_p)


class LV2_Worker_Schedule(C.Structure):
    _fields_ = [("handle", C.c_void_p), ("schedule_work", SCHEDULE)]


WORK = C.CFUNCTYPE(C.c_int, LV2_Handle, RESPOND, C.c_void_p, C.c_uint32, C.c_void_p)
WORK_RESPONSE = C.CFUNCTYPE(C.c_int, LV2_Handle, C.c_uint32, C.c_void_p)
END_RUN = C.CFUNCTYPE(C.c_int, LV2_Handle)


class LV2_Worker_Interface(C.Structure):
    _fields_ = [("work", WORK), ("work_response", WORK_RESPONSE), ("end_run", END_RUN)]


class LV2_Options_Option(C.Structure):
    _fields_ = [("context", C.c_uint32), ("subject", C.c_uint32), ("key", C.c_uint32), ("size", C.c_uint32),
                ("type", C.c_uint32), ("value", C.c_void_p)]


class Plugin:
    def __init__(self, so, uri, audio_in, audio_out, controls, control_out=(), atom_in=(), rate=48000, max_block=8192, options=False):
        self.lib = C.CDLL(so)
        self.lib.lv2_descriptor.restype = C.POINTER(LV2_Descriptor)
        self.lib.lv2_descriptor.argtypes = [C.c_uint32]
        i, self.desc = 0, None
        while True:
            d = self.lib.lv2_descriptor(i)
            if not d:
                break
            if d.contents.URI.decode() == uri:
                self.desc = d.contents
                break
            i += 1
        if self.desc is None:
            raise KeyError(f"{uri} not in {so}")
        self._uris = {}
        self._map_fn = MAP_FN(lambda h, u: self._uris.setdefault(u.decode(), len(self._uris) + 1))
        self._map = LV2_URID_Map(None, self._map_fn)
        self._pending, self._requests = [], []
        self._respond_fn = RESPOND(self._respond)
        self._schedule_fn = SCHEDULE(self._schedule)
        self._sched = LV2_Worker_Schedule(None, self._schedule_fn)
        m = lambda u: self._map_fn(None, u.encode())
        self._ints = [C.c_int32(max_block), C.c_int32(1), C.c_int32(512)]
        self._rate = C.c_float(rate)
        opts = [LV2_Options_Option(0, 0, m(f"http://lv2plug.in/ns/ext/buf-size#{k}"), 4, m("http://lv2plug.in/ns/ext/atom#Int"),
                                   C.cast(C.pointer(v), C.c_void_p))
                for k, v in zip(("maxBlockLength", "minBlockLength", "nominalBlockLength"), self._ints)]
        opts.append(LV2_Options_Option(0, 0, m("http://lv2plug.in/ns/ext/parameters#sampleRate"), 4,
                                       m("http://lv2plug.in/ns/ext/atom#Float"), C.cast(C.pointer(self._rate), C.c_void_p)))
        self._opts = (LV2_Options_Option * (len(opts) + 1))(*opts, LV2_Options_Option(0, 0, 0, 0, 0, None))
        feats = [LV2_Feature(b"http://lv2plug.in/ns/ext/urid#map", C.cast(C.pointer(self._map), C.c_void_p)),
                 LV2_Feature(b"http://lv2plug.in/ns/ext/worker#schedule", C.cast(C.pointer(self._sched), C.c_void_p)),
                 LV2_Feature(b"http://lv2plug.in/ns/ext/buf-size#boundedBlockLength", None)]
        if options:
            feats.append(LV2_Feature(b"http://lv2plug.in/ns/ext/options#options", C.cast(self._opts, C.c_void_p)))
        self._feats = (C.POINTER(LV2_Feature) * (len(feats) + 1))(*[C.pointer(f) for f in feats], None)
        bundle = (so.rsplit("/", 1)[0] + "/").encode()
        self.handle = self.desc.instantiate(C.byref(self.desc), float(rate), bundle, self._feats)
        if not self.handle:
            raise RuntimeError(f"{uri}: instantiate failed")
        self.worker = None
        ext = self.desc.extension_data(b"http://lv2plug.in/ns/ext/worker#interface") if self.desc.extension_data else None
        if ext:
            self.worker = C.cast(ext, C.POINTER(LV2_Worker_Interface)).contents
        self.audio_in, self.audio_out = list(audio_in), list(audio_out)
        self.bufs = {}
        for p in self.audio_in + self.audio_out:
            self.bufs[p] = np.zeros(max_block, np.float32)
            self.desc.connect_port(self.handle, p, self.bufs[p].ctypes.data)
        self.ctl = {}
        for p, v in list(controls.items()) + [(p, 0.0) for p in control_out]:
            self.ctl[p] = C.c_float(v)
            self.desc.connect_port(self.handle, p, C.addressof(self.ctl[p]))
        seq_type = self._map_fn(None, b"http://lv2plug.in/ns/ext/atom#Sequence")
        self._atoms = []
        for p in atom_in:  # an empty LV2_Atom_Sequence: size 8 (its body header), type Sequence
            buf = (C.c_uint32 * 64)(8, seq_type, 0, 0)
            self._atoms.append(buf)
            self.desc.connect_port(self.handle, p, C.addressof(buf))
        if C.cast(self.desc.activate, C.c_void_p).value:
            self.desc.activate(self.handle)
        self.block_us = []

    def _schedule(self, handle, size, data):
        """Queue the request; it runs after run() returns, as a host's worker thread would
        (running it inside run() let a plugin reallocate under its own feet)."""
        if self.worker is None:
            return 1
        self._requests.append(C.string_at(data, size))
        return 0

    def _respond(self, handle, size, data):
        self._pending.append(C.string_at(data, size))
        return 0

    def set(self, port, value):
        self.ctl[port].value = float(value)

    def get(self, port):
        return self.ctl[port].value

    def run_block(self, ins):
        n = len(ins[0])
        for p, x in zip(self.audio_in, ins):
            self.bufs[p][:n] = x
        t = time.perf_counter()
        self.desc.run(self.handle, n)
        if self.worker is not None:
            while self._requests:
                req = self._requests.pop(0)
                buf = C.create_string_buffer(req, len(req))
                self.worker.work(self.handle, self._respond_fn, None, len(req), buf)
            while self._pending:
                body = self._pending.pop(0)
                self.worker.work_response(self.handle, len(body), body)
            if C.cast(self.worker.end_run, C.c_void_p).value:
                self.worker.end_run(self.handle)
        self.block_us.append((time.perf_counter() - t) * 1e6)
        return [self.bufs[p][:n].copy() for p in self.audio_out]

    def process(self, x, block=512, schedule=None):
        """Mono x through the plugin's first input (others get the same) -> first output."""
        out = np.zeros(len(x), np.float32)
        for i in range(0, len(x), block):
            if schedule:
                schedule(i, self)
            seg = x[i:i + block].astype(np.float32)
            if len(seg) < block:
                seg = np.pad(seg, (0, block - len(seg)))
            y = self.run_block([seg] * len(self.audio_in))[0]
            out[i:i + block] = y[: min(block, len(x) - i)]
        return out

    def close(self):
        if C.cast(self.desc.deactivate, C.c_void_p).value:  # optional in LV2: NULL in some plugins
            self.desc.deactivate(self.handle)
        self.desc.cleanup(self.handle)
