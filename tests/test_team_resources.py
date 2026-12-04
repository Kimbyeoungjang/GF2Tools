from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.profile import _rank_catalog, replay_doll_timeline
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.team_resources import DEDICATED
from test_team_survival import e, m, start, run, hit, ally


def init(n, u, sids=(), points=3, cap=6, keys=()):
    return e(n, 'team_resource_start', unit_id=u, initial_points=points, point_cap=cap,
             initial_cooldowns=[dict(skill_id=sid, remaining=cd) for sid, cd in sids], key_ids=list(keys))


def receipt(n, u, kind, **kw):
    return e(n, 'team_resource_event', unit_id=u, receipt=dict(event=kind, **kw))


def cast(n, u, sid, spent=0, cooldown=4):
    return receipt(n, u, 'confirmed_skill_cast', skill_id=sid, spent_points=spent,
                   cooldown_on_use=cooldown, other_requirements_confirmed=True)


def link(n, u, c, hits, peritya=False):
    return e(n, 'team_resource_peritya_reduction' if peritya else 'team_resource_cast_hits',
             unit_id=u, cast_occurrence=c, cast_hit_ids=hits)


def h(n, u, sid, rank=0, target=99, **selection):
    event = hit(n, u)
    event['hit'].update(target_id=target, selection=dict(rank=rank, skill_id=sid, **selection),
                        attack_type='area' if sid in (10210701, 10210702) else 'single')
    return event


def skill_cases(field):
    grades, _ = _rank_catalog()
    for (did, rank), rows in grades.items():
        if did in DEDICATED:
            continue
        for sid in sorted({row['skill_id'] for row in rows}):
            rule = getattr(BY_DOLL[did], field, {}).get(sid)
            if rule is not None:
                yield did, rank, sid, rule


@pytest.mark.parametrize('did', sorted(set(BY_DOLL)-DEDICATED-{0}))
def test_initial_state(did):
    out = run([init(1, 1, points=4, cap=9)], [m(1, did)])
    assert out['team_resource_states'][1]['remaining_points'] == 4
    assert out['team_resource_states'][1]['point_cap'] == 9
    assert out['expected_total'] == dict(before=0, after=0)


@pytest.mark.parametrize('did,rank,sid,rule', list(skill_cases('SKILL_GAINS')))
def test_rank_bound_gains(did, rank, sid, rule):
    mode, amount, _ = rule
    count = 1 if mode == 'fixed' else 3
    extra = {} if mode == 'fixed' else dict(recipient_count=count)
    es = [init(1, 1, [(sid, 0)], points=4), start(2), cast(3, 1, sid),
          receipt(4, 1, 'confirmed_skill_cast_gain', skill_id=sid, cast_occurrence=3, **extra)]
    out = run(es, [m(1, did, rank)])['team_resource_states'][1]
    assert out['remaining_points'] == min(6, 4+amount*count)
    assert out['wasted_gain'] == max(0, 4+amount*count-6)
    assert out['cooldowns'] == [dict(skill_id=sid, remaining=4)]


@pytest.mark.parametrize('did,rank,sid,rule', list(skill_cases('SKILL_OUTCOMES')))
def test_rank_bound_outcomes(did, rank, sid, rule):
    _, nominal, families, op, amount, _, _ = rule
    grades, _ = _rank_catalog()
    allowed = {row['skill_id'] for row in grades[did, rank]}
    targets = [next(iter(set(family)&allowed)) for family in families]
    es = [init(1, 1, [(sid, 0)]+[(s, 4) for s in targets]), start(2), cast(3, 1, sid),
          receipt(4, 1, 'confirmed_skill_outcome', skill_id=sid, cast_occurrence=3, evidence=True)]
    out = run(es, [m(1, did, rank)])['team_resource_states'][1]
    assert out['remaining_points'] == 3+nominal
    assert all(row['remaining'] == (0 if op == 'reset' else 4-amount) for row in out['cooldowns'] if row['skill_id'] in targets)


@pytest.mark.parametrize('did,rank,sid,rule', [x for x in skill_cases('SKILL_TERMS') if x[3][0] == 'spend_all'])
def test_spend_all(did, rank, sid, rule):
    es = [init(1, 1, [(sid, 0)], points=4), start(2), cast(3, 1, sid, spent=4)]
    out = run(es, [m(1, did, rank)])['team_resource_states'][1]
    assert out['remaining_points'] == 0
    assert out['events'][-1]['skill_receipt']['damage_term']['raw_coefficient'] == rule[1]+4*rule[2]
    with pytest.raises(ValueError):
        run(es[:2]+[cast(3, 1, sid, spent=3)], [m(1, did, rank)])


