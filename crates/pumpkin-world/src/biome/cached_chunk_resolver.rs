use std::sync::PoisonError;

use dashmap::DashMap;
use pumpkin_util::math::{square_f64, vector2::Vector2};
use rustc_hash::FxBuildHasher;

use crate::chunk::ChunkData;
use crate::chunk::palette::SectionBiomePalette;
use crate::generation::biome::corner_offset;
use crate::level::SyncChunk;

const QUART_PER_SECTION: usize = 4;
const MARGIN: i32 = 1;
const SIZE: usize = 6;
const CELLS: usize = 5;
const BLOCKS_PER_QUART: usize = 4;
const BLOCKS_PER_CELL: usize = BLOCKS_PER_QUART.pow(3);
const CORNERS: usize = 8;

pub struct CachedChunkBiomeResolver {
    noise_biomes: Box<[u8]>,
    fiddle: Box<[[f64; 3]]>,
    y_size: usize,
}

impl CachedChunkBiomeResolver {
    // Vanilla reads the margin from neighbours that are at least at the noise biome status. A
    // neighbour that isn't loaded here is replaced by the chunk's own edge.
    #[must_use]
    pub fn new(
        chunk: &ChunkData,
        loaded_chunks: &DashMap<Vector2<i32>, SyncChunk, FxBuildHasher>,
        biome_zoom_seed: i64,
    ) -> Self {
        let chunk_min_quart_x = chunk.x << 2;
        let chunk_min_quart_z = chunk.z << 2;
        let min_quart_x = chunk_min_quart_x - MARGIN;
        let min_quart_y = (chunk.section.min_y >> 2) - MARGIN;
        let min_quart_z = chunk_min_quart_z - MARGIN;
        let y_size = chunk.section.count * QUART_PER_SECTION + 2 * MARGIN as usize;
        let len = SIZE * y_size * SIZE;
        let mut noise_biomes = vec![0u8; len].into_boxed_slice();
        let mut fiddle = vec![[0.0; 3]; len].into_boxed_slice();
        let own_pos = Vector2::new(chunk.x, chunk.z);

        for x in 0..SIZE {
            for z in 0..SIZE {
                let quart_x = min_quart_x + x as i32;
                let quart_z = min_quart_z + z as i32;
                let pos = Vector2::new(quart_x >> 2, quart_z >> 2);
                let neighbour = if pos == own_pos {
                    None
                } else {
                    loaded_chunks.get(&pos).map(|entry| entry.value().clone())
                };
                let (source, source_x, source_z) = neighbour.as_deref().map_or_else(
                    || {
                        (
                            chunk,
                            quart_x.clamp(chunk_min_quart_x, chunk_min_quart_x + 3),
                            quart_z.clamp(chunk_min_quart_z, chunk_min_quart_z + 3),
                        )
                    },
                    |neighbour| (neighbour, quart_x, quart_z),
                );

                let sections = source
                    .section
                    .biome_sections
                    .read()
                    .unwrap_or_else(PoisonError::into_inner);
                let source_min_quart_y = source.section.min_y >> 2;
                let source_max_rel_y = (sections.len() * QUART_PER_SECTION).max(1) as i32 - 1;
                for y in 0..y_size {
                    let index = Self::index(x, y, z, y_size);
                    let quart_y = min_quart_y + y as i32;
                    let rel_y = (quart_y - source_min_quart_y).clamp(0, source_max_rel_y);
                    noise_biomes[index] =
                        sections.get((rel_y >> 2) as usize).map_or(0, |section| {
                            section.get(
                                (source_x & 3) as usize,
                                (rel_y & 3) as usize,
                                (source_z & 3) as usize,
                            )
                        });
                    fiddle[index] = corner_offset(biome_zoom_seed, quart_x, quart_y, quart_z);
                }
            }
        }

        Self {
            noise_biomes,
            fiddle,
            y_size,
        }
    }

    #[must_use]
    pub fn fill_sections(&self) -> Box<[SectionBiomePalette]> {
        let sections = (self.y_size - 2 * MARGIN as usize) / QUART_PER_SECTION;
        (0..sections)
            .map(|index| self.fill_section(index))
            .collect()
    }

