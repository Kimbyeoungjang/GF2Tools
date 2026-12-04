"""Observed Lainie named opcode34 counters; no inferred execution or damage."""
from fractions import Fraction

from ..combat_formula_research import _number
from ..combat_key_effects import REVISION
from .receipts import _int, _shape
from .sentinel_lainie import DOLL_ID, NAMED_RECORD_GAINS, NAMED_RECORD_RESET


def _nonnegative(value, label):
    value = Fraction(_number(value, label))
    if value < 0:
        raise ValueError('음수 누적 기록 금지')
    return value


def compare_named_record_transitions(*, revision, members, timeline, replay_trace, transitions):
    """Compare caller-confirmed command occurrences with actual replay hit evidence.

    Counter identities are target-local and names are never aliases. The caller
    selects the contributing commands and the damage basis; a reset observation
    is not a replay of the triggered skill or evidence of its activation.
    """
    from .record_formulas import calculate_record_formula

    if revision != REVISION or replay_trace is None or type(transitions) is not list or not 1 <= len(transitions) <= 256:
        raise ValueError('명시적 누적 기록 변화 및 전투 재생 필요')
    roster = {m['unit_id']: m for m in members}
    allowed = {0, *timeline}
    hits = {r['occurrence']: r for r in replay_trace if r['event'] == 'enemy_hit_observed'}
    attacks = {r['occurrence']: r for r in replay_trace if r['event'] in ('lainie_hit_observed', 'summon_attack_observed')}
    targets = {r['target_id']: r['occurrence'] for r in replay_trace if r['event'] == 'enemy_state_start'}
    names = {name for name, _ in NAMED_RECORD_GAINS.values()}
    states, counter_owners, used_commands, checkpoints, output = {}, {}, set(), set(), []
    last = 0
    linked_releases = set()
    # A linked release cannot read a record updated after the attack.
    state_checkpoints = {}
    for row in transitions:
        common = ('after_occurrence', 'formula_unit_id', 'target_id', 'record_name', 'operation', 'before', 'after')
        if not isinstance(row, dict):
            raise ValueError('누적 기록 변화 객체 필요')
        op = row.get('operation')
        extra = {'start': (), 'gain': ('command_buff_ids', 'basis', 'confirmed_mapping'),
                 'reset': ('command_skill_id', 'confirmed_mapping'), 'observe': ()}
        if not isinstance(op, str) or op not in extra:
            raise ValueError('누적 기록 변화 종류 오류')
        _shape(row, common + extra[op] + (('trigger_hit',) if op == 'reset' and 'trigger_hit' in row else ()))
        n = _int(row['after_occurrence'], last, 1000000, '누적 기록 시점')
        owner = _int(row['formula_unit_id'], 1, 1000000, '레이니 소유자')
        target = _int(row['target_id'], 1, 1000000, '누적 기록 대상')
        name = row['record_name']
        if (n not in allowed or roster.get(owner, {}).get('doll_id') != DOLL_ID or target not in targets
                or (n and targets[target] > n) or not isinstance(name, str) or name not in names):
            raise ValueError('검토된 누적 기록 대상·소유자·시점 필요')
        last = n
        key = (owner, target, name)
        if counter_owners.setdefault((target, name), owner) != owner:
            raise ValueError('동일 대상 기록의 다중 레이니 소유 관계 미확정')
        checkpoint = (n, *key)
        if checkpoint in checkpoints:
            raise ValueError('동일 누적 기록 시점 중복')
        after = _nonnegative(row['after'], '기록 이후')
        diagnostic = {}
        if op == 'start':
            if key in states or row['before'] is not None:
                raise ValueError('누적 기록 시작 중복')
            before = None
        else:
            before = _nonnegative(row['before'], '기록 이전')
            if key not in states or states[key] != before or not n:
                raise ValueError('누적 기록 직전 상태 불일치')
            if op == 'observe':
                if after != before:
                    raise ValueError('누적 기록 유지 관측 불일치')
            elif op == 'gain':
                event = hits.get(n)
                commands = row['command_buff_ids']
                basis = row['basis']
                if (row['confirmed_mapping'] is not True or event is None or event['unit_id'] != owner
                        or event['target_id'] != target or 'derived_damage_overflow' not in event
                        or basis not in ('offered', 'applied') or type(commands) is not list or not 1 <= len(commands) <= 2
                        or any(type(c) is not int or c not in NAMED_RECORD_GAINS for c in commands)
                        or len(set(commands)) != len(commands) or after < before):
                    raise ValueError('동일 타격의 명시적 누적 명령 및 피해 기준 필요')
                value = event['observed_damage_' + basis]
                terms = []
                expected = Fraction(0)
                for command in commands:
                    counter, fid = NAMED_RECORD_GAINS[command]
                    identity = (n, command)
                    if counter != name or identity in used_commands:
                        raise ValueError('누적 기록 명령 이름 불일치 또는 중복 적용')
                    raw = calculate_record_formula(revision=revision, doll_id=DOLL_ID, rank=roster[owner]['rank'],
                                                   formula_id=fid, operands={'1:Dynamicmakepostdamage': value}, confirmed=True)
                    term = Fraction(raw['exact_raw_fraction'])
                    terms.append(dict(command_buff_id=command, formula_id=fid, exact_increment=str(term)))
                    expected += term
                    used_commands.add(identity)
                observed = after - before
                diagnostic = dict(hit_occurrence=event['trigger_hit'], basis=basis, exact_damage_basis=str(Fraction(value)),
                                  command_terms=terms, exact_expected_increment=str(expected),
                                  observed_minus_expected=str(observed-expected), exact_match=observed==expected)
                if 'summon_instance_id' in event:
                    diagnostic['summon_instance_id'] = event['summon_instance_id']
            else:
                skill, counter, fid, scale = NAMED_RECORD_RESET
                if (row['confirmed_mapping'] is not True or type(row['command_skill_id']) is not int
                        or row['command_skill_id'] != skill or name != counter or after != 0):
                    raise ValueError('검토된 명시 초기화 명령과 0 잔여 기록 필요')
                diagnostic = dict(command_skill_id=skill, formula_id=fid, exact_raw_before_reset=str(before*scale),
                                  reset_command_observed_by_caller=True, triggered_skill_replayed=False)
                if 'trigger_hit' in row:
                    hit_id = _int(row['trigger_hit'], 1, n-1, '누적 피해 공격 번호')
                    attack, hit = attacks.get(hit_id, {}), hits.get(n, {})
                    component = attack.get('compound_component', attack.get('persona_component', {}))
                    if (hit_id in linked_releases or hit.get('trigger_hit') != hit_id or attack.get('skill_id') != skill
                            or attack.get('unit_id') != owner or attack.get('target_id') != target
                            or state_checkpoints[key] >= hit_id or component.get('record_name') != name
                            or component.get('exact_raw_milli') != str(before*scale)):
                        raise ValueError('누적 피해 공격과 동일 대상의 직전 기록 및 초기화 관측 불일치')
                    linked_releases.add(hit_id)
                    diagnostic.update(trigger_hit=hit_id, triggered_skill_replayed=True)
                    if 'summon_instance_id' in attack:
                        diagnostic['summon_instance_id'] = attack['summon_instance_id']
        states[key] = after
        state_checkpoints[key] = n
        checkpoints.add(checkpoint)
        output.append(dict(after_occurrence=n, formula_unit_id=owner, target_id=target, record_name=name,
                           operation=op, exact_before=None if before is None else str(before), exact_after=str(after),
                           **diagnostic))
    return dict(transitions=output, runtime_binding_confirmed=False, activation_confirmed=False, damage_scoring=False,
                scope='Explicit named counter observations, raw command arithmetic only; no inferred activation or extra damage.')
