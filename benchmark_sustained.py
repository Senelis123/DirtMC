#!/usr/bin/env python3
"""Bounded, matched loopback swarm with a fixed concurrent measurement window."""
import argparse
from hashlib import sha256
import itertools
import json
import os
from pathlib import Path
import re
from shutil import copytree, ignore_patterns, rmtree
import statistics
import subprocess
import time

from benchmark_idle import snapshot
from benchmark_replay import PORT, Server, configure
from benchmark_swarm import make_fixture
from summarize_client_load import summarize


def topology(cpu):
    fields = Path(f'/sys/devices/system/cpu/cpu{cpu}/topology')
    return tuple(int((fields / name).read_text()) for name in ('physical_package_id', 'core_id'))


def choose_cpus(allowed):
    for a, b in itertools.combinations(sorted(allowed), 2):
        if topology(a) != topology(b):
            return a, b, True
    a, b = sorted(allowed)[:2]
    return a, b, False


def trial_order(labels, trial, balanced):
    if balanced:
        if len(labels) != 4:
            raise ValueError('balanced order requires exactly four builds')
        return [labels[(i + trial) % 4] for i in (0, 1, 3, 2)]
    return list(reversed(labels)) if trial % 2 else list(labels)


def proc_sample(pid):
    path = Path(f'/proc/{pid}')
    stat = (path / 'stat').read_text().rsplit(')', 1)[1].split()
    return int(stat[11]) + int(stat[12]), int(stat[21]) * os.sysconf('SC_PAGE_SIZE') / 2**20


def server_tids(pid):
    return sorted(int(t) for t in os.listdir(f'/proc/{pid}/task'))


