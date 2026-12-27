#!/usr/bin/env python3
"""Build pinned benchmark inputs. Does not run a server or change system packages."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import urllib.request

PUMPKIN_RELEASE = '0.3.1+26.4.1-26.70'
CALCITE_RELEASE = 'v1.0.2'
CALCITE_COMMIT = '8dcfb4828d181f786813fa9243d5e788090760f9'
CALX_RELEASE = 'v0.1.0-nightly.202612242309'
CALX_COMMIT = '27bf8cf208d3cbde5924e018436e71bf3ec532ec'
RELEASE = 'https://github.com/{repo}/releases/download/{tag}/{filename}'
INPUTS = [
    ('Pumpkin-MC/Pumpkin', '0.3.1%2B26.4.1-26.70', 'pumpkin-X64-v3-Linux',
     '82ae889b21aea9dbfb9f8ca64263b9cdaa5e923ecb7249c0855ae006bcdcfcb8'),
    ('ellipog/calcite', CALCITE_RELEASE, 'calcite-linux-x64-v2.tar.gz',
     'fdb405b344843d948bb635997afbc8768b5007e65fe8891fb2c6c23c3c3b35e0'),
    ('ellipog/calx', CALX_RELEASE, 'calx-0.1.0-nightly.202612242309-linux-x64.tar.gz',
     '4534e20ab79da31fbf2556f7efaaa74db71c4d6e6470fd26791c314e9b87b01c'),
    ('ellipog/calx', CALX_RELEASE, 'calx-toolchain-llvm-23.1.5-linux-x64.tar.xz',
     'c25411b751b040134c0f7612e36a466d561bc9ffeddfd6a5f0de6ff9d2b2e6d9'),
    ('FEDIXCZ/chunkloader', 'v0.4.0', 'chunkloader.wasm',
     '674e237118ad94bb7485763fb77c2b5452fe4af7ba7ae07cd2565569a7e16f0b'),
]
PUMPKIN_IMAGE = 'sha256:445d86fe50741ca74d0fca7636a896b4509cea138e4e70c1d7cd6fef4be487e9'
GLIBC_LAYER = 'sha256:07873f573b71b12308b6c7fe38318dd9970613a2c6bc77b3bfe5cb60a7bee04f'
GLIBC_FILES = ['ld-linux-x86-64.so.2', 'libc.so.6', 'libm.so.6', 'libgcc_s.so.1']


def verify_sha256(path, expected):
    with path.open('rb') as fd:
        digest = hashlib.sha256()
        for block in iter(lambda: fd.read(1024 * 1024), b''):
            digest.update(block)
    if digest.hexdigest() != expected:
        raise RuntimeError(f'Digest mismatch for {path.name}')


def fetch(url, destination, sha256, headers=None):
    temporary = destination.with_suffix(destination.suffix + '.part')
    request = urllib.request.Request(url)
    for key, value in (headers or {}).items():
        if key.lower() == 'authorization':
            request.add_unredirected_header(key, value)
        else:
            request.add_header(key, value)
    with urllib.request.urlopen(request, timeout=45) as response:
        with temporary.open('wb') as fd:
            shutil.copyfileobj(response, fd)
    verify_sha256(temporary, sha256)
    temporary.replace(destination)
    return destination


def unpack(archive, directory):
    # Both archive names and contents are pinned by digest and checked above.
    subprocess.run(['tar', '-xf', str(archive), '-C', str(directory), '--no-same-owner'], check=True)


def release_json(repo, tag='latest'):
    endpoint = ('latest' if tag == 'latest' else f'tags/{tag}')
    url = f'https://api.github.com/repos/{repo}/releases/{endpoint}'
    with urllib.request.urlopen(url, timeout=15) as response:
        return json.load(response)


def check_current_inputs():
    for repo, expected in [('Pumpkin-MC/Pumpkin', PUMPKIN_RELEASE), ('ellipog/calcite', CALCITE_RELEASE)]:
        release = release_json(repo)
        if release['tag_name'] != expected:
            raise RuntimeError(f'{repo} latest stable is now {release["tag_name"]}; recheck protocol and update pins first')
        expected_digests = {f: ('sha256:' + d) for r, _, f, d in INPUTS if r == repo}
        observed = {a['name']: a.get('digest') for a in release['assets']}
        if any(observed.get(filename) != digest for filename, digest in expected_digests.items()):
            raise RuntimeError(f'{repo} has changed a pinned asset')
    url = RELEASE.format(repo='ellipog/calcite', tag=CALCITE_RELEASE, filename='nightly.json')
    with urllib.request.urlopen(url, timeout=15) as response:
        metadata = json.load(response)
    if (metadata.get('commit'), metadata.get('calx'), metadata.get('calx_release'), metadata.get('protocol')) != (
        CALCITE_COMMIT, CALX_COMMIT, CALX_RELEASE, 779
    ):
        raise RuntimeError('Expected Calcite release source, toolchain or Minecraft protocol no longer matches')


def copy_glibc(root):
    registry = 'https://ghcr.io/v2/pumpkin-mc/pumpkin'
    token_url = 'https://ghcr.io/token?scope=repository:pumpkin-mc/pumpkin:pull'
    with urllib.request.urlopen(token_url, timeout=15) as response:
        token = json.load(response)['token']
    headers = {'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.oci.image.manifest.v1+json'}
    manifest_path = fetch(registry + '/manifests/' + PUMPKIN_IMAGE, root / 'stock-image-manifest.json',
                          PUMPKIN_IMAGE.removeprefix('sha256:'), headers)
    if json.loads(manifest_path.read_text())['layers'][0]['digest'] != GLIBC_LAYER:
        raise RuntimeError('Unexpected Pumpkin base layer')
    archive = fetch(registry + '/blobs/' + GLIBC_LAYER, root / 'stock-image-layer.tgz',
                    GLIBC_LAYER.removeprefix('sha256:'), headers)
    output = root / 'stock-glibc'
    output.mkdir()
    with tarfile.open(archive, 'r:*') as layer:
        for name in GLIBC_FILES:
            member = layer.getmember('usr/lib/x86_64-linux-gnu/' + name)
            if not member.isfile():
                raise RuntimeError('Unexpected base-layer library type')
            with layer.extractfile(member) as src, (output / name).open('wb') as dst:
                shutil.copyfileobj(src, dst)
    loader = output / GLIBC_FILES[0]
    loader.chmod(0o755)
    return [str(loader), '--library-path', str(output)]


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
    ap.add_argument('output', type=Path, nargs='?')
    ap.add_argument('--base', type=Path)
    ap.add_argument('--parity', type=Path)
    ap.add_argument('--perlin', type=Path)
    ap.add_argument('--integrated', type=Path)
    ap.add_argument('--check-only', action='store_true',
"""Build pinned benchmark inputs. Does not run a server or change system packages."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import urllib.request

