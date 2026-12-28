pub mod level_chunk;
pub mod light;
pub mod util;

pub use level_chunk::CChunkData;
pub use light::ChunkLightExt;

use std::sync::Arc;

use pumpkin_util::math::vector2::Vector2;
use pumpkin_world::biome::cached_chunk_resolver::CachedChunkBiomeResolver;
use pumpkin_world::chunk::ChunkData;
use pumpkin_world::chunk::palette::SectionBiomePalette;
use pumpkin_world::level::Level;

/// Which of the eight neighbours were loaded when the layout was derived.
///
/// The resolver replaces a neighbour that is not loaded with this chunk's own edge, so the same chunk
/// legitimately derives different palettes depending on which neighbours are present. The cache is
/// therefore only valid for the same neighbour mask and the same biome revision.
fn neighbour_mask(chunk: &ChunkData, level: &Level) -> u8 {
    let mut mask = 0u8;
    let offsets = [
        (0i32, -1i32),
        (1, 0),
        (0, 1),
        (-1, 0),
        (1, -1),
        (1, 1),
        (-1, 1),
        (-1, -1),
    ];
    for (bit, (dx, dz)) in offsets.into_iter().enumerate() {
        if level
            .loaded_chunks
            .contains_key(&Vector2::new(chunk.x + dx, chunk.z + dz))
        {
            mask |= 1 << bit;
        }
    }
    mask
}

/// The per-block biome layout sent to clients.
///
/// Deriving it costs an interpolation over every section of the chunk, and it is asked for once per
/// client the chunk is sent to. The result only depends on this chunk's biomes and on which neighbours
/// are loaded, so it is cached on the chunk against both.
#[must_use]
pub fn section_biomes(chunk: &ChunkData, level: &Level) -> Arc<[SectionBiomePalette]> {
    let revision = chunk
        .section
        .biome_revision
        .load(std::sync::atomic::Ordering::Relaxed);
    let mask = neighbour_mask(chunk, level);
    if let Some((cached_mask, cached_revision, palettes)) = chunk
        .section
        .network_biomes
        .read()
        .unwrap_or_else(std::sync::PoisonError::into_inner)
        .as_ref()
        && *cached_mask == mask
        && *cached_revision == revision
    {
        return Arc::clone(palettes);
    }
    let derived: Arc<[SectionBiomePalette]> =
        CachedChunkBiomeResolver::new(chunk, &level.loaded_chunks, level.biome_zoom_seed())
            .fill_sections()
            .into();
    *chunk
        .section
        .network_biomes
        .write()
        .unwrap_or_else(std::sync::PoisonError::into_inner) =
        Some((mask, revision, Arc::clone(&derived)));
    derived
}
