#!/usr/bin/env python3
"""Generate a deterministic vanilla 26.4.1 GameTest pack with an open-air fixture."""
import argparse
import gzip
import json
from pathlib import Path
import struct


def nbt_tag(kind, name, value):
    key = name.encode('ascii')
    return bytes([kind]) + struct.pack('>H', len(key)) + key + value


def number(value):
    return struct.pack('>i', value)


def nbt_list(kind, *items):
    return bytes([kind]) + number(len(items)) + b''.join(items)


SUITES = {
    'farmland': ('watering', 'conversion_displaces', 'tool_shield_priority', 'tilling_constraints',
                 'scheduled_conversions', 'trample_displaces'),
    'tripwire': ('tripwire_recheck_shape', 'tripwire_shears_wear', 'tripwire_shears_break_without_pulse'),
    'shulker': ('shulker_box_viewer_events',),
    'cushion': ('cushion_get_up_sound',),
    'armor_stand': ('armor_stand_fire_damage',),
    'painting': ('painting_support_recheck',),
    'vault': ('vault_resumes_saved_ejection',),
    'sculk_catalyst': ('sculk_catalyst_absorbs_mob_experience', 'sculk_catalyst_zero_charge_bloom', 'sculk_catalyst_spreads_to_stone'),
    'warden_warning': ('warning_sync_and_cooldown', 'fourth_warning_summons_warden_after_90_ticks'),
    'sculk_shrieker': ('sculk_shrieker_filters_and_shriek_duration',),
}


def generate(root, suite='farmland'):
    pack = root / suite
    test = pack / 'data' / 'dirtmc' / 'test_instance'
    structure = pack / 'data' / 'dirtmc' / 'structure'
    test.mkdir(parents=True)
    structure.mkdir()
    (pack / 'pack.mcmeta').write_text(json.dumps({'pack': {
        'description': 'DirtMC vanilla behavior oracle: ' + suite, 'min_format': 129, 'max_format': 129,
    }}) + '\n')
    air = nbt_tag(8, 'Name', b'\x00\rminecraft:air') + b'\x00'
    fixture = b''.join((nbt_tag(3, 'DataVersion', number(5141)),
                        nbt_tag(9, 'size', nbt_list(3, number(15), number(10), number(15))),
                        nbt_tag(9, 'palette', nbt_list(10, air)),
                        nbt_tag(9, 'blocks', nbt_list(10)),
                        nbt_tag(9, 'entities', nbt_list(10)), b'\x00'))
    (structure / 'field.nbt').write_bytes(gzip.compress(nbt_tag(10, '', fixture), mtime=0))
    for name in SUITES[suite]:
        (test / f'{name}.json').write_text(json.dumps({
            'type': 'minecraft:function', 'environment': 'minecraft:default', 'structure': 'dirtmc:field',
            'function': 'dirtmc:' + name, 'max_ticks': 120 if suite == 'warden_warning' else 155 if suite == 'sculk_shrieker' else 80 if suite == 'vault' else 20, 'setup_ticks': 5,
        }) + '\n')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('output', type=Path)
    cli.add_argument('--suite', choices=SUITES, default='farmland')
    args = cli.parse_args()
    generate(args.output, args.suite)
