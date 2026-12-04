"""Same-turn nominal strong acid changes the actual roster damage operand."""
from copy import deepcopy
from decimal import Decimal

import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster
from test_combat_roster_klukai_counter import config
from test_combat_roster_klukai_drift import replay
from test_combat_roster_acid_support import scenario as support_scenario
from gfl2tool.services.doll_combat.peritya_support import ROSTER_SUPPORT_EVENT


def enable(d, stacks=2, mode='per_stack_percent'):
    k=next(t for t in d['templates'] if t['doll_id']==1052)
    k['klukai_counter']['strong_acid']=dict(initial_stacks=stacks,
        assume_same_turn_no_enemy_actions=True,assume_hit_grants_before_thresholds=True,
        assume_no_other_stack_changes=True,assume_new_own_grant_one=True,
        defense_research=dict(defense_mode=mode,assume_base_defense_excludes_strong_acid=True,
            assume_action_start_snapshot=True))
    d['target']['target_base_defense']=1000
    return d


@pytest.mark.parametrize('mode,first,second',[('none',1000,1000),('single_percent',990,990),('per_stack_percent',980,950)])
def test_action_snapshot(mode,first,second):
    d=enable(config(),mode=mode)
    old=deepcopy(d)
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row)
    assert d==old
    assert [h['nominal_acid_defense']['stacks'] for h in r['hits']]==[2,5,5]
    assert [h['base_target_defense'] for h in r['hits']]==[first,second,second]
    assert row['best_turns'][0]['klukai_acid'][2]['stacks']==7
    assert [e['cause'] for e in r['klukai_nominal_acid_events']]==['ally_acid_damage','resource_threshold','own_active_damage']
    assert r['expected_total']['after']==row['expected_damage']


def test_damage_and_none_compatibility():
    d=enable(config())
    v=search_roster(**d)['results'][0]['expected_damage']
    d['templates'][1]['klukai_counter']['strong_acid']['defense_research']['defense_mode']='none'
    none=search_roster(**d)['results'][0]['expected_damage']
    d['templates'][1]['klukai_counter'].pop('strong_acid')
    old=search_roster(**d)['results'][0]['expected_damage']
    assert v>none==old


@pytest.mark.parametrize('initial,final',[(0,1),(14,15),(15,15)])
def test_empty_and_capped_stacks(initial,final):
    d=enable(config(),stacks=initial)
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    assert row['best_turns'][0]['klukai_acid'][2]['stacks']==final


def test_support_uses_pre_action_stacks():
    d=enable(config())
    p=support_scenario()['templates'][0]
    d.update(pool=[1021,1051,1052],team_size=3,templates=[p,*d['templates']])
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row)
    support=next(h for h in r['hits'] if h['sequence_kind']==ROSTER_SUPPORT_EVENT)
    source=next(h for h in r['hits'] if h['attacker_id']==2)
    assert support['nominal_acid_defense']==source['nominal_acid_defense']


@pytest.mark.parametrize('fault',['rank','turns','stacks','overlap','snapshot'])
def test_invalid_configs(fault):
    d=enable(config(1 if fault=='rank' else 3))
    acid=d['templates'][1]['klukai_counter']['strong_acid']
    if fault=='turns':d.update(turns=2,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    if fault=='stacks':acid['initial_stacks']=16
    if fault=='overlap':acid['defense_research']['assume_base_defense_excludes_strong_acid']=False
    if fault=='snapshot':acid['defense_research']['assume_action_start_snapshot']=False
    with pytest.raises(ValueError):search_roster(**d)


def test_ranking_uses_defense_hypothesis():
    from test_combat_roster_acid_support import unit
    d=enable(config(),stacks=12)
    l=unit(1041,10410101)
    l['actions'][0]['events'][0]['hit']['panel']['attack']=2000
    d['pool'].append(1041)
    d['templates'].append(l)
    d['required']=[1051]
    result=search_roster(**d)
    assert result['ranking'][0]==[1051,1052]
    assert result['results'][1]['expected_damage']==Decimal('1951.2')
    d['templates'][1]['klukai_counter']['strong_acid']['defense_research']['defense_mode']='none'
    result=search_roster(**d)
    assert result['ranking'][0]==[1041,1051]
    assert result['results'][1]['expected_damage']==1815


def test_account_key_and_defense():
    from test_combat_roster_klukai_drift import scenario
    from test_combat_roster_search import account_data
    from test_team_account import synthetic
    from test_integrated_search import key_obs
    d=scenario()
    d.pop('pool')
    k=d['templates'][0]
    k['klukai_counter']=dict(initial_counter=1,assume_positive_hits=True)
    enable(d,stacks=2)
    k['resource']['initial_cooldowns'][0]['remaining']=2
    k['resource'].pop('key_ids')
    a=k['actions'][0]
    for e in (a['events'][0],a['klukai_drift']['recast_hit']):
        e['hit']['panel']=None
        e['hit_observations']=[key_obs()]
    _,session,_=account_data()
    session['panel']['private_results']={1052:session['panel']['private_results'][1051]}
    b=synthetic(1052,3,205201)
    b.archive_sha256=session['bundle_sha256']
    row=search_roster(**d,bundle=b,panel_session=session,confirmed_account_panel_no_overlap=True)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row)
    assert [h['nominal_acid_defense']['stacks'] for h in r['hits']]==[3,3]
    assert [h['base_target_defense'] for h in r['hits']]==[970,970]
    assert row['best_turns'][0]['klukai_acid'][1]['stacks']==5
