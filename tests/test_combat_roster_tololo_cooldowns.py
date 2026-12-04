from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.doll_combat.roster_search import search_roster
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_combat_roster_tololo import config, replay


def scenario(rank=0, buffs=3, points=0, tick=True, remaining=0, turns=2, base=4):
    d=config(rank,points)
    t=d['templates'][0]
    sid=10250401 if rank<3 else 10250402 if rank<6 else 10250403
    a,b=t['actions']
    for row,skill,element in ((a,sid,'water'),(b,10250101,'physical')):
        row['candidate']['skill_id']=skill
        row['events'][0]['hit']['selection']['skill_id']=skill
        row['events'][0]['hit']['element']=element
        row['events'][0]['hit']['weakness_count']=0
        row['tololo_state'].update(own_buff_count=buffs,weakness_hit=False,other_confirmed_gain=0)
        row['tololo_extra_ids']=['a1']
    t['tololo']['cooldown_plan']=dict(skills=[dict(skill_id=sid,initial_remaining=remaining,cooldown_on_use=base),dict(skill_id=10250101,initial_remaining=0,cooldown_on_use=0)],tick_on_turn_start=tick)
    if turns>1:
        d.update(turns=turns,turn_boundary=dict(cooldowns_tick=tick,buffs_tick=True,external_gains=[]))
    return d,sid


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('buffs',[2,3])
def test_rank_cooldown_and_damage(rank,buffs):
    d,sid=scenario(rank,buffs,turns=1)
    before=deepcopy(d)
    row=search_roster(**d)['results'][0]; assert row['status']=='ranked',row
    r=replay(d,row); assert d==before and r['expected_total']['after']==row['expected_damage']
    assert [x['hit']['selection']['skill_id'] for x in row['best_replay_events'] if x['event']=='tololo_attack']==[sid]
    receipt=next(x['cooldown_receipt'] for x in r['trace'] if 'cooldown_receipt' in x)
    reduction=0 if buffs==2 else 2 if rank<3 else 3
    assert receipt['cooldown_after']==4-reduction
    assert r['tololo_states'][1]['cooldowns'][sid]['remaining']==4-reduction
    assert row['best_turns'][0]['tololo'][1]['cooldowns'][sid]['remaining']==4-reduction
    assert r['hits'][0]['skill_multiplier']==Decimal('1.8')
    assert r['hits'][0]['mechanic_receipt']['skill_displayed_damage_bonus_percent']==(0 if buffs==2 else 15 if rank<3 else 30)

@pytest.mark.parametrize('rank,tick,expected',[(0,True,1),(3,True,2),(3,False,1)])
def test_multi_turn(rank,tick,expected):
    d,sid=scenario(rank,tick=tick)
    row=search_roster(**d)['results'][0]; assert row['status']=='ranked',row
    r=replay(d,row)
    hits=[x['hit']['selection']['skill_id'] for x in row['best_replay_events'] if x['event']=='tololo_attack']
    assert hits.count(sid)==expected and hits.count(10250101)==2-expected
    assert r['expected_total']['after']==row['expected_damage']
    assert search_roster(**d,path_budget=4,path_strategy='adaptive')['results'][0]['expected_damage']==row['expected_damage']


def test_extra_action_cannot_recast_on_cooldown():
    d,sid=scenario(3,points=6,turns=1)
    a,b=d['templates'][0]['actions'];a['tololo_extra_ids']=['a0']
    # Ultimate->ultimate blocked; basic->basic remains legal.
    row=search_roster(**d)['results'][0]; assert row['status']=='ranked',row
    hits=[x['hit']['selection']['skill_id'] for x in row['best_replay_events'] if x['event']=='tololo_attack']
    assert hits==[10250101,10250101]
    d['templates'][0]['actions'][0]['tololo_extra_ids']=['a1']
    row=search_roster(**d)['results'][0]
    assert [x['hit']['selection']['skill_id'] for x in row['best_replay_events'] if x['event']=='tololo_attack']==[sid,10250101]


def test_replay_rejects_unready_ultimate():
    d,sid=scenario(3,turns=1)
    row=search_roster(**d)['results'][0]
    initial=deepcopy(row['tololo_initial']); initial[0]['cooldown_plan']['skills'][0]['initial_remaining']=1
    with pytest.raises(ValueError,match='쿨타임'):
        replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=row['members'],tololo_initial=initial,events=row['best_replay_events'])

