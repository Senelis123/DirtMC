#!/usr/bin/env bash
# Run from the root of the checked-out benchmark branch. No release publication.
set -euo pipefail
if [ "$#" -ne 3 ]; then
  printf 'Usage: %s output-root upstream-executable candidate-executable\n' "$0" >&2
  exit 2
fi
out=$(mkdir -p -- "$1" && realpath -- "$1")
base=$(realpath -- "$2")
candidate=$(realpath -- "$3")
read -r one two < <(python3 - <<'PY'
import os
cpus = sorted(os.sched_getaffinity(0))
if len(cpus) < 2:
    raise SystemExit('Two independently pin-able logical CPUs are required')
print(*cpus[:2])
PY
)
printf 'Server CPU for load: %s; client CPU for load: %s\n' "$one" "$two"
uname -srm
lscpu | grep -E '^(Architecture|CPU\(s\)|Model name|Thread\(s\) per core|Hypervisor vendor):'
git rev-parse HEAD
sha256sum "$base" "$candidate"
python3 prepare_verification.py "$out/assets" --base "$base" --candidate "$candidate"
spec="$out/assets/builds.json"
python3 benchmark_replay.py boot "$spec" "$out/boot" --repeat 5 --cpus 1
python3 benchmark_replay.py pregen "$spec" "$out/pregen-1" --repeat 3 --cpus 1
python3 benchmark_replay.py pregen "$spec" "$out/pregen-2" --repeat 3 --cpus 2
taskset -c "$one,$two" python3 benchmark_swarm.py "$spec" "$out/assets/swarm" "$out/swarm-100" \
  --bots 100 --seconds 54 --rate 8 --repeat 2
python3 benchmark_summary.py "$out"
