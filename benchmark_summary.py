#!/usr/bin/env python3
"""Summarize one runner's complete benchmarks and surface missing measurements."""
import argparse
import json
from pathlib import Path
from statistics import median

VARIANTS = ('calcite', 'stock-pumpkin', 'upstream-base', 'deepslate')


def numbers(rows, key, scale=1):
    values = [row[key] * scale for row in rows if row.get(key) is not None]
    return f'{median(values):.2f}' if values else 'missing'


def report(root):
    missing = []
    for subfolder, workload in [('boot', 'Warm startup'), ('pregen-1', 'Pregen + save, 1 CPU'),
                                 ('pregen-2', 'Pregen + save, 2 CPUs'), ('swarm-100', '100-bot load')]:
        data = json.loads((root / subfolder / 'results.json').read_text())
        print(f'\n{workload}')
        for variant in VARIANTS:
            rows = [row for row in data if row.get('variant', row.get('label')) == variant]
            if subfolder == 'boot':
                print(f'  {variant}: {len(rows)}/5, ready {numbers(rows, "ready_s", 1000)} ms, '
                      f'RSS {numbers(rows, "ready_rss_mib")} MiB')
                if len(rows) != 5:
                    missing.append(f'{subfolder}:{variant}')
            elif subfolder.startswith('pregen'):
                valid = [row for row in rows if row.get('saved_target_chunks') == 1024]
                print(f'  {variant}: {len(valid)}/3, pregen + flush {numbers(valid, "pregen_save_s")} s')
                if len(valid) != 3:
                    missing.append(f'{subfolder}:{variant}')
            else:
                valid = [r for r in rows if r.get('valid_full_swarm') and r.get('game_tps') is not None]
                print(f'  {variant}: {len(valid)}/2 valid; '
                      f'full view {numbers(valid, "last_view_s")} s; TPS {numbers(valid, "game_tps")}; '
                      f'MSPT {numbers(valid, "late_rolling_mspt")}; CPU {numbers(valid, "late_cpu_pct_single_core")}% '
                      f'one core; peak sampled RSS {numbers(valid, "sampled_peak_rss_mib")} MiB')
                for row in rows:
                    if row not in valid:
                        print(f'    trial {row.get("trial")}: joined={row.get("joined")}, '
                              f'closed={row.get("closed")}, died={row.get("died")}, '
                              f'kicked={len(row.get("kicked", []))}, TPS={row.get("game_tps")}')
                if len(valid) != 2:
                    missing.append(f'{subfolder}:{variant}')
    if missing:
        raise SystemExit('Comparison incomplete (no estimate for invalid trials): ' + ', '.join(missing))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('result_dir', type=Path)
    report(ap.parse_args().result_dir)


if __name__ == '__main__':
    main()
