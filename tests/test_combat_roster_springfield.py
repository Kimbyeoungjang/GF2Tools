"""Partial False Information research: real replay, rank/clock and isolation."""
from copy import deepcopy
from decimal import Decimal
import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster, _compile, _evaluate_paths, _support_opportunities
from gfl2tool.services.doll_combat.roster_springfield import FIELD, START, FLAGS, info_skill
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_combat_roster_tololo import config, replay
from test_combat_roster_mechanics import action, local_hit, qiongjiu


def scenario(rank=0, turns=1, points=6):
    d=config(points=points)
    sid=info_skill(rank)
    sf=dict(doll_id=1047,rank=rank,resource=dict(initial_points=0,point_cap=6,initial_cooldowns=[dict(skill_id=sid,remaining=0)],key_ids=[]),actions=[action(sid,[dict(event='confirmed_hit',hit=local_hit(sid,rank,'water'))])])
    sf[FIELD]=dict.fromkeys(FLAGS,True)
    d['templates'][0]['tololo']['reviewed_ally_water_skill_ids']=[sid]
    d.update(team_size=2,pool=[1025,1047],templates=d['templates']+[sf],turns=turns)
    if turns>1: d['turn_boundary']=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[])
    return d

@pytest.mark.parametrize('rank',range(7))
def test_rank_and_order(rank):
    d=scenario(rank); original=deepcopy(d)
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row)
    assert d==original and r['expected_total']['after']==row['expected_damage']
    assert row['best_orders'][0][0]['action_id'].startswith('1047:')
    rate=10 if rank<4 else 20
    assert r['springfield_false_info_research']['rate']==rate
    assert not r['hits'][0].get('nominal_springfield_false_info')
    projections=[h['nominal_springfield_false_info'] for h in r['hits'] if 'nominal_springfield_false_info' in h]
    assert projections and all(p['bonus_percent']==rate and not p['actual_application_confirmed'] for p in projections)
    assert (1047,1025,FIELD) in _support_opportunities(d['pool'],{x['doll_id']:x for x in d['templates']})
    d['templates'][1].pop(FIELD)
    assert search_roster(**d)['results'][0]['expected_damage']<row['expected_damage']


def test_two_turn_expiry_and_refresh():
    d=scenario(4,turns=3,points=0)
    sf=d['templates'][1]; a=sf['actions'][0]; a['candidate']['cooldown_on_use']=3
    sf['actions'].append(action(10470101,[dict(event='confirmed_hit',hit=local_hit(10470101,4))],name='fallback'))
    sf['resource']['initial_cooldowns'].append(dict(skill_id=10470101,remaining=0))
    row=search_roster(**d,path_budget=16,path_strategy='adaptive')['results'][0]
    assert row['status']=='ranked',row
    result=replay(d,row)
    grants=result['springfield_false_info_research']['grant_occurrences']
    assert grants
    hits=result['hits']
    for h in hits:
        p=h.get('nominal_springfield_false_info')
        if p:
            assert h['turn']<p['expires_before_turn'] and p['source_hit_occurrence']<h['sequence_occurrence']
    # Independently retain just one cast, then advance time without a new hit.
    events=row['best_replay_events']; first=grants[0]
    prefix=[e for e in events if e['occurrence']<=first]
    turn=next(h['turn'] for h in hits if h['sequence_occurrence']==first)
    for step in (1,2):
        prefix.append(dict(event='confirmed_turn_start',occurrence=prefix[-1]['occurrence']+1,turn=turn+step))
        res=replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=row['members'],tololo_initial=row['tololo_initial'],events=prefix)
        assert res['springfield_false_info_research']['remaining_turns']==2-step

@pytest.mark.parametrize('fault',['flag','wrong_doll','key','element','missing_candidate','area','no_tick'])
def test_invalid_template(fault):
    d=scenario(); sf=d['templates'][1]
    if fault=='flag': sf[FIELD][FLAGS[0]]=False
    elif fault=='wrong_doll': d['templates'][0][FIELD]=sf.pop(FIELD)
    elif fault=='key': sf['resource']['key_ids']=[204701]
    elif fault=='element': sf['actions'][0]['events'][0]['hit']['element']='physical'
    elif fault=='area': sf['actions'][0]['events'][0]['hit']['attack_type']='area'
    elif fault=='missing_candidate': sf['actions']=[action(10470101,[dict(event='confirmed_hit',hit=local_hit(10470101))])]
    else:
        d.update(turns=2,turn_boundary=dict(cooldowns_tick=True,buffs_tick=False,external_gains=[]))
        assert search_roster(**d)['results'][0]['status']=='not_evaluated'; return
    with pytest.raises(ValueError): search_roster(**d)


