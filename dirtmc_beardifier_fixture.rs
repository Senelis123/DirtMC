use super::*;
use crate::generation::{
    generator::WorldGenerator,
    get_world_gen,
    proto_chunk::ProtoChunk,
    structure::structures::{StructureInstance, jigsaw::PoolElementStructurePiece},
};
use pumpkin_data::{dimension::Dimension, structures::StructureKeys};
use pumpkin_util::world_seed::Seed;
use std::{
    fs::File,
    io::{BufWriter, Write},
};

fn bytes_for_noise(replay: &mut impl Write, chunk: &ProtoChunk) -> std::io::Result<()> {
    for z in 0..16 {
        for x in 0..16 {
            for y in 0..i32::from(chunk.height()) {
                replay.write_all(&chunk.get_block_state_raw(x, y, z).as_u16().to_le_bytes())?;
            }
        }
    }
    Ok(())
}

#[test]
fn structure_adaptation_replay_matches_exact_block_states() -> Result<(), Box<dyn std::error::Error>>
{
    let output = std::env::var_os("DIRTMC_BEARD_REPLAY").expect("runner must name an output");
    let mut out = BufWriter::new(File::create(output)?);
    let seed = Seed(4458871359951470451);
    let world = get_world_gen(seed, Dimension::OVERWORLD, false, Vec::new(), String::new());
    let WorldGenerator::Noise(generator) = &*world else {
        unreachable!()
    };
    let targets = [
        (-92, 17, StructureKeys::VillageSavanna),
        (-88, -97, StructureKeys::TrialChambers),
    ];
    for (x, z, key) in targets {
        let build = |has_structures: bool| {
            let mut chunk = ProtoChunk::new(x, z, &world);
            chunk.step_to_biomes(generator);
            chunk.set_structure_starts(generator);
            if has_structures {
                let Some(StructureInstance::Start(start)) = chunk.structure_starts.get(&key) else {
                    panic!("fixture has no expected structure start at {x},{z}");
                };
                let cx = x * 16;
                let cz = z * 16;
                let collector = start.collector.lock().unwrap();
                let near = collector
                    .pieces
                    .iter()
                    .filter_map(|p| p.as_any().downcast_ref::<PoolElementStructurePiece>())
                    .filter(|p| {
                        p.piece
                            .bounding_box
                            .intersects_raw_xz(cx - 12, cz - 12, cx + 27, cz + 27)
                    })
                    .flat_map(|p| p.junctions.iter())
                    .filter(|j| {
                        j.source_x > cx - 12
                            && j.source_x < cx + 27
                            && j.source_z > cz - 12
                            && j.source_z < cz + 27
                    })
                    .count();
                assert!(near >= 1, "fixture has no applicable junctions at {x},{z}");
                println!("BEARDIFIER_FIXTURE={x},{z} {near} eligible junctions");
            }
            chunk.set_structure_references(generator);
            if !has_structures {
                chunk.structure_starts.clear();
                chunk.structure_references.clear();
            }
            chunk.step_to_noise(generator);
            chunk
        };
        let shaped = build(true);
        let unshaped = build(false);
        assert_eq!(shaped.height(), 384);
        let mut changed = 0;
        for z in 0..16 {
            for x in 0..16 {
                for y in 0..i32::from(shaped.height()) {
                    changed += usize::from(
                        shaped.get_block_state_raw(x, y, z)
                            != unshaped.get_block_state_raw(x, y, z),
                    );
                }
            }
        }
        assert!(changed > 0, "structures did not affect terrain");
        println!("BEARDIFIER_EFFECT={x},{z} {changed} changed block states against no structures");
        bytes_for_noise(&mut out, &shaped)?;
        bytes_for_noise(&mut out, &unshaped)?;
    }
    // Check the exact signed extents and mixed vertical roles at the public sampler
    // boundary as well as the generated noise terrain above.
    let shape = Beardifier::new(
        vec![
            BeardifierStructure {
                bounding_box: BlockBox::new(0, 0, 0, 2, 5, 2),
                terrain_adaptation: TerrainAdaptation::BeardThin,
                ground_level_delta: 2,
            },
            BeardifierStructure {
                bounding_box: BlockBox::new(4, 2, -5, 8, 8, 2),
                terrain_adaptation: TerrainAdaptation::BeardBox,
                ground_level_delta: -2,
            },
        ],
        vec![BeardifierJunction {
            x: 0,
            ground_y: 0,
            z: 0,
        }],
        Some(BlockBox::new(-16, -16, -16, 16, 16, 16)),
    );
    for dz in -15..=15 {
        for dx in -15..=15 {
            for dy in -15..=15 {
                out.write_all(
                    &shape
                        .sample_value_unchecked(dx, dy, dz)
                        .to_bits()
                        .to_le_bytes(),
                )?;
            }
        }
    }
    out.flush()?;
    Ok(())
}
