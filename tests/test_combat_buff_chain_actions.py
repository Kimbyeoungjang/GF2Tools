"""Rank-bound presentation hints, explicit grants and distinct extra cast search."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.buff_chains import chain_references, EFFECT_EVENT
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_search import search_team_orders
from test_combat_buff_chains import seed, events
from test_combat_buff_chain_bridges import action, run
from test_combat_buff_chain_effects import numbered
from test_team_survival import m, ally, start
from test_team_resources import init, cast
from test_batch_search import round_plan, cast_action, single
from test_team_search import config

SID=10210701


def cases():
    for did,module in BY_DOLL.items():
        if not getattr(module,'BUFF_CHAIN_ACTION_HINTS',{}):continue
        for rank in range(7):
            refs=chain_references(module,rank,include_effects=True)
            paths={r['buff_id']:[seed(r)] for r in refs['roots']}
            queue=list(paths)
            while queue:
                bid=queue.pop(0)
                for cmd in refs['commands'].get(bid,()):
                    if cmd['opcode']==5 and cmd['buff_id'] not in paths:
                        paths[cmd['buff_id']]=paths[bid]+[action(bid,cmd)]
                        queue.append(cmd['buff_id'])
            for bid,cmds in refs['effects'].items():
                for cmd in cmds:
                    if cmd['opcode']==17:
                        yield pytest.param(did,rank,bid,cmd,paths[bid],id=f'{did}-{rank}-{bid}-{cmd["command_index"]}')


CASES=list(cases())


def observed(bid,cmd,recipient=2):
    common=dict(event=EFFECT_EVENT,unit_id=1,source_recipient_id=1,source_buff_id=bid,
                command_index=cmd['command_index'],opcode=17,activation_observed=True,recipient_id=recipient)
    if cmd['presentation_hint']=='Buff_MoveAgain':
        return common|dict(action_kind='move_again',observed_tiles=3)
    return common|dict(action_kind='extra_action',observed_action_count=1,allowed_skill_ids=[SID])


@pytest.mark.parametrize('did,rank,bid,cmd,path',CASES)
def test_each_action_path(did,rank,bid,cmd,path):
    ms=[m(1,did,rank),m(2,1021)]
    row=observed(bid,cmd)
    es=events(*path,row); original=deepcopy(es)
    out=run(es,ms)
    assert original==es
    ref=out['trace'][-1]['chain_effect_reference']
    assert ref['raw_operands']==cmd['raw_operands'] and ref['source_grant_occurrence']==len(path)+1
    assert not ref['automatic_activation_confirmed'] and not ref['action_semantics_confirmed']
    assert out['expected_total']==dict(before=0,after=0)
    ob=out['chain_action_observations'][0]
    if row['action_kind']=='move_again':
        assert ob['observed_tiles']==3 and not ob['path_legality_confirmed']
        assert not out['chain_extra_action_grants']
        wrong={k:v for k,v in row.items() if k!='observed_tiles'}|dict(action_kind='extra_action',observed_action_count=1,allowed_skill_ids=[SID])
        bads=[dict(observed_tiles=-1),dict(observed_tiles=True)]
    else:
        assert out['chain_extra_action_grants'][len(es)]['remaining']==1
        wrong={k:v for k,v in row.items() if k not in ('observed_action_count','allowed_skill_ids')}|dict(action_kind='move_again',observed_tiles=3)
        bads=[dict(observed_action_count=0),dict(observed_action_count=True),dict(allowed_skill_ids=[SID,SID]),dict(allowed_skill_ids=[1])]
    for bad in [*bads,dict(unit_id=2),dict(recipient_id=99),dict(activation_observed=False),dict(source_grant_occurrence=1),dict(command_index=1024)]:
        with pytest.raises(ValueError):run(events(*path,row|bad),ms)
    with pytest.raises(ValueError):run(events(*path,wrong),ms)
    with pytest.raises(ValueError,match='중복'):run(events(*path,row,row),ms)
    with pytest.raises(ValueError,match='활성 원인'):run(events(*path,dict(event='observe_remove',recipient_id=1,buff_id=bid),row),ms)
    assert not run(events(*path),ms)['chain_action_observations']


def test_scope():
    assert len(CASES)==111 and len({c.values[0] for c in CASES})==14
    assert sum(c.values[3]['presentation_hint']=='Buff_SecondAp' for c in CASES)==34


def example(kind='Buff_SecondAp'):
    return next(c.values for c in CASES if c.values[3]['presentation_hint']==kind)


def test_cast_grant_binding_and_turn_scope():
    did,rank,bid,cmd,path=example()
    ms=[m(1,did,rank),m(2,1021)]
    prefix=numbered(init(1,2,[(SID,0)],points=4),start(),*path,observed(bid,cmd))
    n=len(prefix)
    use=cast(n+1,2,SID,spent=1,cooldown=0)|dict(chain_extra_action_grant=n)
    out=run(prefix+[use],ms)
    assert out['chain_extra_action_grants'][n]['remaining']==0
    assert out['chain_extra_action_uses']==[dict(grant_occurrence=n,cast_occurrence=n+1,unit_id=2,turn=1,skill_id=SID,remaining=0)]
    assert out['team_resource_states'][2]['remaining_points']==3
    with pytest.raises(ValueError):run(numbered(*prefix,use,use),ms)
    with pytest.raises(ValueError):run(numbered(*prefix,dict(event='confirmed_turn_start',turn=2),use),ms)
    with pytest.raises(ValueError):run(prefix+[use|dict(chain_extra_action_grant=1)],ms)
    with pytest.raises(ValueError):run(prefix+[use|dict(unit_id=1)],ms)
    with pytest.raises(ValueError):run(prefix+[use|dict(receipt=use['receipt']|dict(spent_points=5))],ms)
    assert run(prefix,ms)['chain_extra_action_grants'][n]['remaining']==1
    # An unmarked ordinary replay cast does not consume an observed grant.
    assert run(prefix+[cast(n+1,2,SID,spent=1,cooldown=0)],ms)['chain_extra_action_grants'][n]['remaining']==1


def test_dedicated_and_dead_recipients():
    did,rank,bid,cmd,path=example()
    row=observed(bid,cmd)
    with pytest.raises(ValueError,match='전용'):run(events(*path,row),[m(1,did,rank),m(2,1025)])
    with pytest.raises(ValueError,match='생존'):run(events(ally(1,2,hp=0),*path,row),[m(1,did,rank),m(2,1021)])


def plan_args(grant=True, count=1, cooldown=0, kind='Buff_SecondAp'):
    from gfl2tool.services.doll_combat.profile import _rank_catalog, reviewed_cast_skills
    did,rank,bid,cmd,path=example(kind)
    skill=next(r['skill_id'] for r in _rank_catalog()[0][did,rank] if r['skill_id'] in reviewed_cast_skills(BY_DOLL[did]))
    row=observed(bid,cmd)
    if kind=='Buff_SecondAp':row['observed_action_count']=count
    a=cast_action(skill,path+[row] if grant else [],unit=1,cost=0,cooldown=0,name='grant')
    b=cast_action(SID,[],unit=2,cost=1,cooldown=cooldown,name='main')
    c=cast_action(SID,[],unit=2,cost=1,cooldown=0,name='extra')|dict(extra_action=True)
    args=config([a,b,c]);args.update(members=[m(1,did,rank),m(2,1021)],events=numbered(init(1,1,[(skill,0)],points=4),init(2,2,[(SID,0)],points=4),start()))
    args['rounds']=[round_plan(args.pop('actions'),3)];args.pop('action_count')
    return args


def test_search_extra_action_order_and_selected_path():
    args=plan_args(); original=deepcopy(args)
    out=search_team_rounds(**args)
    assert args==original and out['declared_orders']==3 and out['ranked_orders']==2
    assert {tuple(x['action_id'] for x in p) for p in out['best_orders']}=={('grant','main','extra'),('main','grant','extra')}
    state=run(out['best_replay_events'],args['members'])
    assert len(state['chain_extra_action_uses'])==1 and state['team_resource_states'][2]['remaining_points']==2
    selected=out['best_orders'][0]
    chosen=search_team_rounds(**args,selected_path=selected,selected_path_only=True)
    assert chosen['ranked_orders']==1 and chosen['best_orders']==[selected]
    with pytest.raises(ValueError):search_team_rounds(**args,selected_path=list(reversed(selected)))


@pytest.mark.parametrize('kwargs',[dict(grant=False),dict(cooldown=1),dict(kind='Buff_MoveAgain')])
def test_search_does_not_invent_extra_action(kwargs):
    out=search_team_rounds(**plan_args(**kwargs))
    assert out['ranked_orders']==0


def test_multiple_extra_actions_and_overuse():
    args=plan_args(count=2)
    plan=args['rounds'][0];plan['actions'].append(deepcopy(plan['actions'][-1])|dict(id='extra2'));plan['action_count']=4
    out=search_team_rounds(**args)
    assert out['ranked_orders']>0
    assert len(run(out['best_replay_events'],args['members'])['chain_extra_action_uses'])==2
    args['rounds'][0]['actions'].append(deepcopy(plan['actions'][-1])|dict(id='extra3'));plan['action_count']=5
    assert search_team_rounds(**args)['ranked_orders']==0


def test_single_round_legacy_exclusive_and_snapshot():
    args=plan_args(); actions=args.pop('rounds')[0]['actions']
    with pytest.raises(ValueError):search_team_orders(**args,actions=actions,action_count=2)
    out=search_team_orders(**args,actions=actions[:2],action_count=2)
    assert out['ranked_orders']==2
    assert any(r['snapshot']['chain_extra_action_grants'] for r in out['branches'] if r['leaf'] and r['status']=='replayed')


def test_extra_cast_damage_is_counted_once_per_cast():
    from test_team_search import hit
    args=plan_args()
    for a in args['rounds'][0]['actions'][1:]:
        a['events']=[hit(2)]
    out=search_team_rounds(**args)
    assert out['ranked_orders']==2
    state=run(out['best_replay_events'],args['members'])
    assert len(state['hits'])==2 and state['expected_total']['after']>0
    assert state['expected_total']['after']==sum(h['after']['expected_damage'] for h in state['hits'])
    assert len(state['chain_extra_action_uses'])==1
    assert out['best_unit_damage_delta'][2]['hits']==2


def test_grant_cannot_carry_to_next_round():
    args=plan_args()
    plan=args['rounds'][0]; a,b,c=plan['actions']
    args['rounds']=[round_plan([a,b],2),round_plan([b,c],2)]
    out=search_team_rounds(**args)
    assert out['ranked_orders']==0
    assert any(r.get('extra_action_readiness',{}).get('reason')=='missing_observed_grant' for r in out['branches'])


def test_ambiguous_grants_not_arbitrarily_allocated():
    args=plan_args()
    plan=args['rounds'][0]
    # Separate live origin recipients create distinct grants to unit 2.
    # The search must not choose a grant if both are eligible.
    args['members'].append(m(3,1021))
    tail=plan['actions'][0]['events']
    second=[dict(row,**({'source_recipient_id':3} if 'source_recipient_id' in row else {}),
                 **({'recipient_id':3} if row['event']!=EFFECT_EVENT else {})) for row in tail]
    tail.extend(second)
    out=search_team_rounds(**args)
    assert out['ranked_orders']==0
    assert any(r.get('extra_action_readiness',{}).get('reason')=='ambiguous_observed_grant' for r in out['branches'])


def test_extra_path_budget_and_template_validation():
    args=plan_args();plan=args['rounds'][0]
    plan['actions'] += [deepcopy(plan['actions'][2])|dict(id=f'extra-{i}') for i in range(10)]
    plan['action_count']=6
    with pytest.raises(ValueError,match='1000'):search_team_rounds(**args)
    args=plan_args();args['rounds'][0]['actions'][2]['extra_action']=False
    with pytest.raises(ValueError):search_team_rounds(**args)
    args=plan_args();args['rounds'][0]['actions'].pop(1)
    with pytest.raises(ValueError,match='주 행동'):search_team_rounds(**args)