def test_interleaved_units_and_explicit_elapsed():
    a, b = 10210701, 10170701
    es = [init(1, 1, [(a, 0)], points=2, keys=[202105]), init(2, 2, [(b, 0)]),
          receipt(3, 1, 'key_gain', receipt=dict(event='confirmed_battle_start_gain', key_id=202105)),
          start(4), cast(5, 1, a, spent=1), cast(6, 2, b), h(7, 1, a), h(8, 1, a, target=98),
          h(9, 1, a, target=98), link(10, 1, 5, [7, 8, 9], True),
          receipt(11, 2, 'confirmed_skill_cast_gain', skill_id=b, cast_occurrence=6, recipient_count=2),
          start(12, 2), receipt(13, 1, 'confirmed_cooldown_elapsed', skill_id=a, units=1)]
    original = deepcopy(es)
    ms = [m(1, 1021), m(2, 1017)]
    out = run(es, ms)
    assert es == original
    assert out['team_resource_states'][1]['remaining_points'] == 4
    assert out['team_resource_states'][2]['remaining_points'] == 5
    assert out['team_resource_states'][1]['cooldowns'][0]['remaining'] == 1
    assert out['team_resource_states'][2]['cooldowns'][0]['remaining'] == 4
    assert out['team_resource_hit_links'][5]['target_ids'] == [98,99]
    assert out['expected_total'] == run([x for x in es if x['event'] in ('confirmed_turn_start','confirmed_hit')], ms)['expected_total']
    # Explicit cross-check against standalone engine, with no implicit turn tick.
    standalone = replay_doll_timeline(revision='1216453', doll_id=1021, rank=0, key_ids=[202105],
        initial_points=2, point_cap=6, initial_cooldowns=[dict(skill_id=a, remaining=0)], events=[
        es[2]['receipt'], dict(es[4]['receipt'], occurrence=5),
        dict(event='confirmed_skill_reduction', skill_id=a, cast_occurrence=5, evidence=2), es[-1]['receipt']])
    assert out['team_resource_states'][1] == standalone


@pytest.mark.parametrize('rank', range(7))
def test_peritya_rank(rank):
    grades, _ = _rank_catalog()
    sid = next(row['skill_id'] for row in grades[1021,rank] if row['skill_id'] in (10210701,10210702))
    es = [init(1, 1, [(sid,0)]), start(2), cast(3,1,sid,cooldown=1), h(4,1,sid,rank), h(5,1,sid,rank), link(6,1,3,[4,5],True)]
    out = run(es,[m(1,1021,rank)])
    assert out['team_resource_states'][1]['cooldowns'][0]['remaining']==0
    assert out['team_resource_hit_links'][3]['receipt']['skill_receipt']['nominal_reduction']==1


def test_spend_link():
    sid=10830701
    es=[init(1,1,[(sid,0)],points=4),start(2),cast(3,1,sid,spent=4),h(4,1,sid,spent_points=4),link(5,1,3,[4])]
    out=run(es,[m(1,1083)])
    assert out['expected_total']['after']>0
    assert out['team_resource_hit_links'][3]['cast_hit_ids']==[4]
    es[3]['hit']['selection']['spent_points']=3
    with pytest.raises(ValueError): run(es,[m(1,1083)])


@pytest.mark.parametrize('bad', [
    [init(1,1),init(2,1)], [start(),cast(2,1,10210701)],
    [init(1,1,[(10210702,0)])], [init(1,1,keys=[208301])],
    [init(1,1,[(10210701,0)]),cast(2,1,10210701)],
    [init(1,1,[(10210701,0)]),start(2),cast(3,1,10210701),cast(4,1,10210701)],
    [init(1,1,[(10210701,0)]),start(2),cast(3,1,10210701),h(4,1,10210701),link(5,1,3,[],True)],
    [init(1,1,[(10210701,0)]),start(2),cast(3,1,10210701),h(4,1,10210701),link(5,1,3,[4],True),link(6,1,3,[4],True)],
    [init(1,1,[(10210701,0)]),start(2),cast(3,1,10210701),h(4,1,10210701),start(5,2),link(6,1,3,[4],True)],
    [init(1,1,[(10210701,0)]),start(2),cast(3,1,10210701),receipt(4,1,'confirmed_skill_reduction',skill_id=10210701,cast_occurrence=3,evidence=2)],
    [init(1,1,[(10210701,0)]),start(2),cast(3,1,10210701),h(4,1,10210701),e(5,'peritya_cooldown_receipt',unit_id=1,skill_id=10210701,cast_hit_ids=[4],cooldown_before=4,cooldown_after=3)],
    [init(1,1,[(10210701,0)]),start(2),ally(3,1,hp=0),cast(4,1,10210701)],
    [init(1,1),start(2),receipt(3,1,'confirmed_outcome',gain=6,cooldown_changes=[])],
    [init(1,1),start(2),receipt(3,1,'confirmed_external_gain',points=1,occurrence=3)],
])
def test_bad_resource_events(bad):
    with pytest.raises(ValueError): run(bad,[m(1,1021)])


