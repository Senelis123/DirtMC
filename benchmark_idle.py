#!/usr/bin/env python3
"""Replay a quiet loaded world, with no clients or timed console commands."""
import argparse
import json
import os
from pathlib import Path
import shutil
import statistics
import time

from benchmark_replay import Server, configure


def read_kib(path):
    values = {}
    for line in path.read_text().splitlines():
        key, _, rest = line.partition(':')
        parts = rest.split()
        if len(parts) == 2 and parts[0].isdigit() and parts[1] == 'kB':
            values[key] = int(parts[0])
    return values


def snapshot(server):
    before = time.monotonic()
    if server.proc.poll() is not None:
        raise RuntimeError('Server exited while sampling idle resource use')
    pids, pending = set(), [server.proc.pid]
    totals = dict(rss_kib=0, pss_kib=0, rss_anon_kib=0, threads=0, cpu_ticks=0)
    while pending:
        pid = pending.pop()
        if pid in pids:
            continue
        pids.add(pid)
        proc = Path('/proc') / str(pid)
        tasks = list((proc / 'task').iterdir())
        for task in tasks:
            try:
                pending.extend(map(int, (task / 'children').read_text().split()))
            except FileNotFoundError:
                pass  # Short-lived thread, not an exited server process.
        stat = (proc / 'stat').read_text().rsplit(')', 1)[1].split()
        rollup = read_kib(proc / 'smaps_rollup')
        totals['threads'] += len(tasks)
        totals['cpu_ticks'] += int(stat[11]) + int(stat[12])
        totals['rss_kib'] += rollup['Rss']
        totals['pss_kib'] += rollup['Pss']
        totals['rss_anon_kib'] += rollup['Anonymous']
    after = time.monotonic()
    if not 0 < totals['pss_kib'] <= totals['rss_kib'] or not 0 <= totals['rss_anon_kib'] <= totals['rss_kib']:
        raise RuntimeError('Inconsistent process memory rollup')
    return dict(time_s=(before + after) / 2, probe_ms=(after - before) * 1000,
                pids=sorted(pids), **totals)


def run(spec, directory, world, cpus, settle, sample, spacing):
    directory.mkdir()
    configure(directory, spec['engine'])
    shutil.copytree(world, directory / 'world', ignore=shutil.ignore_patterns('session.lock'))
    server = Server(spec['engine'], spec['argv'], directory, cpus, spec.get('env'))
    try:
        ready_s = server.ready()
        target = time.monotonic() + settle
        rows = []
        # Fixed schedule; one sample at each end plus evenly spaced interior points.
        steps = max(2, round(sample / spacing))
        for k in range(steps + 1):
            deadline = target + k * sample / steps
            time.sleep(max(0., deadline - time.monotonic()))
            rows.append(snapshot(server))
        if any(row['pids'] != rows[0]['pids'] for row in rows):
            raise RuntimeError('Process inventory changed during idle sampling')
        server.stop()
    finally:
        server.close()
    window = rows[-1]['time_s'] - rows[0]['time_s']
    cpu_ticks = rows[-1]['cpu_ticks'] - rows[0]['cpu_ticks']
    if cpu_ticks < 0 or window < .95 * sample:
        raise RuntimeError('Invalid idle CPU accounting window')
    return dict(ready_s=ready_s, settle_s=settle, idle_window_s=window,
                idle_cpu_pct_one_core=100 * cpu_ticks / (window * os.sysconf('SC_CLK_TCK')),
                median_rss_mib=statistics.median(r['rss_kib'] for r in rows) / 1024,
                median_pss_mib=statistics.median(r['pss_kib'] for r in rows) / 1024,
                median_anon_rss_mib=statistics.median(r['rss_anon_kib'] for r in rows) / 1024,
                median_threads=statistics.median(r['threads'] for r in rows),
                peak_probe_ms=max(r['probe_ms'] for r in rows), samples=rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('config', type=Path)
    p.add_argument('fixture', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--cpus', type=int, default=1)
    p.add_argument('--repeat', type=int, default=3)
    p.add_argument('--settle', type=float, default=15)
    p.add_argument('--seconds', type=float, default=45)
    p.add_argument('--spacing', type=float, default=5)
    a = p.parse_args()
    cpus = sorted(os.sched_getaffinity(0))[:a.cpus]
    if (len(cpus) != a.cpus or a.cpus < 1 or a.repeat < 1 or a.settle <= 0
            or a.seconds <= 0 or a.spacing <= 0 or not (a.fixture / 'level.dat').is_file()):
        p.error('invalid fixture, timing, CPU count or repetitions')
    specs = json.loads(a.config.read_text())
    a.output.mkdir(parents=True)
    rows = []
    for trial in range(a.repeat):
        order = list(specs)
        if trial % 2:
            order.reverse()
        for label in order:
            stats = run(specs[label], a.output / f'{trial}-{label}', a.fixture,
                        cpus, a.settle, a.seconds, a.spacing)
            rows.append(dict(label=label, trial=trial, cpus=cpus, **stats))
            (a.output / 'results.json').write_text(json.dumps(rows, indent=2) + '\n')
            print(json.dumps({k: v for k, v in rows[-1].items() if k != 'samples'}), flush=True)


if __name__ == '__main__':
    main()
