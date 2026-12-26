use pumpkin_util::noise::{perlin::{Noise, PerlinNoise, SmearedPerlinNoise}, volume::DensityVolume};
use pumpkin_util::random::xoroshiro128::Xoroshiro;
use std::{io::{self, Write}, hint::black_box, time::Instant};

fn make_replay() -> io::Result<()> {
    let mut out = io::BufWriter::new(io::stdout().lock());
    for seed in [0, 1, 42, u64::MAX] {
        let mut random = Xoroshiro::from_seed(seed);
        let p = PerlinNoise::new(&mut random);
        for fudge in [0.001, 0.125, 1.0, 32.0] {
            let s = SmearedPerlinNoise::new(&mut random, fudge);
            for (scale, y_scale) in [(1.0, 0.0), (-0.25, -0.125), (0.0625, 0.03125), (2.0, 8.0), (1.0/80.0, 1.0/160.0)] {
                for volume in [
                    DensityVolume::new(5,49,5,-16,-64,24,4,8,4),
                    DensityVolume::new(5,49,5,-30_000_000,-64,30_000_000,4,8,4),
                    DensityVolume::with_block_step(2,3,2,16,16_777_212,-16),
                    DensityVolume::with_block_step(7, 385, 3, 72, -192, -64),
                    DensityVolume::with_block_step(5, 1, 1, -1, -2, -3),
                    DensityVolume::new(33, 45, 4, -17, -67, 31, 4, 9, 4),
                ] {
                    for variant in [&p as &dyn Noise, &s as &dyn Noise] {
                        let mut buf: Vec<f32> = (0..volume.size()+2).map(|i| ((i % 11) as f32 - 5.0) / 7.0).collect();
                        variant.add_to_volume(&mut buf, &volume, scale, y_scale, -0.37);
                        for val in buf { out.write_all(&val.to_bits().to_le_bytes())?; }
                    }
                }
            }
        }
    }
    out.flush()
}

fn run_case(noise: &dyn Noise, volume: DensityVolume, scale: f64, ys: f64, count: usize) -> f64 {
    let mut buf = vec![0.0f32; volume.size()];
    let start = Instant::now();
    for _ in 0..count {
        buf.fill(0.0);
        noise.add_to_volume(black_box(&mut buf), black_box(&volume), black_box(scale), black_box(ys), 0.7);
        black_box(&buf);
    }
    start.elapsed().as_secs_f64() * 1e9 / (count * volume.size()) as f64
}

fn main() -> io::Result<()> {
    if std::env::args().nth(1).as_deref() == Some("replay") {return make_replay();}
    let mut random = Xoroshiro::from_seed(123456);
    let p = PerlinNoise::new(&mut random);
    let s = SmearedPerlinNoise::new(&mut random, 0.125);
    let chunk = DensityVolume::new(5,49,5,864,-64,-576,4,8,4);
    let dense = DensityVolume::with_block_step(16,384,16,-80,-64,384);
    let slab = DensityVolume::with_block_step(16,1,16,-80,-64,384);
    println!("{:.5},{:.5},{:.5},{:.5},{:.5},{:.5}",
         run_case(&p,chunk,0.03125,0.028,8500), run_case(&s,chunk,0.03125,0.028,8500),
         run_case(&p,dense,0.1875,0.25,100), run_case(&s,dense,0.1875,0.25,100),
         run_case(&p,slab,0.03125,0.0,15000), run_case(&s,slab,0.03125,0.0,15000));
    Ok(())
}
