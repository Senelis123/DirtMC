#!/usr/bin/env python3
"""Compare first-use, fresh-save and reused-save startup without flushing host caches."""
import argparse
import json
import os
import shutil
from pathlib import Path
import time

from benchmark_replay import Server, configure
from benchmark_sustained import trial_order


def run(spec, directory, cpus):
    server = Server(spec['engine'], spec['argv'], directory, cpus, spec.get('env'))
    try:
        ready_s = server.ready()
        listener_ready_s = time.monotonic() - server.started
        ram_mib, cpu_s = server.sample()
        server.stop()
        return dict(ready_log_s=ready_s, listener_ready_s=listener_ready_s,
                    cpu_s_after_ready=cpu_s, rss_mib_after_ready=ram_mib)
    finally:
        server.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('config', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--repeat', type=int, default=5)
    p.add_argument('--cpus', type=int, default=1)
    p.add_argument('--discard-worlds', action='store_true', help='drop per-trial worlds only after the reused-save observation')
    p.add_argument('--balanced', action='store_true', help='four-build Williams order, requires four repeats')
    a = p.parse_args()
    cpus = sorted(os.sched_getaffinity(0))[:a.cpus]
    if a.repeat < 1 or a.cpus < 1 or len(cpus) != a.cpus:
        p.error('invalid repeats or CPU count')
    builds = json.loads(a.config.read_text())
    if a.balanced and (len(builds) != 4 or a.repeat != 4):
        p.error('balanced order requires four builds and four repeats')
    a.output.mkdir(parents=True)
    rows = []
    for trial in range(a.repeat):
        for label in trial_order(list(builds), trial, a.balanced):
            spec = builds[label]
            directory = a.output / f'{trial}-{label}'
            directory.mkdir()
            configure(directory, spec['engine'])
            for state in ('first-install', 'fresh-save', 'reused-save'):
                row = dict(label=label, trial=trial, startup_state=state, cpus=cpus, **run(spec, directory, cpus))
                (directory / 'server.log').replace(directory / f'{state}.log')
                if not (directory / 'world' / 'level.dat').is_file():
                    raise RuntimeError(f'Missing persisted benchmark world: {label}, {state}')
                if state == 'first-install':
                    (directory / 'world').rename(directory / 'first-install-world')
                print(json.dumps(row), flush=True)
                rows.append(row)
                (a.output / 'results.json').write_text(json.dumps(rows, indent=2) + '\n')
            if a.discard_worlds:
                for world in ('world', 'first-install-world'):
                    shutil.rmtree(directory / world)


if __name__ == '__main__':
    main()
