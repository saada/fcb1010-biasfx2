//! A port of guitarmood/src/guitarmood/tuner.py Estimator + guitar_match.yin (experiments D43):
//! every 1024-sample hop, YIN on the last 8192 samples, then the strongest of harmonics 1-3
//! refined by its phase advance over the hop.

use realfft::num_complex::Complex64;
use realfft::{ComplexToReal, RealFftPlanner, RealToComplex};
use std::f64::consts::PI;
use std::sync::Arc;

pub const WINDOW: usize = 8192;
pub const HOP: usize = 1024;
const GATE_DB: f64 = -60.0;
const F0_MIN: f64 = 55.0;
const F0_MAX: f64 = 1100.0;
const YIN_THRESHOLD: f64 = 0.15;

pub struct Estimator {
    sr: f64,
    buf: Vec<f64>,
    win: Vec<f64>,
    prev_spec: Option<Vec<Complex64>>,
    pending: Vec<f64>,
    fft_win: Arc<dyn RealToComplex<f64>>,
    fft_2w: Arc<dyn RealToComplex<f64>>,
    ifft_2w: Arc<dyn ComplexToReal<f64>>,
    // scratch
    tmp: Vec<f64>,
    spec: Vec<Complex64>,
    pad_a: Vec<f64>,
    pad_b: Vec<f64>,
    sa: Vec<Complex64>,
    sb: Vec<Complex64>,
    r: Vec<f64>,
    sq: Vec<f64>,
    d: Vec<f64>,
    dn: Vec<f64>,
}

fn princarg(x: f64) -> f64 {
    // numpy: (x + pi) % (2 pi) - pi, with a floor modulo (sign of the divisor)
    let m = 2.0 * PI;
    let y = x + PI;
    let mut r = y % m;
    if r != 0.0 && (r < 0.0) != (m < 0.0) {
        r += m;
    }
    r - PI
}

impl Estimator {
    pub fn new(sr: f64) -> Self {
        let mut planner = RealFftPlanner::<f64>::new();
        let fft_win = planner.plan_fft_forward(WINDOW);
        let fft_2w = planner.plan_fft_forward(2 * WINDOW);
        let ifft_2w = planner.plan_fft_inverse(2 * WINDOW);
        // np.hanning(M): 0.5 - 0.5 cos(2 pi n / (M - 1))
        let win = (0..WINDOW).map(|n| 0.5 - 0.5 * (2.0 * PI * n as f64 / (WINDOW - 1) as f64).cos()).collect();
        Estimator {
            sr, buf: vec![0.0; WINDOW], win, prev_spec: None, pending: Vec::new(),
            tmp: vec![0.0; WINDOW], spec: fft_win.make_output_vec(),
            pad_a: vec![0.0; 2 * WINDOW], pad_b: vec![0.0; 2 * WINDOW],
            sa: fft_2w.make_output_vec(), sb: fft_2w.make_output_vec(), r: vec![0.0; 2 * WINDOW],
            sq: vec![0.0; WINDOW + 1], d: Vec::new(), dn: Vec::new(),
            fft_win, fft_2w, ifft_2w,
        }
    }

    /// -> one (hz or 0, level dBFS) per hop completed by these samples.
    pub fn feed(&mut self, x: &[f64], out: &mut Vec<(f64, f64)>) {
        self.pending.extend_from_slice(x);
        while self.pending.len() >= HOP {
            self.buf.copy_within(HOP.., 0);
            self.buf[WINDOW - HOP..].copy_from_slice(&self.pending[..HOP]);
            self.pending.drain(..HOP);
            let r = self.estimate();
            out.push(r);
        }
    }

