//! A port of tone3000.analog_echo (no reverb, no wet_db) + wav_write (experiments D43).

pub const ECHO_TRIM_GUARD_DB: f64 = -79.0;

pub fn analog_echo_ir(delay_ms: f64, feedback: f64, repeats: usize, cutoff_hz: f64, rate: usize) -> Vec<f64> {
    let d = (rate as f64 * delay_ms / 1000.0) as usize;
    let mut h = vec![0.0f64; d * (repeats + 1) + rate / 10];
    let a = (-2.0 * std::f64::consts::PI * cutoff_hz / rate as f64).exp();
    let mut pulse = vec![0.0f64; 1 + rate / 20];
    pulse[0] = 1.0;
    let mut y = vec![0.0f64; pulse.len()];
    for k in 1..=repeats {
        let mut prev = 0.0;
        for (i, &v) in pulse.iter().enumerate() {
            prev = (1.0 - a) * v + a * prev;
            y[i] = prev;
        }
        let mut prev = 0.0;
        let g = if k > 1 { feedback } else { 1.0 };
        for (i, &v) in y.iter().enumerate() {
            prev = (1.0 - a) * v + a * prev;
            pulse[i] = prev * g;
        }
        for (i, &v) in pulse.iter().enumerate() {
            h[k * d + i] += v;
        }
    }
    let peak = h.iter().fold(0.0f64, |m, v| m.max(v.abs()));
    let last = h.iter().rposition(|v| v.abs() > peak * 1e-3).unwrap();
    let end = (last + rate / 50).min(h.len());
    h.truncate(end);
    for v in h.iter_mut() {
        *v /= peak;
    }
    let peak = h.iter().fold(0.0f64, |m, v| m.max(v.abs()));
    for v in h.iter_mut() {
        *v = *v / peak * 0.9;
    }
    h[0] = 10f64.powf(ECHO_TRIM_GUARD_DB / 20.0);
    h
}

pub fn wav_write(samples: &[f64], rate: u32) -> Vec<u8> {
    let n = samples.len() + samples.len() % 2;
    let mut pcm = Vec::with_capacity(n * 3);
    for i in 0..n {
        let v = if i < samples.len() { samples[i] } else { 0.0 };
        let s = ((v * 8388607.0).round_ties_even() as i64).clamp(-8388608, 8388607) as i32;
        pcm.extend_from_slice(&s.to_le_bytes()[..3]);
    }
    let mut out = Vec::with_capacity(44 + pcm.len());
    out.extend_from_slice(b"RIFF");
    out.extend_from_slice(&((4 + 8 + 16 + 8 + pcm.len()) as u32).to_le_bytes());
    out.extend_from_slice(b"WAVEfmt ");
    out.extend_from_slice(&16u32.to_le_bytes());
    out.extend_from_slice(&1u16.to_le_bytes());
    out.extend_from_slice(&1u16.to_le_bytes());
    out.extend_from_slice(&rate.to_le_bytes());
    out.extend_from_slice(&(rate * 3).to_le_bytes());
    out.extend_from_slice(&3u16.to_le_bytes());
    out.extend_from_slice(&24u16.to_le_bytes());
    out.extend_from_slice(b"data");
    out.extend_from_slice(&(pcm.len() as u32).to_le_bytes());
    out.extend_from_slice(&pcm);
    out
}
