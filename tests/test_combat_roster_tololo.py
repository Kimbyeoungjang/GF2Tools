from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.roster_search import search_roster, _support_opportunities
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_combat_roster_mechanics import action, local_hit, qiongjiu
from test_combat_roster_search import data
from test_batch_search import tololo_template


def config(rank=2, points=6):
    d=data()
    t=tololo_template(rank)['tololo_attacks']
    actions=[]
    for i,entry in enumerate(t):
        h={k:v for k,v in entry['hit'].items() if k not in ('attacker_id','target_id','target_base_defense','cover_multiplier')}
        a=action(h['selection']['skill_id'],[dict(event='confirmed_hit',hit=h)],f'a{i}')
        a.update(tololo_state={k:entry[k] for k in ('own_buff_count','weakness_hit','target_killed','other_confirmed_gain')},tololo_extra_ids=['a1'])
        actions.append(a)
    d.update(team_size=1,pool=[1025],required=[],excluded=[],templates=[dict(doll_id=1025,rank=rank,resource=None,actions=actions,tololo=dict(initial_points=points,initial_stacks=2,battle_start=False,reviewed_ally_water_skill_ids=[],confirmed_base_passive_only=True))])
    return d


def replay(d,row):
    return replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=row['members'],tololo_initial=row['tololo_initial'],events=row['best_replay_events'])


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('points',[0,6])
def test_ranked_extra(rank,points):
    d=config(rank,points);old=deepcopy(d)
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    result=replay(d,row)
    assert d==old and result['expected_total']['after']==row['expected_damage']
    assert len(result['hits'])==(2 if points==6 else 1)
    assert row['best_turns'][0]['tololo'][1]['extra_action_pending'] is False


def test_water_order_and_support():
    d=config();t=d['templates'][0]
    sid=10470501
    a=action(sid,[dict(event='confirmed_hit',hit=local_hit(sid,element='water'))])
    ally=dict(doll_id=1047,rank=0,resource=dict(initial_points=0,point_cap=6,initial_cooldowns=[dict(skill_id=sid,remaining=0)],key_ids=[]),actions=[a])
    t['tololo']['reviewed_ally_water_skill_ids']=[sid]
    d.update(team_size=3,pool=[1025,1027,1047],templates=[t,ally,qiongjiu([10250702,sid])])
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row)
    assert r['expected_total']['after']==row['expected_damage']
    assert len([e for e in row['best_replay_events'] if e['event']=='tololo_water_stack'])==1
    assert r['tololo_states'][1]['stacks']==3 and r['qiongjiu_states'][2]['used']==3
    assert [h['mechanic_receipt']['pre_hit_stacks'] for h in r['hits'] if 'pre_hit_stacks' in (h.get('mechanic_receipt') or {})]==[3,3]
    assert (1025,1047,'tololo_water_stack') in _support_opportunities(d['pool'],{x['doll_id']:x for x in d['templates']})
    t['tololo']['reviewed_ally_water_skill_ids']=[]
    no=search_roster(**d)['results'][0]
    assert no['expected_damage']<row['expected_damage']


def test_multi_turn_sample_and_battle_start():
    d=config(points=0);d['templates'][0]['tololo']['battle_start']=True
    d.update(turns=2,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    row=search_roster(**d)['results'][0]
    bounded=search_roster(**d,path_budget=4,path_strategy='adaptive')['results'][0]
    assert row['status']==bounded['status']=='ranked'
    assert row['expected_damage']==bounded['expected_damage']==replay(d,row)['expected_total']['after']
    assert sum(e['event']=='tololo_battle_start' for e in row['best_replay_events'])==1
    assert len(row['best_turns'])==2


def test_missing_extra_not_ranked():
    d=config()
    for a in d['templates'][0]['actions']: a['tololo_extra_ids']=[]
    row=search_roster(**d)['results'][0]
    assert row['status']!='ranked' and 'expected_damage' not in row


@pytest.mark.parametrize('fault',['missing','resource','unconfirmed','skill','element','weakness','kill','extra','gain','water_ids'])
def test_bad_config(fault):
    d=config();t=d['templates'][0];a=t['actions'][0];s=a['tololo_state']
    if fault=='missing':t.pop('tololo')
    elif fault=='resource':t['resource']={}
    elif fault=='unconfirmed':t['tololo']['confirmed_base_passive_only']=False
    elif fault=='skill':a['candidate']['skill_id']=10250101
    elif fault=='element':a['events'][0]['hit']['element']='ice'
    elif fault=='weakness':s['weakness_hit']=True
    elif fault=='kill':s['target_killed']=True
    elif fault=='extra':a['tololo_extra_ids']=['bad']
    elif fault=='gain':s['other_confirmed_gain']=-1
    else:t['tololo']['reviewed_ally_water_skill_ids']=[1,1]
    with pytest.raises(ValueError):search_roster(**d)

@pytest.mark.parametrize('key',[None,921025])
def test_account_panel_and_key_gate(key):
    from test_observed_search import account_panel_input
    from test_team_account import synthetic
    _,args=account_panel_input()
    session=args['panel_session']
    session['panel']['private_results'][1025]=session['panel']['private_results'].pop(1051)
    bundle=synthetic(1025,2,key)
    bundle.archive_sha256=session['bundle_sha256']
    d=config();d['confirmed_account_panel_no_overlap']=True
    for a in d['templates'][0]['actions']:
        event=a['events'][0];event['hit']['panel']=None
        event['hit_observations']=[dict(event='team_key_hit',confirmations={},guard_state={})]
    row=search_roster(**d,bundle=bundle,panel_session=session)['results'][0]
    if key is None:
        assert row['status']=='ranked',row
        assert row['panel_coverage'][0]['panel']['attack']=='228.766'
        assert replay(d,row)['expected_total']['after']==row['expected_damage']
    else:
        assert row['status']=='not_evaluated' and 'expected_damage' not in row


def test_mixed_roster_and_refinement():
    d=config();d.update(team_size=1,pool=[1025,1027],templates=d['templates']+[qiongjiu([10250702])])
    exact=search_roster(**d)
    assert exact['ranked_teams']==2 and exact['ranking'][0]==[1025]
    r=search_roster(**d,path_budget=1,path_strategy='adaptive',refine_top=2,refine_path_budget=2,refine_total_budget=4,refine_policy='growth_diversity')
    assert r['refinement']['combined_ranked_scores'][0]['doll_ids']==[1025]
    assert r['refinement']['combined_ranked_scores'][0]['expected_damage']==exact['results'][0]['expected_damage']
