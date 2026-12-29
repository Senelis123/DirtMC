//! Anti-x-ray obfuscation of the blocks a player is not meant to see.
//!
//! The server keeps the real world; only the payload a client receives is rewritten. A block
//! that is hidden and not exposed to air is replaced by an ordinary block picked from the
//! replacement set with a hash of its own position and the chunk seed, so the same block looks
//! the same on every resend but different blocks do not form the real ore pattern.

use pumpkin_data::BlockStateId;

/// One section is 16 x 16 x 16 blocks, indexed `y << 8 | z << 4 | x`.
///
/// Built with explicit grouping: `y as usize << 8` parses as turbofish, not a shift.
const fn block_index(x: usize, y: usize, z: usize) -> usize {
    (y << 8) | (z << 4) | x
}

pub const SECTION_BLOCKS: usize = 4096;

/// A deterministic value for one block position, stable across resends of the same chunk.
#[must_use]
pub fn position_hash(seed: u64, index: usize, salt: u64) -> u64 {
    // SplitMix64: cheap, no allocation, and good enough to break the spatial pattern.
    let mut z = seed
        .wrapping_add(salt)
        .wrapping_add((index as u64).wrapping_mul(0x9E37_79B9_7F4A_7C15));
    z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    z ^ (z >> 31)
}

/// What an obfuscator needs to know about one section.
pub struct SectionObfuscation<'a> {
    /// The real block states of the section, indexed as [`SECTION_BLOCKS`] describes.
    pub states: &'a [BlockStateId],
    /// Blocks that must not be visible.
    pub hidden: &'a [BlockStateId],
    /// Blocks a hidden one may be replaced with. Must not be empty.
    pub replacements: &'a [BlockStateId],
    /// Seed for the replacement choice, normally the world seed mixed with the chunk position.
    pub seed: u64,
    /// Whether the section lies above the configured maximum height, in which case nothing is
    /// touched. A section is either entirely below or entirely above, never both.
    pub above_max_height: bool,
    /// Whether the section holds any hidden block at all. Lets the caller skip the copy.
    pub has_hidden: bool,
}

/// Rewrites the hidden, non-exposed blocks of one section.
///
/// Returns `None` when the section needs no change, so the caller can keep the real payload and
/// pay nothing. `exposed` answers whether the block at an index can be seen from air; the caller
/// owns that test because it needs the neighbouring sections and chunks.
#[must_use]
pub fn obfuscate_section(
    section: &SectionObfuscation<'_>,
    exposed: impl Fn(usize) -> bool,
) -> Option<Vec<BlockStateId>> {
    if section.above_max_height || !section.has_hidden || section.replacements.is_empty() {
        return None;
    }
    let mut rewritten: Option<Vec<BlockStateId>> = None;
    for (index, &state) in section.states.iter().enumerate() {
        if !section.hidden.contains(&state) || exposed(index) {
            continue;
        }
        let choice = (position_hash(section.seed, index, 0) % section.replacements.len() as u64)
            as usize;
        let replacement = section.replacements[choice];
        let buffer = rewritten.get_or_insert_with(|| section.states.to_vec());
        buffer[index] = replacement;
    }
    rewritten
}

/// A flat, section-major copy of a chunk's block states, used for the exposure test.
///
/// The copy is made once per chunk revision, not once per player. Anything outside this chunk
/// counts as exposed: a border block is then never hidden on a guess about a neighbour chunk we
/// cannot see from here. The cost is that a block whose only opening is in the next chunk keeps
/// its real identity, which is a far smaller hole than hiding a block the player can plainly see.
pub struct ChunkStates {
    states: Vec<BlockStateId>,
    sections: usize,
}

impl ChunkStates {
    /// An all-air chunk of `sections` sections.
    #[must_use]
    pub fn new(sections: usize) -> Self {
        Self {
            states: vec![
                BlockStateId::new(0).expect("air is a registered block state");
                sections * SECTION_BLOCKS
            ],
            sections,
        }
    }

