use crate::{
    chunk_system::{Chunk, generation_cache::SurfaceBiomeNeighborhood},
    generation::{
        generator::{VanillaGenerator, WorldGenerator},
        proto_chunk::ProtoChunk,
    },
};
use pumpkin_data::dimension::Dimension;
use pumpkin_util::world_seed::Seed;
use std::sync::Arc;

fn surface_chunk(world: &WorldGenerator, x: i32, z: i32) -> ProtoChunk {
    let WorldGenerator::Noise(generator) = world else {
        unreachable!()
    };
    let mut surface = SurfaceBiomeNeighborhood::new(x, z);
    for nx in x - 1..=x + 1 {
        for nz in z - 1..=z + 1 {
            if nx == x && nz == z {
                continue;
            }
            let mut neighbor = ProtoChunk::new(nx, nz, world);
            neighbor.step_to_biomes(generator);
            assert!(surface.push_chunk(&Chunk::Proto(Box::new(neighbor))));
        }
    }
    let mut center = ProtoChunk::new(x, z, world);
    center.step_to_biomes(generator);
    let chunk = Chunk::Proto(Box::new(center));
    assert!(surface.push_chunk(&chunk));
    let Chunk::Proto(mut center) = chunk else {
        unreachable!()
    };
    center.set_structure_starts(generator);
    center.set_structure_references(generator);
    center.step_to_noise(generator);
    center.step_to_surface(generator, &surface);
    *center
}

#[test]
fn exact_surface_program_matches_tree() {
    let cases = [
        ("overworld", Dimension::OVERWORLD, true),
        ("amplified", Dimension::OVERWORLD, true),
        ("nether", Dimension::THE_NETHER, true),
        ("end", Dimension::THE_END, false),
    ];
    let offsets = [
        (0, 0),
        (-17, 13),
        (15, -17),
        (-92, 17),
        (-88, -97),
        (257, -193),
        (3, -2),
        (44, 33),
    ];
    let mut positions = 0usize;
    for seed in [4458871359951470451i64, -791283059719552614] {
        for (name, dimension, expect_program) in &cases {
            let mut baseline = VanillaGenerator::new_with_settings(
                Seed(seed as u64),
                dimension.clone(),
                Some(name),
            );
            let candidate = VanillaGenerator::new_with_settings(
                Seed(seed as u64),
                dimension.clone(),
                Some(name),
            );
            assert_eq!(
                candidate.surface_program.is_some(),
                *expect_program,
                "{name}"
            );
            if let Some(prepared) = &candidate.surface_program {
                assert!(prepared.matches(candidate.surface_rule));
                assert!(
                    !prepared.matches(
                        pumpkin_data::material_rule::MaterialRule::from_name("end").unwrap()
                    )
                );
            }
            baseline.surface_program = None;
            let base_world = WorldGenerator::Noise(Arc::new(baseline));
            let candidate_world = WorldGenerator::Noise(Arc::new(candidate));
            for (x, z) in offsets {
                let a = surface_chunk(&base_world, x, z);
                let b = surface_chunk(&candidate_world, x, z);
                assert_eq!(a.height(), b.height());
                assert_eq!(a.bottom_y(), b.bottom_y());
                assert!((128..=384).contains(&a.height()));
                let mut distinct = std::collections::BTreeSet::new();
                for lx in 0..16 {
                    for lz in 0..16 {
                        for y in 0..i32::from(a.height()) {
                            let left = a.get_block_state_raw(lx, y, lz);
                            let right = b.get_block_state_raw(lx, y, lz);
                            assert_eq!(left, right, "{name} {seed} {x}/{z}: {lx}/{y}/{lz}");
                            positions += 1;
                            distinct.insert(left.as_u16());
                        }
                    }
                }
                println!(
                    "SURFACE_TERRAIN={seed}|{name}|{x}|{z}|{}|{}",
                    a.height(),
                    distinct.len()
                );
            }
        }
    }
    println!("SURFACE_BLOCK_POSITIONS={positions}");
}
