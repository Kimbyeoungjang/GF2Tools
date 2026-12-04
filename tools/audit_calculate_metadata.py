"""Offline CalculateData body/interval research; never resolves live references."""
import argparse
from collections import Counter
from fractions import Fraction
import json
import re

from audit_calculate_data import HASHES, load, describe
from calculate_data_expression import parse, indexes, evaluate, number

_BOUND = r'-?(?:\d+(?:\.\d+)?|\.\d+)'
_INTERVAL = re.compile(r'([\[(])(' + _BOUND + r')?,(' + _BOUND + r')?([\])]):(.+)\Z')


def parse_intervals(tokens):
    """Preserve literal brackets and source order, including overlaps and gaps."""
    result = []
    for token in tokens:
        match = _INTERVAL.fullmatch(token)
        if not match:
            raise ValueError('unsupported interval syntax')
        left, lo, hi, right, value = match.groups()
        lower = number(lo) if lo is not None else None
        upper = number(hi) if hi is not None else None
        if lower is not None and upper is not None and lower > upper:
            raise ValueError('reversed interval')
        dynamic = value.startswith('$(') and value.endswith(')')
        tree = parse(value[2:-1]) if dynamic else ('num', number(value))
        result.append(dict(token=token, lower=lower, upper=upper, left=left, right=right,
                           tree=tree, dynamic=dynamic))
    if not result:
        raise ValueError('empty interval list')
    return result


def interval_matches(interval, value, policy):
    if policy not in ('literal', 'left_closed', 'right_closed'):
        raise ValueError('unknown boundary policy')
    left = interval['left'] == '[' if policy == 'literal' else policy == 'left_closed'
    right = interval['right'] == ']' if policy == 'literal' else policy == 'right_closed'
    lo, hi = interval['lower'], interval['upper']
    return ((lo is None or value > lo or (left and value == lo))
            and (hi is None or value < hi or (right and value == hi)))


def exact(value):
    return dict(numerator=value.numerator, denominator=value.denominator)


def operand_indexes(body, intervals):
    return indexes(body).union(*(indexes(i['tree']) for i in intervals))


def evaluate_candidates(row, operands):
    """Explicit positional input only; results are alternative hypotheses, not final values."""
    item = describe(row)
    if not item['template_matches_decimal_parameters']:
        raise ValueError('template mismatch requires review')
    body = parse(item['expression'])
    intervals = parse_intervals(item['reference_fields']['12']) if '12' in item['reference_fields'] else []
    needed = operand_indexes(body, intervals)
    if type(operands) is not dict or any(type(k) is not int for k in operands) or set(operands) != needed:
        raise ValueError('operand index set mismatch')
    for value in operands.values():
        number(value)
    raw = evaluate(body, {k: operands[k] for k in indexes(body)})
    results = {}
    if intervals:
        for policy in ('literal', 'left_closed', 'right_closed'):
            candidates = []
            for i, interval in enumerate(intervals):
                if interval_matches(interval, raw, policy):
                    tree = interval['tree']
                    try:
                        value = evaluate(tree, {k: operands[k] for k in indexes(tree)})
                    except ValueError as exc:
                        candidates.append(dict(index=i, token=interval['token'], error=str(exc)))
                    else:
                        candidates.append(dict(index=i, token=interval['token'], result=exact(value)))
            results[policy] = dict(status='gap' if not candidates else 'ambiguous' if len(candidates)>1 else 'single_candidate', candidates=candidates)
    return dict(formula_id=item['formula_id'], body=exact(raw), argument_indexes=sorted(needed),
                metadata_fields=item['other_field_ids'], interval_hypotheses=results,
                final_value_confirmed=False, runtime_binding_confirmed=False, damage_scoring=False)


def interval_profile(intervals):
    boundaries = sorted({v for i in intervals for v in (i['lower'], i['upper']) if v is not None})
    probes = set(boundaries)
    if boundaries:
        probes.update((boundaries[0]-1, boundaries[-1]+1))
        probes.update((a+b)/2 for a,b in zip(boundaries,boundaries[1:]))
    else:
        probes.add(Fraction(0))
    return [dict(value=exact(v), matches={p:[i for i,r in enumerate(intervals) if interval_matches(r,v,p)]
                for p in ('literal','left_closed','right_closed')}) for v in sorted(probes)]


