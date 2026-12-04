from copy import deepcopy
from decimal import Decimal
from itertools import product, permutations

import pytest

from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from test_team_search import action, config, hit
from test_team_followup_mechanics import (recast_parent, recast, vector, daiyan_start, daiyan_attack)
from test_team_sequence import attack, hit as sequence_hit
from test_team_survival import m, start
from test_team_resources import init
from test_team_readiness import reviewed_cases


def no_numbers(e, *fields):
    return {k:v for k,v in e.items() if k not in ('occurrence',*fields)}


def cast_action(sid, events, unit=1, cost=1, cooldown=1, name='skill'):
    a=action(name,unit,cost,cooldown,events)
    a['candidate']['skill_id']=sid
    return a


def single(did,rank,sid,events,extra=()):
    a=cast_action(sid,events)
    args=config([a],1,1)
    args.update(members=[m(1,did,rank)],events=[init(1,1,[(sid,0)],points=4),start(2),*extra])
    return args


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('eligible',[False,True])
def test_conditional_klukai(rank,eligible):
    p=recast_parent(1,rank,hit_count=2 if eligible else 1,kill_count=2 if eligible else 0)
    events=[no_numbers(p,'unit_id','skill_id'),dict(event='klukai_recast_hit_if_available',hit=recast(2,rank)['hit']),dict(event='klukai_recast_end_if_available')]
    args=single(1052,rank,p['skill_id'],events)
    out=search_team_orders(**args)
    assert out['ranked_orders']==1
    row=out['branches'][0]
    assert row['modeled_delta']['after']==(1100 if eligible else 0)
    assert len(row['snapshot']['recast_skips'])==(0 if eligible else 2)


@pytest.mark.parametrize('rank',range(7))
def test_vector_nominal_not_ranked(rank):
    v=vector(1,rank)
    args=single(1044,rank,v['hit']['selection']['skill_id'],[no_numbers(v,'unit_id')])
    out=search_team_orders(**args)
    row=out['branches'][0]
    assert out['ranked_orders']==1
    assert row['modeled_delta']['after']==(1320 if rank<3 else 1650)
    assert row['nominal_vector_fixed_delta']==(1250 if rank<3 else 2000)


@pytest.mark.parametrize('rank',range(7))
def test_daiyan_stack_search(rank):
    v=daiyan_attack(4,rank,count=1)
    args=single(1032,rank,10320101,[dict(event='daiyan_stack_event',stack_event=dict(event='confirmed_action_start')),no_numbers(v,'unit_id')],extra=[daiyan_start(3,3,0)])
    row=search_team_orders(**args)['branches'][0]
    assert row['status']=='replayed'
    assert row['snapshot']['daiyan_states'][1]==dict(ordinary=4,permanent=0)
    assert row['modeled_delta']['after']==3036


def round_plan(actions,count=1,before=None):
    return dict(actions=actions,action_count=count,before=before or [])


def rounds_config(actions,plans,units=1):
    args=config(actions,1,units)
    args.pop('actions'); args.pop('action_count')
    return dict(args,rounds=plans)


def tick(unit=1,sid=10210701):
    return dict(event='cooldown_tick',unit_id=unit,skill_id=sid)


def test_multiround_cooldown_and_points():
    a=action('a',cost=1,cooldown=1,events=[hit(1)])
    args=rounds_config([a],[round_plan([a]),round_plan([a],before=[tick()]),round_plan([a],before=[tick()])])
    original=deepcopy(args)
    result=search_team_rounds(**args)
    assert args==original
    assert result['declared_orders']==result['ranked_orders']==1
    leaf=result['branches'][-1]
    assert leaf['modeled_delta']['after']==2970 and leaf['snapshot']['resources'][1]['points']==0
    assert [r['turn'] for r in result['best_orders'][0]]==[1,2,3]


def test_missing_tick_blocks_second_round():
    a=action('a',cost=1,cooldown=1,events=[hit(1)])
    result=search_team_rounds(**rounds_config([a],[round_plan([a]),round_plan([a])]))
    assert result['ranked_orders']==0 and result['branches'][-1]['status']=='blocked'