    #[must_use]
    pub fn fill_section(&self, section_index: usize) -> SectionBiomePalette {
        let min_quart_y_in_section = section_index * QUART_PER_SECTION + MARGIN as usize;
        let noise_biome = self.noise_biome(1, min_quart_y_in_section, 1);
        if !self.has_several_possible_biomes(min_quart_y_in_section, noise_biome) {
            return SectionBiomePalette::Homogeneous(noise_biome);
        }

        let min_quart_y_below_section = min_quart_y_in_section - 1;
        // Interpolate by cell, retaining the palette's original y/z/x input order.
        let mut interpolated = [[0; BLOCKS_PER_CELL]; CELLS * CELLS * CELLS];
        for quart_x in 0..CELLS {
            for quart_y in 0..CELLS {
                for quart_z in 0..CELLS {
                    let cell = Self::cell_index(quart_x, quart_y, quart_z);
                    let base = [quart_x, min_quart_y_below_section + quart_y, quart_z];
                    if let Some(biome) = self.uniform_cell(base[0], base[1], base[2]) {
                        interpolated[cell].fill(biome);
                        continue;
                    }
                    let x_range = Self::section_cell_offsets(quart_x);
                    let y_range = Self::section_cell_offsets(quart_y);
                    let z_range = Self::section_cell_offsets(quart_z);
                    let (corners, costs) = self.cell_corner_costs(base);
                    let values = &mut interpolated[cell];
                    for y in y_range {
                        for x in x_range.clone() {
                            let xy: [f64; CORNERS] =
                                std::array::from_fn(|i| costs[0][x][i] + costs[1][y][i]);
                            for z in z_range.clone() {
                                // Ties must pick the first corner, exactly as in the vanilla loop.
                                let distances = std::array::from_fn(|i| xy[i] + costs[2][z][i]);
                                values[Self::block_index(x, y, z)] =
                                    corners[Self::closest_corner(distances)];
                            }
                        }
                    }
                }
            }
        }
        SectionBiomePalette::from_fn(|x, y, z| {
            let [x, y, z] = [x + 2, y + 2, z + 2];
            let cell = Self::cell_index(
                x / BLOCKS_PER_QUART,
                y / BLOCKS_PER_QUART,
                z / BLOCKS_PER_QUART,
            );
            interpolated[cell][Self::block_index(
                x % BLOCKS_PER_QUART,
                y % BLOCKS_PER_QUART,
                z % BLOCKS_PER_QUART,
            )]
        })
    }

    #[inline]
    fn closest_corner(distances: [f64; CORNERS]) -> usize {
        let closer = |a, b| if distances[a] > distances[b] { b } else { a };
        let offsets = [closer(0, 1), closer(2, 3), closer(4, 5), closer(6, 7)];
        closer(
            closer(offsets[0], offsets[1]),
            closer(offsets[2], offsets[3]),
        )
    }

    const fn cell_index(x: usize, y: usize, z: usize) -> usize {
        (x * CELLS + y) * CELLS + z
    }

    const fn block_index(x: usize, y: usize, z: usize) -> usize {
        (y * BLOCKS_PER_QUART + z) * BLOCKS_PER_QUART + x
    }

    // Section-edge cells contribute only two blocks along the boundary axis.
    fn section_cell_offsets(cell: usize) -> std::ops::Range<usize> {
        if cell == 0 {
            2..BLOCKS_PER_QUART
        } else if cell == CELLS - 1 {
            0..2
        } else {
            0..BLOCKS_PER_QUART
        }
    }

    fn cell_corner_costs(
        &self,
        [x, y, z]: [usize; 3],
    ) -> ([u8; CORNERS], [[[f64; CORNERS]; BLOCKS_PER_QUART]; 3]) {
        let mut biomes = [0; CORNERS];
        let mut costs = [[[0.0; CORNERS]; BLOCKS_PER_QUART]; 3];
        for (i, biome) in biomes.iter_mut().enumerate() {
            let offsets = [(i >> 2) & 1, (i >> 1) & 1, i & 1];
            let index = Self::index(x + offsets[0], y + offsets[1], z + offsets[2], self.y_size);
            let fiddle = self.fiddle[index];
            *biome = self.noise_biomes[index];
            for (axis, axis_costs) in costs.iter_mut().enumerate() {
                for (block, block_costs) in axis_costs.iter_mut().enumerate() {
                    let fract = block as f64 / BLOCKS_PER_QUART as f64 - offsets[axis] as f64;
                    block_costs[i] = square_f64(fract + fiddle[axis]);
                }
            }
        }
        (biomes, costs)
    }