    /// The states of one section, indexed as [`SECTION_BLOCKS`] describes.
    #[must_use]
    pub fn section(&self, section: usize) -> &[BlockStateId] {
        let start = section * SECTION_BLOCKS;
        &self.states[start..start + SECTION_BLOCKS]
    }

    /// Replaces one section.
    pub fn set_section(&mut self, section: usize, states: &[BlockStateId]) {
        assert_eq!(states.len(), SECTION_BLOCKS, "a section holds 4096 blocks");
        let start = section * SECTION_BLOCKS;
        self.states[start..start + SECTION_BLOCKS].copy_from_slice(states);
    }

    /// Whether the block at `(section, index)` can be reached from air within `radius` blocks.
    ///
    /// `opaque` decides what counts as a wall, so the caller can say that lava hides what is
    /// behind it while air does not.
    #[must_use]
    pub fn exposed(
        &self,
        section: usize,
        index: usize,
        radius: u8,
        opaque: impl Fn(BlockStateId) -> bool,
    ) -> bool {
        let x = index & 15;
        let z = (index >> 4) & 15;
        let y = index >> 8;
        let reach = i32::from(radius);
        for dy in -reach..=reach {
            for dz in -reach..=reach {
                for dx in -reach..=reach {
                    if dx == 0 && dy == 0 && dz == 0 {
                        continue;
                    }
                    let nx = x as i32 + dx;
                    let nz = z as i32 + dz;
                    let ny = y as i32 + dy;
                    if !(0..16).contains(&nx) || !(0..16).contains(&nz) {
                        return true;
                    }
                    let neighbour = if ny < 0 {
                        match section.checked_sub(1) {
                            Some(previous) => {
                                let base = previous * SECTION_BLOCKS;
                                self.states[base + block_index(nx as usize, 15, nz as usize)]
                            }
                            None => return true,
                        }
                    } else if ny > 15 {
                        match section.checked_add(1) {
                            Some(next) if next < self.sections => {
                                let base = next * SECTION_BLOCKS;
                                self.states[base + block_index(nx as usize, 0, nz as usize)]
                            }
                            _ => return true,
                        }
                    } else {
                        let base = section * SECTION_BLOCKS;
                        self.states[base + block_index(nx as usize, ny as usize, nz as usize)]
                    };
                    if !opaque(neighbour) {
                        return true;
                    }
                }
            }
        }
        false
    }
}

/// Reads block states by absolute world position, across chunk borders.
///
/// The obfuscator must not guess what lies in the next chunk: the outer ring of a chunk is 60 of
/// its 256 columns, so treating the outside as open would leave about a quarter of the ores
/// visible. The caller supplies this reader from the loaded chunk map.
pub trait NeighbourBlocks {
    /// The state at an absolute block position, or `None` when that chunk is not loaded.
    fn state_at(&self, block_x: i32, block_y: i32, block_z: i32) -> Option<BlockStateId>;
}

/// Whether a block can be reached from air within `radius`, reading the neighbouring chunks.
///
/// A position in an unloaded chunk counts as exposed, because hiding a block we cannot verify
/// would be a guess in the dangerous direction.
#[must_use]
pub fn exposed_in_world(
    blocks: &dyn NeighbourBlocks,
    chunk_x: i32,
    chunk_z: i32,
    local_x: usize,
    block_y: i32,
    local_z: usize,
    radius: u8,
    opaque: impl Fn(BlockStateId) -> bool,
) -> bool {
    let base_x = chunk_x * 16 + local_x as i32;
    let base_z = chunk_z * 16 + local_z as i32;
    let reach = i32::from(radius);
    for dy in -reach..=reach {
        for dz in -reach..=reach {
            for dx in -reach..=reach {
                if dx == 0 && dy == 0 && dz == 0 {
                    continue;
                }
                match blocks.state_at(base_x + dx, block_y + dy, base_z + dz) {
                    Some(state) if opaque(state) => {}
                    Some(_) => return true,
                    None => return true,
                }
            }
        }
    }
    false
}

