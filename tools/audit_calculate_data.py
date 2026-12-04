"""Offline pinned CalculateData inventory and explicit positional arithmetic.

No client discovery, reference dereferencing, automatic activation or scoring.
"""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
import json
import math
import re
import struct
from zipfile import ZipFile

from calculate_data_expression import parse, indexes, normalize, substitute_parameters, evaluate
from research_skill_graph import recs

HASHES = {'CalculateData': '7b2fc031c0c61b366c46b9162f05acaa357657c6bc679a87b12ccf4ce8a03b87',
          'BattleBuffData': 'de282734434a017aa6ceff8ac7d341999e7b5a09c5261c419255dbec15074bc4',
          'BattleSkillData': '9b972b627cba098622b4673d1f56a176df0cc5cf594de25299405d1278f66020'}


def load(path):
    with ZipFile(path) as z:
        for name, digest in HASHES.items():
            if sha256(z.read(name+'.bytes')).hexdigest() != digest:
                raise ValueError(f'pinned table mismatch: {name}')
        tables = {name: recs(z, name) for name in HASHES}
    result = {}
    for name, rows in tables.items():
        index = {r[1][0]: r for r in rows}
        if len(index) != len(rows):
            raise ValueError(f'duplicate row ID: {name}')
        result[name] = index
    return result


def strings(row, field):
    return [s.decode('ascii') for raw in row.get(field, []) for s in raw.split(b';')]


def describe(row):
    fid = row[1][0]
    expression = row[2][0].decode('ascii')
    tree = parse(expression)
    args = sorted(indexes(tree))
    template = parse(row[17][0].decode('ascii'), template=True)
    blob = b''.join(row.get(18, []))
    doubles = [v[0] for v in struct.iter_unpack('<d', blob)]
    if not all(math.isfinite(v) for v in doubles):
        raise ValueError('nonfinite parameter')
    params = {i: Fraction(str(v)) for i, v in enumerate(doubles, 1)}
    same_param_indexes = indexes(template, 'param') == set(params)
    matches = same_param_indexes and normalize(tree) == normalize(substitute_parameters(template, params))
    # Only field3/7 have previously reviewed positional examples. Other fields
    # are preserved rather than assigned invented meanings or parameter order.
    refs = {str(k): strings(row, k) for k in (3,4,5,6,7,10,11,12,13,15,16,20) if k in row}
    extra = sorted(k for k in range(3,17) if k in row and k not in (3,7))
    if 20 in row:
        extra.append(20)
    candidate = [(k,t) for k in (3,7) for t in refs.get(str(k), [])]
    simple_shape = not extra and all(t for _,t in candidate) and args == list(range(len(candidate)))
    # Even shape-matched rows are positional arithmetic only. Field12 can alter
    # the returned value; all additional metadata blocks the explicit CLI.
    reasons = []
    if extra:
        reasons.append('additional_fields')
    if not all(t for _,t in candidate) or args != list(range(len(candidate))):
        reasons.append('operand_shape')
    if not matches:
        reasons.append('template_mismatch')
    status = 'positional_only' if simple_shape and matches else 'metadata_or_template_review'
    return dict(formula_id=fid,expression=expression,argument_indexes=args,reference_fields=refs,
                other_field_ids=extra,other_numeric_fields={str(k): row[k] for k in extra if k == 14},
                template_expression=row[17][0].decode('ascii'),template_parameters=[str(v) for v in doubles],
                template_matches_decimal_parameters=matches,
                candidate_field3_7_order=[{'field':k,'token':t} for k,t in candidate] if simple_shape else None,
                status=status,block_reasons=reasons,runtime_binding_confirmed=False,damage_scoring=False)


