"""Explicit Mityl/Colphne mirage replay; no automatic spawn or damage scoring."""
from fractions import Fraction
from .receipts import _events, _int, _shape, _bool
from .mirage_sources import rank_mirage_references
from .mirage_effects import MirageEffects, mityl_title_components
from .mityl_resonance import ResonanceObservations
from .compound_damage_research import compare_compound_damage
from .raw_formula_operands import calculate_formula_operands, FORMULAS
from ..combat_key_effects import REVISION
from ..combat_formula_research import _number


def replay_mirage_lifecycle(*, revision, doll_id, rank, owner_id, events, confirmed):
    """Replay one owner's complete-from-start observed stream, not a battle forecast."""
    if revision != REVISION or confirmed is not True or type(doll_id) is not int or doll_id not in (1077, 1084):
        raise ValueError('검토된 분신 인형 및 관측 확인 필요')
    _int(owner_id, 1, 1000000, '소유자')
    ref, = rank_mirage_references(doll_id, rank)
    mityl = doll_id == 1077
    model = ref['model_id']
    spawn_skill, = ref['rank_reference_command_ids']
    cap = 2 if mityl or rank < 2 else 3
    duration = None if mityl else (2 if rank < 2 else 3)
    threshold = (6 if rank == 0 else 4) if mityl else None
    turn = turn_gain = cumulative = 0
    instances, targets, deaths, trace = {}, set(), set(), []
    effects = MirageEffects(doll_id, rank)
    resonance_observations = ResonanceObservations(rank)
    turn_end_attacks = set()
    gain_hits = set()
    common = ('event', 'occurrence')

    def external(uid):
        _int(uid, 1, 1000000, '외부 대상')
        if uid == owner_id or uid in instances:
            raise ValueError('외부 대상 ID 충돌')
        return uid

    def active(uid):
        _int(uid, 1, 1000000, '분신 ID')
        if uid not in instances or not instances[uid]['active']:
            raise ValueError('활성 분신 필요')
        return instances[uid]

    def calc(fid, values):
        return calculate_formula_operands(revision=revision, doll_id=doll_id, rank=rank, formula_id=fid,
                                          confirmed=True, operands=dict(zip(FORMULAS[fid][2]+FORMULAS[fid][3], values, strict=True)))

    for e in _events(events):
        kind = e.get('event')
        info = dict(event=kind, occurrence=e['occurrence'], turn=turn)
        if kind == 'turn_start':
            _shape(e, common+('turn',))
            turn = _int(e['turn'], turn+1, turn+1, '연속 전체턴')
            turn_gain = 0
            info['turn'] = turn
        elif not turn:
            raise ValueError('전체턴 시작 필요')
        elif kind == 'spawn':
            _shape(e, common+('instance_id','model_id','skill_id','target_id','trigger','activation_observed'))
            uid = _int(e['instance_id'], 1, 1000000, '분신 ID')
            target = external(e['target_id'])
            if uid == owner_id or uid == target or uid in instances or uid in targets:
                raise ValueError('분신 ID 중복 또는 충돌')
            allowed = {'active_cast': spawn_skill} if mityl else {'marked_death': spawn_skill}
            if not mityl:
                allowed['marked_death_summon'] = spawn_skill+1
            if not mityl and rank >= 3:
                allowed['collapse_hit'] = 108407121 if rank < 5 else 108407131
                allowed['collapse_hit_summon'] = 108407122 if rank < 5 else 108407132
            if (type(e['trigger']) is not str or e['trigger'] not in allowed or e['activation_observed'] is not True
                    or type(e['model_id']) is not int or e['model_id'] != model
                    or type(e['skill_id']) is not int or e['skill_id'] != allowed[e['trigger']]):
                raise ValueError('돌파별 분신 소환 원본 및 발동 관측 필요')
            if sum(row['active'] for row in instances.values()) >= cap:
                raise ValueError('관측된 분신 상한 초과: 제거 먼저 기록 필요')
            if e['trigger'] in ('marked_death', 'marked_death_summon'):
                if target in deaths:
                    raise ValueError('동일 적 처치 중복 소환')
                deaths.add(target)
            targets.add(target)
            instances[uid] = dict(instance_id=uid, model_id=model, source_target_id=target, active=True,
                                  spawn_turn=turn, spawn_occurrence=e['occurrence'], nominal_duration=duration,
                                  source_skill_id=e['skill_id'], trigger=e['trigger'], transfers=0,
                                  source_opcode=10 if e['trigger'] in ('collapse_hit_summon', 'marked_death_summon') else 22,
                                  model_table='BattleSummonedData' if e['trigger'] in ('collapse_hit_summon', 'marked_death_summon') else 'BattleMirageData')
            info.update(instances[uid])
        elif kind == 'transfer' and mityl:
            _shape(e, common+('instance_id','skill_id','activation_observed'))
            row = active(e['instance_id'])
            if type(e['skill_id']) is not int or e['skill_id'] != 107705012 or e['activation_observed'] is not True:
                raise ValueError('호영 전송 관측 필요')
            row['transfers'] += 1
            info.update(instance_id=e['instance_id'], transfers=row['transfers'])
        elif kind == 'remove':
            _shape(e, common+('instance_id','reason','activation_observed'))
            row = active(e['instance_id'])
            if e['activation_observed'] is not True or e['reason'] not in ('expired','destroyed','other'):
                raise ValueError('분신 제거 관측 필요')
            row.update(active=False, remove_occurrence=e['occurrence'], remove_turn=turn, remove_reason=e['reason'])
            info.update(instance_id=e['instance_id'], reason=e['reason'], observed_turn_difference=turn-row['spawn_turn'])
        elif kind == 'resonance' and mityl:
            _shape(e, common+('instance_id','target_id','skill_id','trigger','reference_count','attack','activation_observed')
                   + tuple(k for k in ('cast_id', 'damage_context') if k in e))
            row = active(e['instance_id'])
            target = external(e['target_id'])
            if (type(e['skill_id']) is not int or e['skill_id'] != 10770800 or e['activation_observed'] is not True
                    or e['trigger'] not in ('turn_end','title_gain','other') or (rank == 0 and e['trigger']=='title_gain')):
                raise ValueError('피팅 공명 원본 공격 관측 필요')
            key = (turn,e['instance_id'])
            if e['trigger'] == 'turn_end':
                # Multiple targets may be hit by the same attack; one receipt per target.
                key += (target,)
                if key in turn_end_attacks:
                    raise ValueError('턴 종료 동일 분신·대상 공격 중복')
                turn_end_attacks.add(key)
            attack = Fraction(_number(e['attack'], '관측 공격력'))
            if attack < 0:
                raise ValueError('음수 공격력')
            coefficient = Fraction(calc(10770800,[e['reference_count']])['exact_raw_fraction'])
            targets.add(target)
            info.update(instance_id=row['instance_id'], target_id=target, exact_coefficient=str(coefficient),
                        exact_nominal_attack=str(attack*coefficient/1000), trigger=e['trigger'])
            resonance_observations.hit(e, turn)
            if 'damage_context' in e:
                info['damage_comparison'] = resonance_observations.compare(e, min(3,1+cumulative//threshold), coefficient)
        elif kind == 'fitting_amplify' and mityl:
            active(e['instance_id'])
            info.update(resonance_observations.amplify(e, turn))
        elif kind == 'summon_basic' and not mityl:
            _shape(e, common+('instance_id','target_id','skill_id','attack','activation_observed')
                   + (('damage_context',) if 'damage_context' in e else ()))
            row = active(e['instance_id'])
            target = external(e['target_id'])
            if (row['model_table'] != 'BattleSummonedData' or type(e['skill_id']) is not int or
                    e['skill_id'] != 10840121 or e['activation_observed'] is not True):
                raise ValueError('일반 소환물 원본 기본 공격 관측 필요')
            attack = Fraction(_number(e['attack'], '관측 공격력'))
            if attack < 0:
                raise ValueError('음수 공격력')
            targets.add(target)
            info.update(instance_id=row['instance_id'], target_id=target, exact_coefficient='800',
                        exact_nominal_attack=str(attack*Fraction(4,5)), model_table=row['model_table'])
        elif kind == 'water_gain' and mityl:
            _shape(e, common+('source_id','target_id','hit_id','attacker_water_tile','target_water_tile','observed_gain','activation_observed'))
            uid = _int(e['source_id'],1,1000000,'공격 주체')
            if uid != owner_id:
                active(uid)
            target = external(e['target_id'])
            hit = _int(e['hit_id'],1,1000000,'관측 타격 ID')
            if e['activation_observed'] is not True or hit in gain_hits:
                raise ValueError('탁류 피해 후 고유 지수 관측 필요')
            a, b = _bool(e['attacker_water_tile']), _bool(e['target_water_tile'])
            nominal = min(6-turn_gain,1+int(a or b))
            gain = _int(e['observed_gain'],0,6,'상한 적용 후 획득 지수(초과 지수 포함)')
            if gain != nominal:
                raise ValueError('탁류 지수 설명과 관측 불일치')
            gain_hits.add(hit)
            targets.add(target)
            before = cumulative
            cumulative += gain
            turn_gain += gain
            info.update(gain=gain, cumulative_gain=cumulative, nominal_title_tier=min(3,1+cumulative//threshold),
                        threshold_crossings=cumulative//threshold-before//threshold,
                        title_level_increases=min(2,cumulative//threshold)-min(2,before//threshold),
                        nominal_resonance_triggers=(cumulative//threshold-before//threshold if rank==6 else
                                                    min(2,cumulative//threshold)-min(2,before//threshold) if rank else 0))
        elif kind == 'collapse' and not mityl:
            _shape(e, common+('target_id','skill_id','max_hp','hp','eligible_count','marker_a','marker_b','attack','activation_observed')
                   + (('damage_context',) if 'damage_context' in e else ()))
            target = external(e['target_id'])
            sid = 10840701 if rank < 3 else 10840702
            if type(e['skill_id']) is not int or e['skill_id'] != sid or e['activation_observed'] is not True:
                raise ValueError('분신 붕괴 공격 관측 필요')
            attack = Fraction(_number(e['attack'],'관측 공격력'))
            if attack < 0:
                raise ValueError('음수 공격력')
            coefficient = Fraction(calc(108407011 if rank < 3 else 108407021,
                                        [e[k] for k in ('max_hp','hp','eligible_count','marker_a','marker_b')])['exact_raw_fraction'])
            targets.add(target)
            info.update(target_id=target, exact_coefficient=str(coefficient), exact_nominal_attack=str(attack*coefficient/1000))
        elif kind in ('spawn_effect', 'effect_consume') and not mityl:
            info.update(effects.apply(e, instances, turn))
        elif kind == 'collapse_gain' and not mityl:
            _shape(e, common+('hit_count','already_count','observed_gain','activation_observed'))
            if e['activation_observed'] is not True:
                raise ValueError('붕괴 지수 획득 관측 필요')
            expected = Fraction(calc(1084070111,[e['hit_count'],e['already_count']])['exact_raw_fraction'])
            gain = _int(e['observed_gain'],0,3,'관측 지수')
            info.update(exact_nominal_gain=str(expected), observed_gain=gain, exact_difference=str(gain-expected))
        else:
            raise ValueError('미지원 분신 관측 이벤트')
        if kind in ('collapse', 'summon_basic') and 'damage_context' in e:
            info['research_damage'] = compare_compound_damage(e['attack'], info['exact_nominal_attack'], e['damage_context'])
        trace.append(info)
    return dict(revision=revision,doll_id=doll_id,rank=rank,owner_id=owner_id,model_id=model,turn=turn,
                nominal_instance_cap=cap,nominal_duration=duration,instances=instances,trace=trace,
                cumulative_water_gain=cumulative if mityl else None,
                nominal_title_tier=min(3,1+cumulative//threshold) if mityl else None,
                title_threshold=threshold, current_turn_water_gain=turn_gain if mityl else None,
                nominal_title_components=mityl_title_components(min(3,1+cumulative//threshold)) if mityl else None,
                observed_spawn_effects=effects.snapshot(),
                observed_fitting_stacks=dict(resonance_observations.stacks),
                automatic_activation_confirmed=False, inheritance_confirmed=False,
                damage_scoring=False)
