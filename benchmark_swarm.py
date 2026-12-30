#!/usr/bin/env python3
"""Replay the same Minecraft client swarm with a byte-identical world copy per server."""
import argparse
import json
import os
from pathlib import Path
import re
from shutil import copytree, ignore_patterns
import statistics
import subprocess
import time

from benchmark_replay import CALCITE, PORT, Server, configure


def make_fixture(spec, scratch, output, cpus):
    scratch.mkdir(parents=True)
    configure(scratch, CALCITE)
    server = Server(CALCITE, spec['argv'], scratch, cpus)
    try:
        server.ready()
        server.command('pregen shape square', 'pregen center 0 0', 'pregen radius 256', 'pregen start')
        server.wait_for(r'Pregen minecraft:overworld done: 1024 chunks', 90)
        server.command('forceload add -48 -48 48 48')
        server.wait_for(r'Marked .*force loaded', 15)
        server.command('fill -48 149 -48 48 149 48 minecraft:stone', 'setworldspawn 0 150 0', 'forceload remove all', 'save-all flush')
        server.wait_for(r'Successfully filled', 15)
        server.wait_for(r'Set the world spawn point', 15)
        server.wait_for(r'Saved the game', 20)
        server.stop()
    finally:
        server.close()
    copytree(scratch / 'world', output, ignore=ignore_patterns('session.lock', 'playerdata', 'stats', 'advancements'))
    return output


def tps_window(readings, final_after):
    chosen = [r for r in readings if final_after <= r[0]]
    if len(chosen) < 2:
        return None
    (a, first), (b, last) = chosen[0], chosen[-1]
    return (last - first) / (b - a)


def run_bots(spec, directory, fixture, swarm, host_cpus, bots, duration, rate):
    directory.mkdir(parents=True)
    configure(directory, spec['engine'])
    copytree(fixture, directory / 'world')
    server = Server(spec['engine'], spec['argv'], directory, host_cpus[:1], spec.get('env'))
    argv = ['taskset', '-c', ','.join(map(str, host_cpus[1:])), str(swarm), str(PORT),
            str(bots), str(rate), str(duration), '10', '--walk-at-once', '--roam=12', '--use-item']
    try:
        boot_s = server.ready()
        readings, ticks, rss = [], [], []
        with (directory / 'swarm.log').open('w') as log:
            with subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT) as clients:
                try:
                    start = time.monotonic()
                    next_query = start + 1.25
                    while clients.poll() is None and next_query <= start + duration - 2.0:
                        time.sleep(max(0.0, next_query - time.monotonic()))
                        ram_mib, cpu_s = server.sample()
                        rss.append((time.monotonic() - start, ram_mib, cpu_s))
                        server.command('time query gametime', 'tick query')
                        at = server.wait_for(r'The game time is \d+ tick', 8)
                        readings.append((at - start, int(re.search(r'The game time is (\d+)', server.last_line)[1])))
                        server.wait_for(r'Average time per tick:', 8)
                        value = re.search(r'Average time per tick:\s*([0-9.]+)\s*ms', server.last_line)
                        if value:
                            ticks.append((time.monotonic() - start, float(value[1])))
                        next_query += 2.5
                        next_query = max(next_query, time.monotonic())
                    if clients.wait(timeout=12) != 0:
                        raise RuntimeError(f'swarm failed, see {log.name}')
                finally:
                    if clients.poll() is None:
                        clients.kill()
        server.stop()
    finally:
        server.close()
    summary = json.loads((directory / 'swarm.log').read_text().splitlines()[-1])
    complete_view_ms = summary.get('all_loaded_ms')
    first_at = complete_view_ms / 1e3 if complete_view_ms is not None else None
    valid = (summary['joined'] == bots and first_at is not None and summary['closed'] == 0
             and not summary['kicked'] and not summary['died'])
    steady = [value for at, value in ticks if first_at is not None and at >= first_at + 5]
    late_start = max(first_at + 5, duration - 15) if first_at is not None else None
    cpu = [(at, time_used) for at, _, time_used in rss if late_start is not None and at >= late_start]
    cpu_pct = 100*(cpu[-1][1] - cpu[0][1])/(cpu[-1][0] - cpu[0][0]) if len(cpu) > 1 else None
    return dict(ready_s=boot_s, bots=summary['bots'], joined=summary['joined'],
                closed=summary['closed'], died=summary['died'], kicked=summary['kicked'],
                valid_full_swarm=valid, last_view_s=first_at, chunks_received=summary['chunks'],
                game_tps=tps_window(readings, late_start) if valid else None,
                late_cpu_pct_single_core=cpu_pct if valid else None,
                late_rolling_mspt=statistics.median(steady[-3:]) if valid and steady else None,
                sampled_peak_rss_mib=max((ram for _, ram, _ in rss), default=None),
                time_queries=readings, tick_queries=ticks, cpu_and_rss_samples=rss)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('config', type=Path)
    args.add_argument('swarm', type=Path)
    args.add_argument('output', type=Path)
    args.add_argument('--bots', type=int, default=100)
    args.add_argument('--seconds', type=int, default=50)
    args.add_argument('--rate', type=int, default=8)
    args.add_argument('--repeat', type=int, default=2)
    args.add_argument('--first-trial', type=int, default=0, help='Set to 1 to start with reversed order')
    args.add_argument('--fixture', type=Path)
    a = args.parse_args()
    cpus = sorted(os.sched_getaffinity(0))
    if len(cpus) < 2:
        args.error('one server CPU plus at least one client CPU is required')
    a.output.mkdir(parents=True)
    with a.config.open() as f:
        specs = json.load(f)
    fixture = a.fixture
    if fixture is None:
        fixture = make_fixture(specs['calcite'], a.output / 'build-fixture', a.output / 'world-fixture', cpus)
    rows = []
    for trial in range(a.first_trial, a.first_trial + a.repeat):
        names = list(specs)
        for label in names if trial % 2 else reversed(names):
            row = run_bots(specs[label], a.output / f'{trial}-{label}', fixture, a.swarm, cpus,
                           a.bots, a.seconds, a.rate)
            rows.append(dict(label=label, trial=trial, **row))
            (a.output / 'results.json').write_text(json.dumps(rows, indent=2) + '\n')
            print(json.dumps(rows[-1]), flush=True)


if __name__ == '__main__':
    main()
