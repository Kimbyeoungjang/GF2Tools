"""Shared summon attribution and opt-in cooldown continuity."""
from copy import deepcopy

import pytest

from test_combat_springfield_eagle import sample
from test_combat_springfield_team import receipt
from test_combat_springfield_tololo_support import replay
from test_combat_tololo_keys import team_fixture as star_fixture
from test_combat_tololo_refraction import team_fixture as leap_fixture
from test_combat_observed_team import report, run
from gfl2tool.services.doll_combat.profile import _rank_catalog
from gfl2tool.services.doll_combat.sentinel_tololo import SKILL_RECAST_RULES


def summon_fixture(observed=900):
    s = star_fixture()
    sf = s['springfield']
    sf['state'] = sample(stacks=0)
    es = sf['state']['events']
    es.pop()
    for e in es:
        e['occurrence'] += 1
    sf['damage_receipts'] = [receipt(4,91,400,0,500),receipt(4,92,400,0,500)]
    t = s['tololo']
    t['events'][1]['occurrence'] = 20
    t['events'][2]['occurrence'] = 21
    t['damage_receipts'][0]['occurrence'] = 21
    side = t['starlight_observations']
    se = side['state']['events']
    se[2].update(occurrence=22,hit_id=21)
    se[3].update(occurrence=23,action_id=21)
    se[4]['occurrence'] = 24
    side['damage_receipts'][0].update(occurrence=24,damage_offered=observed)
    es.extend([dict(event='eagle_summon_bonus',occurrence=25,instance_id=8,source_instance_id=11,hit_id=24,source_kind='allied_summon',base_damage=600,observed_damage=observed,isolated_observed=True),
               dict(event='eagle_wet',occurrence=26,instance_id=8,source_instance_id=11,hit_id=24,source_kind='allied_summon',target_id=91,wet_before=0,wet_after=1,element='water',isolated_observed=True)])
    return s


@pytest.mark.parametrize('offered',[800,900,1000,1200])
def test_summon_support(offered):
    s = summon_fixture(offered)
    original = deepcopy(s)
    r = replay(s)
    assert s==original
    h = r['hits'][-1]
    assert h['exact_applied_damage']=='800' and h['exact_expected_damage'] is None
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='2200'
    a,b = h['springfield_summon_support_links']
    assert a['exact_isolated_bonus_candidate']=='900' and a['exact_candidate_error']==str(offered-900)
    assert b['wet_after']==1 and a['source_identity_verified'] and not a['damage_scoring']


@pytest.mark.parametrize('bad',['wrong_hit','wrong_instance','wrong_target','offered','future','removed','no_offered','unknown_instance'])
def test_summon_invalid(bad):
    s = summon_fixture()
    es = s['springfield']['state']['events']
    if bad=='wrong_hit':
        es[-2]['hit_id']=23
    elif bad=='wrong_instance':
        es[-2]['source_instance_id']=12
    elif bad=='wrong_target':
        es[-1]['target_id']=92
    elif bad=='offered':
        es[-2]['observed_damage']=901
    elif bad=='future':
        es[-2]['occurrence']=19
    elif bad=='removed':
        es.insert(-2,dict(event='eagle_remove',occurrence=19,instance_id=8,isolated_observed=True))
    elif bad=='no_offered':
        s['tololo']['starlight_observations']['damage_receipts'][0]['damage_offered']=None
    else:
        es[-1]['source_instance_id']=99
    with pytest.raises(ValueError):
        replay(s)


def test_unknown_external_preserved():
    s = summon_fixture()
    for e in s['springfield']['state']['events'][-2:]:
        e.update(source_instance_id=90,hit_id=100)
    r = replay(s)
    assert r['support_observations']['springfield_summon_support_links']==[]
    assert not r['support_observations']['springfield_damage_candidates'][-1]['source_identity_verified']


def cooldown_fixture(rank=6,ultimate=False):
    from test_combat_springfield_tololo_support import scenario
    s = scenario(tololo_rank=rank) if ultimate else leap_fixture()
    t = s['tololo']
    grades,_ = _rank_catalog()
    black = next(r['skill_id'] for r in grades[1025,rank] if r['skill_id'] in (10250501,10250502))
    ult = next(r['skill_id'] for r in grades[1025,rank] if r['skill_id'] in SKILL_RECAST_RULES)
    sid = ult if ultimate else black
    t['events'][2]['hit']['selection']['skill_id']=sid
    reduction = SKILL_RECAST_RULES[ult][1] if ultimate else 0
    entries = [dict(occurrence=8,skill_id=sid,event='cast',before=0,after=3-reduction,after_cast=3,isolated_observed=True)]
    if not ultimate:
        entries.append(dict(occurrence=12,skill_id=black,event='leap',before=3,after=2,after_cast=None,isolated_observed=True))
    t['cooldown_observations'] = dict(initial={str(black):0,str(ult):0},observations=entries)
    return s


