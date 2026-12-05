//! The router bench probe (experiments D43): one load generator and clock for every language.
//! Two clients of its own ("LB probe tx" / "LB probe rx"), never the rig's ports.
//!
//!   probe switch  ROUTER|direct OUT.csv N   LAYOUT.json PID   presses, round robin, 1 ms apart
//!   probe stream  ROUTER OUT.csv N RATE CC  LAYOUT.json PID   EXP pedal at RATE Hz (CC 7 or 27)
//!   probe blast   ROUTER OUT.csv N          LAYOUT.json PID   CC 7 back to back: throughput
//!   probe idle    ROUTER OUT.csv SECONDS    LAYOUT.json PID   CPU and wakeups with no input
//!   probe startup NAME OUT.csv RUNS -- CMD...                 exec -> the router's "to rig" port
//! Prints one JSON summary line; OUT.csv holds the raw samples.
use alsa::seq::{Addr, EvCtrl, Event, EventType, PortCap, PortSubscribe, PortType, Seq};
use lang_bench::translator::{load_layout, volume_cc, Msg};
use lang_bench::{cpu_ns, ctx_switches, rss_kb};
use std::ffi::CString;
use std::io::Write;
use std::time::{Duration, Instant};

const SENTINEL_CH: u8 = 14;

fn open(name: &str, port: &str, caps: PortCap) -> (Seq, i32) {
    let s = Seq::open(None, None, false).unwrap();
    s.set_client_name(&CString::new(name).unwrap()).unwrap();
    let p = s.create_simple_port(&CString::new(port).unwrap(), caps, PortType::MIDI_GENERIC | PortType::APPLICATION).unwrap();
    (s, p)
}

fn find(seq: &Seq, client: &str, port: &str) -> Option<Addr> {
    for c in alsa::seq::ClientIter::new(seq) {
        if c.get_name().ok()? != client {
            continue;
        }
        for p in alsa::seq::PortIter::new(seq, c.get_client()) {
            if p.get_name().ok()?.trim() == port {
                return Some(p.addr());
            }
        }
    }
    None
}

fn subscribe(seq: &Seq, from: Addr, to: Addr) {
    let sub = PortSubscribe::empty().unwrap();
    sub.set_sender(from);
    sub.set_dest(to);
    let _ = seq.subscribe_port(&sub);
}

fn msg_event(m: Msg) -> Event<'static> {
    match m {
        Msg::Pc(ch, v) => Event::new(EventType::Pgmchange, &EvCtrl { channel: ch, param: 0, value: v as i32 }),
        Msg::Cc(ch, p, v) => Event::new(EventType::Controller, &EvCtrl { channel: ch, param: p as u32, value: v as i32 }),
        Msg::Pb(ch, v) => Event::new(EventType::Pitchbend, &EvCtrl { channel: ch, param: 0, value: v - 0x2000 }),
    }
}

fn to_msg(ev: &Event) -> Option<Msg> {
    let c = ev.get_data::<EvCtrl>()?;
    match ev.get_type() {
        EventType::Pgmchange => Some(Msg::Pc(c.channel, c.value as u8)),
        EventType::Controller => Some(Msg::Cc(c.channel, c.param as u8, c.value as u8)),
        EventType::Pitchbend => Some(Msg::Pb(c.channel, c.value + 0x2000)),
        _ => None,
    }
}

struct Bench {
    tx: Seq,
    txp: i32,
    rx: Option<Seq>,
    rx_addr: Addr,
    t0: Instant,
}

impl Bench {
    fn new(router: &str) -> Bench {
        let (tx, txp) = open("LB probe tx", "tx", PortCap::READ | PortCap::SUBS_READ);
        let (rx, rxp) = open("LB probe rx", "rx", PortCap::WRITE | PortCap::SUBS_WRITE);
        let tx_addr = Addr { client: tx.client_id().unwrap(), port: txp };
        let rx_addr = Addr { client: rx.client_id().unwrap(), port: rxp };
        if router == "direct" {
            subscribe(&tx, tx_addr, rx_addr);
        } else {
            let mut found = None;
            for _ in 0..100 {
                if let (Some(i), Some(o)) = (find(&tx, router, "from FCB"), find(&tx, router, "to rig")) {
                    found = Some((i, o));
                    break;
                }
                std::thread::sleep(Duration::from_millis(50));
            }
            let (i, o) = found.expect("router ports");
            subscribe(&tx, tx_addr, i);
            subscribe(&tx, o, rx_addr);
        }
        std::thread::sleep(Duration::from_millis(300));
        Bench { tx, txp, rx: Some(rx), rx_addr, t0: Instant::now() }
    }

