use serde::{Deserialize, Serialize};

/// Configuration for packet compression.
///
/// Controls whether network packet compression is enabled and the compression parameters.
#[derive(Deserialize, Serialize, Clone, toml_spanner::Toml)]
#[serde(default)]
#[toml(ignore_unknown_fields, recoverable)]
pub struct CompressionConfig {
    /// Whether compression is enabled.
    #[toml(default = Self::default().enabled)]
    pub enabled: bool,
    /// Detailed compression settings.
    #[serde(flatten)]
    #[toml(flatten, with = toml_spanner::helper::flatten_any)]
    pub info: CompressionInfo,
}

impl Default for CompressionConfig {
    fn default() -> Self {
        Self {
            enabled: true,
            info: CompressionInfo::default(),
        }
    }
}

/// Detailed information for packet compression settings.
///
/// Can also be used independently of the config.
#[derive(Deserialize, Serialize, Clone, toml_spanner::Toml)]
#[serde(default)]
#[toml(ignore_unknown_fields, recoverable)]
pub struct CompressionInfo {
    /// The compression threshold in bytes.
    /// Packets smaller than this will not be compressed.
    #[toml(default = Self::default().threshold)]
    pub threshold: u32,
    /// Compression level, between `0..9`.
    /// `1` = optimize for speed, `9` = optimize for size.
    #[toml(default = Self::default().level)]
    pub level: u32,
}

impl Default for CompressionInfo {
    fn default() -> Self {
        Self {
            threshold: 256,
            // Level 1 is a deliberate DirtMC default. Measured at 90 clients, 4 repeats, one binary,
            // three configs (run 52249172480): level 4 gives 46.81 ms per tick at 94.0% of one core and
            // 8.61 MiB/s on the wire; level 1 gives 40.95 ms at 82.1% and 10.84 MiB/s. That is 12.5%
            // off the tick and 11.9 points of CPU for 25.8% more bandwidth, outside the run's 9.6% tie
            // band. Compression off entirely is 38.34 ms, so this captures most of what compression can
            // give without the 357% bandwidth cost. Any zlib level decodes on a vanilla client, so this
            // changes speed and bandwidth, not compatibility.
            level: 1,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::CompressionInfo;

    #[test]
    fn default_prefers_speed_over_size() {
        let info = CompressionInfo::default();
        assert_eq!(
            info.level, 1,
            "the shipped default must stay the measured fast level"
        );
        assert_eq!(
            info.threshold, 256,
            "the vanilla compression threshold must not change"
        );
    }
}
