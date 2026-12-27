#!/usr/bin/env python3
"""Time generation and flush; accept a trial only if every target saved as full."""
import argparse
from collections import Counter
import csv
import json
import itertools
import re
import os
from pathlib import Path
import shutil
import threading
import time

from benchmark_replay import CALCITE, PUMPKIN, Server, configure, positions, pregenerate
from compare_pregen_terrain import AnvilWorld


def prepare(directory, spec):
    directory.mkdir()
    configure(directory, spec['engine'])
    if spec['engine'] == PUMPKIN:
        plugin = directory / 'plugins' / 'data' / 'chunkloader'
        plugin.mkdir(parents=True)
        shutil.copy2(spec['plugin'], directory / 'plugins')
        (plugin / 'config.json').write_text(json.dumps({
            'force_load_existing_chunks': True,
            'update_check': False,
        }))
        with (directory / 'pumpkin.toml').open('a') as config:
            config.write('\n[plugins.overrides.chunkloader]\n'
                         'allowed_permissions=["fs.read.data","fs.write.data"]\n'
                         'blocked_permissions=["http.outbound"]\n')


STRUCTURE_SEED = '4458871359951470451'
STRUCTURE_CENTER = (-1472, 272)  # Savanna village start from the checked fixture.


def target_positions(x, z, radius):
    return itertools.product(range((x-radius)//16, (x+radius)//16),
                             range((z-radius)//16, (z+radius)//16))


def timed_generate(server, center, radius):
    x, z = center
    target = list(target_positions(x, z, radius))
    if server.name == PUMPKIN:
        path = server.directory / 'plugins' / 'data' / 'chunkloader' / 'bench.csv'
        with path.open('w', newline='') as file:
            csv.writer(file).writerows(target)
        server.command('chunkloader limit 0', 'chunkloader pattern csv bench')
        server.wait_for(r'Pattern changed to csv', 8)
    elif server.name == CALCITE:
        server.command('pregen shape square', f'pregen center {x} {z}', f'pregen radius {radius}')
        server.wait_for(rf'Pregen radius set to {radius}\b', 8)
    samples = []
    done = threading.Event()

    def collect():
        while not done.wait(.25):
            samples.append(server.sample())

    worker = threading.Thread(target=collect)
    prior = server.sample()
    worker.start()
    start = time.monotonic()
    try:
        if server.name == CALCITE:
            server.command('pregen start')
            server.wait_for(rf'Pregen minecraft:overworld done: {len(target)} chunks')
        else:
            server.command('chunkloader start')
            server.wait_for(rf'Task finished.*Processed: {len(target)} chunks')
        server.command('save-all flush')
        finish = server.wait_for('Saved the game')
        after = server.sample()
    finally:
        done.set()
        worker.join()
    return dict(pregen_save_s=finish-start, process_tree_cpu_s=after[1]-prior[1],
                sampled_peak_rss_mib=max([prior[0], after[0], *(rss for rss, _ in samples)]),
                rss_samples=len(samples)+2)


def run(spec, directory, cpus):
    prepare(directory, spec)
    config = directory / ('pumpkin.toml' if spec['engine'] == PUMPKIN else 'server.properties')
    pattern = r'^seed="[^"]*"$' if spec['engine'] == PUMPKIN else r'^level-seed=[^\n]+$'
    value = f'seed="{STRUCTURE_SEED}"' if spec['engine'] == PUMPKIN else f'level-seed={STRUCTURE_SEED}'
    text, n = re.subn(pattern, value, config.read_text(), flags=re.MULTILINE)
    if n != 1:
        raise RuntimeError('Benchmark seed did not match a single explicit entry')
    config.write_text(text)
    server = Server(spec['engine'], spec['argv'], directory, cpus, spec.get('env'))
    try:
        server.ready()
        if spec['engine'] == PUMPKIN and not any('Loaded chunkloader (0.4.0)' in line for line in server.seen):
            raise RuntimeError('Expected ChunkLoader 0.4.0 to load')
        pregenerate(server, 0, 64)
        stats = timed_generate(server, STRUCTURE_CENTER, 256)
        server.stop()
    finally:
        server.close()
    world = AnvilWorld(directory / 'world')
    regions = sum(path.stat().st_size for path in (directory / 'world').glob('**/region/*.mca'))
    states = Counter()
    for x, z in target_positions(*STRUCTURE_CENTER, 256):
        value = world.chunk(x, z)
        states[str(value.get('Status', value.get('status')))] += 1
    if states != {'minecraft:full': 1024}:
        raise RuntimeError(f'The saved target was not all full: {states}')
    return dict(**stats, states=states, region_file_bytes=regions, seed=STRUCTURE_SEED, center=STRUCTURE_CENTER)


def physical_cores(allowed):
    cores = {}
    for cpu in sorted(allowed):
        path = Path(f'/sys/devices/system/cpu/cpu{cpu}/topology')
        key = tuple((path / name).read_text().strip() for name in ('physical_package_id', 'core_id'))
        cores.setdefault(key, cpu)
    return list(cores.values())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('config', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--repeat', type=int, default=3)
    p.add_argument('--cpus', type=int, default=1)
    p.add_argument('--distinct-cores', action='store_true', help='Avoid reported SMT siblings')
    p.add_argument('--balanced', action='store_true', help='Four-build Williams order; requires four repeats')
    p.add_argument('--discard-worlds', action='store_true', help='Drop disposable worlds after checking their output')
    a = p.parse_args()
    allowed = os.sched_getaffinity(0)
    cpus = (physical_cores(allowed) if a.distinct_cores else sorted(allowed))[:a.cpus]
    if not 0 < a.cpus == len(cpus) or a.repeat < 1:
        p.error('invalid CPU or repeat count')
    builds = json.loads(a.config.read_text())
    order = list(builds)
    if a.balanced and (len(order) != 4 or a.repeat != 4):
        p.error('balanced order requires four builds and four repeats')
    a.output.mkdir(parents=True)
    rows = []
    for trial in range(a.repeat):
        if a.balanced:
            run_order = [order[(index + trial) % 4] for index in (0, 1, 3, 2)]
        else:
            run_order = list(reversed(order)) if trial % 2 else order
        for label in run_order:
            directory = a.output / f'{trial}-{label}'
            result = run(builds[label], directory, cpus)
            rows.append(dict(label=label, trial=trial, cpus=cpus,
                             distinct_reported_cores=a.distinct_cores, **result))
            (a.output / 'results.json').write_text(json.dumps(rows, indent=2) + '\n')
            print(json.dumps(rows[-1]), flush=True)
            if a.discard_worlds:
                shutil.rmtree(directory / 'world')


if __name__ == '__main__':
    main()
