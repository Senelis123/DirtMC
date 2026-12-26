# DeepslateMC performance benchmarks

DeepslateMC is a GPL-3.0 fork of [PumpkinMC](https://github.com/Pumpkin-MC/Pumpkin). This branch is for benchmarking only; it does not change server behavior, its license, or the plugin API.

## Workloads

- **Warm startup:** start and stop each server five times after priming its caches. Record time to the ready log and confirm the listener accepts a loopback connection. The initial run is excluded. Each engine reuses its own disposable world in this test.
- **Pregeneration + save:** create fresh worlds from seed `114862964781274189`. Warm up on 64 chunk positions around the origin, then generate and save the same 1,024 positions near block coordinates (1,000,000, 1,000,000). Alternate order across repetitions. Read Anvil terrain indexes after shutdown and reject incomplete results. This checks that terrain entries exist, not that their contents are the same. Calcite uses native `pregen`. Pumpkin and DeepslateMC use the same ChunkLoader plugin file with Anvil output.
- **Live Java clients:** pregenerate a disposable hub, build a walking platform and clone that world for each variant. Run the same Calcite swarm with 8 joins per second, Java view/simulation distance 10, walking within 12 blocks of each start, chat and item-use attempts. Keep the server and client on separate logical CPUs. Run without plugins. Report last full initial view, kicks and deaths, game-clock TPS, rolling MSPT, sampled peak RSS and late server-process CPU. A dropped client invalidates the steady full-swarm performance result. This is not a player-capacity test or a dispersed survival workload.

Tests bind Java to `127.0.0.1:25643` in disposable directories. Never use production worlds or production credentials. The first Calcite boot needs its official Minecraft data cache; ensure you accept the Minecraft EULA before running the fixture.

## Reproduce

Use Linux with Python 3, `taskset` and at least two available logical CPUs for the swarm. Use a local filesystem for timed data, not a synced drive. Verify downloaded binaries against the release's published digests. For initial reference:

- [Pumpkin 0.3.1+26.4.1-26.70](https://github.com/Pumpkin-MC/Pumpkin/releases/tag/0.3.1+26.4.1-26.70), `pumpkin-X64-v3-Linux` on an x86-64-v3 host. Use a compatible glibc or Pumpkin's own Ubuntu-based image; do not replace system libc.
- [Calcite v1.0.0](https://github.com/ellipog/calcite/releases/tag/v1.0.0), commit `fe8d57969dad0bd68dcc6a89cf9bc96610e98982`, `calcite-linux-x64-v2.tar.gz`. Build `src/rig/swarm.calx` from that commit with the Calx compiler pinned in the release's `nightly.json` (`calx build src/rig/swarm.calx -o /absolute/path/swarm`).
- [ChunkLoader v0.4.0](https://github.com/FEDIXCZ/chunkloader/releases/tag/v0.4.0), SHA-256 `674e237118ad94bb7485763fb77c2b5452fe4af7ba7ae07cd2565569a7e16f0b` for `chunkloader.wasm`. The scripts leave signature settings untouched. The plugin receives only read/write access to its disposable data directory.

Pass a JSON file to the scripts. Keep `calcite` as the label when making a new swarm fixture. Variants that use Pumpkin's console and config use `"engine": "pumpkin"`.

```json
{
  "pumpkin": {"engine": "pumpkin", "argv": ["/absolute/path/pumpkin"], "plugin": "/absolute/path/chunkloader.wasm"},
  "calcite": {"engine": "calcite", "argv": ["/absolute/path/calcite", "--nogui"]},
  "deepslate": {"engine": "pumpkin", "argv": ["/absolute/path/deepslate"], "plugin": "/absolute/path/chunkloader.wasm"}
}
```

Leave out `deepslate` until you have a separately built candidate. To measure a code change, also run the exact upstream base commit built with the same compiler, features and profile as the candidate, so release-build flags cannot be mistaken for a code improvement.

```sh
python3 benchmark_replay.py boot builds.json /tmp/deepslate-boot --repeat 5 --cpus 1
python3 benchmark_replay.py pregen builds.json /tmp/deepslate-pregen-1 --repeat 3 --cpus 1
python3 benchmark_replay.py pregen builds.json /tmp/deepslate-pregen-2 --repeat 3 --cpus 2
python3 benchmark_swarm.py builds.json /absolute/path/swarm /tmp/deepslate-load-100 --bots 100 --seconds 54 --repeat 2
```

Before comparing release versions, check that they support the same protocol. Record the exact versions, hashes, host, CPU allocation, plugins, storage format, fixture and run order. Don't combine runs from different fixtures. Review the raw logs and `results.json`; rollover windows and startup are distinct from sustained game-clock TPS. Add new workloads for multi-region exploration, plugin compatibility, save integrity and latency rather than treating one busy hub as the whole server.
