"""Cross-clock positive water triggers and isolated vulnerability candidates."""
from copy import deepcopy

import pytest

from test_combat_springfield_tololo_support import scenario, replay
from test_combat_observed_team import report, run
from test_team_sequence import action, turn
from test_combat_springfield_team import receipt


def stack_scenario(rank=6, tololo_rank=6, initial=2):
    s = scenario(rank,tololo_rank)
    side = s['tololo']
    side['tololo_initial'][0]['initial_stacks'] = initial
    side['events'].append(dict(event='tololo_water_stack',occurrence=12,unit_id=2,trigger_hit=10,trigger_target_id=91))
    a = deepcopy(side['events'][2])
    a['occurrence'] = 14
    a['hit']['target_id'] = 92
    start = action(13)
    start['unit_id'] = 2
    side['events'].extend([start,a])
    side['damage_receipts'].append(receipt(14,92))
    return s


@pytest.mark.parametrize('rank',[3,4,5,6])
@pytest.mark.parametrize('tololo_rank',range(7))
@pytest.mark.parametrize('initial',[0,7,8])
def test_stack(rank,tololo_rank,initial):
    s = stack_scenario(rank,tololo_rank,initial)
    original = deepcopy(s)
    r = replay(s)
    assert s == original
    link = r['support_observations']['tololo_water_stack_links'][0]
    assert link['stacks_before'] == initial and link['stacks_after'] == min(8,initial+1)
    assert r['resource_by_unit'][2]['tololo']['stacks'] == min(8,initial+1)
    clock = {c['occurrence']:c for c in r['observed_context']['checkpoints']}
    assert clock[12]['resources']['tololo'][2]['stacks'] == min(8,initial+1)
    assert len(r['hits']) == 3
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded'] == '1120'
    first,last = r['hits'][0],r['hits'][-1]
    assert (last['exact_expected_damage'] != first['exact_expected_damage']) == (initial<8)


@pytest.mark.parametrize('bad',['target','source','duplicate','zero','missing','future','turn','unit','bool_target','own_hit','unconfirmed'])
def test_reject_stack(bad):
    s = stack_scenario()
    es = s['tololo']['events']
    e = es[3]
    if bad == 'target':
        e['trigger_target_id'] = 92
    elif bad == 'source':
        e['trigger_hit'] = 3
    elif bad == 'duplicate':
        es.append(dict(e,occurrence=15))
    elif bad == 'zero':
        s['springfield']['damage_receipts'][0].update(hp_lost=0,shield_consumed=0)
    elif bad == 'missing':
        s['springfield']['damage_receipts'] = []
    elif bad == 'future':
        e['trigger_hit'] = 14
    elif bad == 'turn':
        es.insert(3,turn(11,2))
        s['springfield']['state']['events'][-1] = dict(event='talis',occurrence=11,receipt=dict(event='turn_start',turn=2))
    elif bad == 'unit':
        e['unit_id'] = 1
    elif bad == 'bool_target':
        e['trigger_target_id'] = True
    elif bad == 'own_hit':
        e['trigger_hit'] = 8
    else:
        s['springfield']['damage_receipts'][0]['isolated_observed'] = False
    with pytest.raises(ValueError):
        replay(s)


def observation(**kw):
    return dict(hit_id=8,target_id=91,false_info_active=True,broken_before=True,distance_to_tracked=0,
                talis_debuff_stacks=0,stability_before=5,stability_after=0,
                observed_water_vulnerability_percent=None,isolated_observed=True,baseline_excludes_springfield_water=True)|kw


@pytest.mark.parametrize('rank',[3,4,5,6])
@pytest.mark.parametrize('info',[False,True])
@pytest.mark.parametrize('broken',[False,True])
def test_vulnerability(rank,info,broken):
    from fractions import Fraction
    s = scenario(rank)
    s['tololo']['water_effect_observations'] = [observation(false_info_active=info,broken_before=broken,talis_debuff_stacks=3 if rank==6 else 0)]
    r = replay(s)
    h = r['hits'][0]
    c = h['springfield_water_candidate']
    rate = 10+(10 if rank<4 else 20)*int(info and broken)+(15 if rank==6 else 0)
    assert sum(c['vulnerability_components_percent'].values()) == rate
    assert Fraction(c['isolated_multiplier_candidate']['exact_expected_damage']) == Fraction(h['exact_expected_damage'])*(1+Fraction(rate,100))
    assert not c['stacking_confirmed'] and not c['false_info_source_verified']
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded'] == '1000'


