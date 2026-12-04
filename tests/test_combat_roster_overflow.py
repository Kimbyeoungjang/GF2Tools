"""Opt-in exact HP/record ledger and bounded water projection."""
from copy import deepcopy
from fractions import Fraction
from decimal import Decimal

import pytest

from gfl2tool.services.doll_combat import roster_springfield as sf
from gfl2tool.services.doll_combat.roster_search import search_roster, _compile, _evaluate_paths, _support_opportunities
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_combat_roster_springfield import scenario, replay
from test_combat_roster_mechanics import action


def cfg(hp=10000):
    return dict.fromkeys(sf.OVERFLOW_FLAGS, True) | dict(provider_attack=1000, recipient_initial_hp=hp, recipient_max_hp=10000)


def case(rank=1, turns=2, points=0, hp=10000, only_heal=True):
    d=scenario(rank,turns=turns,points=points)
    s=d['templates'][1]
    s.pop(sf.FIELD)
    sid=sf.overflow_skill(rank)
    s['actions'] = ([] if only_heal else s['actions']) + [action(sid,[],name='heal')]
    s['resource']['initial_cooldowns'].append(dict(skill_id=sid,remaining=0))
    s[sf.OVERFLOW_FIELD]=cfg(hp)
    return d


@pytest.mark.parametrize('rank',range(7))
def test_exact_heal_cap(rank):
    s=sf.overflow_init(cfg(),2,1,99,rank)
    g=sf.overflow_grant(s,1,100)
    assert g['exact_record_after']=='0'
    assert g['exact_offered']==('1000' if rank==0 else '1300')
    for n in range(5):
        row=sf.overflow_after_attack(s,1,n+101)
        assert row['exact_recovered']=='0'
        assert row['exact_overflow']==('50' if rank==0 else '150')
    assert sf.overflow_bonus(s,1)==((Fraction(50,3),16) if rank==0 else (50,50))
    for n in range(20): sf.overflow_after_attack(s,2,n+200)
    assert sf.overflow_bonus(s,2)==((35,35) if rank==0 else (70,70))
    assert sf.overflow_bonus(s,3)==(0,0)
    assert sf.overflow_after_attack(s,3,300) is None
    sf.overflow_grant(s,3,301)
    assert sf.overflow_bonus(s,3)==(0,0)


def test_missing_hp_and_exact_fraction():
    s=sf.overflow_init(cfg(8600),2,1,99,1)
    sf.overflow_grant(s,1,100)
    assert s['hp']==9900
    r=sf.overflow_after_attack(s,1,101)
    assert r['exact_recovered']=='100' and r['exact_overflow']=='50'
    assert sf.overflow_bonus(s,1)==(Fraction(10,3),3)
    r=sf.overflow_after_attack(s,2,102)
    assert r['exact_record_after']=='200' and sf.overflow_bonus(s,2)==(Fraction(40,3),13)
    sf.overflow_grant(s,2,103)
    assert s['hp']==10000 and sf.overflow_bonus(s,2)==(0,0)


def test_projection_recipient_element_and_timing():
    s=sf.overflow_init(cfg(),2,1,99,1)
    sf.overflow_grant(s,1,100)
    h=dict(attacker_id=1,element='water',other_effects=dict(damage_bonus_percent=20))
    assert sf.overflow_project(s,h,1,'tololo_attack')==(h,None)
    sf.overflow_after_attack(s,1,101)
    p,record=sf.overflow_project(s,h,1,'tololo_attack')
    assert p['other_effects']['damage_bonus_percent']=='30' and record['bonus_percent']==10
    assert h['other_effects']['damage_bonus_percent']==20
    for other,kind,turn in [(dict(h,attacker_id=2),'tololo_attack',1),(dict(h,element='physical'),'tololo_attack',1),(h,sf.TALIS_SUPPORT,1),(h,'tololo_attack',3)]:
        assert sf.overflow_project(s,other,turn,kind)==(other,None)