def audit(tables):
    records = []
    token_types = Counter()
    buff_tokens = Counter()
    formula_by_buff = defaultdict(set)
    formula_by_skill = defaultdict(set)
    field3_attributes = Counter()
    by_formula = tables['CalculateData']
    buffs = tables['BattleBuffData']
    for fid, row in sorted(by_formula.items()):
        item = describe(row)
        records.append(item)
        for f, tokens in item['reference_fields'].items():
            if f not in ('3','4','6','7','11','13','15','16'):
                continue
            for token in tokens:
                token_types[(f,token.split(':')[0])] += 1
                if f == '3':
                    attribute = re.fullmatch(r'(\d+):([^,]+),(\d+)',token)
                    if attribute:
                        field3_attributes[attribute.groups()] += 1
                if f == '7':
                    m = re.fullmatch(r'(\d+):(\d+):(\d+)',token)
                    if m:
                        target = int(m[3])
                        buff_tokens[(m[1],m[2], 'buff_id_exists' if target in buffs else 'buff_id_missing')] += 1
    for bid, row in buffs.items():
        for f in (21,30):
            for raw in row.get(f, []):
                if isinstance(raw, bytes):
                    for match in re.finditer(rb'#(\d+)(?!\d)',raw):
                        fid = int(match[1])
                        if fid in by_formula:
                            formula_by_buff[fid].add(bid)
    for sid, row in tables['BattleSkillData'].items():
        for raw in row.get(17, []):
            if isinstance(raw, bytes):
                for match in re.finditer(rb'#(\d+)(?!\d)',raw):
                    fid = int(match[1])
                    if fid in by_formula:
                        formula_by_skill[fid].add(sid)
    for item in records:
        item['matching_skill_command_ids'] = sorted(formula_by_skill[item['formula_id']])
        item['matching_buff_command_ids'] = sorted(formula_by_buff[item['formula_id']])
    smoke = Counter()
    for item in records:
        if item['status'] != 'positional_only':
            continue
        tree = parse(item['expression'])
        for value in (0, 1, 3, '0.125', -3):
            try:
                evaluate(tree, {i:value for i in item['argument_indexes']})
            except ValueError as exc:
                if str(exc) != 'division by zero':
                    raise
                smoke['division_by_zero_rejected'] += 1
            else:
                smoke['numeric_result'] += 1
    return dict(source_hashes=HASHES,record_count=len(records),unique_expressions=len({x['expression'] for x in records}),
                statuses=dict(Counter(x['status'] for x in records)),
                template_matches=sum(x['template_matches_decimal_parameters'] for x in records),
                block_reason_counts=dict(Counter(reason for x in records for reason in x['block_reasons'])),
                synthetic_smoke=dict(smoke),
                interval_field12_count=sum(12 in x['other_field_ids'] for x in records),
                reference_prefix_counts=[dict(field=f,prefix=p,count=n) for (f,p),n in sorted(token_types.items())],
                field7_buff_id_matches=[dict(prefix=p,subtype=s,match=m,count=n) for (p,s,m),n in sorted(buff_tokens.items())],
                field3_attribute_tokens=[dict(prefix=p,attribute=a,mode=m,count=n) for (p,a,m),n in sorted(field3_attributes.items())],
                formulas_with_matching_buff_commands=sum(bool(v) for v in formula_by_buff.values()),formulas_with_matching_skill_commands=sum(bool(v) for v in formula_by_skill.values()),records=records,
                semantics='Structural evidence only; ID matches do not prove target, scope, operand order or runtime meaning.')


def calculate(tables, fid, operands):
    row = tables['CalculateData'].get(fid)
    if row is None:
        raise ValueError('formula not in pinned table')
    item = describe(row)
    if item['status'] != 'positional_only':
        raise ValueError('additional metadata or template mismatch requires review')
    result = evaluate(parse(item['expression']), operands)
    return dict(formula_id=fid,expression=item['expression'],numerator=result.numerator,denominator=result.denominator,
                exact_rational_arithmetic=True,runtime_binding_confirmed=False,damage_scoring=False)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('base_zip')
    p.add_argument('--formula',type=int)
    p.add_argument('--operands',nargs='*',default=None,help='Positional integers or decimal strings, in index order')
    args = p.parse_args()
    tables = load(args.base_zip)
    if args.formula is None:
        if args.operands is not None: p.error('--operands requires --formula')
        result = audit(tables)
    else:
        if args.operands is None: p.error('--formula requires explicit --operands')
        result = calculate(tables,args.formula,dict(enumerate(args.operands)))
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