use crate::chunk::ChunkData;
use crate::chunk::palette::BlockPalette;

/// The anti-xray settings a chunk encoder needs, with the block names already resolved.
#[derive(Clone, Debug)]
pub struct AntiXrayParams {
    /// Block states a player must not be able to locate.
    pub hidden: Vec<BlockStateId>,
    /// Block states a hidden block may be replaced with.
    pub replacements: Vec<BlockStateId>,
    /// How many blocks a hidden block may be from a non-opaque block and still count as exposed.
    pub radius: u8,
    /// Highest Y at which obfuscation still applies.
    pub max_block_height: i32,
    /// Whether lava hides what is behind it.
    pub lava_obscures: bool,
    /// The lava block state, when `lava_obscures` is false and lava must be seen through.
    pub lava: Option<BlockStateId>,
}

/// Rewrites the block sections of one chunk for a client that must not see hidden blocks.
///
/// Returns `None` when the chunk needs no change, so the caller can keep the plain payload and
/// pay nothing. Sections that hold no hidden block are shared with the plain payload, so a chunk
/// with a single ore section copies one section, not the whole chunk.
#[must_use]
pub fn obfuscated_sections(
    chunk: &ChunkData,
    params: &AntiXrayParams,
    seed: u64,
    neighbours: &dyn NeighbourBlocks,
) -> Option<Vec<BlockPalette>> {
    if params.hidden.is_empty() || params.replacements.is_empty() {
        return None;
    }
    let air = BlockStateId::new(0).expect("air is a registered block state");
    let lava = params.lava;
    let opaque = move |id: BlockStateId| {
        if id == air {
            return false;
        }
        params.lava_obscures || Some(id) != lava
    };
    let sections = chunk.section.block_sections.read().ok()?;
    let mut out: Option<Vec<BlockPalette>> = None;
    for (section_index, palette) in sections.iter().enumerate() {
        let base_y = chunk.section.min_y + section_index as i32 * 16;
        if base_y > params.max_block_height {
            continue;
        }
        if !palette.contains_matching(|id| params.hidden.contains(&id)) {
            continue;
        }
        let mut states = Vec::with_capacity(SECTION_BLOCKS);
        for y in 0..16 {
            for z in 0..16 {
                for x in 0..16 {
                    states.push(palette.get(x, y, z));
                }
            }
        }
        let mut rewritten: Option<BlockPalette> = None;
        for (index, &state) in states.iter().enumerate() {
            if !params.hidden.contains(&state) {
                continue;
            }
            let x = index & 15;
            let z = (index >> 4) & 15;
            let y = index >> 8;
            if exposed_in_world(
                neighbours,
                chunk.x,
                chunk.z,
                x,
                base_y + y as i32,
                z,
                params.radius,
                opaque,
            ) {
                continue;
            }
            let choice = (position_hash(seed, index, section_index as u64)
                % params.replacements.len() as u64) as usize;
            rewritten
                .get_or_insert_with(|| palette.clone())
                .set(x, y, z, params.replacements[choice]);
        }
        if let Some(palette) = rewritten {
            out.get_or_insert_with(|| sections.to_vec())[section_index] = palette;
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashMap;

    fn air() -> BlockStateId {
        BlockStateId::new(0).expect("air is a registered block state")
    }

    fn stone() -> BlockStateId {
        BlockStateId::new(1).expect("stone is a registered block state")
    }

    fn diamond() -> BlockStateId {
        BlockStateId::new(2).expect("diamond ore is a registered block state")
    }

    fn solid(id: BlockStateId) -> bool {
        id != air()
    }

    /// Holds the hidden and replacement slices so a section can borrow them for its lifetime.
    struct Fixture {
        hidden: [BlockStateId; 1],
        replacements: [BlockStateId; 1],
    }

    impl Fixture {
        fn new() -> Self {
            Self {
                hidden: [diamond()],
                replacements: [stone()],
            }
        }

        fn section<'a>(
            &'a self,
            states: &'a [BlockStateId],
            above: bool,
        ) -> SectionObfuscation<'a> {
            SectionObfuscation {
                states,
                hidden: &self.hidden,
                replacements: &self.replacements,
                seed: 42,
                above_max_height: above,
                has_hidden: states.contains(&self.hidden[0]),
            }
        }
    }

    #[test]
    fn a_hidden_block_behind_stone_is_replaced() {
        let fixture = Fixture::new();
        let mut states = vec![stone(); 8];
        states[3] = diamond();
        let out = obfuscate_section(&fixture.section(&states, false), |_| false).expect("a change");
        assert_eq!(out[3], stone());
        assert_eq!(out[0], stone());
    }

    #[test]
    fn an_exposed_hidden_block_is_left_alone() {
        let fixture = Fixture::new();
        let mut states = vec![stone(); 8];
        states[3] = diamond();
        assert!(obfuscate_section(&fixture.section(&states, false), |index| index == 3).is_none());
    }

    #[test]
    fn a_section_above_the_height_limit_is_untouched() {
        let fixture = Fixture::new();
        let mut states = vec![stone(); 8];
        states[3] = diamond();
        assert!(obfuscate_section(&fixture.section(&states, true), |_| false).is_none());
    }

    #[test]
    fn the_replacement_is_stable_across_resends() {
        let fixture = Fixture::new();
        let mut states = vec![stone(); 16];
        states[3] = diamond();
        states[9] = diamond();
        let first = obfuscate_section(&fixture.section(&states, false), |_| false).expect("a change");
        let second =
            obfuscate_section(&fixture.section(&states, false), |_| false).expect("a change");
        assert_eq!(first, second);
    }

    #[test]
    fn a_block_beside_air_is_exposed() {
        let mut chunk = ChunkStates::new(2);
        let mut states = vec![stone(); SECTION_BLOCKS];
        states[5] = diamond();
        states[6] = air();
        chunk.set_section(0, &states);
        assert!(chunk.exposed(0, 5, 1, solid));
    }

    #[test]
    fn a_block_inside_stone_is_not_exposed() {
        let mut chunk = ChunkStates::new(2);
        let states = vec![stone(); SECTION_BLOCKS];
        chunk.set_section(0, &states);
        assert!(!chunk.exposed(0, 5, 1, solid));
    }

    #[test]
    fn a_block_on_the_chunk_border_counts_as_exposed() {
        let mut chunk = ChunkStates::new(1);
        let states = vec![stone(); SECTION_BLOCKS];
        chunk.set_section(0, &states);
        // x = 0, y = 0, z = 0: the neighbour below is outside this chunk.
        assert!(chunk.exposed(0, 0, 1, solid));
    }

    #[test]
    fn the_vertical_neighbour_section_is_consulted() {
        let mut chunk = ChunkStates::new(2);
        chunk.set_section(0, &vec![stone(); SECTION_BLOCKS]);
        let mut upper = vec![stone(); SECTION_BLOCKS];
        upper[5] = air();
        chunk.set_section(1, &upper);
        // y = 15 in section 0 sees the y = 0 block of section 1, which is air at index 5.
        let index = 15 << 8 | 5;
        assert!(chunk.exposed(0, index, 1, solid));
    }

    struct FakeWorld(HashMap<(i32, i32, i32), BlockStateId>);

    impl NeighbourBlocks for FakeWorld {
        fn state_at(&self, block_x: i32, block_y: i32, block_z: i32) -> Option<BlockStateId> {
            self.0.get(&(block_x, block_y, block_z)).copied()
        }
    }

    fn stone_world() -> FakeWorld {
        let mut blocks = HashMap::new();
        for x in -40..40 {
            for z in -40..40 {
                for y in 60..70 {
                    blocks.insert((x, y, z), stone());
                }
            }
        }
        FakeWorld(blocks)
    }

    fn flat_stone_world() -> FakeWorld {
        let mut blocks = HashMap::new();
        for x in -40..40 {
            for z in -40..40 {
                for y in 0..16 {
                    blocks.insert((x, y, z), stone());
                }
            }
        }
        FakeWorld(blocks)
    }

    fn section_index(x: usize, y: usize, z: usize) -> usize {
        block_index(x, y, z)
    }

    fn obfuscate_with_world(
        states: &[BlockStateId],
        world: &FakeWorld,
    ) -> Option<Vec<BlockStateId>> {
        let fixture = Fixture::new();
        let section = fixture.section(states, false);
        obfuscate_section(&section, |index| {
            exposed_in_world(
                world,
                0,
                0,
                index & 15,
                (index >> 8) as i32,
                (index >> 4) & 15,
                1,
                solid,
            )
        })
    }

    #[test]
    fn a_border_ore_is_exposed_by_air_in_the_neighbour_chunk() {
        // Ore at the very edge of chunk 0,0; the only opening is in chunk -1,0.
        let mut world = stone_world();
        world.0.insert((0, 64, 0), diamond());
        world.0.insert((-1, 64, 0), air());
        assert!(exposed_in_world(&world, 0, 0, 0, 64, 0, 1, solid));
    }

    #[test]
    fn a_border_ore_with_no_opening_anywhere_is_not_exposed() {
        let mut world = stone_world();
        world.0.insert((0, 64, 0), diamond());
        assert!(!exposed_in_world(&world, 0, 0, 0, 64, 0, 1, solid));
    }

    #[test]
    fn an_unloaded_neighbour_counts_as_exposed() {
        let mut blocks = HashMap::new();
        blocks.insert((0, 64, 0), diamond());
        // Nothing around it is known, so the reader reports every neighbour as unloaded.
        let world = FakeWorld(blocks);
        assert!(exposed_in_world(&world, 0, 0, 0, 64, 0, 1, solid));
    }

    #[test]
    fn a_sealed_border_ore_is_hidden_end_to_end() {
        // The ore sits at the very edge of chunk 0,0 and nothing opens onto it, not even in the
        // neighbouring chunk, so the payload a player receives must not contain it.
        let mut world = flat_stone_world();
        let index = section_index(0, 5, 0);
        world.0.insert((0, 5, 0), diamond());
        let mut states = vec![stone(); SECTION_BLOCKS];
        states[index] = diamond();
        let out = obfuscate_with_world(&states, &world).expect("the border ore must be rewritten");
        assert_eq!(out[index], stone());
    }

    #[test]
    fn a_border_ore_open_to_the_neighbour_chunk_stays_visible() {
        // The same ore, but the neighbouring chunk has air against it, so the player can see it
        // and hiding it would be a lie the client can disprove.
        let mut world = flat_stone_world();
        let index = section_index(0, 5, 0);
        world.0.insert((0, 5, 0), diamond());
        world.0.insert((-1, 5, 0), air());
        let mut states = vec![stone(); SECTION_BLOCKS];
        states[index] = diamond();
        assert!(obfuscate_with_world(&states, &world).is_none());
    }

    #[test]
    fn an_interior_ore_is_hidden_end_to_end() {
        let mut world = flat_stone_world();
        let index = section_index(8, 5, 8);
        world.0.insert((8, 5, 8), diamond());
        let mut states = vec![stone(); SECTION_BLOCKS];
        states[index] = diamond();
        let out = obfuscate_with_world(&states, &world).expect("the ore must be rewritten");
        assert_eq!(out[index], stone());
    }

    #[test]
    fn a_section_without_hidden_blocks_costs_nothing() {
        let fixture = Fixture::new();
        let states = vec![stone(); 16];
        assert!(obfuscate_section(&fixture.section(&states, false), |_| false).is_none());
    }
}
