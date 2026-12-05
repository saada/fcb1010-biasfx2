//! The minimal GuitarMood-like window in Slint (experiments D43): a title, an EXP meter bar and its
//! value, 800x480, rendered by Slint's software renderer into memory (no display needed, like Qt's
//! offscreen platform). Idle for IDLE_S, then the value moves at 100 Hz for STREAM_S, then exit.
//! Prints FIRST_FRAME <CLOCK_MONOTONIC s> and the frame counts per phase.
use slint::platform::software_renderer::{MinimalSoftwareWindow, PremultipliedRgbaColor, RepaintBufferType};
use slint::platform::{Platform, WindowAdapter};
use std::rc::Rc;
use std::time::{Duration, Instant};

slint::slint! {
    export component Main inherits Window {
        in property <int> value: 0;
        width: 800px; height: 480px;
        background: #1e1e2e;
        Text { x: 32px; y: 32px; text: "GuitarMood · minimal"; color: #cdd6f4; font-size: 32px; }
        Text { x: 32px; y: 96px; text: "EXP A  " + value; color: #a6adc8; font-size: 24px; }
        Rectangle { x: 32px; y: 150px; width: 736px; height: 40px; background: #313244; border-radius: 6px;
            Rectangle { x: 0px; y: 0px; width: parent.width * value / 127; height: 40px; background: #a6e3a1; border-radius: 6px; }
        }
    }
}

struct P { window: Rc<MinimalSoftwareWindow>, t0: Instant }

impl Platform for P {
    fn create_window_adapter(&self) -> Result<Rc<dyn WindowAdapter>, slint::PlatformError> { Ok(self.window.clone()) }
    fn duration_since_start(&self) -> Duration { self.t0.elapsed() }
}

fn mono() -> f64 {
    let mut ts = std::mem::MaybeUninit::<[i64; 2]>::uninit();
    unsafe extern "C" { fn clock_gettime(c: i32, t: *mut [i64; 2]) -> i32; }
    unsafe { clock_gettime(1, ts.as_mut_ptr()); let t = ts.assume_init(); t[0] as f64 + t[1] as f64 * 1e-9 }
}

fn main() {
    let idle_s: f64 = std::env::var("IDLE_S").ok().and_then(|v| v.parse().ok()).unwrap_or(30.0);
    let stream_s: f64 = std::env::var("STREAM_S").ok().and_then(|v| v.parse().ok()).unwrap_or(30.0);
    let t0 = Instant::now();
    let window = MinimalSoftwareWindow::new(RepaintBufferType::ReusedBuffer);
    slint::platform::set_platform(Box::new(P { window: window.clone(), t0 })).unwrap();
    let ui = Main::new().unwrap();
    window.set_size(slint::PhysicalSize::new(800, 480));
    ui.show().unwrap();
    let mut buf = vec![PremultipliedRgbaColor::default(); 800 * 480];
    let (mut frames_idle, mut frames_stream, mut first) = (0u64, 0u64, false);
    let timer = slint::Timer::default();
    let mut streaming = false;
    let weak = ui.as_weak();
    let mut i = 0i32;
    let tick = Rc::new(std::cell::Cell::new(0i32));
    loop {
        let t = t0.elapsed().as_secs_f64();
        if !streaming && t >= idle_s {
            streaming = true;
            let w = weak.clone();
            let tick = tick.clone();
            timer.start(slint::TimerMode::Repeated, Duration::from_millis(10), move || {
                let k = tick.get() + 1;
                tick.set(k);
                let ph = (k % 200) as f64 / 200.0;
                w.upgrade().unwrap().set_value((127.0 * (1.0 - 2.0 * ph).abs()).round() as i32);
            });
        }
        if t >= idle_s + stream_s {
            break;
        }
        slint::platform::update_timers_and_animations();
        window.draw_if_needed(|r| {
            r.render(&mut buf, 800);
            if !first {
                first = true;
                println!("FIRST_FRAME {:.6}", mono());
            }
            if streaming { frames_stream += 1 } else { frames_idle += 1 }
        });
        i += 1;
        let next = slint::platform::duration_until_next_timer_update().unwrap_or(Duration::from_millis(250));
        let until_phase = Duration::from_secs_f64(((idle_s - t).max(0.0)).min(0.25)).max(Duration::from_millis(1));
        let wait = if window.has_active_animations() { Duration::from_millis(16) } else { next.min(until_phase).max(Duration::from_micros(500)) };
        // a display would pace frames at 60 Hz: never render faster than that
        std::thread::sleep(wait.max(Duration::from_millis(if streaming { 16 } else { 0 })));
    }
    std::hint::black_box(i);
    println!("FRAMES idle {frames_idle} stream {frames_stream}");
}
