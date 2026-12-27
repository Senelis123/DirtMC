<div align="center">

# DirtMC

[![License: GPL](https://img.shields.io/badge/License-GPLv3-yellow.svg)](https://opensource.org/licenses/gpl-3-0)

</div>

DirtMC is a Minecraft: Java Edition server written in Rust. It is a fork of
[PumpkinMC](https://github.com/Pumpkin-MC/Pumpkin) built around two goals: behave
exactly like vanilla, and be measurably faster than other server
implementations under the same load.

## What DirtMC is

- A fork of PumpkinMC that tracks the upstream project and merges its changes.
- Focused on runtime performance: world generation, chunk loading, and player
  load. Every optimisation is measured against an unmodified build of the same
  source, and against the current upstream release, before it is kept.
- Committed to vanilla parity. Behaviour is checked against a real vanilla
  server of the same version, not against documentation or another server's
  claims.
- Aiming for PumpkinMC plugin API compatibility. The crate layout and the plugin
  API stay as upstream defines them, so an existing plugin has a path to run
  here. That is a goal, not a guarantee: compatibility is verified for the
  contracts we test, and a plugin that depends on behaviour we have not
  exercised may still differ.

## Status

DirtMC is under active development and follows upstream's feature coverage.
Performance and parity work is developed on branches and merged only after it
passes the correctness and benchmark gates, so the default branch does not
necessarily contain every optimisation under test.

No performance number is published until it reproduces across repeated runs on
the same world fixture. Fork builds and upstream builds are compared with
identical build options.

## Building from source

Requires the Rust stable toolchain, 1.97 or newer.

```sh
git clone https://github.com/Senelis123/DirtMC.git
cd DirtMC
cargo build --release
```

The server binary is `target/release/pumpkin`.

## Running

Run the binary in an empty directory. It writes its configuration to
`pumpkin.toml` on first start.

```sh
mkdir dirtmc-server && cd dirtmc-server
/path/to/DirtMC/target/release/pumpkin
```

## Relationship to PumpkinMC

DirtMC is not affiliated with or endorsed by the PumpkinMC project. Upstream
Pumpkin is the source of this codebase, its documentation, and most of its
features, and it is the place for upstream questions and support:

- Upstream repository: https://github.com/Pumpkin-MC/Pumpkin
- Upstream docs: https://docs.pumpkinmc.org/

## License and attribution

- **DirtMC server**: licensed under the
  [GNU General Public License v3.0](LICENSE), inherited from PumpkinMC.
  Copyright stays with the PumpkinMC contributors and the other authors
  recorded in the git history.
- **Plugin API (`pumpkin-plugin-api` & `pumpkin-plugin-wit`)**: stays under its
  original dual license, [MIT](crates/pumpkin-plugin-api/LICENSE-MIT) OR
  [Apache-2.0](crates/pumpkin-plugin-api/LICENSE-APACHE), so plugins written
  against upstream keep the same terms.
- **Third-party assets & data**: Bedrock mappings, protocol conversion data and
  Minecraft assets keep their own licenses and attribution terms. See
  [assets/NOTICE.md](assets/NOTICE.md).
