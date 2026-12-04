"""Check manually aligned gauge/cooldown/stack readings against replay receipts."""
from decimal import Decimal

from .receipts import _int, _shape
from .buff_receipts import _nonnegative
from .shield_ledger import SHIELD_INSTANCE_EVENTS
from .team_resources import COMMAND_GAIN_EVENT, DERIVED_CAST_EVENTS

BUFF_METRICS = frozenset(('buff_stacks','buff_remaining_ticks','buff_present'))
TARGET_METRICS = BUFF_METRICS | frozenset(('stability','stability_broken','hp','shield','max_hp','support_remaining'))
DECIMAL_METRICS = frozenset(('hp','shield','max_hp'))


def resource_checkpoints(trace):
    """Expose only fields emitted by the existing validated event replay.

    Values supplied as initial/cast/elapsed inputs are distinguished from
    results of reviewed linked gains, reductions and dedicated mechanics.
    """
    rows = []
    turn = 0
    for event in trace:
        kind = event['event']
        if kind == 'confirmed_turn_start':
            turn = event['turn']
        values = []

        def add(metric, value, provenance, skill_id=None, target_id=None):
            if type(value) not in (int,bool) and not (metric in DECIMAL_METRICS and isinstance(value,Decimal)):
                raise RuntimeError('검토된 지수 상태 자료형 오류')
            values.append(dict(metric=metric, skill_id=skill_id, value=value, provenance=provenance))
            if target_id is not None:
                values[-1]['target_id'] = target_id

        def stability_values(target, state, provenance):
            add('stability', state['current'], provenance, target_id=target)
            add('stability_broken', state['broken'], provenance, target_id=target)

        receipt = event.get('receipt') or {}
        if kind == 'confirmed_turn_start':
            for row in event.get('qiongjiu_support_reset', []):
                add('support_remaining',row['remaining'],'reviewed_dedicated_transition',target_id=row['unit_id'])
        elif kind == 'team_resource_start':
            state = event['state']
            add('points', state['remaining_points'], 'declared_initial')
            for cd in state['cooldowns']:
                add('cooldown',cd['remaining'],'declared_initial',cd['skill_id'])
        elif (kind in ('team_resource_event','team_resource_peritya_reduction','team_resource_cast_hits',COMMAND_GAIN_EVENT) or kind in DERIVED_CAST_EVENTS) and 'points_after' in receipt:
            sub = receipt['event']
            provenance = 'declared_transition' if sub in ('confirmed_skill_cast','confirmed_external_gain','confirmed_cooldown_set','confirmed_cooldown_elapsed') else 'reviewed_receipt_transition'
            add('points',receipt['points_after'],provenance)
            if 'cooldown_after' in receipt:
                add('cooldown',receipt['cooldown_after'],provenance,receipt['skill_id'])
            for cd in receipt.get('cooldown_changes',[]):
                add('cooldown',cd['cooldown_after'],provenance,cd['skill_id'])
        elif kind.startswith('tololo_') and 'points_after' in receipt:
            provenance = ('declared_mixed_external_gain' if event.get('other_confirmed_gain',0)>0 else 'reviewed_dedicated_transition')
            add('points',receipt['points_after'],provenance)
            add('stacks',receipt['stacks'],'reviewed_dedicated_transition' if kind=='tololo_water_stack' else 'replayed_snapshot')
            if kind == 'tololo_attack':
                add('extra_action_granted',receipt['extra_action_granted'],provenance)
        elif kind in ('daiyan_state_start','daiyan_stack_event','daiyan_attack'):
            provenance = ('declared_initial' if kind=='daiyan_state_start' else
                          'reviewed_dedicated_transition' if kind=='daiyan_stack_event' else 'replayed_snapshot')
            add('ordinary_stacks',event['ordinary'],provenance)
            add('permanent_stacks',event['permanent'],provenance)
        elif kind.startswith('lainie_') and 'points' in event:
            provenance = 'declared_initial' if kind=='lainie_state_start' else 'declared_transition' if kind in ('lainie_gain','lainie_remove') else 'reviewed_dedicated_transition'
            points_provenance = ('declared_shortfall_observation' if event.get('shortfall_observed') else provenance)
            add('points',event['points'],points_provenance)
            add('summon_present',event['summon_present'],provenance)
        elif kind in ('qiongjiu_support','qiongjiu_support_if_available','qiongjiu_ultimate') and 'remaining' in receipt:
            add('support_remaining',receipt['remaining'],'reviewed_dedicated_transition',target_id=event['unit_id'])
        elif kind=='qiongjiu_support_if_available' and event.get('skipped') in ('support_limit','target_dead'):
            add('support_remaining',event['remaining'],'replayed_snapshot',target_id=event['unit_id'])
        elif kind in ('team_equipment_state_start','team_equipment_state_event'):
            counters = event['equipment_state']['counters']
            if 'kill_damage_stacks' in counters:
                provenance = ('declared_initial' if kind=='team_equipment_state_start' else
                              'declared_linked_observation' if 'kill_observation' in event else 'declared_transition')
                add('kill_damage_stacks',counters['kill_damage_stacks'],provenance)
        elif kind == 'enemy_state_start':
            for metric in ('hp','shield','max_hp'):
                add(metric,event['state'][metric],'declared_initial',target_id=event['target_id'])
        elif kind in ('enemy_state_observed','enemy_hit_observed'):
            for metric in ('hp','shield'):
                add(metric,event['after'][metric], 'declared_linked_observation' if kind=='enemy_hit_observed' else 'declared_transition',target_id=event['target_id'])
        elif kind == 'ally_state_start':
            for metric in ('hp','shield','max_hp'):
                add(metric,event['state'][metric],'declared_initial',target_id=event['unit_id'])
        elif kind in ('ally_damage_observed','ally_shield_observed') or kind in SHIELD_INSTANCE_EVENTS:
            for metric in (('hp','shield') if kind in ('ally_damage_observed','ally_shield_instances_damage') else ('shield',)):
                add(metric,event['after'][metric],'declared_transition',target_id=event['unit_id'])
        elif kind in ('team_shield_grant','team_heal','ally_heal_overflow_observed'):
            metric = 'shield' if kind=='team_shield_grant' else 'hp'
            for change in event['observed_changes']:
                add(metric,change[metric+'_after'],'declared_linked_observation',target_id=change['target_id'])
        elif kind == 'team_remolding_heal_observed':
            change = event['observed_change']
            add('hp',change['hp_after'],'declared_linked_observation',target_id=change['target_id'])
        elif kind == 'stability_start':
            stability_values(event['target_id'], event['state'], 'declared_initial')
        elif kind == 'stability_observed':
            stability_values(event['target_id'], event['after'], 'declared_transition')
        elif kind in ('stability_hit', 'stability_recovery'):
            for change in event['observed_changes']:
                stability_values(change['target_id'], change['after'], 'declared_linked_observation')
        elif kind == 'peritya_cooldown_receipt':
            add('cooldown', event['cooldown_after'], 'declared_linked_observation', event['skill_id'])
        linked = event.get('followup_state_receipt', {})
        if 'potential' in linked:
            add('points', linked['potential']['points_after'], 'declared_linked_observation')
        if 'stability' in linked:
            change = linked['stability']['observed_changes'][0]
            stability_values(change['target_id'], change['after'], 'declared_linked_observation')
        for change in event.get('buff_changes', []):
            after=change['after']
            for metric,value in [('buff_present',after is not None),('buff_stacks',after['stacks'] if after else 0),
                                 ('buff_remaining_ticks',after['remaining_confirmed_ticks'] if after else 0)]:
                if value is not None:
                    add(metric,value,change['provenance'],target_id=change['recipient_id'])
                    values[-1]['buff_id']=change['buff_id']
        if values:
            rows.append(dict(occurrence=event['occurrence'],turn=turn,unit_id=event.get('unit_id'),event=kind,values=values))
    return rows


