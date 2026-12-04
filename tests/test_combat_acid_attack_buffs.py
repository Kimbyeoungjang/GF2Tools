"""Attack-local buff comparisons and acid squad cohort isolation."""
from copy import deepcopy

import pytest

from test_combat_klukai_allies import fixture, result
from test_combat_peritya_support import config, snap, leap_fixture
from test_combat_klukai_team import scenario, state
from test_combat_observed_team import report, run
from test_combat_mechty_buffs import night
from test_combat_klukai_unified import fixture as drift_fixture


def receipt(n, i, *pairs):
    return dict(occurrence=n, hit_index=i, isolated_observed=True,
                buffs=[dict(buff_id=b, stacks=s) for b, s in pairs if s])


def setup(rank=6, movement=3, actual=None):
    s = fixture(ally_rank=rank)
    s['peritya_observations'] = [config([snap(2, [91], movement=movement,
        points=dict(before=0, after=3 if rank>=5 else 1))])]
    bid = 102108013 if rank<5 else 102108023 if rank<6 else 102108033
    s['attack_buff_observations'] = [receipt(1, i, (10520802, 3)) for i in (1, 2, 3)] + [
        receipt(2, 1, (bid, min(movement, 3) if actual is None else actual))]
    return s


@pytest.mark.parametrize('rank', range(7))
@pytest.mark.parametrize('movement', [0, 2, 4])
def test_peritya_support(rank, movement):
    s = setup(rank, movement)
    original = deepcopy(s)
    r = result(s)
    assert s == original
    assert not r['support_observations']['attack_buffs']['incomplete']
    h = next(h for h in r['hits'] if h['unit_id'] == 2)
    c, = h['acid_attack_buffs']['comparisons']
    assert c['nominal_permille'] == min(movement, 3)*100
    assert c['stack_error'] == 0
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded'] == '650'


@pytest.mark.parametrize('rank', range(7))
def test_klukai_zeal(rank):
    s = scenario(state(rank), rank)
    bid = 10520801 if rank<2 else 10520802
    s['attack_buff_observations'] = [receipt(1, i, (bid, 3)) for i in (1, 2, 3)]
    r = result(s)
    for h in r['hits']:
        c, = h['acid_attack_buffs']['comparisons']
        assert c['nominal_permille'] == 150 and c['stack_error'] == 0
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded'] == '400'


def test_narrow_drift_and_scope():
    s = scenario(drift_fixture())
    s['attack_buff_observations'] = [receipt(5, 1, (10520802, 4), (105204131, 1), (10520402, 5))]
    r = result(s)
    h = next(h for h in r['hits'] if h['occurrence'] == 5)
    assert {c['buff_id']: c['nominal_permille'] for c in h['acid_attack_buffs']['comparisons']} == {10520802:200,105204131:400,10520402:500}
    assert all('acid_attack_buffs' not in h for h in r['hits'] if h['occurrence'] != 5)
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded'] == '1300'


def test_leap_target_specific_and_unknown_movement():
    s = leap_fixture()
    s['peritya_observations'][0]['attacks'][-1]['targets'][-1]['debuff_count'] = 5
    s['attack_buff_observations'] = [receipt(1, i, (10520802, 3)) for i in (1,2,3)] + [
        receipt(2,1,(102108033,3)), receipt(3,1,(102108033,3)),
        receipt(5,1,(102109082,3)), receipt(6,1,(102109082,5))]
    r = result(s)
    for h in [x for x in r['hits'] if x['occurrence'] in (5,6)]:
        c = {x['buff_id']:x for x in h['acid_attack_buffs']['comparisons']}
        assert c[102108033]['nominal_stacks'] is None
        assert c[102109082]['nominal_permille'] == (150 if h['occurrence']==5 else 250)
    assert not r['support_observations']['attack_buffs']['incomplete']


@pytest.mark.parametrize('rank', range(7))
def test_ultimate_and_imprint(rank):
    s = setup(rank)
    sid = 10210401 if rank<3 else 10210402 if rank==3 else 10210403
    s['ally_attacks'][1].update(unit_id=2, skill_id=sid)
    s['peritya_observations'][0]['attacks'].append(snap(4, [92,93]))
    s['peritya_observations'][0]['imprint'] = True
    bid = 10210401 if rank<3 else 10210402
    s['attack_buff_observations'] += [receipt(n,1,(bid,2),(102109071,1)) for n in (3,4)]
    r = result(s)
    h = next(h for h in r['hits'] if h['occurrence']==3)
    assert {c['buff_id']:c['nominal_permille'] for c in h['acid_attack_buffs']['comparisons']} == {bid:100,102109071:70}


