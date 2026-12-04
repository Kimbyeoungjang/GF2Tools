"""Offline command-anchored Field4 arithmetic against the pinned Base ZIP.

Positional operands are explicit. A command reference proves a source location,
not its owner, runtime activation, units or effect on the target.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from audit_calculate_data import describe, load
from audit_calculate_metadata import command_occurrences
from calculate_data_expression import evaluate, indexes, number, parse

ANCHOR_FIELDS = ('table', 'row_id', 'field', 'command_index', 'offset')


def inventory(tables):
    rows = {fid: describe(row) for fid, row in tables['CalculateData'].items() if 4 in row}
    occurrences = command_occurrences(tables, set(rows))
    for fid, row in rows.items():
        row['command_occurrences'] = occurrences[fid]
        row['eligible'] = (row['template_matches_decimal_parameters']
                           and set(row['other_field_ids']) == {4}
                           and bool(occurrences[fid]))
    return rows


def anchor_key(anchor):
    if type(anchor) is not dict or set(anchor) != set(ANCHOR_FIELDS):
        raise ValueError('exact command anchor required')
    if anchor['table'] not in ('BattleSkillData', 'BattleBuffData'):
        raise ValueError('invalid command table')
    for k in ANCHOR_FIELDS[1:]:
        if type(anchor[k]) is not int or anchor[k] < 0:
            raise ValueError('invalid command position')
    return tuple(anchor[k] for k in ANCHOR_FIELDS)


def calculate(rows, *, formula_id, anchor, operands, confirmed, observed_raw_return=None):
    if confirmed is not True or type(formula_id) is not int or formula_id not in rows:
        raise ValueError('explicit confirmation and Field4 formula required')
    row = rows[formula_id]
    if not row['eligible']:
        raise ValueError('unlinked formula, template conflict or unsupported metadata')
    key = anchor_key(anchor)
    matches = [o for o in row['command_occurrences'] if tuple(o[k] for k in ANCHOR_FIELDS) == key]
    if len(matches) != 1:
        raise ValueError('formula not referenced at this exact command location')
    if type(operands) is not list:
        raise ValueError('explicit positional operand list required')
    tree = parse(row['expression'])
    needed = sorted(indexes(tree))
    if needed != list(range(len(operands))):
        raise ValueError('operand count or shape mismatch')
    result = evaluate(tree, dict(enumerate(operands)))
    out = dict(formula_id=formula_id, anchor=anchor.copy(), expression=row['expression'],
               reference_fields=row['reference_fields'], exact_raw_fraction=str(result),
               opcode=matches[0]['command'].split(',')[0], runtime_binding_confirmed=False,
               activation_confirmed=False, final_value_confirmed=False, damage_scoring=False)
    if observed_raw_return is not None:
        observed = number(observed_raw_return)
        out['comparison'] = dict(observed_fraction=str(observed),
                                 observed_minus_calculated=str(observed-result),
                                 exact_match=observed == result)
    return out


def audit(rows):
    results = []
    for fid, row in sorted(rows.items()):
        tests = Counter()
        if row['eligible']:
            count = len(row['argument_indexes'])
            for occurrence in row['command_occurrences']:
                anchor = {k: occurrence[k] for k in ANCHOR_FIELDS}
                for value in (0, 1, '123.456', 1200, -1):
                    try:
                        calculate(rows, formula_id=fid, anchor=anchor, operands=[value]*count, confirmed=True)
                    except ValueError as exc:
                        if str(exc) != 'division by zero':
                            raise
                        tests['division_by_zero_blocked'] += 1
                    else:
                        tests['computed'] += 1
        results.append(dict(formula_id=fid, expression=row['expression'], references=row['reference_fields'],
                            eligible=row['eligible'], command_occurrences=row['command_occurrences'], tests=dict(tests)))
    return dict(formulas=len(rows), eligible=sum(r['eligible'] for r in rows.values()),
                linked=sum(bool(r['command_occurrences']) for r in rows.values()),
                command_positions=sum(len(r['command_occurrences']) for r in rows.values()),
                synthetic_computed=sum(r['tests'].get('computed', 0) for r in results),
                division_by_zero_blocked=sum(r['tests'].get('division_by_zero_blocked', 0) for r in results),
                entries=results, runtime_binding_confirmed=False, damage_scoring=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base_zip')
    parser.add_argument('output', type=Path)
    parser.add_argument('--request', type=Path, help='JSON containing formula_id, anchor, operands and confirmed')
    args = parser.parse_args()
    rows = inventory(load(args.base_zip))
    result = calculate(rows, **json.loads(args.request.read_text(encoding='utf-8'))) if args.request else audit(rows)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    main()
