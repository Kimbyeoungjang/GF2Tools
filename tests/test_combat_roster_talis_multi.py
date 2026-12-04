"""Opt-in single direct ally water support, synthetic Nikketa/Tololo roster."""
from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.doll_combat import roster_springfield as sf
from gfl2tool.services.doll_combat.roster_search import search_roster, _support_opportunities, _compile, _evaluate_paths
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_combat_roster_talis import talis_case
from test_combat_roster_mechanics import action, local_hit, qiongjiu
def replay(d,row):
    return replay_team_sequence(revision=d["revision"],model=SEQUENCE_MODEL,members=row["members"],tololo_initial=row.get("tololo_initial",[]),events=row["best_replay_events"])


def multi_case(rank=6, element='water', eligible=True, with_qiongjiu=False):
    d=talis_case(rank,points=6,hp=20000)
    sid=10550701
    ally=dict(doll_id=1055,rank=0,resource=dict(initial_points=0,point_cap=6,initial_cooldowns=[dict(skill_id=sid,remaining=0)],key_ids=[]),actions=[action(sid,[dict(event='confirmed_hit',hit=local_hit(sid,0,element))])])
    d['templates'][1][sf.TALIS_FIELD][sf.MULTI_FIELD]=dict.fromkeys(sf.MULTI_FLAGS,True)|dict(eligible_skill_ids=[sid] if eligible else [])
    d['templates'].append(ally); d['pool'].append(1055); d['team_size']=3
    if with_qiongjiu:
        d['templates'].append(qiongjiu([sid,10250702]));d['pool'].append(1027);d['pool'].sort();d['team_size']=4
    return d

@pytest.mark.parametrize('rank',range(7))
def test_multi_rank_support(rank):
    d=multi_case(rank); old=deepcopy(d)
    row=search_roster(**d,path_budget=32,path_strategy='guided')['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row); assert d==old and row['expected_damage']==r['expected_total']['after']
    hits=[h for h in r['hits'] if h['sequence_kind']==sf.TALIS_SUPPORT]
    assert len(hits)==(0 if rank<3 else 2)
    if hits:
        assert row['best_orders'][0][0]['action_id']=='1047:summon'
        assert all(h['after']['expected_damage']==(8000 if rank==6 else 4000) for h in hits)
        assert (1047,1055,sf.TALIS_FIELD) in _support_opportunities(d['pool'],{a['doll_id']:a for a in d['templates']})
        assert r['springfield_talis_research']['turn_support_count']==2

@pytest.mark.parametrize('element,eligible',[('physical',True),('water',False)])
def test_undeclared_or_nonwater_no_callback(element,eligible):
    d=multi_case(element=element,eligible=eligible)
    row=search_roster(**d,path_budget=32,path_strategy='guided')['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row)
    assert r['springfield_talis_research']['turn_support_count']==1


def test_legacy_gate_and_no_tololo():
    d=multi_case(); legacy=deepcopy(d); legacy['templates'][1][sf.TALIS_FIELD].pop(sf.MULTI_FIELD)
    assert search_roster(**legacy)['results'][0]['status']=='not_evaluated'
    d['templates'].pop(0);d['pool'].remove(1025);d['team_size']=2
    row=search_roster(**d)['results'][0]; assert row['status']=='ranked',row
    assert replay(d,row)['springfield_talis_research']['turn_support_count']==1

@pytest.mark.parametrize('fault',['flag','duplicate','basic','unknown'])
def test_bad_allowlist(fault):
    d=multi_case();c=d['templates'][1][sf.TALIS_FIELD][sf.MULTI_FIELD]
    if fault=='flag':c[sf.MULTI_FLAGS[0]]=False
    elif fault=='duplicate':c['eligible_skill_ids']*=2
    elif fault=='basic':c['eligible_skill_ids']=[10550101]
    else:c['eligible_skill_ids']=[123456789]
    with pytest.raises(ValueError):search_roster(**d)


def test_four_member_mixed_support():
    d=multi_case(with_qiongjiu=True)
    row=search_roster(**d,path_budget=32,path_strategy='guided')['results'][0];assert row['status']=='ranked',row
    r=replay(d,row)
    assert r['springfield_talis_research']['turn_support_count']==2
    assert any(h['sequence_kind']=='qiongjiu_support_if_available' for h in r['hits'])
    assert r['expected_total']['after']==row['expected_damage']


def test_forged_generic_callback_rejected():
    d=multi_case(); row=search_roster(**d,path_budget=32,path_strategy='guided')['results'][0]
    events=deepcopy(row['best_replay_events']); attack=next(e for e in events if e['event']=='confirmed_hit' and e['hit']['selection']['skill_id']==10550701)
    index=next(i for i,e in enumerate(events) if e['event']==sf.TALIS_SUPPORT and e['trigger_hit']==attack['occurrence'])
    events[index]['trigger_hit']=attack['occurrence']-1
    with pytest.raises(ValueError):replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=row['members'],tololo_initial=row['tololo_initial'],events=events)


def test_branch_equivalence():
    d=multi_case();sc, members=_compile(d['pool'],{a['doll_id']:a for a in d['templates']},d['target'])
    args=dict(revision=d['revision'],members=members,**sc)
    a=_evaluate_paths(args,8,'guided',_reuse_branches=False)
    b=_evaluate_paths(args,8,'guided',_reuse_branches=True)
    assert a['best_orders']==b['best_orders'] and a['best_replay_events']==b['best_replay_events'] and a['best_unit_damage_delta']==b['best_unit_damage_delta']

@pytest.mark.parametrize('rank,expected',[(3,2),(6,3)])
def test_shared_limit_across_attackers(rank,expected):
    d=multi_case(rank); d['templates'][0]['actions'][0]['tololo_extra_ids']=['a0']
    row=search_roster(**d,path_budget=32,path_strategy='guided')['results'][0]
    r=replay(d,row)
    assert r['springfield_talis_research']['turn_support_count']==expected
    assert sum(x.get('skipped')=='limit' for x in r['trace'] if x['event']==sf.TALIS_SUPPORT)==3-expected


def test_four_member_damage_difference():
    a=search_roster(**multi_case(with_qiongjiu=True,eligible=False),path_budget=32,path_strategy='guided')['results'][0]
    b=search_roster(**multi_case(with_qiongjiu=True),path_budget=32,path_strategy='guided')['results'][0]
    assert a['expected_damage']==Decimal('16304.48')
    assert b['expected_damage']==Decimal('24304.48')