    fn estimate(&mut self) -> (f64, f64) {
        let tail = &self.buf[WINDOW - 2048..];
        let level = 10.0 * (tail.iter().map(|v| v * v).sum::<f64>() / 2048.0 + 1e-12).log10();
        for i in 0..WINDOW {
            self.tmp[i] = self.buf[i] * self.win[i];
        }
        self.fft_win.process(&mut self.tmp, &mut self.spec).unwrap();
        let spec = self.spec.clone();
        let prev = self.prev_spec.replace(spec);
        if level < GATE_DB {
            return (0.0, level);
        }
        let f0 = self.yin();
        let Some(prev) = prev else { return (f0, level) };
        if f0 == 0.0 {
            return (f0, level);
        }
        let spec = self.prev_spec.as_ref().unwrap();
        let df = self.sr / WINDOW as f64;
        let mut best: Option<(usize, usize)> = None;
        let mut best_mag = 0.0;
        for k in 1..=3usize {
            let b = (k as f64 * f0 / df).round_ties_even() as i64;
            if b <= 1 || b >= spec.len() as i64 - 1 {
                continue;
            }
            let b = b as usize;
            // np.argmax: the first of equal maxima
            let mut j = 0;
            let mut m = spec[b - 1].norm();
            for (i, c) in spec[b..b + 2].iter().enumerate() {
                if c.norm() > m {
                    m = c.norm();
                    j = i + 1;
                }
            }
            let b = b - 1 + j;
            let mag = spec[b].norm();
            if mag > best_mag * (if k == 1 { 1.0 } else { 1.6 }) {
                best = Some((k, b));
                best_mag = mag;
            }
        }
        let Some((k, b)) = best else { return (f0, level) };
        let omega = 2.0 * PI * b as f64 / WINDOW as f64;
        let dphi = princarg(spec[b].arg() - prev[b].arg() - omega * HOP as f64);
        let fk = (omega + dphi / HOP as f64) * self.sr / (2.0 * PI);
        let refined = fk / k as f64;
        if (1200.0 * (refined / f0).log2()).abs() > 30.0 {
            return (f0, level);
        }
        (refined, level)
    }

    /// guitar_match.yin for one frame of WINDOW samples.
    fn yin(&mut self) -> f64 {
        let width = WINDOW;
        let w = width / 2;
        let tmax = ((self.sr / F0_MIN) as usize + 2).min(w);
        let tmin = (self.sr / F0_MAX) as usize;
        // r = irfft(rfft(frame, 2w) * conj(rfft(a, 2w)))[:tmax]
        self.pad_a[..width].copy_from_slice(&self.buf);
        self.pad_a[width..].fill(0.0);
        self.pad_b[..w].copy_from_slice(&self.buf[..w]);
        self.pad_b[w..].fill(0.0);
        self.fft_2w.process(&mut self.pad_a, &mut self.sa).unwrap();
        self.fft_2w.process(&mut self.pad_b, &mut self.sb).unwrap();
        for (x, y) in self.sa.iter_mut().zip(self.sb.iter()) {
            *x *= y.conj();
        }
        // numpy's irfft ignores the imaginary parts of the DC and Nyquist bins
        let n = self.sa.len();
        self.sa[0].im = 0.0;
        self.sa[n - 1].im = 0.0;
        self.ifft_2w.process(&mut self.sa, &mut self.r).unwrap();
        let scale = 1.0 / (2 * width) as f64;
        self.sq[0] = 0.0;
        let mut acc = 0.0;
        for i in 0..width {
            acc += self.buf[i] * self.buf[i];
            self.sq[i + 1] = acc;
        }
        let e0 = self.sq[w];
        self.d.clear();
        for tau in 0..tmax {
            let et = self.sq[tau + w] - self.sq[tau];
            self.d.push((e0 + et - 2.0 * self.r[tau] * scale).max(0.0));
        }
        self.d[0] = 0.0;
        self.dn.clear();
        self.dn.push(1.0);
        let mut cm = 0.0;
        for tau in 1..tmax {
            cm += self.d[tau];
            let c = cm / tau as f64;
            self.dn.push(self.d[tau] / c.max(1e-20));
        }
        let row = &self.dn;
        let seg = &row[tmin..tmax - 1];
        let Some(mut t) = seg.iter().position(|&v| v < YIN_THRESHOLD) else { return 0.0 };
        while t + 1 < seg.len() && seg[t + 1] < seg[t] {
            t += 1;
        }
        let tau = t + tmin;
        let (y0, y1, y2) = (row[tau - 1], row[tau], row[tau + 1]);
        let den = y0 - 2.0 * y1 + y2;
        let tau = tau as f64 + if den.abs() > 1e-12 { 0.5 * (y0 - y2) / den } else { 0.0 };
        self.sr / tau
    }
}
