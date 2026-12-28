//! Anti-x-ray obfuscation of the blocks a player is not meant to see.
//!
//! The server keeps the real world; only the payload a client receives is rewritten. A block
//! that is hidden and not exposed to air is replaced by an ordinary block picked from the
//! replacement set with a hash of its own position and the chunk seed, so the same block looks
//! the same on every resend but different blocks do not form the real ore pattern.

use pumpkin_data::BlockStateId;

/// One section is 16 x 16 x 16 blocks, indexed `y << 8 | z << 4 | x`.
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

#[cfg(test)]
mod tests {
    use super::*;


    const STONE: BlockStateId = BlockStateId(1);
    const DIAMOND: BlockStateId = BlockStateId(2);

    fn section(states: &[BlockStateId], above: bool) -> SectionObfuscation<'_> {
        SectionObfuscation {
            states,
            hidden: &[DIAMOND],
            replacements: &[STONE],
            seed: 42,
            above_max_height: above,
            has_hidden: states.contains(&DIAMOND),
        }
    }

    #[test]
    fn a_hidden_block_behind_stone_is_replaced() {
        let states = vec![STONE; 8];
        let mut states = states;
        states[3] = DIAMOND;
        let out = obfuscate_section(&section(&states, false), |_| false).expect("a change");
        assert_eq!(out[3], STONE);
        assert_eq!(out[0], STONE);
    }

    #[test]
    fn an_exposed_hidden_block_is_left_alone() {
        let mut states = vec![STONE; 8];
        states[3] = DIAMOND;
        assert!(obfuscate_section(&section(&states, false), |index| index == 3).is_none());
    }

    #[test]
    fn a_section_above_the_height_limit_is_untouched() {
        let mut states = vec![STONE; 8];
        states[3] = DIAMOND;
        assert!(obfuscate_section(&section(&states, true), |_| false).is_none());
    }

    #[test]
    fn the_replacement_is_stable_across_resends() {
        let mut states = vec![STONE; 16];
        states[3] = DIAMOND;
        states[9] = DIAMOND;
        let first = obfuscate_section(&section(&states, false), |_| false).expect("a change");
        let second = obfuscate_section(&section(&states, false), |_| false).expect("a change");
        assert_eq!(first, second);
    }

    #[test]
    fn a_section_without_hidden_blocks_costs_nothing() {
        let states = vec![STONE; 16];
        assert!(obfuscate_section(&section(&states, false), |_| false).is_none());

    }
}