    fn now_us(&self) -> f64 {
        self.t0.elapsed().as_nanos() as f64 / 1000.0
    }

    fn send(&self, m: Msg) {
        let mut ev = msg_event(m);
        ev.set_source(self.txp);
        ev.set_subs();
        ev.set_direct();
        self.tx.event_output_direct(&mut ev).unwrap();
    }

    fn sentinel(&self) {
        let mut ev = msg_event(Msg::Cc(SENTINEL_CH, 127, 127));
        ev.set_source(self.txp);
        ev.set_dest(self.rx_addr);
        ev.set_direct();
        let _ = self.tx.event_output_direct(&mut ev);
    }
}

fn read_until(rx: &Seq, t0: Instant, want: usize, timeout: Duration) -> Vec<(f64, Msg)> {
    // rx is blocking; a poll with timeout guards a lost message
    use alsa::PollDescriptors;
    let mut got = Vec::new();
    let mut input = rx.input();
    let deadline = Instant::now() + timeout;
    let mut fds = (rx, Some(alsa::Direction::Capture)).get().unwrap();
    while got.len() < want {
        if input.event_input_pending(true).unwrap_or(0) == 0 {
            let left = deadline.saturating_duration_since(Instant::now());
            if left.is_zero() {
                break;
            }
            alsa::poll::poll(&mut fds, left.as_millis().max(1) as i32).unwrap();
            if input.event_input_pending(true).unwrap_or(0) == 0 {
                continue;
            }
        }
        let ev = input.event_input().unwrap();
        let t = t0.elapsed().as_nanos() as f64 / 1000.0;
        if let Some(m) = to_msg(&ev) {
            if m == Msg::Cc(SENTINEL_CH, 127, 127) {
                break;
            }
            got.push((t, m));
        }
    }
    got
}