@pytest.mark.parametrize('did', sorted(DEDICATED))
def test_dedicated_ledger_exclusion(did):
    from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
    with pytest.raises(ValueError,match='일반 지수 원장 대상 아님'):
        replay_team_sequence(revision='1216453',members=[m(1,did)],model=SEQUENCE_MODEL,
            tololo_initial=[dict(unit_id=1,initial_points=3,initial_stacks=0)] if did==1025 else [],events=[init(1,1)])


def test_late_hit_rejected_and_new_cast_allowed():
    sid = 10210701
    es = [init(1,1,[(sid,0)]), start(2), cast(3,1,sid,cooldown=1), h(4,1,sid), link(5,1,3,[4],True)]
    with pytest.raises(ValueError,match='추가 타격'):
        run(es+[h(6,1,sid)], [m(1,1021)])
    out=run(es+[cast(6,1,sid,cooldown=0),h(7,1,sid),link(8,1,6,[7],True)], [m(1,1021)])
    assert set(out['team_resource_hit_links']) == {3,6}


def test_cross_unit_cast_and_stale_outcome():
    sid = 10170701
    es = [init(1,1,[(sid,0)]),init(2,2,[(sid,0)]),start(3),cast(4,1,sid)]
    ms = [m(1,1017),m(2,1017)]
    with pytest.raises(ValueError):
        run(es+[receipt(5,2,'confirmed_skill_cast_gain',skill_id=sid,cast_occurrence=4,recipient_count=1)],ms)
    with pytest.raises(ValueError):
        run(es+[start(5,2),receipt(6,1,'confirmed_skill_cast_gain',skill_id=sid,cast_occurrence=4,recipient_count=1)],ms)


@pytest.mark.parametrize('did,rank,sid,rule', [x for x in skill_cases('SKILL_RECAST_RULES') if x[0]!=1021])
@pytest.mark.parametrize('evidence',[True,False])
def test_nagant_rank(did,rank,sid,rule,evidence):
    es=[init(1,1,[(sid,0)]),start(2),cast(3,1,sid,cooldown=3),
        receipt(4,1,'confirmed_skill_reduction',skill_id=sid,cast_occurrence=3,evidence=evidence)]
    out=run(es,[m(1,did,rank)])['team_resource_states'][1]
    assert out['cooldowns'][0]['remaining']==3-rule[1]*int(evidence)


def key_gain_cases():
    from gfl2tool.services.combat_key_catalog import KEY_CATALOG
    from gfl2tool.services.combat_key_events import key_event_rules
    return [(k,KEY_CATALOG[k][3],r) for k,r in key_event_rules().items() if KEY_CATALOG[k][3] not in DEDICATED and KEY_CATALOG[k][3]]


@pytest.mark.parametrize('kid,did,rule',key_gain_cases())
def test_key_gain_bridge(kid,did,rule):
    kind = rule['event']
    data = dict(event=kind,key_id=kid)
    es = [init(1,1,points=1,keys=[kid])]
    if rule['limit']!='once_per_replay':
        es.append(start(2))
        if rule['limit']=='per_turn': data['turn']=1
        if rule['limit']=='per_source_whole_turn': data.update(whole_turn=1,source_unit=2)
    es.append(receipt(len(es)+1,1,'key_gain',receipt=data))
    out=run(es,[m(1,did),m(2,1021)])['team_resource_states'][1]
    assert out['remaining_points']==min(6,1+rule['nominal_remolding_points'])
    if rule['limit']=='once_per_replay':
        with pytest.raises(ValueError): run(es+[receipt(len(es)+1,1,'key_gain',receipt=data)],[m(1,did)])


def key_cooldown_cases():
    from gfl2tool.services.combat_key_catalog import KEY_CATALOG
    from gfl2tool.services.combat_key_timeline import key_cooldown_rules
    grades,_=_rank_catalog()
    for kid,rule in key_cooldown_rules().items():
        did=KEY_CATALOG[kid][3]
        if not did or did in DEDICATED: continue
        for rank in range(7):
            for sid in {x['skill_id'] for x in grades[did,rank]}&set(rule['target_skill_ids']):
                yield kid,did,rank,sid,rule


@pytest.mark.parametrize('kid,did,rank,sid,rule',list(key_cooldown_cases()))
def test_key_cooldown_bridge(kid,did,rank,sid,rule):
    es=[init(1,1,[(sid,4)],keys=[kid]),start(2),receipt(3,1,'key_cooldown',skill_id=sid,key_id=kid)]
    out=run(es,[m(1,did,rank)])['team_resource_states'][1]
    assert out['cooldowns'][0]['remaining']==(0 if rule['operation']=='reset' else max(0,4-rule['reduction']))