PUMPKIN_RELEASE = '0.3.1+26.4.1-26.70'
CALCITE_RELEASE = 'v1.0.2'
CALCITE_COMMIT = '8dcfb4828d181f786813fa9243d5e788090760f9'
CALX_RELEASE = 'v0.1.0-nightly.202612242309'
CALX_COMMIT = '27bf8cf208d3cbde5924e018436e71bf3ec532ec'
RELEASE = 'https://github.com/{repo}/releases/download/{tag}/{filename}'
INPUTS = [
    ('Pumpkin-MC/Pumpkin', '0.3.1%2B26.4.1-26.70', 'pumpkin-X64-v3-Linux',
     '82ae889b21aea9dbfb9f8ca64263b9cdaa5e923ecb7249c0855ae006bcdcfcb8'),
    ('ellipog/calcite', CALCITE_RELEASE, 'calcite-linux-x64-v2.tar.gz',
     'fdb405b344843d948bb635997afbc8768b5007e65fe8891fb2c6c23c3c3b35e0'),
    ('ellipog/calx', CALX_RELEASE, 'calx-0.1.0-nightly.202612242309-linux-x64.tar.gz',
     '4534e20ab79da31fbf2556f7efaaa74db71c4d6e6470fd26791c314e9b87b01c'),
    ('ellipog/calx', CALX_RELEASE, 'calx-toolchain-llvm-23.1.5-linux-x64.tar.xz',
     'c25411b751b040134c0f7612e36a466d561bc9ffeddfd6a5f0de6ff9d2b2e6d9'),
    ('FEDIXCZ/chunkloader', 'v0.4.0', 'chunkloader.wasm',
     '674e237118ad94bb7485763fb77c2b5452fe4af7ba7ae07cd2565569a7e16f0b'),
]
PUMPKIN_IMAGE = 'sha256:445d86fe50741ca74d0fca7636a896b4509cea138e4e70c1d7cd6fef4be487e9'
GLIBC_LAYER = 'sha256:07873f573b71b12308b6c7fe38318dd9970613a2c6bc77b3bfe5cb60a7bee04f'
GLIBC_FILES = ['ld-linux-x86-64.so.2', 'libc.so.6', 'libm.so.6', 'libgcc_s.so.1']


