//! The FCB router's ALSA loop in Rust (experiments D43): the same client shape as fcb_router.Router
//! ("from FCB" in, "to rig" out), the same wait (TICK while the whammy glides, else 250 ms), a
//! housekeeping tick after every wake, one drain per burst, and a once-a-second port scan in place
//! of Router._connect. The bench probe makes the connections.
//!
//!   router LAYOUT.json "CLIENT NAME" [wah|whammy]
use alsa::seq::{EvCtrl, Event, EventType, PortCap, PortType, Seq};
use alsa::PollDescriptors;
use lang_bench::translator::{load_layout, Msg, Translator, TICK};
use std::ffi::CString;
use std::time::Instant;

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let layout = load_layout(&args[1]);
    let name = args.get(2).cloned().unwrap_or("LB Router rust".into());
    let mode = args.get(3).cloned().unwrap_or(layout.exp_a.clone());
    let mut tr = Translator::new(&layout, &mode);

    let seq = Seq::open(None, None, true).expect("open seq");
    seq.set_client_name(&CString::new(name).unwrap()).unwrap();
    let inp = seq.create_simple_port(&CString::new("from FCB").unwrap(), PortCap::WRITE | PortCap::SUBS_WRITE,
                                     PortType::MIDI_GENERIC | PortType::APPLICATION).unwrap();
    let out_port = seq.create_simple_port(&CString::new("to rig").unwrap(), PortCap::READ | PortCap::SUBS_READ,
                                          PortType::MIDI_GENERIC | PortType::APPLICATION).unwrap();
    let _ = inp;
    println!("ready");
    let mut fds = (&seq, Some(alsa::Direction::Capture)).get().unwrap();
    let t_base = Instant::now();
    let mut next_check = 1.0;
    let mut out: Vec<Msg> = Vec::with_capacity(64);
    let mut input = seq.input();

    let send = |seq: &Seq, msgs: &[Msg]| {
        if msgs.is_empty() {
            return;
        }
        for m in msgs {
            let (ty, c) = match *m {
                Msg::Pc(ch, v) => (EventType::Pgmchange, EvCtrl { channel: ch, param: 0, value: v as i32 }),
                Msg::Cc(ch, p, v) => (EventType::Controller, EvCtrl { channel: ch, param: p as u32, value: v as i32 }),
                Msg::Pb(ch, v) => (EventType::Pitchbend, EvCtrl { channel: ch, param: 0, value: v - 0x2000 }),
            };
            let mut ev = Event::new(ty, &c);
            ev.set_source(out_port);
            ev.set_subs();
            ev.set_direct();
            seq.event_output(&mut ev).unwrap();
        }
        seq.drain_output().unwrap();
    };

    loop {
        let timeout = if tr.whammy.gliding() { TICK } else { 0.25 };
        // drain everything pending, else wait
        let mut got = false;
        loop {
            match input.event_input() {
                Ok(ev) => {
                    got = true;
                    let now = t_base.elapsed().as_secs_f64();
                    out.clear();
                    let msg = match ev.get_type() {
                        EventType::Pgmchange => ev.get_data::<EvCtrl>().map(|c| Msg::Pc(c.channel, c.value as u8)),
                        EventType::Controller => ev.get_data::<EvCtrl>().map(|c| Msg::Cc(c.channel, c.param as u8, c.value as u8)),
                        _ => None,
                    };
                    if let Some(m) = msg {
                        tr.translate(m, now, &mut out);
                        send(&seq, &out);
                    }
                    // housekeeping after the event, as Router.run does
                    out.clear();
                    tr.tick(t_base.elapsed().as_secs_f64(), &mut out);
                    send(&seq, &out);
                    break;
                }
                Err(e) if e.errno() == libc::EAGAIN => break,
                Err(e) => panic!("{e}"),
            }
        }
        if !got {
            let _ = alsa::poll::poll(&mut fds, (timeout * 1000.0).ceil() as i32);
            let now = t_base.elapsed().as_secs_f64();
            if !matches!(input.event_input_pending(true), Ok(n) if n > 0) {
                out.clear();
                tr.tick(now, &mut out);
                send(&seq, &out);
            }
        }
        let now = t_base.elapsed().as_secs_f64();
        if now >= next_check {
            // Router._connect's port scan: every client, every port, by name
            let mut n = 0;
            for c in alsa::seq::ClientIter::new(&seq) {
                for p in alsa::seq::PortIter::new(&seq, c.get_client()) {
                    n += p.get_name().map(|s| s.len()).unwrap_or(0);
                }
            }
            std::hint::black_box(n);
            next_check = now + 1.0;
        }
    }
}
