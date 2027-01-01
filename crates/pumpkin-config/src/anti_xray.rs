use serde::{Deserialize, Serialize};

/// Obfuscation of hidden blocks in the chunk packets a player receives.
///
/// A client that receives the real block data can read every ore around it, which is the
/// whole basis of x-ray cheats. This rewrites the payload so that a block the player is not
/// meant to see is sent as something ordinary instead, while the server keeps the truth.
/// The engine modes follow the well-known three: hide hidden blocks only, obfuscate every
/// non-exposed solid block, or add a fake air and fluid layer on top of that.
#[derive(Deserialize, Serialize, Clone, Debug, toml_spanner::Toml)]
#[serde(default)]
#[toml(ignore_unknown_fields, recoverable)]
pub struct AntiXrayConfig {
    /// Whether hidden blocks are obfuscated before they are sent. Default is false.
    #[toml(default = Self::default().enabled)]
    pub enabled: bool,
    /// 1 hides hidden blocks, 2 obfuscates every non-exposed solid block, 3 also fakes an
    /// air and fluid layer. Default is 2.
    #[toml(default = Self::default().engine_mode)]
    pub engine_mode: u8,
    /// How many blocks a block may be from air and still count as exposed. Default is 1.
    #[toml(default = Self::default().update_radius)]
    pub update_radius: u8,
    /// Blocks a player must not be able to locate. Default is the overworld ores.
    #[toml(default = Self::default().hidden_blocks)]
    pub hidden_blocks: Vec<String>,
    /// Blocks used in place of a hidden one. Default is stone and deepslate.
    #[toml(default = Self::default().replacement_blocks)]
    pub replacement_blocks: Vec<String>,
    /// Highest Y at which obfuscation still applies. Default is 64.
    #[toml(default = Self::default().max_block_height)]
    pub max_block_height: i32,
    /// Whether lava counts as opaque, so blocks behind it stay hidden. Default is true.
    #[toml(default = Self::default().lava_obscures)]
    pub lava_obscures: bool,
    /// Permission node that bypasses obfuscation for a player. Default is
    /// `dirtmc.anti_xray.bypass`.
    #[toml(default = Self::default().bypass_permission)]
    pub bypass_permission: String,
}

impl Default for AntiXrayConfig {
    fn default() -> Self {
        Self {
            enabled: false,
            engine_mode: 2,
            update_radius: 1,
            hidden_blocks: [
                "minecraft:coal_ore",
                "minecraft:deepslate_coal_ore",
                "minecraft:copper_ore",
                "minecraft:deepslate_copper_ore",
                "minecraft:iron_ore",
                "minecraft:deepslate_iron_ore",
                "minecraft:gold_ore",
                "minecraft:deepslate_gold_ore",
                "minecraft:redstone_ore",
                "minecraft:deepslate_redstone_ore",
                "minecraft:lapis_ore",
                "minecraft:deepslate_lapis_ore",
                "minecraft:diamond_ore",
                "minecraft:deepslate_diamond_ore",
                "minecraft:emerald_ore",
                "minecraft:deepslate_emerald_ore",
                "minecraft:nether_gold_ore",
                "minecraft:nether_quartz_ore",
                "minecraft:ancient_debris",
            ]
            .into_iter()
            .map(str::to_string)
            .collect(),
            replacement_blocks: [
                "minecraft:stone",
                "minecraft:deepslate",
                "minecraft:andesite",
                "minecraft:diorite",
                "minecraft:granite",
                "minecraft:tuff",
            ]
            .into_iter()
            .map(str::to_string)
            .collect(),
            max_block_height: 64,
            lava_obscures: true,
            bypass_permission: "dirtmc.anti_xray.bypass".to_string(),
        }
    }
}

impl AntiXrayConfig {
    /// The engine mode the obfuscator will actually use: 1, 2 or 3, with anything else
    /// falling back to 2 rather than silently disabling the feature.
    #[must_use]
    pub const fn effective_engine_mode(&self) -> u8 {
        if self.engine_mode >= 1 && self.engine_mode <= 3 {
            self.engine_mode
        } else {
            2
        }
    }

    /// Reports an out-of-range engine mode at startup.
    pub fn validate(&self) {
        debug_assert!(
            (1..=3).contains(&self.engine_mode),
            "anti-xray engine mode must be 1, 2 or 3"
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn anti_xray_is_off_by_default() {
        let config = AntiXrayConfig::default();
        assert!(!config.enabled);
        assert_eq!(config.engine_mode, 2);
        assert!(!config.hidden_blocks.is_empty());
        assert!(!config.replacement_blocks.is_empty());
    }

    #[test]
    fn an_unknown_engine_mode_falls_back_to_obfuscate() {
        let config = AntiXrayConfig {
            engine_mode: 9,
            ..AntiXrayConfig::default()
        };
        assert_eq!(config.effective_engine_mode(), 2);
        assert_eq!(AntiXrayConfig::default().effective_engine_mode(), 2);
    }

    #[test]
    fn the_default_hidden_set_covers_the_overworld_ores() {
        let config = AntiXrayConfig::default();
        assert!(
            config
                .hidden_blocks
                .iter()
                .any(|b| b == "minecraft:diamond_ore")
        );
        assert!(
            config
                .replacement_blocks
                .iter()
                .any(|b| b == "minecraft:stone")
        );
    }
}
