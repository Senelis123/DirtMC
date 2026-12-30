#!/usr/bin/env python3
"""Matched loopback-only boot and pregeneration replay using disposable worlds."""
import argparse
from collections import deque
import csv
import itertools
import json
import os
from pathlib import Path
import re
import selectors
import signal
import socket
import subprocess
import time

SEED = 114862964781274189
PORT = 25643
CALCITE = 'calcite'
PUMPKIN = 'pumpkin'
READY = {CALCITE: r'Done \([\d.]+s\)!', PUMPKIN: r'Server is now running.*127\.0\.0\.1:25643'}


class Server:
    def __init__(self, name, command, directory, cpus, env=None):
        self.name, self.directory = name, directory
        self.lines = selectors.DefaultSelector()
        self.buffer = bytearray()
        self.seen = deque(maxlen=250)
        self.history = (directory / 'server.log').open('w', encoding='utf-8')
        self.started = time.monotonic()
        self.proc = subprocess.Popen(['taskset', '-c', ','.join(map(str, cpus)), *command],
                                     cwd=directory, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, start_new_session=True,
                                     env={**os.environ, **(env or {})})
        self.lines.register(self.proc.stdout, selectors.EVENT_READ)

    def command(self, *commands):
        self.proc.stdin.write(('\n'.join(commands) + '\n').encode())
        self.proc.stdin.flush()

    def wait_for(self, expr, limit=90):
        expression = re.compile(expr)
        deadline = time.monotonic() + limit
        while time.monotonic() < deadline:
            line, sep, remaining = self.buffer.partition(b'\n')
            if sep:
                self.buffer = remaining
                output = line.decode(errors='replace')
                at = time.monotonic()
                print(f'{at-self.started:.6f}\t{output}', file=self.history, flush=True)
                self.last_line = output
                self.seen.append(output)
                if expression.search(output):
                    return at
            else:
                if not self.lines.select(max(0, deadline - time.monotonic())):
                    break
                chunk = os.read(self.proc.stdout.fileno(), 65536)
                if not chunk:
                    raise RuntimeError(f'{self.name} exited; see {self.history.name}')
                self.buffer.extend(chunk)
        raise TimeoutError(f'{self.name}: {expr} not found; see {self.history.name}')

    def ready(self):
        at = self.wait_for(READY[self.name], 70)
        with socket.create_connection(('127.0.0.1', PORT), timeout=2):
            pass
        return at - self.started

    def sample(self):
        ids = [self.proc.pid]
        total = cpu_ticks = 0
        visited = set()
        while ids:
            pid = ids.pop()
            if pid in visited:
                continue
            visited.add(pid)
            try:
                tasks = list((Path('/proc') / str(pid) / 'task').iterdir())
                children = {int(child) for task in tasks for child in (task / 'children').read_text().split()}
                ids.extend(children)
                rss_kib = (Path('/proc') / str(pid) / 'status').read_text()
                match = re.search(r'^VmRSS:\s+(\d+) kB', rss_kib, re.M)
                total += int(match.group(1)) if match else 0
                stat = (Path('/proc') / str(pid) / 'stat').read_text().rsplit(')', 1)[1].split()
                cpu_ticks += int(stat[11]) + int(stat[12])
            except (FileNotFoundError, ProcessLookupError):
                pass
        return total / 1024, cpu_ticks / os.sysconf('SC_CLK_TCK')

    def rss(self):
        return self.sample()[0]

    def stop(self):
        self.command('stop')
        # Drain output so a full log pipe never prevents the process from exiting.
        deadline = time.monotonic() + 35
        self.history.write(self.buffer.decode(errors='replace'))
        self.buffer.clear()
        while time.monotonic() < deadline:
            if not self.lines.select(max(0, deadline - time.monotonic())):
                break
            data = os.read(self.proc.stdout.fileno(), 65536)
            if not data:
                break
            self.history.write(data.decode(errors='replace'))
        if self.proc.wait(timeout=max(.2, deadline - time.monotonic())) != 0:
            raise RuntimeError(f'{self.name} did not stop cleanly; see {self.history.name}')

    def close(self):
        if self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGKILL)
            self.proc.wait()
        self.lines.close()
        self.history.close()
        self.proc.stdin.close()
        self.proc.stdout.close()


def configure(directory, engine, extra_toml=None):
    if engine == CALCITE:
        (directory / 'eula.txt').write_text('eula=true\n')
        (directory / 'server.properties').write_text(
            'server-ip=127.0.0.1\nserver-port=25643\nonline-mode=false\n'
            f'level-seed={SEED}\nview-distance=10\nsimulation-distance=10\nmax-players=150\n')
    else:
        (directory / 'pumpkin.toml').write_text(
            f'seed="{SEED}"\nallow_nether=false\nallow_end=false\n'
            '[update_checker]\nenabled=false\n[telemetry]\nenabled=false\n'
            '[logging]\ncolor=false\n'
            '[networking.java]\naddress="127.0.0.1:25643"\nonline_mode=false\nencryption=false\n'
            'view_distance=10\nsimulation_distance=10\nmax_players=150\n'
            '[networking.bedrock]\nenabled=false\n'
            '[world.chunk]\ntype="anvil"\n' + (extra_toml or ''))