def verify_sha256(path, expected):
    with path.open('rb') as fd:
        digest = hashlib.sha256()
        for block in iter(lambda: fd.read(1024 * 1024), b''):
            digest.update(block)
    if digest.hexdigest() != expected:
        raise RuntimeError(f'Digest mismatch for {path.name}')


def fetch(url, destination, sha256, headers=None):
    temporary = destination.with_suffix(destination.suffix + '.part')
    request = urllib.request.Request(url)
    for key, value in (headers or {}).items():
        if key.lower() == 'authorization':
            request.add_unredirected_header(key, value)
        else:
            request.add_header(key, value)
    with urllib.request.urlopen(request, timeout=45) as response:
        with temporary.open('wb') as fd:
            shutil.copyfileobj(response, fd)
    verify_sha256(temporary, sha256)
    temporary.replace(destination)
    return destination


def unpack(archive, directory):
    # Both archive names and contents are pinned by digest and checked above.
    subprocess.run(['tar', '-xf', str(archive), '-C', str(directory), '--no-same-owner'], check=True)


def release_json(repo, tag='latest'):
    endpoint = ('latest' if tag == 'latest' else f'tags/{tag}')
    url = f'https://api.github.com/repos/{repo}/releases/{endpoint}'
    with urllib.request.urlopen(url, timeout=15) as response:
        return json.load(response)


def check_current_inputs():
    for repo, expected in [('Pumpkin-MC/Pumpkin', PUMPKIN_RELEASE), ('ellipog/calcite', CALCITE_RELEASE)]:
        release = release_json(repo)
        if release['tag_name'] != expected:
            raise RuntimeError(f'{repo} latest stable is now {release["tag_name"]}; recheck protocol and update pins first')
        expected_digests = {f: ('sha256:' + d) for r, _, f, d in INPUTS if r == repo}
        observed = {a['name']: a.get('digest') for a in release['assets']}
        if any(observed.get(filename) != digest for filename, digest in expected_digests.items()):
            raise RuntimeError(f'{repo} has changed a pinned asset')
    url = RELEASE.format(repo='ellipog/calcite', tag=CALCITE_RELEASE, filename='nightly.json')
    with urllib.request.urlopen(url, timeout=15) as response:
        metadata = json.load(response)
    if (metadata.get('commit'), metadata.get('calx'), metadata.get('calx_release'), metadata.get('protocol')) != (
        CALCITE_COMMIT, CALX_COMMIT, CALX_RELEASE, 779
    ):
        raise RuntimeError('Expected Calcite release source, toolchain or Minecraft protocol no longer matches')