@pytest.mark.parametrize('fault',['missing','duplicate','wrong_rank','tick','negative','untracked','basic_cd','ultimate_cd'])
def test_invalid_plan(fault):
    d,sid=scenario(0); cfg=d['templates'][0]['tololo'];p=cfg['cooldown_plan']
    if fault=='missing':cfg.pop('cooldown_plan')
    elif fault=='duplicate':p['skills'][1]=deepcopy(p['skills'][0])
    elif fault=='wrong_rank':p['skills'][0]['skill_id']=10250403
    elif fault=='tick':p['tick_on_turn_start']=False
    elif fault=='negative':p['skills'][0]['initial_remaining']=-1
    elif fault=='untracked':p['skills'].pop()
    elif fault=='basic_cd':p['skills'][1]['cooldown_on_use']=1
    else:p['skills'][0]['cooldown_on_use']=0
    if fault=='tick':
        assert search_roster(**d)['results'][0]['status']=='not_evaluated'
    else:
        with pytest.raises(ValueError):search_roster(**d)

@pytest.mark.parametrize('rank',[0,6])
def test_all_four_skills_support_and_water(rank):
    from test_combat_roster_mechanics import action, local_hit, qiongjiu
    d,sid=scenario(rank,turns=1)
    t=d['templates'][0]
    originals=config(rank,0)['templates'][0]['actions']
    from gfl2tool.services.doll_combat.profile import _rank_catalog
    sid_blackhole=next(r['skill_id'] for r in _rank_catalog()[0][1025,rank] if r['skill_id'] in (10250501,10250502))
    originals[0]['candidate']['skill_id']=sid_blackhole
    originals[0]['events'][0]['hit']['selection']['skill_id']=sid_blackhole
    originals[0]['events'][0]['hit']['element']='water'
    for i,a in enumerate(originals):
        a['id']=f'active{i}'
        a['tololo_extra_ids']=['a1']
        t['actions'].append(a)
        t['tololo']['cooldown_plan']['skills'].append(dict(skill_id=a['candidate']['skill_id'],initial_remaining=0,cooldown_on_use=2))
    ally_sid=10470501
    ally=dict(doll_id=1047,rank=0,resource=dict(initial_points=0,point_cap=6,initial_cooldowns=[dict(skill_id=ally_sid,remaining=0)],key_ids=[]),actions=[action(ally_sid,[dict(event='confirmed_hit',hit=local_hit(ally_sid,element='water'))])])
    t['tololo']['reviewed_ally_water_skill_ids']=[ally_sid]
    d.update(team_size=3,pool=[1025,1027,1047],templates=[t,ally,qiongjiu([sid,ally_sid])])
    row=search_roster(**d)['results'][0]; assert row['status']=='ranked',row
    assert {a['skill_id'] for a in row['action_catalog'] if a['doll_id']==1025}=={a['candidate']['skill_id'] for a in t['actions']}
    r=replay(d,row)
    assert r['expected_total']['after']==row['expected_damage']
    assert r['qiongjiu_states'][2]['used']==2
    assert r['tololo_states'][1]['stacks']==3
    assert next(h['mechanic_receipt']['pre_hit_stacks'] for h in r['hits'] if 'pre_hit_stacks' in (h.get('mechanic_receipt') or {}))==3


def test_checkpoint_cooldown_isolation():
    from gfl2tool.services.doll_combat.team_replay_memo import TeamReplayMemo
    from test_combat_roster_mechanics import qiongjiu
    d,sid=scenario(3,turns=4)
    d.update(team_size=2,pool=[1025,1027],templates=d['templates']+[qiongjiu([sid,10250101])])
    row=search_roster(**d)['results'][0]
    kw=dict(revision=d['revision'],model=SEQUENCE_MODEL,members=row['members'],tololo_initial=row['tololo_initial'])
    memo=TeamReplayMemo(max_branches=4)
    events=row['best_replay_events']; first=events[:row['best_turns'][0]['event_count']]
    r=memo.replay(replay_team_sequence,kw,first); r['tololo_states'][1]['cooldowns'][sid]['remaining']=99
    for t in row['best_turns']:
        stream=events[:t['event_count']]
        assert memo.replay(replay_team_sequence,kw,stream)==replay_team_sequence(**kw,events=stream)
    assert memo.branch_hits>0


@pytest.mark.parametrize('key',[None,921025])
def test_account_panel_and_key_gate(key):
    from test_observed_search import account_panel_input
    from test_team_account import synthetic
    _,args=account_panel_input(); session=args['panel_session']
    session['panel']['private_results'][1025]=session['panel']['private_results'].pop(1051)
    bundle=synthetic(1025,2,key); bundle.archive_sha256=session['bundle_sha256']
    d,sid=scenario(2,turns=1);d['confirmed_account_panel_no_overlap']=True
    for a in d['templates'][0]['actions']:
        event=a['events'][0];event['hit']['panel']=None
        event['hit_observations']=[dict(event='team_key_hit',confirmations={},guard_state={})]
    row=search_roster(**d,bundle=bundle,panel_session=session)['results'][0]
    if key is None:
        assert row['status']=='ranked',row
        assert replay(d,row)['expected_total']['after']==row['expected_damage']
    else:
        assert row['status']=='not_evaluated' and 'expected_damage' not in row