def reference_inventory(tables):
    """Classify exact token syntax, preserve ID collisions and reviewed local anchors."""
    from gfl2tool.services.doll_combat.raw_formula_operands import FORMULAS
    attributes = Counter()
    buff_refs = Counter()
    anchors = []
    rows = tables['CalculateData']
    for fid, row in sorted(rows.items()):
        item = describe(row)
        for token in item['reference_fields'].get('3', []):
            m = re.fullmatch(r'(\d+):([^,]+),(\d+)',token)
            attributes[m.groups() if m else ('unparsed',token,'')] += 1
        for token in item['reference_fields'].get('7', []):
            m = re.fullmatch(r'(\d+):(\d+):(\d+)',token)
            if m:
                owner, subtype, target = m.groups()
                target = int(target)
                matches = tuple(name for name in ('BattleBuffData','BattleSkillData','CalculateData') if target in tables[name])
                buff_refs[(owner,subtype,matches)] += 1
            else:
                buff_refs[('unparsed',token,())] += 1
        if fid in FORMULAS:
            did, expr, f3, f7, unit = FORMULAS[fid]
            if (item['expression'],tuple(item['reference_fields'].get('3',[])),tuple(item['reference_fields'].get('7',[]))) != (expr,f3,f7):
                raise ValueError('reviewed formula differs from source')
            anchors.append(dict(formula_id=fid,doll_id=did,field3=list(f3),field7=list(f7),unit=unit,
                                runtime_binding_confirmed=False))
    return dict(attribute_shapes=[dict(prefix=p,attribute=a,mode=m,count=n) for (p,a,m),n in sorted(attributes.items())],
                field7_id_matches=[dict(prefix=p,subtype=s,tables=list(t),count=n) for (p,s,t),n in sorted(buff_refs.items())],
                reviewed_anchors=anchors)


def command_occurrences(tables, wanted):
    """Exact #ID matches with command field and ordinal, not inferred execution edges."""
    result = {fid: [] for fid in wanted}
    for name, fields in (('BattleBuffData',(21,30)),('BattleSkillData',(17,))):
        for rid,row in sorted(tables[name].items()):
            for field in fields:
                ordinal = 0
                for raw in row.get(field, []):
                    if not isinstance(raw, bytes):
                        continue
                    for command in raw.split(b';'):
                        for match in re.finditer(rb'#(\d+)(?!\d)',command):
                            fid = int(match[1])
                            if fid in result:
                                result[fid].append(dict(table=name,row_id=rid,field=field,command_index=ordinal,
                                                        offset=match.start(),command=command.decode('ascii')))
                        ordinal += 1
    return result


def audit(tables):
    rows = tables['CalculateData']
    intervals = []
    statuses = Counter()
    smoke = Counter()
    for fid,row in sorted(rows.items()):
        item = describe(row)
        status = 'body_only_review' if item['template_matches_decimal_parameters'] else 'template_mismatch_blocked'
        if item['status'] == 'positional_only':
            status = 'previous_positional'
        statuses[status] += 1
        if status != 'template_mismatch_blocked':
            body = parse(item['expression'])
            parsed = parse_intervals(item['reference_fields']['12']) if '12' in item['reference_fields'] else []
            for value in (0, 1, 3, '0.125', -3):
                try:
                    result = evaluate_candidates(row, {i:value for i in operand_indexes(body, parsed)})
                except ValueError as exc:
                    if str(exc) != 'division by zero':
                        raise
                    smoke['body_division_by_zero'] += 1
                else:
                    smoke['body_result'] += 1
                    for hypothesis in result['interval_hypotheses'].values():
                        smoke['interval_'+hypothesis['status']] += 1
                        smoke['interval_candidate_errors'] += sum('error' in c for c in hypothesis['candidates'])
        if '12' not in item['reference_fields']:
            continue
        parsed = parse_intervals(item['reference_fields']['12'])
        probes = interval_profile(parsed)
        intervals.append(dict(formula_id=fid,expression=item['expression'],tokens=item['reference_fields']['12'],
                              body_indexes=item['argument_indexes'],all_indexes=sorted(operand_indexes(parse(item['expression']),parsed)),
                              dynamic_count=sum(i['dynamic'] for i in parsed),probes=probes,
                              literal_overlap=any(len(p['matches']['literal'])>1 for p in probes),
                              literal_gap=any(not p['matches']['literal'] for p in probes),
                              policy_difference=any(len({tuple(v) for v in p['matches'].values()})>1 for p in probes)))
    occurrences = command_occurrences(tables, {x['formula_id'] for x in intervals})
    for item in intervals:
        item['matching_commands'] = occurrences[item['formula_id']]
    return dict(source_hashes=HASHES,record_count=len(rows),statuses=dict(statuses),interval_count=len(intervals),
                interval_rule_count=sum(len(x['tokens']) for x in intervals),
                dynamic_interval_count=sum(x['dynamic_count'] for x in intervals),
                literal_overlap_count=sum(x['literal_overlap'] for x in intervals),
                literal_gap_count=sum(x['literal_gap'] for x in intervals),
                policy_difference_count=sum(x['policy_difference'] for x in intervals),
                intervals=intervals,synthetic_smoke=dict(smoke),reference_inventory=reference_inventory(tables),runtime_binding_confirmed=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('base_zip')
    p.add_argument('--formula',type=int)
    p.add_argument('--operands',nargs='*',help='Explicit index:value pairs, including dynamic branch arguments')
    args=p.parse_args()
    tables=load(args.base_zip)
    if args.formula is None:
        if args.operands is not None:
            p.error('--operands requires --formula')
        result=audit(tables)
    else:
        if args.operands is None or args.formula not in tables['CalculateData']:
            p.error('known formula and explicit operands required')
        values={}
        for token in args.operands:
            k, sep, v=token.partition(':')
            if not sep or not re.fullmatch(r'0|[1-9]\d?',k) or int(k) in values:
                p.error('unique index:value pairs required')
            values[int(k)]=v
        result=evaluate_candidates(tables['CalculateData'][args.formula],values)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