def copy_glibc(root):
    registry = 'https://ghcr.io/v2/pumpkin-mc/pumpkin'
    token_url = 'https://ghcr.io/token?scope=repository:pumpkin-mc/pumpkin:pull'
    with urllib.request.urlopen(token_url, timeout=15) as response:
        token = json.load(response)['token']
    headers = {'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.oci.image.manifest.v1+json'}
    manifest_path = fetch(registry + '/manifests/' + PUMPKIN_IMAGE, root / 'stock-image-manifest.json',
                          PUMPKIN_IMAGE.removeprefix('sha256:'), headers)
    if json.loads(manifest_path.read_text())['layers'][0]['digest'] != GLIBC_LAYER:
        raise RuntimeError('Unexpected Pumpkin base layer')
    archive = fetch(registry + '/blobs/' + GLIBC_LAYER, root / 'stock-image-layer.tgz',
                    GLIBC_LAYER.removeprefix('sha256:'), headers)
    output = root / 'stock-glibc'
    output.mkdir()
    with tarfile.open(archive, 'r:*') as layer:
        for name in GLIBC_FILES:
            member = layer.getmember('usr/lib/x86_64-linux-gnu/' + name)
            if not member.isfile():
                raise RuntimeError('Unexpected base-layer library type')
            with layer.extractfile(member) as src, (output / name).open('wb') as dst:
                shutil.copyfileobj(src, dst)
    loader = output / GLIBC_FILES[0]
    loader.chmod(0o755)
    return [str(loader), '--library-path', str(output)]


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
    ap.add_argument('output', type=Path, nargs='?')
    ap.add_argument('--base', type=Path)
    ap.add_argument('--parity', type=Path)
    ap.add_argument('--perlin', type=Path)
    ap.add_argument('--integrated', type=Path)
    ap.add_argument('--check-only', action='store_true',
                    help='only verify the pinned baseline is still the latest release, then exit')
    args = ap.parse_args()
    # The baseline is pinned once, at the front of the job, and the series runs to
    # completion on it even if a newer release appears mid-run. Checking here only
    # keeps a run from starting on a stale baseline; the pinned versions are printed
    # so the results always carry them.
    check_current_inputs()
    print('BASELINE_PINS=' + ' '.join(f'{repo}@{tag}' for repo, tag, _, _ in INPUTS))
    if args.check_only:
        return
    if args.output is None or any(getattr(args, name) is None
                                  for name in ('base', 'parity', 'perlin', 'integrated')):
        ap.error('output and --base --parity --perlin --integrated are required')
    builds = {name: getattr(args, name).resolve(strict=True)
              for name in ('base', 'parity', 'perlin', 'integrated')}
    if len({str(p) for p in builds.values()}) != 4:
        ap.error('each variant must be a separate build')
    root = args.output.resolve()
    root.mkdir(parents=True)
    for repo, tag, filename, digest in INPUTS:
        fetch(RELEASE.format(repo=repo, tag=tag, filename=filename), root / filename, digest)
    stock = root / INPUTS[0][2]
    stock.chmod(0o755)
    loader = copy_glibc(root)
    subprocess.run([*loader, '--list', str(stock)], check=True)
    unpack(root / INPUTS[1][2], root)
    unpack(root / INPUTS[2][2], root)
    unpack(root / INPUTS[3][2], root / 'calx')
    build_swarm(root)
    plugin = str(root / 'chunkloader.wasm')
    calcite = {'engine': 'calcite', 'argv': [str(root / 'calcite' / 'calcite'), '--nogui']}
    split = {
        'upstream-base': {'engine': 'pumpkin', 'argv': [str(builds['base'])], 'plugin': plugin},
        'parity-only': {'engine': 'pumpkin', 'argv': [str(builds['parity'])], 'plugin': plugin},
        'perlin-only': {'engine': 'pumpkin', 'argv': [str(builds['perlin'])], 'plugin': plugin},
        'integrated': {'engine': 'pumpkin', 'argv': [str(builds['integrated'])], 'plugin': plugin},
    }
    comparison = {
        'calcite': calcite,
        'stock-pumpkin': {'engine': 'pumpkin', 'argv': [*loader, str(stock)], 'plugin': plugin},
        'upstream-base': split['upstream-base'],
        'integrated': split['integrated'],
    }
    (root / 'calibration-builds.json').write_text(json.dumps({'upstream-base': split['upstream-base']}, indent=2) + '\n')
    (root / 'split-builds.json').write_text(json.dumps(split, indent=2) + '\n')
    (root / 'comparison-builds.json').write_text(json.dumps(comparison, indent=2) + '\n')
    (root / 'calcite.json').write_text(json.dumps(calcite, indent=2) + '\n')


if __name__ == '__main__':
    main()