def start_perf(path, server, seconds):
    """Attach perf to every thread the server already has; new threads inherit the event."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tids = ','.join(str(t) for t in server_tids(server.proc.pid))
    if not tids:
        raise RuntimeError('the server has no threads to sample')
    args = ['perf', 'record', '-F', '999', '-o', str(path), '-p', tids, '--', 'sleep', str(seconds)]
    print('PERF_ATTACH=' + ' '.join(args), flush=True)
    return subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def window_metrics(samples, lo, hi, spacing):
    active = [s for s in samples if lo <= s['at_s'] <= hi]
    if len(active) < 3:
        return None
    a, b = active[0], active[-1]
    elapsed = b['at_s'] - a['at_s']
    if a['at_s'] > lo + spacing or b['at_s'] < hi - spacing or elapsed <= 0:
        return None
    if any(y['at_s'] - x['at_s'] > spacing * 1.5 for x, y in zip(active, active[1:])):
        return None
    if len({tuple(row['server']['pids']) for row in active}) != 1:
        return None
    server_cpu = b['server']['cpu_ticks'] - a['server']['cpu_ticks']
    client_cpu = b['client_cpu_ticks'] - a['client_cpu_ticks']
    gt_elapsed = b['gt_at_s'] - a['gt_at_s']
    gt_ticks = b['gt'] - a['gt']
    if min(server_cpu, client_cpu, gt_ticks) < 0 or gt_elapsed <= 0:
        return None
    factor = 100 / (elapsed * os.sysconf('SC_CLK_TCK'))
    return dict(measured_span_s=elapsed, samples=len(active), game_tps=gt_ticks / gt_elapsed,
                rolling_mspt_median=statistics.median(s['rolling_mspt'] for s in active),
                server_cpu_pct_one_core=server_cpu * factor,
                client_cpu_pct_one_core=client_cpu * factor,
                server_rss_mib_median=statistics.median(s['server']['rss_kib'] for s in active) / 1024,
                server_rss_mib_peak=max(s['server']['rss_kib'] for s in active) / 1024,
                server_pss_mib_median=statistics.median(s['server']['pss_kib'] for s in active) / 1024,
                client_rss_mib_peak=max(s['client_rss_mib'] for s in active))


def client_telemetry(lines, bots, rate, lo, hi):
    launched = [json.loads(line.removeprefix('launch_ms ')) for line in lines if line.startswith('launch_ms ')]
    points = [tuple(map(int, line.split()[1:])) for line in lines if line.startswith('telemetry ')]
    if not launched and not points:
        return None
    if (len(launched) != 1 or len(launched[0]) != bots or not points
            or any(len(point) != 5 for point in points)):
        return dict(valid=False, reason='missing or malformed client measurements')
    launch_lag = [at - i * 1000 / rate for i, at in enumerate(launched[0])]
    active = [point for point in points if lo * 1000 <= point[0] <= hi * 1000]
    if len(active) < 3 or active[0][0] > (lo + 1.5) * 1000 or active[-1][0] < (hi - 1.5) * 1000:
        return dict(valid=False, reason='insufficient client measurement coverage', worst_launch_lag_ms=max(launch_lag))
    previous = active[0]
    for point in active[1:]:
        if not 0 < point[0] - previous[0] <= 1500 or any(x < y for x, y in zip(point[1:], previous[1:])):
            return dict(valid=False, reason='client sample gap or counter rollback')
        previous = point
    a, b = active[0], active[-1]
    elapsed = (b[0] - a[0]) / 1000
    tick, skipped = b[3] - a[3], b[4] - a[4]
    tick_rate = tick / elapsed
    # If the generator missed more than 5% of its intended 20 Hz cadence, treat the load as changed.
    valid = min(launch_lag) >= -1.0 and max(launch_lag) <= 250 and tick_rate >= 19.0
    return dict(valid=valid, measured_span_s=elapsed, launch_span_ms=launched[0][-1] - launched[0][0],
                worst_launch_lag_ms=max(launch_lag), client_tick_rate_per_s=tick_rate,
                skipped_slots=skipped, received_wire_bytes_per_s=(b[1]-a[1])/elapsed,
                received_chunk_packets_per_s=(b[2]-a[2])/elapsed)


def run(spec, directory, fixture, swarm, cpus, bots, rate, warm, steady, spacing,
        allow_uninstrumented, recovery_seconds=(5,), perf_path=None):
    directory.mkdir()
    configure(directory, spec['engine'], spec.get('toml'))
    copytree(fixture, directory / 'world', ignore=ignore_patterns('session.lock'))
    server = Server(spec['engine'], spec['argv'], directory, cpus[:1], spec.get('env'))
    duration = warm + steady + 8
    args = ['taskset', '-c', str(cpus[1]), str(swarm), str(PORT), str(bots), str(rate),
            str(duration), '10', '--walk-at-once', '--roam=12', '--use-item']
    samples = []
    perf = None
    perf_note = None
    try:
        ready = server.ready()
        before = snapshot(server)
        log = directory / 'swarm.log'
        with log.open('w') as output:
            start = time.monotonic()
            with subprocess.Popen(args, stdout=output, stderr=subprocess.STDOUT) as clients:
                try:
                    for point in range(warm, warm + steady + 1, spacing):
                        time.sleep(max(0, start + point - time.monotonic()))
                        if perf_path is not None and perf is None:
                            perf = start_perf(perf_path, server, steady)
                        if clients.poll() is not None:
                            break
                        state = snapshot(server)
                        ct, cr = proc_sample(clients.pid)
                        server.command('time query gametime', 'tick query')
                        try:
                            gt_at = server.wait_for(r'The game time is \d+ tick', 8) - start
                            gt = int(re.search(r'The game time is (\d+)', server.last_line)[1])
                            server.wait_for(r'Average time per tick:', 8)
                            rolling = float(re.search(r'Average time per tick:\s*([0-9.]+)\s*ms', server.last_line)[1])
                        except TimeoutError as exc:
                            return dict(valid=False, reason=str(exc), samples=samples)
                        samples.append(dict(at_s=state['time_s'] - start, gt_at_s=gt_at, gt=gt,
                                            rolling_mspt=rolling, server=state, client_cpu_ticks=ct, client_rss_mib=cr))
                    if perf is not None:
                        output, _ = perf.communicate(timeout=max(30, steady))
                        perf_note = dict(path=str(perf_path), returncode=perf.returncode, output=output[-2000:])
                        print('PERF_RECORD=' + json.dumps(perf_note), flush=True)
                    exit_code = clients.wait(timeout=max(12, start + duration + 12 - time.monotonic()))
                finally:
                    if clients.poll() is None:
                        clients.kill()
                    if perf is not None and perf.poll() is None:
                        perf.kill()
                        perf.communicate()
        # Exclude network teardown from steady-state results; sample idle return at fixed offsets.
        after = []
        disconnected = time.monotonic()
        for offset in recovery_seconds:
            time.sleep(max(0, disconnected + offset - time.monotonic()))
            point = snapshot(server)
            after.append(dict(target_seconds=offset, actual_seconds=point['time_s'] - disconnected,
                              pss_mib=point['pss_kib'] / 1024, rss_mib=point['rss_kib'] / 1024,
                              server_cpu_ticks=point['cpu_ticks'], pids=point['pids']))
        server.stop()
    finally:
        server.close()
    if exit_code or not log.stat().st_size:
        return dict(valid=False, reason=f'swarm exit {exit_code}', samples=samples)
    lines = log.read_text().splitlines()
    report = summarize(json.loads(lines[-1]), bots)
    telemetry = client_telemetry(lines[:-1], bots, rate, warm, warm + steady)
    timing = window_metrics(samples, warm, warm + steady + 0.25, spacing)
    settled = report.get('last_client_chunk_target_from_start_ms', warm * 1000) <= (warm - 5) * 1000
    comparable = telemetry['valid'] if telemetry is not None else allow_uninstrumented
    valid = bool(report['valid'] and settled and timing and comparable)
    return dict(valid=valid, client_completed=report['valid'], window_settled=settled,
                ready_s=ready, planned_join_rate=rate, warmup_s=warm, target_window_s=steady,
                client_report_whole_run=report, client_fixed_window=telemetry,
                fixed_window=timing if valid else None,
                before_load_pss_mib=before['pss_kib'] / 1024,
                recovery_5s_pss_mib=next((p['pss_mib'] for p in after if p['target_seconds'] == 5), None),
                recovery_samples=after, samples=samples, perf=perf_note)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('config', type=Path)
    p.add_argument('swarm', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--fixture', type=Path)
    p.add_argument('--bots', type=int, nargs='+', default=[25, 50, 100, 150])
    p.add_argument('--rate', type=int, default=16)
    p.add_argument('--warm', type=int, default=65)
    p.add_argument('--steady', type=int, default=120)
    p.add_argument('--spacing', type=int, default=5)
    p.add_argument('--repeat', type=int, default=3)
    p.add_argument('--balanced', action='store_true', help='four-build Williams order, requires four repeats')
    p.add_argument('--distinct-cores', action='store_true', help='reject SMT siblings for server and client CPUs')
    p.add_argument('--discard-worlds', action='store_true', help='drop each timed save after evidence is written')
    p.add_argument('--full-evidence', action='store_true', help='include resource samples with each printed trial')
    p.add_argument('--recovery-seconds', type=int, nargs='+', default=[5],
                   help='strictly increasing offsets after client disconnect (e.g. 5 15 30 60)')
    p.add_argument('--allow-uninstrumented', action='store_true', help='Smoke only; allows missing client-side measurements')
    p.add_argument('--perf-record', type=Path,
                   help='Sample the server process with perf across the whole steady window; needs one build, one client count and one repeat')
    a = p.parse_args()
    allowed = os.sched_getaffinity(0)
    if (len(allowed) < 2 or not a.bots or len(set(a.bots)) != len(a.bots) or any(not 1 <= n <= 150 for n in a.bots)
            or a.rate < 1 or a.warm < 10 or a.spacing < 1 or a.steady < 3*a.spacing or a.steady % a.spacing or a.repeat < 1
            or a.recovery_seconds != sorted(set(a.recovery_seconds))
            or any(not 1 <= sec <= 600 for sec in a.recovery_seconds)
            or (a.fixture and not (a.fixture / 'level.dat').is_file())):
        p.error('invalid scheduling, client counts, affinity, or fixture')
    cpus = choose_cpus(allowed)
    if a.distinct_cores and not cpus[2]:
        p.error('server and client CPUs are not distinct guest-reported cores')
    specs = json.loads(a.config.read_text())
    if a.balanced and (len(specs) != 4 or a.repeat != 4):
        p.error('balanced order requires four builds and four repeats')
    if a.perf_record and (a.repeat != 1 or len(specs) != 1 or len(a.bots) != 1 or a.balanced):
        p.error('--perf-record needs exactly one build, one client count and one repeat')
    a.output.mkdir(parents=True)
    fixture = a.fixture or make_fixture(specs['calcite'], a.output / 'make-fixture', a.output / 'world-fixture', cpus[:2])
    fingerprint = sha256()
    for f in sorted(fixture.rglob('*')):
        if f.is_file() and f.name != 'session.lock':
            fingerprint.update(str(f.relative_to(fixture)).encode() + b'\0')
            with f.open('rb') as handle:
                for block in iter(lambda: handle.read(2**20), b''):
                    fingerprint.update(block)
            fingerprint.update(b'\0')
    print('SUSTAINED_WORLD_SHA256=' + fingerprint.hexdigest(), flush=True)
    rows = []
    for trial in range(a.repeat):
        variants = trial_order(list(specs), trial, a.balanced)
        loads = list(reversed(a.bots)) if trial % 2 else a.bots
        for count in loads:
            for label in variants:
                directory = a.output / f'{trial}-{count}-{label}'
                row = run(specs[label], directory, fixture,
                          a.swarm.resolve(), cpus[:2], count, a.rate, a.warm, a.steady, a.spacing,
                          a.allow_uninstrumented, tuple(a.recovery_seconds), a.perf_record)
                rows.append(dict(label=label, bots=count, trial=trial, server_cpu=cpus[0],
                                 client_cpu=cpus[1], distinct_physical_cores=cpus[2], **row))
                (a.output / 'results.json').write_text(json.dumps(rows, indent=2) + '\n')
                output = rows[-1] if a.full_evidence else {k: v for k, v in rows[-1].items() if k != 'samples'}
                print(json.dumps(output), flush=True)
                if a.discard_worlds and (directory / 'world').is_dir():
                    rmtree(directory / 'world')
    if not all(row['valid'] for row in rows):
        raise SystemExit('Incomplete load comparison: see per-trial records')


if __name__ == '__main__':
    main()