def test_checkpoint_equivalence():
    d=scenario(turns=3,points=0)
    sc,members=_compile(d['pool'],{a['doll_id']:a for a in d['templates']},d['target'],d['turns'],d['turn_boundary'])
    args=dict(revision=d['revision'],members=members,**sc)
    a=_evaluate_paths(args,8,'adaptive',_reuse_branches=False)
    b=_evaluate_paths(args,8,'adaptive',_reuse_branches=True)
    assert a['best_orders']==b['best_orders'] and a['best_unit_damage_delta']==b['best_unit_damage_delta']
    assert a['best_replay_events']==b['best_replay_events']


def test_non_water_and_own_hit():
    d=scenario(); d.update(team_size=3,pool=[1025,1027,1047],templates=d['templates']+[qiongjiu([10470501])])
    row=search_roster(**d)['results'][0]; assert row['status']=='ranked',row
    r=replay(d,row)
    for h in r['hits']:
        if h['sequence_kind']=='qiongjiu_support_if_available':
            assert 'nominal_springfield_false_info' not in h
    assert sum('nominal_springfield_false_info_grant' in e for e in r['trace'])==1

@pytest.mark.parametrize('rank,expected,base',[(0,'5236.51','5084.18'),(4,'5608.55','5304.18')])
def test_exact_synthetic_totals(rank,expected,base):
    d=scenario(rank)
    row=search_roster(**d)['results'][0]
    assert row['expected_damage']==Decimal(expected)
    events=[e for e in row['best_replay_events'] if e['event']!=START]
    result=replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=row['members'],tololo_initial=row['tololo_initial'],events=events)
    assert result['expected_total']['after']==Decimal(base)
    assert 'springfield_false_info_research' not in result

@pytest.mark.parametrize('key',[None,204701])
def test_account_key_gate(key):
    from test_observed_search import account_panel_input
    from test_team_account import synthetic
    _,args=account_panel_input(); session=args['panel_session']
    session['panel']['private_results'][1047]=session['panel']['private_results'].pop(1051)
    bundle=synthetic(1047,0,key); bundle.archive_sha256=session['bundle_sha256']
    d=scenario(); sf=d['templates'][1]; d.update(team_size=1,pool=[1047],templates=[sf],confirmed_account_panel_no_overlap=True)
    sf['resource'].pop('key_ids')
    for a in sf['actions']:
        e=a['events'][0]; e['hit']['panel']=None
        e['hit_observations']=[dict(event='team_key_hit',confirmations={},guard_state={})]
    row=search_roster(**d,bundle=bundle,panel_session=session)['results'][0]
    if key is None:
        assert row['status']=='ranked',row
        result=replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=row['members'],tololo_initial=[],events=row['best_replay_events'])
        assert result['expected_total']['after']==row['expected_damage']
    else:
        assert row['status']=='not_evaluated' and 'expected_damage' not in row

@pytest.mark.parametrize('fault',['duplicate_start','missing_cast','other_target','duplicate_hit'])
def test_invalid_replay(fault):
    d=scenario();row=search_roster(**d)['results'][0]; events=deepcopy(row['best_replay_events'])
    start=next(i for i,e in enumerate(events) if e['event']==START)
    hit=next(i for i,e in enumerate(events) if e['event']=='confirmed_hit')
    if fault=='duplicate_start': events.insert(start+1,deepcopy(events[start]))
    elif fault=='missing_cast':
        cast=next(i for i,e in enumerate(events) if e['event']=='team_resource_event' and e['receipt']['event']=='confirmed_skill_cast');events.pop(cast)
    elif fault=='other_target': events[hit]['hit']['target_id']+=1
    else: events.insert(hit+1,deepcopy(events[hit]))
    # Renumber only the prefix ending at the faulty action; no subsequent references.
    cutoff=hit+2 if fault in ('duplicate_start','duplicate_hit') else hit+1
    events=events[:cutoff]
    for i,e in enumerate(events,100): e['occurrence']=i
    with pytest.raises(ValueError):replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=row['members'],tololo_initial=row['tololo_initial'],events=events)
