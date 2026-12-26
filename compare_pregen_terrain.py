#!/usr/bin/env python3
"""Compare deterministic fields in generated Anvil chunks, not region headers or timestamps."""
import argparse
from collections import Counter
import gzip
import io
import json
from pathlib import Path
import struct
import zlib

import lz4.block
import nbtlib

from benchmark_replay import positions


def lz4_stream(src):
    offset = 0
    out = bytearray()
    while offset + 21 <= len(src):
        if src[offset:offset+8] != b'LZ4Block':
            raise ValueError('invalid block-stream signature')
        token, size, expanded, _ = struct.unpack_from('<BIII', src, offset + 8)
        offset += 21
        if size == expanded == 0:
            break
        if not 0 < size <= len(src)-offset or not 0 < expanded <= 32*1024*1024:
            raise ValueError('invalid compressed or expanded block length')
        block = src[offset:offset+size]
        method = token & 0xf0
        if method not in {0x10, 0x20}:
            raise ValueError('unknown LZ4 block method')
        out.extend(block if method == 0x10 else lz4.block.decompress(block, uncompressed_size=expanded))
        offset += size
        if len(out) > 32*1024*1024:
            raise ValueError('chunk too large')
    if offset != len(src):
        raise ValueError('invalid block-stream trailer')
    return bytes(out)


class AnvilWorld:
    def __init__(self, root):
        self.root = root
        self.regions = {}

    def chunk(self, x, z):
        coord = x//32, z//32
        if coord not in self.regions:
            rx, rz = coord
            files = list(self.root.glob(f'**/region/r.{rx}.{rz}.mca'))
            files = [p for p in files if ('overworld' in p.parts or p.parent.parent == self.root)
                     and not any(part.startswith('DIM') for part in p.relative_to(self.root).parts)]
            if len(files) != 1:
                raise RuntimeError(f'Expected one overworld region {rx},{rz} under {self.root}, got {len(files)}')
            self.regions[coord] = files[0].read_bytes()
        region = self.regions[coord]
        idx = 4 * ((z % 32) * 32 + (x % 32))
        off = 4096 * int.from_bytes(region[idx:idx+3], 'big')
        if off < 8192 or off + 5 > len(region):
            raise ValueError(f'missing chunk {x},{z}')
        size = int.from_bytes(region[off:off+4], 'big')
        if size < 2 or off + 4 + size > len(region):
            raise ValueError(f'invalid chunk length at {x},{z}')
        codec, payload = region[off+4], region[off+5:off+4+size]
        data = {1: gzip.decompress, 2: zlib.decompress, 3: bytes, 4: lz4_stream}[codec](payload)
        value = nbtlib.File.parse(io.BytesIO(data))
        if int(value['xPos']) != x or int(value['zPos']) != z:
            raise ValueError('Anvil location does not match chunk coordinates')
        return value


def freeze(tag):
    if isinstance(tag, nbtlib.Compound):
        return tuple(sorted((key, freeze(value)) for key, value in tag.items()))
    if isinstance(tag, (nbtlib.ByteArray, nbtlib.IntArray, nbtlib.LongArray)):
        return type(tag).__name__, tag.tobytes()
    if isinstance(tag, nbtlib.List):
        return tuple(map(freeze, tag))
    return tag


def decoded_palette(container, count, minimum):
    palette = tuple(freeze(x) for x in container['palette'])
    if not palette:
        raise ValueError('empty section palette')
    if len(palette) == 1:
        return (palette[0],) * count
    data = container['data']
    bits = max(minimum, (len(palette)-1).bit_length())
    stride, mask = 64 // bits, (1 << bits) - 1
    if len(data) != (count + stride - 1) // stride:
        raise ValueError('packed section palette length mismatch')
    return tuple(palette[(int(data[i//stride]) >> ((i%stride)*bits)) & mask] for i in range(count))


def different_sections(a, b):
    left = {int(x['Y']): x for x in a['sections']}
    right = {int(x['Y']): x for x in b['sections']}
    if left.keys() != right.keys():
        yield 'section_heights'
        return
    for k in left:
        for field, length, bits in [('block_states',4096,4), ('biomes',64,1)]:
            x, y = left[k].get(field), right[k].get(field)
            if freeze(x) == freeze(y):
                continue
            if x is None or y is None or decoded_palette(x,length,bits) != decoded_palette(y,length,bits):
                yield field
        for field in ('BlockLight','SkyLight'):
            if freeze(left[k].get(field)) != freeze(right[k].get(field)):
                yield field


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('base', type=Path)
    p.add_argument('candidate', type=Path)
    p.add_argument('--center', type=int, default=1000000)
    p.add_argument('--radius', type=int, default=256)
    p.add_argument('--scope', choices=('terrain', 'biomes'), default='terrain')
    p.add_argument('--report-only', action='store_true', help='Validate a noisy stock-to-stock control')
    a = p.parse_args()
    base, candidate = AnvilWorld(a.base), AnvilWorld(a.candidate)
    changes, fully_generated_changes, examples = Counter(), Counter(), {}
    base_status, candidate_status = Counter(), Counter()
    total = full_in_both = 0
    for x,z in positions(a.center, a.radius):
        left, right = base.chunk(x,z), candidate.chunk(x,z)
        first, second = [str(nbt.get('Status', nbt.get('status'))) for nbt in (left, right)]
        base_status[first] += 1
        candidate_status[second] += 1
        full_pair = first == second == 'minecraft:full'
        full_in_both += full_pair
        delta = set(different_sections(left,right))
        for field in ('DataVersion','yPos','Heightmaps','status','block_entities','fluid_ticks','block_ticks'):
            if freeze(left.get(field)) != freeze(right.get(field)):
                delta.add(field)
        if a.scope == 'biomes':
            delta &= {'biomes', 'section_heights'}
        for field in sorted(delta):
            changes[field] += 1
            if full_pair:
                fully_generated_changes[field] += 1
            examples.setdefault(field, [x,z])
        total += 1
    if not total:
        raise SystemExit('No target chunks')
    print(json.dumps(dict(compared_chunks=total, full_in_both=full_in_both,
                          base_status=base_status, candidate_status=candidate_status,
                          differing_chunks_by_tag=changes, differing_full_chunks_by_tag=fully_generated_changes,
                          first_mismatch_by_tag=examples), indent=2))
    incomplete = a.scope == 'terrain' and full_in_both != total
    if (changes or incomplete) and not a.report_only:
        raise SystemExit('Persisted Anvil parity is not established')


if __name__ == '__main__':
    main()