def test_cohorts_and_missing():
    a,b,c = setup(),setup(actual=1),setup()
    c['attack_buff_observations'].pop()
    out = report(run(a,mode='klukai'), run(b,2,mode='klukai'), run(c,3,mode='klukai'))
    assert [g['run_ids'] for g in out['path_cohorts']] == [[1],[2]]
    assert out['pending_run_ids'] == [3]
    assert out['runs'][1]['total']['applied_damage_including_transitions']['exact_all_recorded'] == '650'
    h = next(h for h in out['runs'][1]['hits'] if h['unit_id']==2)
    assert h['acid_attack_buffs']['comparisons'][0]['stack_error'] == -2


@pytest.mark.parametrize('case', ['wrong_rank','other_unit','duplicate','duplicate_buff','stack','zero','bool','index','unreviewed','extra','unknown_hit'])
def test_invalid(case):
    s=setup()
    e=s['attack_buff_observations'][-1]
    b=e['buffs'][0]
    if case=='wrong_rank': b['buff_id']=102108013
    elif case=='other_unit': b['buff_id']=10520802
    elif case=='duplicate': s['attack_buff_observations'].append(deepcopy(e))
    elif case=='duplicate_buff': e['buffs'].append(deepcopy(b))
    elif case=='stack': b['stacks']=4
    elif case=='zero': b['stacks']=0
    elif case=='bool': e['isolated_observed']=1
    elif case=='index': e['hit_index']=2
    elif case=='unreviewed': b['buff_id']=123
    elif case=='extra': e['unknown']=1
    else: e['occurrence']=99
    with pytest.raises(ValueError): result(s)


def test_unconfigured_and_legacy():
    s=fixture()
    assert 'attack_buffs' not in result(s)['support_observations']
    s['attack_buff_observations']=[receipt(1,i,(10520802,3)) for i in (1,2,3)]
    r=result(s)
    assert r['support_observations']['attack_buffs']['unconfigured_peritya_hits']==[dict(occurrence=2,hit_index=1)]
    assert 'pending_followup' in r['coverage_flags']


def test_mechty_receiver_context():
    from test_combat_mechty_buffs import buff
    from test_combat_klukai_unified import direct
    s=night()
    s['mechty_buff_observations'].append(buff(44,'activate',1051072,1,None,
        dict(stacks=1,remaining_confirmed_ticks=None),parent_buff_id=105107))
    s['state']['chain']['events'].append(direct(45,99,10520703,93,900,800))
    s['mechty_buff_observations'].append(buff(46,'consume',1051072,1,
        dict(stacks=1,remaining_confirmed_ticks=None),None,attack_occurrence=45))
    s['event_turns'] += [dict(occurrence=n,turn=1) for n in (44,45,46)]
    s['event_turns'].sort(key=lambda e:e['occurrence'])
    s['attack_buff_observations']=[receipt(10,i,(10520802,3)) for i in (1,2,3)]+[receipt(45,1,(10520802,3))]
    r=result(s)
    assert not r['support_observations']['attack_buffs']['incomplete']
    h=next(h for h in r['hits'] if h['occurrence']==45)
    assert {b['buff_id']:b['nominal_permille'] for b in h['acid_attack_buffs']['received_buff_context']}=={105107:0,1051072:300}
    assert not any(b['buff_id']==1051072 for b in r['support_observations']['mechty_buffs']['final'])
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='600'


def test_linked_imprint_single_target_and_unknown_non_drift():
    from test_combat_klukai_key_cycle import cast, obs
    from test_combat_klukai_unified import direct
    from test_combat_klukai_chain import target
    s=scenario(dict(chain=dict(keys=[901052,205202],passive_initial=dict(zeal=3,tusk_counter=0),
        targets=[target(91)],events=[direct(3,2,10520401,91,1000,900),direct(4,9,10520701,91,900,800)]),
        initial_counter=0,initial_cooldown=0,events=[obs(1,'imprint_turn_start',points=6,point_cap=6,prepared_observed=True),
        cast(2,rank=0,narrow=False,hit_count=1,kill_count=0,imprint_consumed=True,observed_imprint_bonus_percent=10)]),rank=0)
    s['attack_buff_observations']=[receipt(3,1,(10520801,3),(105209021,1),(105209072,1)),receipt(4,1,(10520801,3))]
    r=result(s)
    a,b=[{c['buff_id']:c['nominal_permille'] for c in h['acid_attack_buffs']['comparisons']} for h in r['hits']]
    assert a=={10520801:150,105209021:300,105209072:100}
    assert b=={10520801:150,105209072:None}
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='200'
