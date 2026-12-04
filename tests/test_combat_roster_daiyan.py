from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.doll_combat.roster_search import search_roster
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_combat_roster_mechanics import action, local_hit, qiongjiu
from test_combat_roster_search import data


def scenario(rank=0, timing='after_hit', skills=('basic','ultimate','gain','active'), turns=1):
    ids=dict(basic=10320101,ultimate=10320401 if rank<3 else 10320402 if rank<6 else 10320403,gain=10320701 if rank<2 else 10320702,active=10320501 if rank==0 else 10320502)
    actions=[]
    for name in skills:
        sid=ids[name]
        h=local_hit(sid,rank);h['selection']['source_buff_counts']={'103209094':0}
        a=action(sid,[] if name=='gain' else [dict(event='daiyan_attack',hit=h)],name)
        if name=='ultimate':a['candidate'].update(spent_points=1,cooldown_on_use=2)
        actions.append(a)
    d=data();d.update(team_size=1,pool=[1032],required=[],excluded=[],templates=[dict(doll_id=1032,rank=rank,resource=dict(initial_points=0,point_cap=6,initial_cooldowns=[dict(skill_id=ids[n],remaining=0) for n in skills],key_ids=[]),actions=actions,daiyan=dict(ordinary=3,permanent=0,assume_action_start_before_cast=True,ultimate_stack_timing=timing,confirmed_partial_base_only=True))])
    if turns>1:d.update(turns=turns,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    return d


def replay(d,row):
    return replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=row['members'],tololo_initial=[],events=row['best_replay_events'])


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('timing',['before_hit','after_hit'])
def test_ultimate_timing_and_precast_gain(rank,timing):
    d=scenario(rank,timing,('ultimate',));old=deepcopy(d)
    row=search_roster(**d)['results'][0];assert row['status']=='ranked',row
    r=replay(d,row);assert d==old and r['expected_total']['after']==row['expected_damage']
    st=r['daiyan_states'][1];assert (st['ordinary'],st['permanent'],st['nominal_point_gain'])==(0,1,1)
    assert row['best_turns'][0]['daiyan'][1]==dict(ordinary=0,permanent=1,nominal_point_gain=1)
    assert r['team_resource_states'][1]['remaining_points']==0
    assert r['hits'][0]['mechanic_receipt']['ordinary']==(0 if timing=='before_hit' else 4)
    assert r['hits'][0]['mechanic_receipt']['displayed_damage_bonus_percent']==(0 if timing=='before_hit' else 20)
    assert r['hits'][0]['skill_multiplier']==Decimal('1.9')

@pytest.mark.parametrize('rank',range(7))
def test_stack_gain_then_threshold(rank):
    d=scenario(rank,skills=('gain',),turns=2)
    row=search_roster(**d)['results'][0];assert row['status']=='ranked',row
    r=replay(d,row);assert r['daiyan_states'][1]['ordinary']==10
    assert r['daiyan_states'][1]['nominal_point_gain']==2
    assert r['team_resource_states'][1]['remaining_points']==2
    assert row['expected_damage']==0

@pytest.mark.parametrize('rank',[0,6])
def test_multi_turn_and_support(rank):
    d=scenario(rank,turns=2);ids=[a['candidate']['skill_id'] for a in d['templates'][0]['actions'] if a['events']]
    d.update(team_size=2,pool=[1027,1032],templates=[qiongjiu(ids),*d['templates']])
    row=search_roster(**d)['results'][0];assert row['status']=='ranked',row
    r=replay(d,row);assert r['expected_total']['after']==row['expected_damage']
    assert r['daiyan_states'][2]['nominal_point_gain']==2
    assert r['qiongjiu_states'][1]['used']==1
    assert sum(e['event']=='daiyan_state_start' for e in row['best_replay_events'])==1
    assert len(row['best_turns'])==2

@pytest.mark.parametrize('fault',['timing','count','rank','slot','key','assumption','hit','duplicate_cost'])
def test_invalid_template(fault):
    d=scenario();t=d['templates'][0];a=t['actions'][0]
    if fault=='timing':t['daiyan']['ultimate_stack_timing']='unknown'
    elif fault=='count':a['events'][0]['hit']['selection']['source_buff_counts']['103209094']=-1
    elif fault=='rank':t['rank']=6
    elif fault=='slot':t['resource']['initial_cooldowns'].pop()
    elif fault=='key':t['resource']['key_ids']=[921032]
    elif fault=='assumption':t['daiyan']['assume_action_start_before_cast']=False
    elif fault=='hit':a['events'][0]['event']='confirmed_hit'
    else:
        b=deepcopy(a);b['id']='other';b['candidate']['spent_points']=1;t['actions'][-1]=b
    with pytest.raises(ValueError):search_roster(**d)


def test_blocked_and_capped_points():
    d=scenario(skills=('ultimate',));t=d['templates'][0];t['actions'][0]['candidate']['spent_points']=2
    row=search_roster(**d)['results'][0];assert row['status']!='ranked' and 'expected_damage' not in row
    d=scenario(skills=('basic',));t=d['templates'][0];t['resource']['initial_points']=6
    row=search_roster(**d)['results'][0];assert row['status']=='ranked',row
    assert replay(d,row)['team_resource_states'][1]['remaining_points']==6

@pytest.mark.parametrize('key',[None,921032])
def test_account_panel_and_key_gate(key):
    from test_observed_search import account_panel_input
    from test_team_account import synthetic
    _,args=account_panel_input(); session=args['panel_session']
    session['panel']['private_results'][1032]=session['panel']['private_results'].pop(1051)
    bundle=synthetic(1032,2,key);bundle.archive_sha256=session['bundle_sha256']
    d=scenario(2,skills=('basic','ultimate'));d['confirmed_account_panel_no_overlap']=True
    t=d['templates'][0];t['resource'].pop('key_ids')
    for a in t['actions']:
        e=a['events'][0];e['hit']['panel']=None
        e['hit_observations']=[dict(event='team_key_hit',confirmations={},guard_state={})]
    row=search_roster(**d,bundle=bundle,panel_session=session)['results'][0]
    if key is None:
        assert row['status']=='ranked',row
        assert replay(d,row)['expected_total']['after']==row['expected_damage']
    else:
        assert row['status']=='not_evaluated' and 'expected_damage' not in row


def test_branch_and_adaptive_equivalence():
    from gfl2tool.services.doll_combat.roster_search import _compile,_evaluate_paths
    d=scenario(6,skills=('basic','ultimate'),turns=4)
    bank={1032:d['templates'][0]}
    scenario_args,members=_compile([1032],bank,d['target'],d['turns'],d['turn_boundary'])
    args=dict(scenario_args,revision=d['revision'],members=members)
    a=_evaluate_paths(args,16,'adaptive',_reuse_branches=False)
    b=_evaluate_paths(args,16,'adaptive',_reuse_branches=True)
    assert a['best_replay_events']==b['best_replay_events']
    assert a['best_turns']==b['best_turns']
    assert search_roster(**d)['results'][0]['best_turns']==a['best_turns']


def test_affine_operand_independent_and_thresholds():
    d=scenario(6,skills=('basic',));t=d['templates'][0]
    t['daiyan'].update(ordinary=5,permanent=0)
    h=t['actions'][0]['events'][0]['hit'];h['selection']['source_buff_counts']['103209094']=2
    row=search_roster(**d)['results'][0];r=replay(d,row)
    hit=r['hits'][0]
    assert hit['skill_multiplier']==Decimal('3.8')
    assert hit['mechanic_receipt']['displayed_damage_bonus_percent']==40
    assert hit['mechanic_receipt']['ordinary']==6
