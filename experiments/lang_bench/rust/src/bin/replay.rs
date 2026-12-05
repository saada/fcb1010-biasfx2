//! Replay a gen_trace.py trace through the Rust Translator; same output format as replay.py.
use lang_bench::translator::{load_layout, Msg, Translator};
use std::time::Instant;

enum Act { E(f64, Msg), T(f64), M(f64, String), A(f64) }

fn parse(path: &str) -> Vec<Act> {
    std::fs::read_to_string(path).unwrap().lines().map(|l| {
        let f: Vec<&str> = l.split_whitespace().collect();
        let t: f64 = f[1].parse().unwrap();
        let n = |i: usize| f[i].parse::<i64>().unwrap();
        match f[0] {
            "E" if f[2] == "pc" => Act::E(t, Msg::Pc(n(3) as u8, n(4) as u8)),
            "E" => Act::E(t, Msg::Cc(n(3) as u8, n(4) as u8, n(5) as u8)),
            "T" => Act::T(t),
            "M" => Act::M(t, f[2].to_string()),
            _ => Act::A(t),
        }
    }).collect()
}

fn run(tr: &mut Translator, acts: &[Act], record: bool) -> Vec<String> {
    let mut lines = Vec::new();
    let mut out = Vec::with_capacity(64);
    for a in acts {
        out.clear();
        let addr = match a {
            Act::E(t, m) => tr.translate(*m, *t, &mut out),
            Act::T(t) => { tr.tick(*t, &mut out); None }
            Act::M(_, job) => { tr.set_exp_a(job, &mut out); None }
            Act::A(t) => { if tr.whammy.mode { tr.whammy.toggle_arm(*t, &mut out); } None }
        };
        if record {
            let a = addr.map(|(b, s)| format!("{b},{s}")).unwrap_or("-".into());
            lines.push(format!("{a}|{}", out.iter().map(|m| m.fmt()).collect::<Vec<_>>().join(";")));
        } else {
            std::hint::black_box(&out);
        }
    }
    lines
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let layout = load_layout(&args[1]);
    let acts = parse(&args[2]);
    let mut tr = Translator::new(&layout, &layout.exp_a);
    let lines = run(&mut tr, &acts, true);
    std::fs::write(&args[3], lines.join("\n") + "\n").unwrap();
    let repeat: usize = args.get(4).map(|s| s.parse().unwrap()).unwrap_or(1);
    if repeat > 1 {
        let mut times = Vec::new();
        for _ in 0..repeat {
            let mut tr = Translator::new(&layout, &layout.exp_a);
            let t0 = Instant::now();
            run(&mut tr, &acts, false);
            times.push(t0.elapsed().as_nanos() as f64);
        }
        times.sort_by(|a, b| a.partial_cmp(b).unwrap());
        println!("rust replay: {} actions, best of {repeat}: {:.2} ms = {:.0} ns/action (median {:.0})",
                 acts.len(), times[0] / 1e6, times[0] / acts.len() as f64, times[repeat / 2] / acts.len() as f64);
    }
}