@pytest.mark.parametrize('rank',[0,1,6])
def test_search_and_replay(rank):
    d=case(rank,turns=2,points=6)
    original=deepcopy(d)
    row=search_roster(**d,path_budget=8,path_strategy='adaptive')['results'][0]
    assert row['status']=='ranked',row
    assert row['mechanic_coverage'][sf.OVERFLOW_FIELD]
    r=replay(d,row)
    assert r['expected_total']['after']==row['expected_damage'] and d==original
    summary=r['springfield_overflow_research']
    assert summary['cast_occurrences'] and summary['heals'] and not summary['actual_application_confirmed']
    assert (1047,1025,sf.OVERFLOW_FIELD) in _support_opportunities(d['pool'],{t['doll_id']:t for t in d['templates']})
    projected = [h for h in r['hits'] if 'nominal_springfield_overflow' in h]
    assert len(projected)==1
    assert projected[0]['nominal_springfield_overflow']['bonus_percent']==(6 if rank==0 else 20)
    assert projected[0]['after']['expected_damage']==Decimal('1876.68' if rank==0 else '2085.20')
    assert r['expected_total']['after']==Decimal('5451.16' if rank==0 else '5659.68')
    # Directly reprice the same attack path with the existing RC537 hit model.
    events = [e for e in row['best_replay_events'] if e['event']!=sf.OVERFLOW_START]
    base = replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=row['members'],tololo_initial=row['tololo_initial'],events=events)
    assert base['expected_total']['after']==Decimal('5361.72')
    assert 'springfield_overflow_research' not in base
    for hit in r['hits']:
        if 'nominal_springfield_overflow' in hit:
            assert hit['element']=='water' and hit['sequence_kind']=='tololo_attack'


@pytest.mark.parametrize('fault',['flag','bool','dead','overmax','missing_cast','key'])
def test_invalid_config(fault):
    d=case(); s=d['templates'][1]; c=s[sf.OVERFLOW_FIELD]
    if fault=='flag': c[sf.OVERFLOW_FLAGS[0]]=False
    elif fault=='bool': c['provider_attack']=True
    elif fault=='dead': c['recipient_initial_hp']=0
    elif fault=='overmax': c['recipient_initial_hp']=10001
    elif fault=='missing_cast': s['actions']=scenario(1)['templates'][1]['actions']
    else: s['resource']['key_ids']=[204701]
    with pytest.raises(ValueError): search_roster(**d)


def test_checkpoint_and_competing_direct_skill():
    d=case(1,turns=2,points=0,only_heal=False)
    sc,members=_compile(d['pool'],{a['doll_id']:a for a in d['templates']},d['target'],d['turns'],d['turn_boundary'])
    args=dict(revision=d['revision'],members=members,**sc)
    a=_evaluate_paths(args,8,'adaptive',_reuse_branches=False)
    b=_evaluate_paths(args,8,'adaptive',_reuse_branches=True)
    assert a['best_orders']==b['best_orders'] and a['best_replay_events']==b['best_replay_events'] and a['best_unit_damage_delta']==b['best_unit_damage_delta']


def test_direct_skill_can_win_and_no_phantom_heal():
    d=case(6,turns=2,points=6,only_heal=False)
    row=search_roster(**d,path_budget=16,path_strategy='adaptive')['results'][0]
    r=replay(d,row)
    assert row['expected_damage']==Decimal('8823.94')
    assert not r['springfield_overflow_research']['cast_occurrences']
    assert not r['springfield_overflow_research']['heals']
    assert not any('nominal_springfield_overflow' in h for h in r['hits'])


def test_no_buff_clock_rejected():
    d=case()
    d['turn_boundary']['buffs_tick']=False
    assert search_roster(**d)['results'][0]['status']=='not_evaluated'


def test_other_springfield_options_coexist():
    from test_combat_roster_talis_water import case as talis_water_case
    d=talis_water_case(6,turns=2,points=0)
    s=d['templates'][1]
    sid=sf.overflow_skill(6)
    s['actions'].append(action(sid,[],name='heal'))
    s['resource']['initial_cooldowns'].append(dict(skill_id=sid,remaining=0))
    s[sf.OVERFLOW_FIELD]=cfg()
    row=search_roster(**d,path_budget=8,path_strategy='adaptive')['results'][0]
    assert row['status']=='ranked',row
    result=replay(d,row)
    assert result['expected_total']['after']==row['expected_damage']
    assert all(k in result for k in ('springfield_overflow_research','springfield_talis_research','springfield_talis_water_research','springfield_false_info_research'))