@pytest.mark.parametrize('rank',range(7))
def test_ultimate_clock(rank):
    s = cooldown_fixture(rank,True)
    r = replay(s)
    d = r['support_observations']['tololo_cooldown_clock']
    assert d['observed_continuity'] and not d['automatic_recast']
    assert d['events'][0]['after']==(1 if rank<3 else 0)
    assert d['events'][0]['candidate_error']==0


def test_leap_clock():
    s = cooldown_fixture()
    r = replay(s)
    d = r['support_observations']['tololo_cooldown_clock']
    assert d['final']['10250502']==2
    assert r['support_observations']['tololo_leap_one_links'][-1]['cooldown_continuity_confirmed']
    assert r['observed_context']['checkpoints'][-1]['tololo_cooldowns']['10250502']==2
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='1000'


@pytest.mark.parametrize('bad',['initial','not_ready','missing','wrong_source','wrong_skill','wrong_before','wrong_after','extra','order','after_cast','unconfirmed'])
def test_cooldown_invalid(bad):
    s = cooldown_fixture()
    d = s['tololo']['cooldown_observations']
    a,b = d['observations']
    if bad=='initial':
        d['initial'].pop('10250403')
    elif bad=='not_ready':
        d['initial']['10250502']=1
        a['before']=1
    elif bad=='missing':
        d['observations'].pop()
    elif bad=='wrong_source':
        b['occurrence']=11
    elif bad=='wrong_skill':
        b['skill_id']=10250501
    elif bad=='wrong_before':
        b['before']=2
    elif bad=='wrong_after':
        b['after']=1
    elif bad=='extra':
        d['observations'].append(dict(b,occurrence=13))
    elif bad=='order':
        d['observations'].reverse()
    elif bad=='after_cast':
        b['after_cast']=3
    else:
        b['isolated_observed']=1
    with pytest.raises(ValueError):
        replay(s)


def test_cooldown_tick_and_recast():
    s = cooldown_fixture()
    t = s['tololo']
    from test_team_sequence import turn, action
    t['events'].append(turn(15,2))
    s['springfield']['state']['events'].append(dict(event='talis',occurrence=15,receipt=dict(event='turn_start',turn=2)))
    t['cooldown_observations']['observations'].extend(dict(event='turn_tick',occurrence=15,skill_id=sid,before=b,after=max(0,b-1),after_cast=None,isolated_observed=True) for sid,b in [(10250403,0),(10250502,2)])
    r = replay(s)
    assert r['support_observations']['tololo_cooldown_clock']['final']['10250502']==1
    a = deepcopy(t['events'][2])
    a['occurrence']=17
    a['other_confirmed_gain']=0
    start=action(16)
    start['unit_id']=2
    t['events'].extend([start,a])
    t['damage_receipts'].append(receipt(17,91,500,100,700))
    t['cooldown_observations']['observations'].append(dict(event='cast',occurrence=17,skill_id=10250502,before=1,after=3,after_cast=3,isolated_observed=True))
    with pytest.raises(ValueError):
        replay(s)


def test_cohort_conditions():
    a = cooldown_fixture()
    b = deepcopy(a)
    b['tololo']['cooldown_observations']['initial']['10250403']=1
    out = report(run(a,1,mode='springfield_tololo'),run(b,2,mode='springfield_tololo'))
    assert [g['run_ids'] for g in out['path_cohorts']]==[[1],[2]]


@pytest.mark.parametrize('rank',[3,4,5,6])
@pytest.mark.parametrize('grant',[False,True])
def test_extra_recast(rank,grant):
    s = cooldown_fixture(rank,True)
    t = s['tololo']
    first = t['events'][2]
    first['other_confirmed_gain']=6 if grant else 0
    a = deepcopy(first)
    a.update(occurrence=15,other_confirmed_gain=0)
    t['events'].extend([dict(event='tololo_action_start',occurrence=14,unit_id=2,extra_action=True),a])
    t['damage_receipts'].append(receipt(15,91,500,100,700))
    t['cooldown_observations']['observations'].append(dict(t['cooldown_observations']['observations'][0],occurrence=15))
    if grant:
        r = replay(s)
        assert r['total']['applied_damage_including_transitions']['exact_all_recorded']=='1600'
        assert len(r['support_observations']['tololo_cooldown_clock']['events'])==2
    else:
        with pytest.raises(ValueError):
            replay(s)


def test_summon_cohort_conditions():
    a = summon_fixture()
    b = deepcopy(a)
    b['springfield']['state']['events'][-2]['base_damage']=500
    out = report(run(a,1,mode='springfield_tololo'),run(b,2,mode='springfield_tololo'))
    assert [g['run_ids'] for g in out['path_cohorts']]==[[1],[2]]


def test_cooldown_candidate_mismatch_preserved():
    s = cooldown_fixture(6,True)
    s['tololo']['cooldown_observations']['observations'][0]['after']=1
    r = replay(s)
    assert r['support_observations']['tololo_cooldown_clock']['events'][0]['candidate_error']==1
