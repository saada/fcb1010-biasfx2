//! The tuner estimator and analog_echo in Rust, timed like offline_bench.py (experiments D43).
//!   dsp_bench WORKDIR OUT_DIR
use lang_bench::echo::{analog_echo_ir, wav_write};
use lang_bench::read_f32_file;
use lang_bench::tuner::{Estimator, HOP};
use std::io::Write;
use std::time::Instant;

const ECHOS: [(f64, f64, usize, f64); 5] = [(320.0, 0.35, 8, 3500.0), (375.0, 0.3, 8, 5000.0), (440.0, 0.3, 8, 3200.0),
                                            (550.0, 0.5, 8, 2800.0), (300.0, 0.6, 8, 2800.0)];

fn stats(v: &[f64]) -> (f64, f64, f64, f64) {
    let mut s = v.to_vec();
    s.sort_by(|a, b| a.partial_cmp(b).unwrap());
    (s[0], s[s.len() / 2], s[((s.len() as f64 * 0.99) as usize).min(s.len() - 1)], s[s.len() - 1])
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let (work, out) = (&args[1], &args[2]);
    let mut rows = std::fs::File::create(format!("{out}/offline-rust.csv")).unwrap();
    writeln!(rows, "lang,component,op,n,unit,best_ms,median_ms,repeats,note").unwrap();
    let t0 = Instant::now();
    let x = read_f32_file(&format!("{work}/input.f32"));
    let mut est = Estimator::new(48000.0);
    let setup = t0.elapsed().as_secs_f64() * 1e3;
    let mut f = std::fs::File::create(format!("{out}/tuner-rust.csv")).unwrap();
    writeln!(f, "hop,hz,level_db,us").unwrap();
    let (mut per, mut pitched) = (Vec::new(), Vec::new());
    let mut r = Vec::new();
    let mut i = 0;
    let mut hop = 0;
    while i + HOP <= x.len() {
        r.clear();
        let t = Instant::now();
        est.feed(&x[i..i + HOP], &mut r);
        let ms = t.elapsed().as_secs_f64() * 1e3;
        per.push(ms);
        for (hz, lv) in &r {
            writeln!(f, "{hop},{hz:?},{lv:?},{:.1}", ms * 1000.0).unwrap();
            if *hz > 0.0 { pitched.push(ms); }
            hop += 1;
        }
        i += HOP;
    }
    let (b, m, p99, mx) = stats(&per);
    writeln!(rows, "rust,tuner,Estimator.feed per hop (all),{},hop,{b:.4},{m:.4},{},p99 {p99:.3} ms max {mx:.3} ms; read+FFT plans {setup:.1} ms", per.len(), per.len()).unwrap();
    let (b, m, p99, _) = stats(&pitched);
    writeln!(rows, "rust,tuner,Estimator.feed per hop (pitched),{},hop,{b:.4},{m:.4},{},p99 {p99:.3} ms", pitched.len(), pitched.len()).unwrap();
    println!("tuner: {} hops, median {m:.4} ms/hop", per.len());
    for (k, &(d, fb, rep, cut)) in ECHOS.iter().enumerate() {
        let mut times = Vec::new();
        let mut wav = Vec::new();
        for _ in 0..5 {
            let t = Instant::now();
            wav = wav_write(&analog_echo_ir(d, fb, rep, cut, 48000), 48000);
            times.push(t.elapsed().as_secs_f64() * 1e3);
        }
        std::fs::write(format!("{work}/echo-rust-{k}.wav"), &wav).unwrap();
        let (b, m, _, _) = stats(&times);
        writeln!(rows, "rust,echo,\"analog_echo({d:?}, {fb}, {rep}, {cut:?})\",1,call,{b:.4},{m:.4},5,{} bytes", wav.len()).unwrap();
        println!("echo {k}: best {b:.3} ms");
    }
}
