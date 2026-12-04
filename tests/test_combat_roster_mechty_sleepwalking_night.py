"""Explicit paid Night in sustained sleepwalking; no duplicate sleep or grenade."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.roster_search import search_roster
from test_combat_roster_acid_support import scenario
from test_combat_roster_mechanics import action
from test_combat_roster_mechty_grenade_synergy import enable
from test_combat_roster_mechty_grenades import with_grenades, result
from test_combat_roster_peritya_leap import support_hits, enable_leap, replay

FLAG='assume_sleepwalking_night_followup'
GUARD='assume_guardian_peritya_in_range_and_additive_excluded'


def combined(rank=3):
    d=enable(with_grenades(scenario(),rank))
    m=d['templates'][1]
    m['mechty_sleepwalking'][FLAG]=True
    m['mechty_dream']=dict(initial_remaining=0,assume_three_turn_dream=True,
        assume_immediate_normal_cost_followup=True,assume_omit_other_dream_night_effects=True,
        **{FLAG:True,GUARD:True})
    night=10510701 if rank<3 else 10510702
    m['actions'].insert(0,dict(action(night,[],'night'),mechty_followup_id='basic'))
    m['resource']['initial_cooldowns'].append(dict(skill_id=night,remaining=0))
    enable_leap(d['templates'][0])
    return d


@pytest.mark.parametrize('rank',range(7))
def test_combined_single_grenade_batch_and_guardian(rank):
    d=combined(rank)
    old=deepcopy(d)
    row,r=result(d)
    assert d==old
    assert row['mechanic_coverage']['mechty_sleepwalking_night']
    assert len(r['mechty_nominal_grenade_events'])==1
    assert len(r['mechty_nominal_grenade_events'][0]['shots'])==(2 if rank<3 else 3)
    assert row['best_turns'][0]['mechty_dream'][2]['sweet_sleep_stacks']==0
    assert row['best_turns'][0]['mechty_sleepwalking'][2]['sweet_sleep_stacks']==(2 if rank<3 else 3)
    assert all(h['mechanic_receipt']['mechty_guardian_bonus_percent']==30 for h in support_hits(r))
    assert row['best_turns'][0]['mechty_action_receipts'][0]['followup_skill_id']==(10510501 if rank<4 else 10510502)
    assert r['mechty_nominal_sleepwalking_events'][0]['points_consumed']==4


def test_paid_night_blocked_after_drain():
    d=combined();d['templates'][1]['actions'][0]['candidate']['spent_points']=1
    row,r=result(d)
    assert all(x['action_id']!='1051:night' for path in row['best_orders'] for x in path)
    assert all('mechty_guardian_bonus_percent' not in h['mechanic_receipt'] for h in support_hits(r))


def test_multiturn():
    d=combined();d.update(turns=2,path_budget=32,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    row,r=result(d)
    assert len(r['mechty_nominal_grenade_events'])==2
    assert [e['points_consumed'] for e in r['mechty_nominal_sleepwalking_events']]==[4,0]
    assert sum(t['expected_damage'] for t in row['best_turns'])==row['expected_damage']


@pytest.mark.parametrize('fault',['missing_flag','dream_bonus','dream_remaining','no_key','false'])
def test_invalid_combination(fault):
    d=combined();m=d['templates'][1]
    if fault=='missing_flag':m['mechty_sleepwalking'].pop(FLAG)
    elif fault=='dream_bonus':m['mechty_dream']['assume_sweet_sleep_additive_excluded_from_operands']=True
    elif fault=='dream_remaining':m['mechty_dream']['initial_remaining']=1
    elif fault=='no_key':m['resource']['key_ids']=[]
    else:m['mechty_sleepwalking'][FLAG]=False
    with pytest.raises(ValueError):search_roster(**d)


def test_account_formula():
    from test_team_account import synthetic
    from test_integrated_search import key_obs
    from test_combat_roster_search import account_data
    from test_combat_roster_mechty_grenade_formula import formula
    _,session,_=account_data()
    d=combined(); d.pop('pool')
    g=formula(scenario(),rank=3)['templates'][1]['mechty_sleepwalking']['grenades']
    g['assume_area_grenade_triggers_support']=True
    d['templates'][1]['mechty_sleepwalking']['grenades']=g
    bundle=synthetic(1021,0,921021)
    b=synthetic(1051,3,921051)
    for name,rows in b.rows.items():bundle.rows[name].extend(rows)
    bundle.archive_sha256=session['bundle_sha256']
    metrics=session['panel']['private_results'][1051]
    session['panel']['private_results']={did:deepcopy(metrics) for did in (1021,1051)}
    for t in d['templates']:
        t['resource'].pop('key_ids')
        confirmations={'921021:102109082':0} if t['doll_id']==1021 else {}
        for a in t['actions']:
            for e in a['events']:
                e['hit']['panel']=None
                e['hit_observations']=[key_obs(confirmations)]
    s=d['templates'][0]['peritya_support'];s['hit']['panel']=s['leap_hit']['panel']=None
    s['hit_observations']=[key_obs({'921021:102109082':0})]
    s['leap_hit_observations']=[key_obs({'921021:102109082':5})]
    row=search_roster(**d,bundle=bundle,panel_session=session,confirmed_account_panel_no_overlap=True)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row)
    assert len(r['mechty_nominal_grenade_events'])==1
    assert r['nominal_mechty_grenade_total']>0
    assert all(h['mechanic_receipt']['mechty_guardian_bonus_percent']==30 for h in support_hits(r))


def test_guardian_changes_ranking():
    from test_combat_roster_acid_support import unit
    d=combined()
    d['required']=[1021]
    lotta=unit(1041,10410101)
    lotta['actions'][0]['events'][0]['hit']['panel']['attack']=5500
    d['pool'].append(1041);d['templates'].append(lotta)
    # Find a reproducible comparison with a candidate between the two scores.
    old=deepcopy(d);old['templates'][1]['mechty_dream'].pop(GUARD)
    before=search_roster(**old);after=search_roster(**d)
    assert before['ranking'][0]==[1021,1041],before['ranking']
    assert after['ranking'][0]==[1021,1051],after['ranking']


def test_no_grenades_and_cooldown():
    d=combined();m=d['templates'][1]
    m['mechty_sleepwalking'].pop('grenades')
    m['mechty_sleepwalking']['assume_omit_action_end_effects']=True
    row,r=result(d)
    assert not r['mechty_nominal_grenade_events']
    assert row['best_turns'][0]['mechty_action_receipts'][0]['followup_skill_id']==10510501
    next(c for c in m['resource']['initial_cooldowns'] if c['skill_id']==10510702)['remaining']=1
    row,r=result(d)
    assert all(x['action_id']!='1051:night' for path in row['best_orders'] for x in path)


def test_followup_cost_not_waived():
    d=combined();d['templates'][1]['actions'][1]['candidate']['spent_points']=1
    assert search_roster(**d)['results'][0]['status']=='no_complete_path'
