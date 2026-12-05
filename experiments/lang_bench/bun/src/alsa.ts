// libasound's sequencer through bun:ffi (experiments D43): just what the router needs.
import { dlopen, FFIType, ptr, read, type Pointer } from "bun:ffi";

const { ptr: P, i32, u32, cstring, u64, i16 } = FFIType;

export const asound = dlopen("libasound.so.2", {
  snd_seq_open: { args: [P, cstring, i32, i32], returns: i32 },
  snd_seq_set_client_name: { args: [P, cstring], returns: i32 },
  snd_seq_create_simple_port: { args: [P, cstring, u32, u32], returns: i32 },
  snd_seq_event_input: { args: [P, P], returns: i32 },
  snd_seq_event_input_pending: { args: [P, i32], returns: i32 },
  snd_seq_event_output: { args: [P, P], returns: i32 },
  snd_seq_drain_output: { args: [P], returns: i32 },
  snd_seq_poll_descriptors: { args: [P, P, u32, i16], returns: i32 },
  snd_seq_client_info_malloc: { args: [P], returns: i32 },
  snd_seq_client_info_set_client: { args: [P, i32], returns: FFIType.void },
  snd_seq_client_info_get_client: { args: [P], returns: i32 },
  snd_seq_query_next_client: { args: [P, P], returns: i32 },
  snd_seq_port_info_malloc: { args: [P], returns: i32 },
  snd_seq_port_info_set_client: { args: [P, i32], returns: FFIType.void },
  snd_seq_port_info_set_port: { args: [P, i32], returns: FFIType.void },
  snd_seq_port_info_get_name: { args: [P], returns: cstring },
  snd_seq_query_next_port: { args: [P, P], returns: i32 },
}).symbols;

export const libc = dlopen("libc.so.6", {
  poll: { args: [P, u64, i32], returns: i32 },
}).symbols;

export const SND_SEQ_OPEN_DUPLEX = 3, SND_SEQ_NONBLOCK = 1;
export const EV_CONTROLLER = 10, EV_PGMCHANGE = 11, EV_PITCHBEND = 13;
export const CAP_READ = 1, CAP_WRITE = 2, CAP_SUBS_READ = 1 << 5, CAP_SUBS_WRITE = 1 << 6;
export const TYPE_MIDI_GENERIC = 1 << 1, TYPE_APPLICATION = 1 << 20;
const QUEUE_DIRECT = 253, ADDRESS_SUBSCRIBERS = 254, ADDRESS_UNKNOWN = 253;
const EAGAIN = 11;

function cstr(s: string): Uint8Array {
  return new TextEncoder().encode(s + "\0");
}

export class SeqClient {
  h: Pointer;
  pfd = new Uint8Array(8 * 4);
  nfds = 0;
  evpp = new BigUint64Array(1);
  out = new Uint8Array(28);
  dv = new DataView(this.out.buffer);
  outPtr: Pointer;
  outPort = 0;
  cinfo: Pointer;
  pinfo: Pointer;

  constructor(name: string) {
    const hp = new BigUint64Array(1);
    if (asound.snd_seq_open(ptr(hp), ptr(cstr("default")), SND_SEQ_OPEN_DUPLEX, SND_SEQ_NONBLOCK) < 0) throw new Error("snd_seq_open");
    this.h = Number(hp[0]) as Pointer;
    asound.snd_seq_set_client_name(this.h, ptr(cstr(name)));
    this.nfds = asound.snd_seq_poll_descriptors(this.h, ptr(this.pfd), 4, 1 /* POLLIN */);
    this.outPtr = ptr(this.out);
    const ip = new BigUint64Array(1);
    asound.snd_seq_client_info_malloc(ptr(ip));
    this.cinfo = Number(ip[0]) as Pointer;
    asound.snd_seq_port_info_malloc(ptr(ip));
    this.pinfo = Number(ip[0]) as Pointer;
  }

  port(name: string, caps: number): number {
    return asound.snd_seq_create_simple_port(this.h, ptr(cstr(name)), caps, TYPE_MIDI_GENERIC | TYPE_APPLICATION);
  }

  wait(timeoutMs: number): void {
    libc.poll(ptr(this.pfd), this.nfds, timeoutMs);
  }

  pending(): number {
    return asound.snd_seq_event_input_pending(this.h, 1);
  }

  /** -> [type, channel, param, value] or null when nothing is queued. */
  input(): [number, number, number, number] | null {
    const r = asound.snd_seq_event_input(this.h, ptr(this.evpp));
    if (r === -EAGAIN || r < 0) return null;
    const ev = Number(this.evpp[0]) as Pointer;
    return [read.u8(ev, 0), read.u8(ev, 16), read.u32(ev, 20), read.i32(ev, 24)];
  }

  /** Queue one channel event to our out port's subscribers (direct, no queue). */
  output(type: number, ch: number, param: number, value: number): void {
    const b = this.out;
    b.fill(0);
    b[0] = type;
    b[3] = QUEUE_DIRECT;
    b[13] = this.outPort;
    b[14] = ADDRESS_SUBSCRIBERS;
    b[15] = ADDRESS_UNKNOWN;
    b[16] = ch;
    const dv = this.dv;
    dv.setUint32(20, param, true);
    dv.setInt32(24, value, true);
    asound.snd_seq_event_output(this.h, this.outPtr);
  }

  drain(): void {
    asound.snd_seq_drain_output(this.h);
  }

  /** Router._connect's port scan: every client, every port, by name. */
  scanPorts(): number {
    let n = 0;
    asound.snd_seq_client_info_set_client(this.cinfo, -1);
    while (asound.snd_seq_query_next_client(this.h, this.cinfo) >= 0) {
      const c = asound.snd_seq_client_info_get_client(this.cinfo);
      asound.snd_seq_port_info_set_client(this.pinfo, c);
      asound.snd_seq_port_info_set_port(this.pinfo, -1);
      while (asound.snd_seq_query_next_port(this.h, this.pinfo) >= 0) {
        n += String(asound.snd_seq_port_info_get_name(this.pinfo)).length;
      }
    }
    return n;
  }
}