fn pct(v: &mut Vec<f64>, p: f64) -> f64 {
    if v.is_empty() {
        return f64::NAN;
    }
    v.sort_by(|a, b| a.partial_cmp(b).unwrap());
    v[((v.len() as f64 * p) as usize).min(v.len() - 1)]
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let mode = args[1].as_str();
    if mode == "startup" {
        return startup(&args);
    }
    let router = args[2].as_str();
    let out_path = &args[3];
    let n: usize = args[4].parse().unwrap();
    let (rate, cc, layout_path, pid) = if mode == "stream" {
        (args[5].parse::<f64>().unwrap(), args[6].parse::<u8>().unwrap(), &args[7], args[8].parse::<u32>().unwrap_or(0))
    } else {
        (0.0, 0, &args[5], args[6].parse::<u32>().unwrap_or(0))
    };
    let layout = load_layout(layout_path);
    let mut b = Bench::new(router);
    let mut f = std::fs::File::create(out_path).unwrap();
    let (cpu0, ctx0, w0) = (cpu_ns(pid), ctx_switches(pid), Instant::now());
    let mut summary = String::new();
    match mode {
        "switch" => {
            let mut addrs: Vec<(u8, u8)> = layout.table.iter().filter(|(_, v)| !v.is_empty()).map(|(k, _)| *k).collect();
            addrs.sort();
            writeln!(f, "press,bank,sw,expected,received,match,first_us,last_us").unwrap();
            let (mut firsts, mut lasts, mut bad) = (Vec::new(), Vec::new(), 0);
            for i in 0..n {
                let (bank, sw) = addrs[i % addrs.len()];
                let a = if sw <= 5 { Msg::Pc(15, bank * 10 + sw - 1) } else { Msg::Cc(15, [102, 103, 104, 105, 106][sw as usize - 6], bank) };
                let want: Vec<Msg> = if router == "direct" { vec![a] } else { layout.table[&(bank, sw)].clone() };
                let ts = b.now_us();
                b.send(a);
                let got = read_until(b.rx.as_ref().unwrap(), b.t0, want.len(), Duration::from_secs(2));
                let ok = got.iter().map(|g| g.1).collect::<Vec<_>>() == want;
                bad += (!ok) as usize;
                let first = got.first().map(|g| g.0 - ts).unwrap_or(f64::NAN);
                let last = got.last().map(|g| g.0 - ts).unwrap_or(f64::NAN);
                writeln!(f, "{i},{bank},{sw},{},{},{},{first:.1},{last:.1}", want.len(), got.len(), ok as u8).unwrap();
                firsts.push(first);
                lasts.push(last);
                std::thread::sleep(Duration::from_millis(1));
            }
            let mx = |v: &Vec<f64>| v.iter().cloned().fold(0.0, f64::max);
            summary = format!("\"presses\":{n},\"mismatched\":{bad},\"first_p50_us\":{:.1},\"first_p99_us\":{:.1},\"first_max_us\":{:.1},\"burst_p50_us\":{:.1},\"burst_p99_us\":{:.1},\"burst_max_us\":{:.1}",
                              pct(&mut firsts.clone(), 0.5), pct(&mut firsts.clone(), 0.99), mx(&firsts),
                              pct(&mut lasts.clone(), 0.5), pct(&mut lasts.clone(), 0.99), mx(&lasts));
        }
        "blast" => {
            // closed-loop throughput: windows of 32 CC 7s, each waits for its 32 replies, so no
            // input FIFO overflows (an open-loop flood overruns any router's FIFO: ENOSPC)
            let rx = b.rx.as_ref().unwrap();
            let t_start = b.now_us();
            let mut got_n = 0;
            for w in 0..n / 32 {
                for i in 0..32 {
                    b.send(Msg::Cc(0, 7, ((w * 32 + i) % 128) as u8));
                }
                got_n += read_until(rx, b.t0, 32, Duration::from_secs(2)).len();
            }
            let span = b.now_us() - t_start;
            writeln!(f, "sent,received,span_us,events_per_s").unwrap();
            writeln!(f, "{},{got_n},{span:.0},{:.0}", n / 32 * 32, got_n as f64 / span * 1e6).unwrap();
            summary = format!("\"sent\":{},\"received\":{got_n},\"span_ms\":{:.1},\"events_per_s\":{:.0}", n / 32 * 32, span / 1000.0, got_n as f64 / span * 1e6);
        }
        "stream" => {
            let blast = false;
            let t0 = b.t0;
            let rx = b.rx.take().unwrap();
            let want = if blast || cc == 7 { n } else { usize::MAX };
            let h = std::thread::spawn(move || read_until(&rx, t0, want, Duration::from_secs(if blast { 60 } else { 3600 })));
            let mut sent = Vec::with_capacity(n);
            let start = Instant::now();
            for i in 0..n {
                // EXP pattern: heel-toe triangles, 2 s per sweep at 100 Hz
                let ph = (i % 200) as f64 / 200.0;
                let v = (127.0 * (1.0 - 2.0 * ph).abs()).round() as u8;
                if !blast {
                    let due = start + Duration::from_secs_f64(i as f64 / rate);
                    let now = Instant::now();
                    if due > now {
                        std::thread::sleep(due - now);
                    }
                }
                let ts = b.now_us();
                b.send(Msg::Cc(0, if blast { 7 } else { cc }, v));
                sent.push((ts, v));
            }
            std::thread::sleep(Duration::from_millis(if blast { 2000 } else { 600 }));
            b.sentinel();
            let got = h.join().unwrap();
            if blast {
                let span = got.last().map(|g| g.0).unwrap_or(f64::NAN) - sent[0].0;
                writeln!(f, "sent,received,span_us,events_per_s").unwrap();
                writeln!(f, "{n},{},{span:.0},{:.0}", got.len(), got.len() as f64 / span * 1e6).unwrap();
                summary = format!("\"sent\":{n},\"received\":{},\"span_ms\":{:.1},\"events_per_s\":{:.0}", got.len(), span / 1000.0, got.len() as f64 / span * 1e6);
            } else if cc == 7 {
                writeln!(f, "i,sent_us,raw,want,got,latency_us").unwrap();
                let (mut lat, mut bad) = (Vec::new(), 0);
                for (i, (ts, v)) in sent.iter().enumerate() {
                    let w = volume_cc(*v as i32);
                    let (t, g) = got.get(i).map(|(t, m)| (*t, *m)).unwrap_or((f64::NAN, Msg::Pc(0, 0)));
                    let gv = if let Msg::Cc(0, 7, x) = g { x as i32 } else { -1 };
                    bad += (gv != w as i32) as usize;
                    writeln!(f, "{i},{ts:.1},{v},{w},{gv},{:.1}", t - ts).unwrap();
                    lat.push(t - ts);
                }
                let mx = lat.iter().cloned().fold(0.0, f64::max);
                summary = format!("\"events\":{n},\"received\":{},\"mismatched\":{bad},\"p50_us\":{:.1},\"p99_us\":{:.1},\"max_us\":{mx:.1}",
                                  got.len(), pct(&mut lat.clone(), 0.5), pct(&mut lat.clone(), 0.99));
            } else {
                // whammy: raw streams, analysed by analyze.py
                writeln!(f, "dir,t_us,kind,ch,param,value").unwrap();
                for (ts, v) in &sent {
                    writeln!(f, "tx,{ts:.1},cc,0,{cc},{v}").unwrap();
                }
                for (t, m) in &got {
                    match *m {
                        Msg::Pc(ch, v) => writeln!(f, "rx,{t:.1},pc,{ch},0,{v}").unwrap(),
                        Msg::Cc(ch, p, v) => writeln!(f, "rx,{t:.1},cc,{ch},{p},{v}").unwrap(),
                        Msg::Pb(ch, v) => writeln!(f, "rx,{t:.1},pb,{ch},0,{v}").unwrap(),
                    }
                }
                summary = format!("\"events\":{n},\"received\":{}", got.len());
            }
        }
        "idle" => {
            std::thread::sleep(Duration::from_secs(n as u64));
            writeln!(f, "seconds").unwrap();
            writeln!(f, "{n}").unwrap();
        }
        _ => panic!("mode"),
    }
    let wall = w0.elapsed().as_secs_f64();
    let cpu = cpu_ns(pid).saturating_sub(cpu0) as f64;
    let ctx = ctx_switches(pid).saturating_sub(ctx0) as f64;
    let (rss, pss) = rss_kb(pid);
    println!("{{\"mode\":\"{mode}\",\"router\":\"{router}\",{summary}{}\"wall_s\":{wall:.2},\"router_cpu_ms\":{:.2},\"router_cpu_pct\":{:.3},\"router_wakeups_per_s\":{:.1},\"router_rss_kb\":{rss},\"router_pss_kb\":{pss}}}",
             if summary.is_empty() { "" } else { "," }, cpu / 1e6, cpu / 1e9 / wall * 100.0, ctx / wall);
}

