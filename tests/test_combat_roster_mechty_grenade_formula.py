"""Panel-based grenade expectations stay separate from the trigger ledger."""
from copy import deepcopy
from decimal import Decimal

import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster
from test_combat_roster_mechty_grenades import with_grenades, result
from test_combat_roster_acid_support import scenario
from test_combat_roster_search import account_data, data
from test_team_sequence import ZERO


def formula(d, rank=0, points=4):
    d = with_grenades(d,rank)
    m = d['templates'][1]
    m['resource']['initial_points'] = points
    g = m['mechty_sleepwalking']['grenades']
    for k in ('area_damage','basic_damage','assume_final_damage_includes_bonuses'):
        g.pop(k)
    g['panel_formula'] = dict(area=dict(weakness_count=0,cover_multiplier=1,other_effects=ZERO.copy()),
        basic=dict(weakness_count=0,cover_multiplier=1,other_effects=ZERO.copy()),
        assume_community_formula=True,assume_both_acid=True,assume_shared_cast_panel=True,
        assume_action_end_buffs_start_defense=True,assume_additive_sleepwalking_excluded=True,
        assume_omit_dynamic_key_equipment_and_secondary_effects=True)
    return d


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('points',[0,6])
def test_rank_panel_and_bonuses(rank,points):
    d = formula(scenario(),rank,points)
    original = deepcopy(d)
    row,r = result(d)
    assert d == original
    rec = r['mechty_nominal_grenade_events'][0]
    count = 2 if rank<3 else 3
    normal = Decimal(1300)*(1+Decimal(count*10+points*5)/100)
    expected = normal*Decimal('1.1')
    assert rec['assumed_damage'] == expected*count
    assert rec['damage_mode'] == 'panel_formula'
    assert len(r['hits']) == 3
    assert row['unit_damage'][2]['hits'] == 1
    for shot in rec['shots']:
        assert shot['formula']['skill_multiplier'] == Decimal('1.3')
        assert shot['formula']['after']['normal_hit'] == normal
        assert shot['formula']['resolved_effects']['damage_bonus_percent'] == count*10+points*5
    assert row['unit_damage'][2]['after'] == next(h['after']['expected_damage'] for h in r['hits'] if h['attacker_id']==2)+rec['assumed_damage']


def test_panel_and_kind_operands_recalculate():
    d = formula(scenario(),points=0)
    _,r = result(d)
    assert r['nominal_mechty_grenade_total'] == 3432
    m = d['templates'][1]
    m['actions'][0]['events'][0]['hit']['panel']['attack'] = 2000
    _,r = result(d)
    assert r['nominal_mechty_grenade_total'] == 6864
    g = m['mechty_sleepwalking']['grenades']['panel_formula']
    g['basic']['cover_multiplier'] = '0.5'
    _,r = result(d)
    assert r['nominal_mechty_grenade_total'] == 5148
    # Parent-only effects cannot leak into auxiliary damage.
    m['actions'][0]['events'][0]['hit']['other_effects']['damage_bonus_percent'] = 50
    _,r = result(d)
    assert r['nominal_mechty_grenade_total'] == 5148


def test_active_buff_changes_order_and_before_after():
    d = formula(scenario(),points=0)
    m = d['templates'][1]
    c = data()['templates'][0]
    c['actions'] = c['actions'][:1]
    c['actions'][0]['events'][0]['recipient_doll_id'] = 1051
    d.update(pool=[1024,1051],templates=[c,m])
    row,r = result(d)
    assert [x['action_id'] for x in row['best_orders'][0]] == ['1024:buff','1051:basic']
    rec = r['mechty_nominal_grenade_events'][0]
    assert rec['assumed_damage'] > rec['before_damage']
    assert row['unit_damage'][2]['before'] == r['expected_total']['before']+rec['before_damage']
    assert row['unit_damage'][2]['after'] == r['expected_total']['after']+rec['assumed_damage']


def test_dynamic_defense_and_turn_refresh():
    from test_combat_roster_klukai_lifecycle import lifecycle
    from test_combat_roster_klukai_counter import config
    d = lifecycle(config(),turns=2)
    d['templates'][0] = formula(scenario(),points=6)['templates'][1]
    row,r = result(d)
    rec = r['mechty_nominal_grenade_events']
    assert len(rec)==2 and r['nominal_acid_tick_total']>0
    for e in rec:
        hit = next(h for h in r['hits'] if h['turn']==e['turn'] and h['doll_id']==1051)
        assert all(s['formula']['base_target_defense']==hit['base_target_defense'] for s in e['shots'])
    assert rec[0]['shots'][0]['formula']['resolved_effects']['damage_bonus_percent']==50
    assert rec[1]['shots'][0]['formula']['resolved_effects']['damage_bonus_percent']==20
    assert sum(t['expected_damage'] for t in row['best_turns'])==row['expected_damage']


def test_account_panel_binding():
    from test_team_account import synthetic
    from test_integrated_search import key_obs
    _,session,d = account_data()
    m = formula(scenario())['templates'][1]
    m['resource'].pop('key_ids')
    e = m['actions'][0]['events'][0]
    e['hit']['panel'] = None
    e['hit_observations'] = [key_obs()]
    d['templates'] = [m]
    b = synthetic(1051,0,921051)
    b.archive_sha256 = session['bundle_sha256']
    row = search_roster(**d,bundle=b,panel_session=session)['results'][0]
    assert row['status']=='ranked',row
    rec = row['best_turns'][0]['mechty_grenades'][0]
    assert rec['assumed_damage']>0
    assert row['panel_coverage'][0]['panel']['attack']=='228.766'
    assert rec['assumed_damage'] < 1000


@pytest.mark.parametrize('fault',['mixed','false','missing','cover','weakness','fixed','bool','bonus'])
def test_invalid_formula(fault):
    d = formula(scenario())
    g = d['templates'][1]['mechty_sleepwalking']['grenades']
    f = g['panel_formula']
    if fault=='mixed': g['area_damage']=1
    elif fault=='false': f['assume_both_acid']=False
    elif fault=='missing': f.pop('basic')
    elif fault=='cover': f['area']['cover_multiplier']=2
    elif fault=='weakness': f['area']['weakness_count']=3
    elif fault=='fixed': f['area']['other_effects']['fixed_damage']=1
    elif fault=='bool': f['area']['other_effects']['damage_bonus_percent']=True
    elif fault=='bonus': f['basic']['other_effects']['damage_bonus_percent']=-101
    with pytest.raises(ValueError): search_roster(**d)


def test_grenade_formula_changes_roster_ranking():
    from test_combat_roster_acid_support import unit
    d = formula(scenario(),points=0)
    d['templates'][0].pop('peritya_support')
    l = unit(1041,10410101)
    l['actions'][0]['events'][0]['hit']['panel']['attack']=2400
    d['pool'].append(1041)
    d['templates'].append(l)
    d['required']=[1021]
    old=deepcopy(d)
    old['templates'][1]['mechty_sleepwalking'].pop('grenades')
    old['templates'][1]['mechty_sleepwalking']['assume_omit_action_end_effects']=True
    assert search_roster(**old)['ranking'][0]==[1021,1041]
    r=search_roster(**d)
    assert r['ranking'][0]==[1021,1051]
    m=next(row for row in r['results'] if row['doll_ids']==[1021,1051])
    assert m['mechanic_coverage']['mechty_grenade_panel_formula'] is True
    assert m['best_turns'][0]['nominal_mechty_grenade_damage']==3432
