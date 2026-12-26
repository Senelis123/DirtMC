use super::*;
use crate::generation::{generator::WorldGenerator, get_world_gen, proto_chunk::ProtoChunk};
use pumpkin_data::dimension::Dimension;
use pumpkin_util::world_seed::Seed;
use std::fs::File;
use std::io::{BufWriter, Write};

#[test]
fn persisted_density_fill_replay() -> Result<(), Box<dyn std::error::Error>> {
    let output = std::env::var_os("DIRTMC_DENSITY_REPLAY").expect("runner must name an output");
    let mut out = BufWriter::new(File::create(output)?);
    let mut count = 0;
    let dimensions = [
        Dimension::OVERWORLD,
        Dimension::THE_NETHER,
        Dimension::THE_END,
    ];
    let targets = [
        (0, 0),
        (-17, 13),
        (15, -17),
        (-92, 17),
        (-88, -97),
        (257, -193),
        (3, -2),
        (44, 33),
    ];
    for seed in [4458871359951470451, -791283059719552614i64] {
        for (dimension_index, dimension) in dimensions.iter().enumerate() {
            let world = get_world_gen(
                Seed(seed as u64),
                dimension.clone(),
                false,
                Vec::new(),
                String::new(),
            );
            let WorldGenerator::Noise(generator) = &*world else {
                panic!("expected real noise-based dimensional generator");
            };
            for (x, z) in targets {
                let mut chunk = ProtoChunk::new(x, z, &world);
                chunk.step_to_biomes(generator);
                chunk.set_structure_starts(generator);
                chunk.set_structure_references(generator);
                chunk.step_to_noise(generator);
                let height = i32::from(chunk.height());
                assert!(height >= 128);
                let mut distinct = std::collections::BTreeSet::new();
                for z in 0..16 {
                    for x in 0..16 {
                        for y in 0..height {
                            let state = chunk.get_block_state_raw(x, y, z).as_u16();
                            distinct.insert(state);
                            out.write_all(&state.to_le_bytes())?;
                            count += 1;
                        }
                    }
                }
                assert!(!distinct.is_empty());
                println!(
                    "DENSITY_TERRAIN={seed}|{dimension_index}|{x}|{z}|{height}|{}",
                    distinct.len()
                );
            }
        }
    }
    println!("DENSITY_BLOCK_STATES={count}");
    println!(
        "DENSITY_SIMD_CELLS={}",
        DIRTMC_DENSITY_SIMD_CELLS.load(std::sync::atomic::Ordering::Relaxed)
    );

    // Exercise the native helper directly on complete and clipped cells, arbitrary
    // dimension steps, negative origins, signed zero, subnormals and huge finite input.
    let edges = [
        -f32::MAX,
        -f32::MAX / 16.,
        -1.,
        -f32::from_bits(1),
        -0.,
        0.,
        f32::from_bits(1),
        1.,
        f32::MAX / 16.,
        f32::MAX,
    ];
    let mut float_count = 0;
    for (w, h, dx, dy, dz) in [
        (4, 8, 0, 0, 0),
        (4, 8, 1, 2, 1),
        (4, 4, 1, 0, 0),
        (8, 8, 0, 3, 1),
        (4, 12, 0, 0, 1),
    ] {
        let interpolated = Interpolated::new(0, w, h, -f32::MAX, f32::MAX);
        let volume = DensityVolume::with_block_step(16, 18, 16, -16 + dx, -24 + dy, -16 + dz);
        let cells = DensityVolume::new(2, 2, 2, -16, -24, -16, w, h, w);
        let sentinel = f32::from_bits(0x20ababab);
        for a in edges {
            for b in edges {
                let mut values = vec![sentinel; volume.size() + 19];
                for z in 0..2 {
                    for x in 0..2 {
                        for y in 0..2 {
                            interpolated.fill_cell(
                                &mut values,
                                &volume,
                                &cells,
                                [x, y, z],
                                [a, b, b, a, b, a, a, b],
                            );
                        }
                    }
                }
                assert!(
                    values[..volume.size()]
                        .iter()
                        .any(|v| v.to_bits() != sentinel.to_bits())
                );
                assert!(
                    values[volume.size()..]
                        .iter()
                        .all(|v| v.to_bits() == sentinel.to_bits())
                );
                for value in values {
                    // NaN payload is not part of Rust float semantics. For all other values,
                    // including signed zeros and infinities, require exact bits.
                    let bits = if value.is_nan() {
                        0x7fc0_0000
                    } else {
                        value.to_bits()
                    };
                    out.write_all(&bits.to_le_bytes())?;
                    float_count += 1;
                }
            }
        }
    }
    println!("DENSITY_FLOAT_VALUES={float_count}");
    out.flush()?;
    Ok(())
}