@pytest.mark.parametrize('bad',[dict(target_id=92),dict(hit_id=10),dict(distance_to_tracked=1),dict(distance_to_tracked=None),dict(talis_debuff_stacks=4),dict(isolated_observed=False),dict(stability_after=6),dict(false_info_active=1),dict(baseline_excludes_springfield_water=False)])
def test_reject_vulnerability(bad):
    s = scenario()
    s['tololo']['water_effect_observations'] = [observation(**bad)]
    with pytest.raises(ValueError):
        replay(s)


def test_physical_excludes_water():
    s = scenario()
    s['springfield']['state']['events'] = s['springfield']['state']['events'][:4]
    s['springfield']['damage_receipts'] = []
    e = s['tololo']['events'][-1]
    e['hit']['selection']['skill_id'] = 10250702
    e['hit']['element'] = 'physical'
    e['own_buff_count'] = 2
    s['tololo']['water_effect_observations'] = [observation()]
    h = replay(s)['hits'][0]
    c = h['springfield_water_candidate']
    assert sum(c['vulnerability_components_percent'].values()) == 0
    assert c['isolated_multiplier_candidate']['exact_expected_damage'] == h['exact_expected_damage']


def test_cohorts():
    a = stack_scenario(initial=8)
    b = deepcopy(a)
    b['tololo']['events'].pop(3)
    c = deepcopy(a)
    c['tololo']['water_effect_observations'] = [observation()]
    d = deepcopy(a)
    out = report(*(run(s,rid=i,mode='springfield_tololo') for i,s in enumerate((a,b,c,d),1)))
    assert [g['run_ids'] for g in out['path_cohorts']] == [[1,4],[2],[3]]


@pytest.mark.parametrize('kind',['ultimate','info','basic'])
def test_direct_source(kind):
    from test_combat_springfield_direct import scenario as direct
    s = scenario()
    state = direct(6,kind)
    for e in state['events']:
        e['occurrence'] += 1
    state['events'].insert(0,dict(event='talis',occurrence=1,receipt=dict(event='turn_start',turn=1)))
    s['springfield']['state'] = state
    s['springfield']['damage_receipts'] = [receipt(3,91)]
    side = s['tololo']
    side['events'][0]['occurrence'] = 1
    side['events'].insert(1,dict(event='tololo_water_stack',occurrence=6,unit_id=2,trigger_hit=3,trigger_target_id=91))
    if kind == 'basic':
        with pytest.raises(ValueError):
            replay(s)
    else:
        r = replay(s)
        assert r['resource_by_unit'][2]['tololo']['stacks'] == 3
        if kind == 'ultimate':
            s['springfield']['damage_receipts'].append(receipt(3,92))
            side['events'].append(dict(event='tololo_water_stack',occurrence=9,unit_id=2,trigger_hit=3,trigger_target_id=92))
            with pytest.raises(ValueError):
                replay(s)


def test_eagle_source():
    from test_combat_springfield_team import scenario as eagle
    s = scenario()
    s['springfield'] = eagle()
    s['springfield']['damage_receipts'] = [receipt(14,91)]
    side = s['tololo']
    side['events'][0]['occurrence'] = 1
    side['events'][1]['occurrence'] = 17
    side['events'][2]['occurrence'] = 18
    side['damage_receipts'][0]['occurrence'] = 18
    side['events'].insert(1,dict(event='tololo_water_stack',occurrence=16,unit_id=2,trigger_hit=14,trigger_target_id=91))
    r = replay(s)
    assert r['support_observations']['tololo_water_stack_links'][0]['source_event'] == 'eagle_peck'
    assert r['resource_by_unit'][2]['tololo']['stacks'] == 3