def positions(block, radius):
    start, stop = (block-radius)//16, (block+radius)//16
    return itertools.product(range(start, stop), repeat=2)


def saved_positions(directory, expected):
    regions = {}
    for path in directory.glob('world/**/region/r.*.*.mca'):
        if any(part.startswith('DIM') for part in path.relative_to(directory / 'world').parts):
            continue
        _, x, z, _ = path.name.split('.')
        with path.open('rb') as handle:
            header = handle.read(4096)
        if len(header) == 4096:
            regions[int(x), int(z)] = header
    count = 0
    for x, z in expected:
        header = regions.get((x//32, z//32), bytes(4096))
        offset = 4*((z % 32)*32 + (x % 32))
        count += int(int.from_bytes(header[offset:offset+3], 'big') >= 2 and header[offset+3] > 0)
    return count


def pregenerate(server, center, radius):
    size = len(list(positions(center, radius)))
    start = time.monotonic()
    if server.name == CALCITE:
        server.command('pregen shape square', f'pregen center {center} {center}', f'pregen radius {radius}', 'pregen start')
        server.wait_for(rf'Pregen minecraft:overworld done: {size} chunks')
    else:
        # File and command names are the ChunkLoader 0.4.0 interface.
        path = server.directory / 'plugins' / 'data' / 'chunkloader' / 'bench.csv'
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('w', newline='') as file:
            csv.writer(file).writerows(positions(center, radius))
        server.command('chunkloader limit 0', 'chunkloader pattern csv bench', 'chunkloader start')
        server.wait_for(rf'Task finished.*Processed: {size} chunks')
    server.command('save-all flush')
    finish = server.wait_for('Saved the game')
    return finish - start


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode', choices=['boot', 'pregen'])
    p.add_argument('config', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--repeat', type=int, default=5)
    p.add_argument('--cpus', type=int, default=1)
    a = p.parse_args()
    cpus = sorted(os.sched_getaffinity(0))[:a.cpus]
    if len(cpus) != a.cpus or a.cpus < 1 or a.repeat < 1:
        p.error('invalid CPU or repeat count')
    specs = json.loads(a.config.read_text())
    a.output.mkdir(parents=True)
    results = []
    bases = {}
    for label, spec in specs.items():
        base = a.output / label
        base.mkdir()
        configure(base, spec['engine'])
        if a.mode == 'pregen' and spec['engine'] == PUMPKIN:
            from shutil import copy2
            (base / 'plugins').mkdir()
            copy2(spec['plugin'], base / 'plugins' / Path(spec['plugin']).name)
            with (base / 'pumpkin.toml').open('a') as toml:
                # Keep signature settings untouched. Grant only the two filesystem scopes for
                # this plugin's disposable benchmark data; do not grant it outbound networking.
                toml.write('\n[plugins.overrides.chunkloader]\n'
                           'allowed_permissions=["fs.read.data","fs.write.data"]\n'
                           'blocked_permissions=["http.outbound"]\n')
        bases[label] = base
    # Prime package caches; boot measures the second and later starts of the same saved world.
    for trial in range(-1, a.repeat):
        for label in (list(specs) if trial % 2 else list(reversed(specs))):
            spec, base = specs[label], bases[label]
            if a.mode == 'pregen':
                from shutil import rmtree
                world = base / 'world'
                if world.is_dir():
                    rmtree(world)
            server = Server(spec['engine'], spec['argv'], base, cpus, spec.get('env'))
            try:
                start_s = server.ready()
                stats = dict(variant=label, cpus=cpus, trial=trial, ready_s=start_s, ready_rss_mib=server.rss())
                if a.mode == 'pregen' and spec['engine'] == PUMPKIN:
                    if not any('Loaded chunkloader (0.4.0)' in line for line in server.seen):
                        raise RuntimeError(f'ChunkLoader 0.4.0 did not load; see {server.history.name}')
                if a.mode == 'pregen' and trial >= 0:
                    stats['warmup_s'] = pregenerate(server, 0, 64)
                    stats['pregen_save_s'] = pregenerate(server, 1000000, 256)
                server.stop()
            finally:
                server.close()
                (base / 'server.log').replace(base / f'trial-{trial}.log')
            if a.mode == 'pregen' and trial >= 0:
                stats['saved_target_chunks'] = saved_positions(base, positions(1000000, 256))
                if stats['saved_target_chunks'] != 1024:
                    raise RuntimeError(f'incomplete result: {stats}')
            if trial >= 0:
                results.append(stats)
            print(json.dumps(stats), flush=True)
            (a.output / 'results.json').write_text(json.dumps(results, indent=2) + '\n')


if __name__ == '__main__':
    main()