fn startup(args: &[String]) {
    let name = &args[2];
    let out_path = &args[3];
    let runs: usize = args[4].parse().unwrap();
    let cmd: Vec<&String> = args.iter().skip_while(|a| *a != "--").skip(1).collect();
    let (rx, rxp) = open("LB probe announce", "announce", PortCap::WRITE | PortCap::SUBS_WRITE);
    subscribe(&rx, Addr::system_announce(), Addr { client: rx.client_id().unwrap(), port: rxp });
    let mut f = std::fs::File::create(out_path).unwrap();
    writeln!(f, "run,startup_ms,rss_kb,pss_kb").unwrap();
    let mut times = Vec::new();
    let mut input = rx.input();
    for run in 0..runs {
        while input.event_input_pending(true).unwrap_or(0) > 0 {
            let _ = input.event_input();
        }
        let t0 = Instant::now();
        let mut child = std::process::Command::new(cmd[0]).args(&cmd[1..])
            .stdout(std::process::Stdio::null()).stderr(std::process::Stdio::null()).spawn().unwrap();
        let mut ms = f64::NAN;
        loop {
            let ev = input.event_input().unwrap();
            if ev.get_type() == EventType::PortStart {
                let a: Addr = ev.get_data().unwrap();
                let pname = rx.get_any_port_info(a).ok().and_then(|p| p.get_name().ok().map(|s| s.to_string()));
                let cname = rx.get_any_client_info(a.client).ok().and_then(|c| c.get_name().ok().map(|s| s.to_string()));
                if cname.as_deref() == Some(name.as_str()) && pname.as_deref().map(|s| s.trim()) == Some("to rig") {
                    ms = t0.elapsed().as_secs_f64() * 1000.0;
                    break;
                }
            }
            if t0.elapsed() > Duration::from_secs(60) {
                break;
            }
        }
        std::thread::sleep(Duration::from_millis(1500));
        let (rss, pss) = rss_kb(child.id());
        unsafe { libc::kill(child.id() as i32, libc::SIGTERM) };
        std::thread::sleep(Duration::from_millis(300));
        let _ = child.kill();
        let _ = child.wait();
        writeln!(f, "{run},{ms:.1},{rss},{pss}").unwrap();
        times.push(ms);
        std::thread::sleep(Duration::from_millis(300));
    }
    let mut t = times.clone();
    println!("{{\"mode\":\"startup\",\"name\":\"{name}\",\"runs\":{runs},\"p50_ms\":{:.1},\"min_ms\":{:.1},\"max_ms\":{:.1}}}",
             pct(&mut t, 0.5), times.iter().cloned().fold(f64::INFINITY, f64::min), times.iter().cloned().fold(0.0, f64::max));
}