def compare_dummy_states(*, protocol, scenario, plan_token, observations):
    from .dummy_validation import prepare_dummy_plan
    plan = prepare_dummy_plan(protocol=protocol,scenario=scenario)
    if plan_token != plan['plan_token']:
        raise ValueError('검증 계획 토큰 불일치')
    checkpoints = {r['occurrence']:r for r in plan['ledger']['resource_checkpoints']}
    if not isinstance(observations,list) or not 1<=len(observations)<=200:
        raise ValueError('1~200개 상태 관측 필요')
    seen, results = set(), []
    for item in observations:
        fields = ('run_id','occurrence','metric','skill_id','value')
        _shape(item, fields + tuple(k for k in ('target_id','buff_id') if isinstance(item,dict) and k in item))
        rid = _int(item['run_id'],1,1000000,'반복 번호')
        occ = _int(item['occurrence'],1,1000000000,'상태 발생 번호')
        metric = item['metric']
        if not isinstance(metric,str) or (metric not in BUFF_METRICS and metric not in ('points','cooldown','stacks','extra_action_granted','summon_present','support_remaining','stability','stability_broken','ordinary_stacks','permanent_stacks','hp','shield','max_hp','kill_damage_stacks')):
            raise ValueError('검토된 상태 종류 필요')
        sid = _int(item['skill_id'],1,1000000000,'쿨타임 스킬') if metric=='cooldown' else None
        if metric!='cooldown' and item['skill_id'] is not None:
            raise ValueError('쿨타임 외 스킬 ID는 null 필요')
        value = item['value']
        if metric in ('extra_action_granted','summon_present','stability_broken','buff_present'):
            if type(value) is not bool:
                raise ValueError('상태 관측 true/false 필요')
        elif metric in DECIMAL_METRICS:
            value = _nonnegative(value,'관측 체력/보호막')
        else:
            _int(value,0,1000000 if metric in ('stability','cooldown','buff_stacks','buff_remaining_ticks') else 1000,'상태 관측 정수')
        target = None
        if 'target_id' in item:
            if metric not in TARGET_METRICS:
                raise ValueError('안정/체력/보호막/지원 횟수 상태에만 대상 ID 사용 가능')
            target = _int(item['target_id'],1,1000000,'상태 대상')
        bid = None
        if metric in BUFF_METRICS:
            if target is None or 'buff_id' not in item:
                raise ValueError('버프 상태에는 target_id 및 buff_id 필요')
            bid=_int(item['buff_id'],1,10**12,'버프 ID')
        elif 'buff_id' in item:
            raise ValueError('버프 상태 외 buff_id 사용 금지')
        checkpoint = checkpoints.get(occ)
        if checkpoint is None:
            raise ValueError('상태 발생 번호 불일치 또는 중복')
        readings = [r for r in checkpoint['values'] if (r['metric'],r['skill_id'])==(metric,sid)
                    and (target is None or r.get('target_id')==target) and r.get('buff_id')==bid]
        if len(readings)!=1:
            raise ValueError('해당 발생 시점의 유일한 상태 필요 (다중 대상은 target_id 필수)')
        reading = readings[0]
        key = (rid,occ,metric,sid,reading.get('target_id'),bid)
        if key in seen:
            raise ValueError('상태 발생 번호 불일치 또는 중복')
        seen.add(key)
        results.append(dict(run_id=rid,occurrence=occ,turn=checkpoint['turn'],unit_id=checkpoint['unit_id'],metric=metric,skill_id=sid,
                            observed=value,modeled=reading['value'],provenance=reading['provenance'],
                            status='exact_match' if value==reading['value'] else 'mismatch'))
        if 'target_id' in reading:
            results[-1]['target_id'] = reading['target_id']
        if bid is not None:
            results[-1]['buff_id']=bid
    independent = [r for r in results if r['provenance'].startswith('reviewed_')]
    return dict(plan_token=plan_token,results=results,
                reviewed_transition_match_count=sum(r['status']=='exact_match' for r in independent),
                reviewed_transition_mismatch_count=sum(r['status']=='mismatch' for r in independent),
                declared_or_mixed_count=len(results)-len(independent),matched_count=sum(r['status']=='exact_match' for r in results),
                mismatch_count=sum(r['status']=='mismatch' for r in results),calibrated=False,optimizer_changed=False,
                scope='Only manually aligned checkpoint readings. Declared inputs are not independent evidence of skill cost or cooldown; reviewed receipt transitions still require actual trigger confirmation.')
