#!/usr/bin/env python3
"""Derive join-to-chunk-target and throughput data from the pinned swarm's JSON report."""
import argparse
import json
import math
from pathlib import Path


def summarize(report, expected):
    durations = sorted(report['join_ms'])
    wall = report['end_ms'] / 1000
    completed = (report['bots'] == expected and report['joined'] == expected
                 and len(durations) == expected and report['all_loaded_ms'] is not None
                 and not (report['closed'] or report['died'] or report['kicked']))
    valid = completed and wall > 0 and all(0 <= v <= report['end_ms'] for v in durations)
    if not valid:
        return dict(valid=False, expected=expected, launched=report['bots'], ready=report['joined'],
                    drops=report['closed'], deaths=report['died'], kicks=len(report['kicked']),
                    join_samples=len(durations))
    quantile = lambda q: durations[math.ceil(q * len(durations)) - 1]
    return dict(valid=True, clients=expected, observed_s=wall,
                connect_to_chunk_target_p50_ms=quantile(.5), connect_to_chunk_target_p95_ms=quantile(.95),
                connect_to_chunk_target_p99_ms=quantile(.99),
                last_client_chunk_target_from_start_ms=report['all_loaded_ms'],
                received_bytes_per_second=report['bytes'] / wall,
                received_chunks_per_second=report['chunks'] / wall)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('log', type=Path)
    p.add_argument('--expected-bots', type=int, required=True)
    a = p.parse_args()
    if a.expected_bots < 1:
        p.error('expected-bots must be positive')
    src = a.log.read_text().splitlines()
    summary = summarize(json.loads(src[-1]), a.expected_bots)
    print(json.dumps(summary))
    if not summary['valid']:
        raise SystemExit('Incomplete or invalid client load trial')


if __name__ == '__main__':
    main()
