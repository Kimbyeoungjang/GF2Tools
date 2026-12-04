"""Tololo key candidates and explicit team summon damage receipts."""
from copy import deepcopy

import pytest

from test_combat_tololo_starlight import calc, event, fixture
from test_combat_springfield_tololo_support import scenario, replay
from test_combat_springfield_team import receipt


def key_result(keys, kind, rank=6, **kw):
    return calc(dict(keys=keys,events=[event(1,kind,source_id=1,**kw)]),rank,'tololo_key_observations')['events'][0]['detail']


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('count',[0,1,2,3])
@pytest.mark.parametrize('weakness',[False,True])
def test_purify(rank,count,weakness):
    expected = min(2,count) if weakness else 0
    d = key_result([202505],'weakness_purify',rank,weakness_hit=weakness,target_purifiable_count=count,removed_count=expected)
    assert d['nominal_removed']==expected and d['candidate_error']==0


@pytest.mark.parametrize('hp',[False,True])
@pytest.mark.parametrize('stability',[False,True])
@pytest.mark.parametrize('equipped',[False,True])
def test_cover(hp,stability,equipped):
    expected = 10 if hp and stability and equipped else 0
    d = key_result([202506] if equipped else [],'cover_ignore',full_hp=hp,full_stability=stability,cover_ignore_percent=expected)
    assert d['nominal_cover_ignore_percent']==expected and d['candidate_error']==0


@pytest.mark.parametrize('keys',[[],[202501],[202503],[202501,202503]])
@pytest.mark.parametrize('extra',[False,True])
def test_extra(keys,extra):
    buffs = [201201,205201] if extra and 202503 in keys else []
    move = int(extra and 202501 in keys)
    d = key_result(keys,'extra_action',extra_action_observed=extra,observed_buff_ids=buffs,observed_movement_bonus=move)
    assert d['nominal_attack_percent']==(15 if buffs else 0)
    assert d['nominal_damage_percent']==(20 if buffs else 0)
    assert d['nominal_movement_bonus']==move and not d['missing_buff_ids'] and not d['unexpected_buff_ids']


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('support',[False,True])
def test_debuff(rank,support):
    from gfl2tool.services.doll_combat.profile import _rank_catalog
    grades,_ = _rank_catalog()
    for sid in [r['skill_id'] for r in grades[1025,rank] if r['skill_id'] in (10250501,10250502,10250701,10250702)]:
        black = sid in (10250501,10250502)
        buff = 301201 if black else 401041 if support else None
        duration = 2 if black else int(support)
        d = key_result([202502,202504],'skill_debuff',rank,skill_id=sid,prior_ally_support_observed=support,observed_buff_id=buff,observed_duration=duration)
        assert d['candidate_matches'] and not d['raw_application_path_confirmed']


@pytest.mark.parametrize('points',range(7))
@pytest.mark.parametrize('equipped',[False,True])
def test_imprint(points,equipped):
    expected = 7 if equipped and points<6 else 0
    d = key_result([901025] if equipped else [],'imprint_damage',points=points,point_cap=6,observed_bonus_percent=expected)
    assert d['nominal_damage_percent']==expected and d['candidate_error']==0


@pytest.mark.parametrize('keys',[[202501,202502,202503,202504],[202501,202501],[92102501],[1047],[True]])
def test_invalid_keys(keys):
    with pytest.raises(ValueError):
        key_result(keys,'imprint_damage',points=3,point_cap=6,observed_bonus_percent=7)


def team_fixture(rank=6):
    s = scenario(tololo_rank=rank)
    t = s['tololo']
    state = fixture()
    es = state['events']
    es[2].update(occurrence=12,action_id=8)
    es[3].update(occurrence=9,hit_id=8,skill_id=t['events'][-1]['hit']['selection']['skill_id'])
    es[4]['occurrence'] = 13
    es[2],es[3] = es[3],es[2]
    t['starlight_observations'] = dict(state=state,damage_receipts=[receipt(13,91,700,100,900)])
    return s


@pytest.mark.parametrize('rank',range(7))
def test_team_star(rank):
    s = team_fixture(rank)
    saved = deepcopy(s)
    r = replay(s)
    assert s==saved
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='1800'
    hit = r['hits'][-1]
    assert hit['event']=='tololo_star_call' and hit['exact_applied_damage']=='800'
    assert hit['exact_expected_damage'] is None
    assert hit['research_comparison']['exact_nominal_damage_basis']=='1900'
    points = {c['occurrence']:c for c in r['observed_context']['checkpoints']}
    assert points[hit['pre_event_context_occurrence']]['tololo_starlight']['energy']==2
    assert points[13]['tololo_starlight']['orbit']==1


@pytest.mark.parametrize('bad',['clock','source','target','skill','receipt','zero','extra_receipt','action','collision','phase','ally','no_source_receipt'])
def test_team_invalid(bad):
    s = team_fixture()
    t = s['tololo']
    side = t['starlight_observations']
    es = side['state']['events']
    if bad=='clock':
        es[1]['occurrence']=3
    elif bad=='source':
        es[2]['hit_id']=7
    elif bad=='target':
        es[2]['target_id']=92
    elif bad=='skill':
        es[2]['skill_id']=10250403
    elif bad=='receipt':
        side['damage_receipts']=[]
    elif bad=='zero':
        side['damage_receipts'][0].update(hp_lost=0,shield_consumed=0)
    elif bad=='extra_receipt':
        side['damage_receipts'].append(receipt(14,91,1,0,1))
    elif bad=='action':
        es[3]['action_id']=7
    elif bad=='collision':
        es[2]['occurrence']=10
    elif bad=='phase':
        es[-1]['phase']='enemy_turn_end'
    elif bad=='ally':
        es[2]['target_id']=2
    else:
        t['damage_receipts']=[]
    with pytest.raises(ValueError):
        replay(s)


def test_team_cohorts():
    from test_combat_observed_team import report, run
    a = team_fixture()
    b = deepcopy(a)
    b['tololo']['starlight_observations']['damage_receipts'][0]['hp_lost'] = 600
    c = deepcopy(a)
    c['tololo']['starlight_observations']['state']['events'][-1]['advantage_stacks'] = 2
    out = report(run(a,1,mode='springfield_tololo'),run(b,2,mode='springfield_tololo'),run(c,3,mode='springfield_tololo'))
    assert [g['run_ids'] for g in out['path_cohorts']]==[[1,2],[3]]
    assert out['path_cohorts'][0]['applied_damage']['exact_mean']=='1750'


def test_team_existing_water_candidate():
    from test_combat_springfield_tololo_stacks import observation
    s = team_fixture()
    s['tololo']['water_effect_observations'] = [observation()]
    r = replay(s)
    assert r['hits'][0]['springfield_water_candidate']['damage_scoring'] is False
    assert r['hits'][-1]['event']=='tololo_star_call'