@pytest.mark.parametrize('units,count,turns',[(2,2,2),(2,1,3),(3,2,2)])
def test_exhaustive_rounds(units,count,turns):
    actions=[action(str(i),i,cost=0,cooldown=0) for i in range(1,units+1)]
    args=rounds_config(actions,[round_plan(actions,count) for _ in range(turns)],units)
    result=search_team_rounds(**args)
    orders=list(permutations([a['id'] for a in actions],count))
    expected={tuple(x for turn in p for x in turn) for p in product(orders,repeat=turns)}
    assert result['declared_orders']==result['ranked_orders']==len(expected)
    assert {tuple(x['action_id'] for x in order) for order in result['best_orders']}==expected
    assert result['visited_nodes']==result['declared_nodes']


def tololo_template(rank,additional=True,extra_gain=0):
    sid=10250701 if rank<2 else 10250702
    def entry(buffs,gain):
        a=attack(1,buffs=buffs,element='water' if rank>=2 and buffs>=3 else 'physical',sid=sid,rank=rank,other_confirmed_gain=gain)
        a['hit']['attacker_id']=1
        return no_numbers(a,'unit_id','event')|dict(other_requirements_confirmed=True,followups=[])
    return dict(id='tololo',unit_id=1,tololo_attacks=[entry(3,0)]+([entry(2,extra_gain)] if additional else []))


def tololo_config(rank,points,additional=True,extra_gain=0):
    a=tololo_template(rank,additional,extra_gain)
    args=rounds_config([action('dummy')],[round_plan([a])])
    args.update(members=[m(1,1025,rank)],events=[start()],tololo_initial=[dict(unit_id=1,initial_points=points,initial_stacks=2)])
    return args


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('points',[0,5,6])
def test_tololo_conditional_extra(rank,points):
    args=tololo_config(rank,points)
    result=search_team_rounds(**args)
    assert result['ranked_orders']==1
    leaf=result['branches'][-1]
    assert leaf['snapshot']['hit_count']==(1 if points==0 else 2)
    assert not leaf['snapshot']['tololo'][1]['extra_action_pending']
    # Independently replay exact action/extra sequence to check total.
    t=args['rounds'][0]['actions'][0]['tololo_attacks']; es=[start()]
    for i,entry in enumerate(t[:leaf['snapshot']['hit_count']]):
        es.extend([dict(event='tololo_action_start',occurrence=2+i*2,unit_id=1,extra_action=bool(i)),
                   dict(event='tololo_attack',occurrence=3+i*2,unit_id=1,**{k:v for k,v in entry.items() if k not in ('other_requirements_confirmed','followups')})])
    replay=replay_team_sequence(**{k:v for k,v in args.items() if k not in ('rounds','events')},events=es)
    assert leaf['modeled_delta']==replay['expected_total']


def test_tololo_incomplete_excluded():
    result=search_team_rounds(**tololo_config(2,6,False))
    assert result['ranked_orders']==0 and result['branches'][-1]['status']=='unfinished_followup'


def test_budget_fail_closed():
    actions=[action(str(i),i,cost=0,cooldown=0) for i in range(1,6)]
    with pytest.raises(ValueError,match='1000'):
        search_team_rounds(**rounds_config(actions,[round_plan(actions,5)]*2,5))


def test_duplicate_tick_rejected():
    a=action('a')
    with pytest.raises(ValueError,match='중복'):
        search_team_rounds(**rounds_config([a],[round_plan([a]),round_plan([a],before=[tick(),tick()])]))


def test_catalog_expanded():
    cases=reviewed_cases()
    assert len({d for d,r,s in cases})==64
    assert len({s for d,r,s in cases})==520
    assert len(cases)==1792
    assert {(r,s) for d,r,s in cases if d==1047 and s in (10470401,10470402,10470403)} == {
        (r,10470401 if r<2 else 10470402 if r<5 else 10470403) for r in range(7)}


def test_best_witness_replays_exactly():
    a=action('a',cost=1,cooldown=1,events=[hit(1)])
    args=rounds_config([a],[round_plan([a]),round_plan([a],before=[tick()])])
    out=search_team_rounds(**args)
    witness=replay_team_sequence(**{k:v for k,v in args.items() if k not in ('rounds','events')},events=out['best_replay_events'])
    assert witness['expected_total']==out['branches'][-1]['modeled_delta']
    assert witness['team_resource_states'][1]['remaining_points']==1


