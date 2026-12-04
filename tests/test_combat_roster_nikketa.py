"""Nikketa nominal fixed gain, rank and multi-turn resource regressions."""
from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.doll_combat import roster_nikketa as nk, roster_search as rs
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_combat_roster_search import data
from test_combat_roster_mechanics import action, local_hit
from test_combat_roster_talis_multi import multi_case, replay


def case(rank=0, points=0, cap=6, cost=0, cooldown=0, basic=False, turns=1):
    sid=nk.gain_skill(rank)
    d=data(); a=dict(doll_id=1055,rank=rank,resource=dict(initial_points=points,point_cap=cap,initial_cooldowns=[dict(skill_id=sid,remaining=0)],key_ids=[]),actions=[action(sid,[dict(event='confirmed_hit',hit=local_hit(sid,rank,'water'))],name='gain')])
    a[nk.FIELD]=dict.fromkeys(nk.FLAGS,True)
    a['actions'][0]['candidate'].update(spent_points=cost,cooldown_on_use=cooldown)
    if basic:
        a['actions'].append(action(nk.BASIC,[dict(event='confirmed_hit',hit=local_hit(nk.BASIC,rank))]))
        a['resource']['initial_cooldowns'].append(dict(skill_id=nk.BASIC,remaining=0))
    d.update(pool=[1055],required=[],excluded=[],team_size=1,templates=[a],target=dict(target_id=99,target_base_defense=0,cover_multiplier=1))
    if turns>1:d.update(turns=turns,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    return d


def run(d):
    row=rs.search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    out=replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=row['members'],tololo_initial=row.get('tololo_initial',[]),events=row['best_replay_events'])
    assert out['expected_total']['after']==row['expected_damage']
    return row,out


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('points',[0,5,6])
def test_rank_gain_cap(rank,points):
    d=case(rank,points); old=deepcopy(d); row,out=run(d)
    state=out['team_resource_states'][1]
    assert state['remaining_points']==min(6,points+2)
    assert state['wasted_gain']==max(0,points+2-6)
    assert out['hits'][0]['skill_multiplier']==Decimal('.8' if rank==0 else '1')
    assert row['mechanic_coverage'][nk.FIELD] and d==old
    assert len([e for e in state['events'] if e['event']=='confirmed_skill_cast_gain'])==1


def test_cost_then_gain_and_block():
    row,out=run(case(1,points=2,cost=2,turns=3))
    assert [t['resources'][1]['points'] for t in row['best_turns']]==[2,2,2]
    assert out['team_resource_states'][1]['remaining_points']==2
    assert rs.search_roster(**case(1,points=1,cost=2))['results'][0]['status']=='no_complete_path'


def test_cooldown_basic_and_no_gain():
    row,out=run(case(1,points=0,cooldown=2,basic=True,turns=3))
    assert [x['action_id'] for x in row['best_orders'][0]]==['1055:gain','1055:basic','1055:gain']
    assert [t['resources'][1]['points'] for t in row['best_turns']]==[2,2,4]
    assert len([e for e in out['team_resource_states'][1]['events'] if e['event']=='confirmed_skill_cast_gain'])==2


@pytest.mark.parametrize('fault',['flag','rank','element','area','duplicate','component','untracked','basic_cost','foreign'])
def test_bad_template(fault):
    d=case(1,basic=True);a=d['templates'][0];c=a['actions'][0];h=c['events'][0]['hit']
    if fault=='flag':a[nk.FIELD][nk.FLAGS[0]]=False
    elif fault=='rank':c['candidate']['skill_id']=10550701;h['selection']['skill_id']=10550701;a['resource']['initial_cooldowns'][0]['skill_id']=10550701
    elif fault=='element':h['element']='physical'
    elif fault=='area':h['attack_type']='area'
    elif fault=='duplicate':c['events'].append(deepcopy(c['events'][0]))
    elif fault=='component':h['component_index']=1
    elif fault=='untracked':a['resource']['initial_cooldowns'].pop(0)
    elif fault=='basic_cost':a['actions'][1]['candidate']['spent_points']=1
    else:a['doll_id']=1041
    with pytest.raises(ValueError):rs.search_roster(**d)


def test_legacy_and_mixed_support():
    d=multi_case(with_qiongjiu=True);old=rs.search_roster(**d,path_budget=8,path_strategy='guided')['results'][0]
    d['templates'][2][nk.FIELD]=dict.fromkeys(nk.FLAGS,True)
    new=rs.search_roster(**d,path_budget=8,path_strategy='guided')['results'][0]
    assert new['status']=='ranked' and new['expected_damage']==old['expected_damage']
    r=replay(d,new);unit=next(m['unit_id'] for m in new['members'] if m['doll_id']==1055)
    assert r['team_resource_states'][unit]['remaining_points']==2
    assert r['springfield_talis_research']['turn_support_count']==2
    assert replay(d,old)['team_resource_states'][unit]['remaining_points']==0


def test_checkpoint_equivalence():
    d=case(1,points=1,basic=True,turns=3)
    sc,members=rs._compile(d['pool'],{1055:d['templates'][0]},d['target'],d['turns'],d['turn_boundary'])
    args=dict(revision=d['revision'],members=members,**sc)
    a=rs._evaluate_paths(args,8,'guided',_reuse_branches=False)
    b=rs._evaluate_paths(args,8,'guided',_reuse_branches=True)
    assert a['best_orders']==b['best_orders'] and a['best_replay_events']==b['best_replay_events'] and a['best_unit_damage_delta']==b['best_unit_damage_delta']
