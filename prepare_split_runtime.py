#!/usr/bin/env python3
"""Build pinned client inputs for the split runtime comparison. No stock server binaries."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import urllib.request

CALCITE_RELEASE = 'v1.0.0'
CALCITE_COMMIT = 'fe8d57969dad0bd68dcc6a89cf9bc96610e98982'
CALX_RELEASE = 'v0.1.0-nightly.202612242309'
INPUTS = [
    ('ellipog/calcite', CALCITE_RELEASE, 'calcite-linux-x64-v2.tar.gz',
     'b2ed82e1ffa2456aea46bfdf9f292657afe7aa18eed170d52061fa1a987908ff'),
    ('ellipog/calx', CALX_RELEASE, 'calx-0.1.0-nightly.202612242309-linux-x64.tar.gz',
     '4534e20ab79da31fbf2556f7efaaa74db71c4d6e6470fd26791c314e9b87b01c'),
    ('ellipog/calx', CALX_RELEASE, 'calx-toolchain-llvm-23.1.5-linux-x64.tar.xz',
     'c25411b751b040134c0f7612e36a466d561bc9ffeddfd6a5f0de6ff9d2b2e6d9'),
]
RELEASE = 'https://github.com/{repo}/releases/download/{tag}/{filename}'


def verify_sha256(path, expected):
    with path.open('rb') as fd:
        digest = hashlib.sha256()
        for block in iter(lambda: fd.read(1024 * 1024), b''):
            digest.update(block)
    if digest.hexdigest() != expected:
        raise RuntimeError(f'Digest mismatch for {path.name}')


def fetch(url, destination, sha256):
    temporary = destination.with_suffix(destination.suffix + '.part')
    with urllib.request.urlopen(urllib.request.Request(url), timeout=45) as response:
        with temporary.open('wb') as fd:
            shutil.copyfileobj(response, fd)
    verify_sha256(temporary, sha256)
    temporary.replace(destination)
    return destination


def unpack(archive, directory):
    # Archive names and contents are pinned by digest and checked above.
    subprocess.run(['tar', '-xf', str(archive), '-C', str(directory), '--no-same-owner'], check=True)


def build_swarm(root):
    source = root / 'calcite-source'
    subprocess.run(['git', 'init', '-q', str(source)], check=True)
    subprocess.run(['git', '-C', str(source), 'fetch', '-q', '--depth=1',
                    'https://github.com/ellipog/calcite.git', CALCITE_COMMIT], check=True)
    subprocess.run(['git', '-C', str(source), 'checkout', '-q', '--detach', 'FETCH_HEAD'], check=True)
    rev = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
    if rev != CALCITE_COMMIT:
        raise RuntimeError('Unexpected Calcite bot source')
    swarm_source = source / 'src/rig/swarm.calx'
    subprocess.run(['python3', str(Path(__file__).with_name('instrument_swarm.py')), str(swarm_source)], check=True)
    print('SWARM_INSTRUMENTED_SOURCE_SHA256=' + hashlib.sha256(swarm_source.read_bytes()).hexdigest())
    compiler = root / 'calx' / 'bin' / 'calx'
    subprocess.run([str(compiler), '--version'], check=True)
    subprocess.run([str(compiler), 'build', '--jobs', '2', 'src/rig/swarm.calx', '-o', str(root / 'swarm')],
                   check=True, cwd=source)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('output', type=Path)
    ap.add_argument('--base', type=Path, required=True)
    ap.add_argument('--parity', type=Path, required=True)
    ap.add_argument('--perlin', type=Path, required=True)
    ap.add_argument('--integrated', type=Path, required=True)
    args = ap.parse_args()
    builds = {name: getattr(args, name).resolve(strict=True)
              for name in ('base', 'parity', 'perlin', 'integrated')}
    if len({str(p) for p in builds.values()}) != 4:
        ap.error('each variant must be a separate build')
    root = args.output.resolve()
    root.mkdir(parents=True)
    for repo, tag, filename, digest in INPUTS:
        fetch(RELEASE.format(repo=repo, tag=tag, filename=filename), root / filename, digest)
    unpack(root / INPUTS[0][2], root)
    unpack(root / INPUTS[1][2], root)
    unpack(root / INPUTS[2][2], root / 'calx')
    build_swarm(root)
    specs = {
        'upstream-base': {'engine': 'pumpkin', 'argv': [str(builds['base'])]},
        'parity-only': {'engine': 'pumpkin', 'argv': [str(builds['parity'])]},
        'perlin-only': {'engine': 'pumpkin', 'argv': [str(builds['perlin'])]},
        'integrated': {'engine': 'pumpkin', 'argv': [str(builds['integrated'])]},
    }
    (root / 'builds.json').write_text(json.dumps(specs, indent=2) + '\n')
    calcite = {'engine': 'calcite', 'argv': [str(root / 'calcite' / 'calcite'), '--nogui']}
    (root / 'calcite.json').write_text(json.dumps(calcite, indent=2) + '\n')


if __name__ == '__main__':
    main()
