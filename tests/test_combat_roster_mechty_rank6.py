"""Explicit 6-rank passive damage: independent, opt-in and replayable."""
from copy import deepcopy
from decimal import Decimal

import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster
from test_combat_roster_acid_support import unit, scenario
from test_combat_roster_mechty_dream import replay
from test_combat_roster_peritya_leap import support_hits
from test_combat_roster_mechty_grenade_formula import formula

FLAG = 'mechty_rank6_passive'


def enable(d):
    next(m for m in d['templates'] if m['doll_id']==1051)[FLAG] = dict(
        assume_patch_mode_and_team_buff_active=True,assume_additive_bonuses_excluded=True)
    return d


def setup():
    d=scenario()
    d['templates'][1]=unit(1051,10510502,6,'acid','area')
    p=d['templates'][0]['peritya_support']
    p['eligible_source_skill_ids']=[10510502]
    return d


def best(d):
    before=deepcopy(d)
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    assert d==before
    return row,replay(d,row)


def test_direct_area_and_single_support():
    d=setup()
    old,_=best(d)
    row,r=best(enable(d))
    assert row['mechanic_coverage'][FLAG]
    assert row['expected_damage']-old['expected_damage']==Decimal('643.6')
    m=next(h for h in r['hits'] if h['doll_id']==1051)
    assert m['nominal_mechty_rank6_passive']['acid_bonus_percent']==25
    assert m['nominal_mechty_rank6_passive']['area_bonus_percent']==20
    assert support_hits(r)[0]['nominal_mechty_rank6_passive']['area_bonus_percent']==0
    assert r['expected_total']['after']==row['expected_damage']


def test_basic_crit_and_damage():
    d=setup()
    d.update(pool=[1051],team_size=1,templates=[unit(1051,10510101,6)])
    row,r=best(enable(d))
    h=r['hits'][0]
    assert h['resolved_effects']['crit_damage_bonus_pp']==80
    assert h['resolved_effects']['damage_bonus_percent']==50
    assert h['after']['normal_hit']==1200
    assert h['after']['critical_hit']==2760
    assert row['expected_damage']==1512


def test_area_support_replaces_area_bonus():
    # Turn-local cap and leap index need three eligible attacks in one turn.
    from test_combat_roster_peritya_leap import four_dolls
    d=four_dolls()
    d['templates'][1]=unit(1051,10510502,6,'acid','area')
    p=d['templates'][0]['peritya_support']
    p['eligible_source_skill_ids']=[10510502 if i==10510501 else i for i in p['eligible_source_skill_ids']]
    row,r=best(enable(d))
    support=support_hits(r)
    assert len(support)==3
    assert [h['nominal_mechty_rank6_passive']['area_bonus_percent'] for h in support]==[0,0,80]
    assert support[-1]['nominal_mechty_rank6_passive']['acid_bonus_percent']==25


def test_formula_grenade_passive_separate():
    d=formula(scenario(),rank=6,points=0)
    row,r=best(enable(d))
    shots=r['mechty_nominal_grenade_events'][0]['shots']
    assert [s['nominal_mechty_rank6_passive']['area_bonus_percent'] for s in shots]==[20,0,20]
    assert [s['nominal_mechty_rank6_passive']['basic_bonus_percent'] for s in shots]==[0,0,0]
    assert all(s['nominal_mechty_rank6_passive']['acid_bonus_percent']==25 for s in shots)
    assert sum(x['after'] for x in row['unit_damage'].values())==row['expected_damage']


@pytest.mark.parametrize('fault',['rank','false','wrong_doll','fixed_grenades','duplicate','late'])
def test_invalid_passive(fault):
    d=enable(setup())
    m=d['templates'][1]
    if fault=='rank': m['rank']=5
    elif fault=='false': m[FLAG]['assume_additive_bonuses_excluded']=False
    elif fault=='wrong_doll': d['templates'][0][FLAG]=m.pop(FLAG)
    elif fault=='fixed_grenades':
        from test_combat_roster_mechty_grenades import with_grenades
        d=enable(with_grenades(scenario(),6))
    else:
        row,_=best(d)
        events=row['best_replay_events']
        e=deepcopy(next(e for e in events if e['event']=='mechty_nominal_rank6_passive_start'))
        if fault=='late': events.remove(next(x for x in events if x['event']==e['event']))
        e['occurrence']=events[-1]['occurrence']+1
        events.append(e)
        with pytest.raises(ValueError): replay(d,row)
        return
    with pytest.raises(ValueError): search_roster(**d)


def test_roster_ranking_and_provider_absent():
    d=setup()
    l=unit(1041,10410501,0,'ice','area')
    l['actions'][0]['events'][0]['hit']['panel']['attack']=2300
    d['templates'][0]['peritya_support']['eligible_source_skill_ids'].append(10410501)
    d['templates'][0]['peritya_support']['reviewed_additional_area_skill_ids']=[10410501]
    d['templates'].append(l)
    d['pool'].append(1041)
    d['required']=[1021]
    base=search_roster(**d)
    enabled=search_roster(**enable(d))
    assert base['ranking'][0]==[1021,1041]
    assert enabled['ranking'][0]==[1021,1051]
    other=lambda out:next(r for r in out['results'] if r['doll_ids']==[1021,1041])
    assert other(base)==other(enabled)


def test_account_rank6_binding():
    from test_combat_roster_search import account_data
    from test_team_account import synthetic
    from test_integrated_search import key_obs
    _,session,d=account_data()
    m=unit(1051,10510101,6)
    m['resource'].pop('key_ids')
    e=m['actions'][0]['events'][0]
    e['hit']['panel']=None
    e['hit_observations']=[key_obs()]
    d['templates']=[m]
    b=synthetic(1051,6,None)
    b.archive_sha256=session['bundle_sha256']
    baseline=search_roster(**d,bundle=b,panel_session=session)['results'][0]
    row=search_roster(**enable(d),bundle=b,panel_session=session)['results'][0]
    assert row['status']=='ranked',row
    assert row['panel_coverage']==baseline['panel_coverage']
    assert row['expected_damage']>baseline['expected_damage']
    assert row['mechanic_coverage'][FLAG]


def test_auto_awaken_passive_persists_by_assumption():
    d=enable(formula(scenario(),rank=6,points=4))
    d.update(turns=2,path_budget=12,auto_mechty_awaken=True,
        turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    row,r=best(d)
    assert row['status']=='ranked'
    assert row['mechanic_coverage'][FLAG]
    assert len(row['awakening_variants'])==3
    assert all(h['nominal_mechty_rank6_passive']['source_unit_id']==2 for h in r['hits'])