    fn has_several_possible_biomes(&self, min_quart_y_in_section: usize, first: u8) -> bool {
        (0..SIZE).any(|x| {
            (0..SIZE).any(|z| {
                (0..SIZE).any(|y| self.noise_biome(x, min_quart_y_in_section + y - 1, z) != first)
            })
        })
    }

    fn uniform_cell(&self, quart_x: usize, quart_y: usize, quart_z: usize) -> Option<u8> {
        let first = self.noise_biome(quart_x, quart_y, quart_z);
        let uniform = (0..8).all(|corner| {
            self.noise_biome(
                quart_x + ((corner >> 2) & 1),
                quart_y + ((corner >> 1) & 1),
                quart_z + (corner & 1),
            ) == first
        });
        uniform.then_some(first)
    }

    fn noise_biome(&self, quart_x: usize, quart_y: usize, quart_z: usize) -> u8 {
        self.noise_biomes[Self::index(quart_x, quart_y, quart_z, self.y_size)]
    }

    const fn index(quart_x: usize, quart_y: usize, quart_z: usize, y_size: usize) -> usize {
        (quart_x * SIZE + quart_z) * y_size + quart_y
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn reference_biome(
        resolver: &CachedChunkBiomeResolver,
        section: usize,
        x: usize,
        y: usize,
        z: usize,
    ) -> u8 {
        let [x, y, z] = [x + 2, section * 16 + y + 2, z + 2];
        let fractions = [x & 3, y & 3, z & 3].map(|v| v as f64 / 4.0);
        let base = [x >> 2, y >> 2, z >> 2];
        let mut nearest_distance = f64::INFINITY;
        let mut nearest_biome = 0;
        for i in 0..8 {
            let dx = (i >> 2) & 1;
            let dy = (i >> 1) & 1;
            let dz = i & 1;
            let index = CachedChunkBiomeResolver::index(
                base[0] + dx,
                base[1] + dy,
                base[2] + dz,
                resolver.y_size,
            );
            let [fx, fy, fz] = resolver.fiddle[index];
            let distance = square_f64((fractions[0] - dx as f64) + fx)
                + square_f64((fractions[1] - dy as f64) + fy)
                + square_f64((fractions[2] - dz as f64) + fz);
            if distance < nearest_distance {
                nearest_distance = distance;
                nearest_biome = resolver.noise_biomes[index];
            }
        }
        nearest_biome
    }

    #[test]
    fn preserves_interpolated_biomes_and_palette_order() {
        for fixture in 0..4 {
            let y_size = 3 * QUART_PER_SECTION + 2;
            let mut resolver = CachedChunkBiomeResolver {
                noise_biomes: vec![1; SIZE * y_size * SIZE].into_boxed_slice(),
                fiddle: vec![[0.0; 3]; SIZE * y_size * SIZE].into_boxed_slice(),
                y_size,
            };
            for x in 0..SIZE {
                for z in 0..SIZE {
                    for y in 0..y_size {
                        let i = CachedChunkBiomeResolver::index(x, y, z, y_size);
                        resolver.noise_biomes[i] = match fixture {
                            0 => 1,
                            1 => u8::from(x == 0 && z < 2),
                            2 => ((x + y + z) % 2) as u8,
                            _ => ((x * 11 + y * 7 + z * 13) % 29) as u8,
                        };
                        if fixture != 2 {
                            // Mixed parity with zero offsets deliberately exercises exact ties.
                            resolver.fiddle[i] =
                                corner_offset(123, x as i32 - 41, y as i32 - 17, z as i32 + 3);
                        }
                    }
                }
            }
            for section in 0..3 {
                let actual = resolver.fill_section(section);
                let expected = SectionBiomePalette::from_fn(|x, y, z| {
                    reference_biome(&resolver, section, x, y, z)
                });
                assert_eq!(
                    actual.to_palette_and_packed_data(8),
                    expected.to_palette_and_packed_data(8),
                    "fixture {fixture}, section {section}"
                );
            }
        }
    }
}