def test_optional_buff_tick_with_absent_alternative():
    import json
    from pathlib import Path
    args=json.loads((Path(__file__).resolve().parents[1]/'examples/team_search_SYNTHETIC.json').read_text())
    buff, attack_action=args.pop('actions')
    args.pop('action_count')
    if buff['id']!='buff':
        buff, attack_action=attack_action,buff
    event=buff['events'][0]
    event['remaining_confirmed_ticks']=1
    alt=deepcopy(buff);alt['id']='no_buff';alt['events']=[]
    buff_tick=dict(event='buff_tick_if_active',recipient_id=event['recipient_id'],buff_id=event['buff_id'])
    args['rounds']=[round_plan([buff,alt]),round_plan([attack_action],before=[buff_tick])]
    out=search_team_rounds(**args)
    assert out['ranked_orders']==2
    assert len(out['best_orders'])==2
    assert all(r['modeled_delta']['after']==990 for r in out['branches'] if len(r['path'])==2)
    assert len(out['best_replay_events'])>0
    args['rounds'][1]['before'][0]['event']='buff_tick'
    strict=search_team_rounds(**args)
    assert strict['ranked_orders']==1


def test_extra_loop_incomplete_is_not_ranked():
    out=search_team_rounds(**tololo_config(2,6,True,extra_gain=4))
    assert out['ranked_orders']==0
    assert out['best_replay_events'] is None


from test_team_resources import skill_cases
from gfl2tool.services.doll_combat.profile import _rank_catalog


@pytest.mark.parametrize('did,rank,sid,rule',list(skill_cases('SKILL_OUTCOMES')))
def test_cast_outcome_bound_to_search(did,rank,sid,rule):
    _,nominal,families,op,amount,_,_=rule
    grades,_=_rank_catalog()
    allowed={r['skill_id'] for r in grades[did,rank]}
    targets=[next(iter(set(family)&allowed)) for family in families]
    args=single(did,rank,sid,[dict(event='team_resource_cast_outcome',evidence=True)])
    args['events'][0]=init(1,1,[(sid,0)]+[(s,4) for s in targets],points=3,cap=20)
    row=search_team_orders(**args)['branches'][0]
    assert row['status']=='replayed'
    resource=row['snapshot']['resource_states'][1]
    assert resource['remaining_points']==2+nominal
    assert all(cd['remaining']==(0 if op=='reset' else 4-amount) for cd in resource['cooldowns'] if cd['skill_id'] in targets)


@pytest.mark.parametrize('rank',range(7))
def test_daiyan_stack_skill_and_ultimate(rank):
    grades,_=_rank_catalog()
    from gfl2tool.services.doll_combat.vanguard_daiyan import STACK_MECHANICS
    allowed={r['skill_id'] for r in grades[1032,rank]}
    for kind,key in [('confirmed_stack_skill','gain_skill'),('confirmed_ultimate','ultimate')]:
        sid=next(iter(allowed & set(STACK_MECHANICS[key])))
        args=single(1032,rank,sid,[dict(event='daiyan_stack_event',stack_event=dict(event=kind,skill_id=sid))],extra=[daiyan_start(3,3,0)])
        row=search_team_orders(**args)['branches'][0]
        assert row['status']=='replayed'
        assert row['snapshot']['daiyan_states'][1]==(dict(ordinary=0,permanent=1) if key=='ultimate' else dict(ordinary=min(10,3+STACK_MECHANICS[key][sid]),permanent=0))


def test_tololo_automatic_extra_can_trigger_qiongjiu_support():
    args=tololo_config(2,6)
    args['members'].append(m(2,1027,0))
    for entry in args['rounds'][0]['actions'][0]['tololo_attacks']:
        entry['followups']=[dict(event='qiongjiu_support_if_available',unit_id=2,in_range=True,hit=sequence_hit(2,102701011,0,'physical'))]
    row=search_team_rounds(**args)['branches'][0]
    assert row['status']=='replayed' and row['snapshot']['hit_count']==4
    assert row['snapshot']['qiongjiu'][2]['used']==2


def test_branch_event_limit_no_partial_rank():
    a=action('a',cost=0,cooldown=0,events=[hit(1)]*30)
    args=rounds_config([a],[round_plan([a]),round_plan([a])])
    # RC518 raised the team replay ceiling; a valid path over 64 events
    # must rank, while exhaustion of 512 must fail without a partial rank.
    result = search_team_rounds(**args)
    assert result['ranked_orders'] == 1
    assert 64 < result['max_replay_events'] <= 512
    from test_team_resources import receipt
    last = args['events'][-1]['occurrence']
    args['events'].extend(receipt(last+i, 1, 'confirmed_external_gain', points=1)
                          for i in range(1, 461))
    with pytest.raises(ValueError, match='512'):
        search_team_rounds(**args)
