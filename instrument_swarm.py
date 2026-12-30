#!/usr/bin/env python3
"""Add bounded performance counters to the Calcite v1.0.0 benchmark client only."""
import argparse
from pathlib import Path


def patch(src):
    def once(marker, replacement):
        nonlocal src
        if src.count(marker) != 1:
            raise ValueError(f'unexpected source around {marker!r}')
        src = src.replace(marker, replacement)

    once('    var all_loaded: u64? = none\n', '''    var all_loaded: u64? = none
    var observed_ticks: u64 = 0
    var skipped_tick_slots: u64 = 0
    var next_sample: u64 = SECOND
''')
    once('            if next_tick < after {\n', '''            observed_ticks += 1
            if next_tick < after {
                skipped_tick_slots += (after - next_tick + TICK_NS - 1) / TICK_NS
''')
    once('        if let path = stop_file {\n', '''        if after >= next_sample {
            next_sample = (after / SECOND + 1) * SECOND
            var chunks_now: u64 = 0
            for b in bots { chunks_now += b.chunks }
            println("telemetry {after / 1000000} {bytes} {chunks_now} {observed_ticks} {skipped_tick_slots}")
        }
        if let path = stop_file {
''')
    once('    let loaded = if let at = all_loaded', '''    var launches = String()
    for b in bots {
        if not launches.is_empty() { launches.push(',') }
        launches.push_str("{b.connected_at / 1000000}")
    }
    println("launch_ms [{launches}]")
    let loaded = if let at = all_loaded''')
    return src


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path)
    a = p.parse_args()
    a.source.write_text(patch(a.source.read_text()))


if __name__ == '__main__':
    main()
