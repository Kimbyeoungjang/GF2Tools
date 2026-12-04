"""Rank-bound field30 HP/shield/heal/cooldown observations, not damage forecasts."""
from copy import deepcopy
from decimal import Decimal
import pytest
from gfl2tool.services.doll_combat.buff_chains import chain_references, EFFECT_EVENT
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.profile import _rank_catalog, doll_combat_profile
from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_resources import DEDICATED
from test_combat_buff_chains import seed, events
from test_combat_buff_chain_bridges import action, run
from test_combat_buff_chain_effects import numbered
from test_team_survival import m, ally, REV, e
from test_team_resources import init
from test_batch_search import single, round_plan, cast_action
from test_team_search import config

SID=10210701


def cases():
    for did,module in BY_DOLL.items():
        if not getattr(module,'BUFF_CHAIN_TRANSITION_COMMANDS',{}):continue
        for rank in range(7):
            refs=chain_references(module,rank,include_effects=True)
            paths={r['buff_id']:[seed(r)] for r in refs['roots']}
            todo=list(paths)
            while todo:
                bid=todo.pop(0)
                for cmd in refs['commands'].get(bid,()):
                    if cmd['opcode']==5 and cmd['buff_id'] not in paths:
                        paths[cmd['buff_id']]=paths[bid]+[action(bid,cmd)]
                        todo.append(cmd['buff_id'])
            for bid,cmds in refs['effects'].items():
                for cmd in cmds:
                    if cmd['opcode'] in (1,3,8):
                        yield pytest.param(did,rank,bid,cmd,paths[bid],id=f'{did}-{rank}-{bid}-{cmd["command_index"]}')


CASES=list(cases())


def enemy():
    return e(1,'enemy_state_start',target_id=99,hp=1000,max_hp=1000,shield=200)


def observation(bid,cmd):
    common=dict(event=EFFECT_EVENT,unit_id=1,source_recipient_id=1,source_buff_id=bid,
                command_index=cmd['command_index'],opcode=cmd['opcode'],activation_observed=True)
    return common|{1:dict(recipient_id=99,hp_before=1000,shield_before=200,hp_lost='123.25',shield_consumed='12.5'),
                   3:dict(recipient_id=2,hp_before=1800,hp_recovered=500),
                   8:dict(recipient_id=2,skill_id=SID,cooldown_before=3,cooldown_after=0)}[cmd['opcode']]


@pytest.mark.parametrize('did,rank,bid,cmd,path',CASES)
def test_every_transition(did,rank,bid,cmd,path):
    ms=[m(1,did,rank),m(2,1021)]
    base=numbered(init(1,2,[(SID,3)]),events()[0],enemy(),ally(1,2),*path)
    row=observation(bid,cmd); es=numbered(*base,row); saved=deepcopy(es)
    out=run(es,ms); assert es==saved
    ref=out['trace'][-1]['chain_effect_reference']
    assert ref['raw_operands']==cmd['raw_operands'] and ref['source_grant_occurrence']==len(base)
    assert not ref['automatic_activation_confirmed'] and not ref['operand_semantics_confirmed']
    assert out['expected_total']==dict(before=0,after=0) and out['trace'][-1]['buff_changes']==[]
    records=out['chain_transition_observations']; assert len(records)==1 and records[0]['reference']==ref
    op=cmd['opcode']
    if op==1:
        assert out['enemy_survival_states'][99]==dict(hp=Decimal('876.75'),max_hp=1000,shield=Decimal('187.5'))
        assert not out['enemy_hit_receipts'] and not records[0]['chain_damage_change']['modeled_damage_confirmed']
        assert out['enemy_state_freshness'][99]['fresh']
        for bad in (dict(hp_before=999),dict(shield_before=0),dict(hp_lost=1001),dict(shield_consumed=201),dict(recipient_id=2),dict(hp_lost=True),dict(hp_lost='NaN')):
            with pytest.raises(ValueError):run(numbered(*base,row|bad),ms)
        killed=run(numbered(*base,row|dict(hp_lost=1000,shield_consumed=200)),ms)
        assert killed['enemy_survival_states'][99]['hp']==0
        assert killed['chain_transition_observations'][0]['chain_damage_change']['observed_killed']
    elif op==3:
        assert out['ally_survival_states'][2]['hp']==2300 and not out['team_heal_receipts']
        for bad in (dict(hp_before=1799),dict(hp_recovered=1201),dict(hp_recovered=-1),dict(recipient_id=99),dict(hp_recovered=True)):
            with pytest.raises(ValueError):run(numbered(*base,row|bad),ms)
    else:
        assert out['team_resource_states'][2]['cooldowns']==[dict(skill_id=SID,remaining=0)]
        assert records[0]['chain_cooldown_change']['observed_delta']==-3
        for after in (3,5):
            result=run(numbered(*base,row|dict(cooldown_after=after)),ms)
            assert result['team_resource_states'][2]['cooldowns'][0]['remaining']==after
        for bad in (dict(cooldown_before=2),dict(cooldown_after=1001),dict(cooldown_after=True),dict(skill_id=1),dict(recipient_id=99)):
            with pytest.raises(ValueError):run(numbered(*base,row|bad),ms)
    for bad in (dict(source_grant_occurrence=1),dict(activation_observed=False),dict(command_index=1024),dict(unit_id=2)):
        with pytest.raises(ValueError):run(numbered(*base,row|bad),ms)
    with pytest.raises(ValueError,match='중복'):run(numbered(*base,row,row),ms)
    with pytest.raises(ValueError,match='활성 원인'):run(numbered(*base,dict(event='observe_remove',recipient_id=1,buff_id=bid),row),ms)
    assert not run(base,ms)['chain_transition_observations']


def example(op):
    return next(c.values for c in CASES if c.values[3]['opcode']==op and len(c.values[4])==1 and c.values[0] not in DEDICATED)


def test_scope():
    assert len(CASES)==164 and len({c.values[0] for c in CASES})==16
    assert {op:sum(c.values[3]['opcode']==op for c in CASES) for op in (1,3,8)}=={1:19,3:49,8:96}


@pytest.mark.parametrize('op',[1,3,8])
@pytest.mark.parametrize('multi',[False,True])
def test_search(op,multi):
    did,rank,bid,cmd,path=example(op)
    sid=_rank_catalog()[0][did,rank][0]['skill_id']
    row=observation(bid,cmd)
    if op==3: row['recipient_id']=1
    if op==8: row.update(recipient_id=1,skill_id=sid,cooldown_before=1)
    extra=[dict(enemy(),occurrence=3),ally(4,1)]
    args=single(did,rank,sid,path+[row],extra=extra)
    if multi:
        args['rounds']=[round_plan(args.pop('actions'))];args.pop('action_count')
        out=search_team_rounds(**args)
    else: out=search_team_orders(**args)
    assert out['ranked_orders']==1
    leaf=next(r for r in reversed(out['branches']) if r['status']=='replayed')
    assert leaf['snapshot']['chain_transition_observations'][0]['reference']['opcode']==op
    assert doll_combat_profile(revision=REV,doll_id=did,rank=rank)['buff_chain_effect_references']==chain_references(BY_DOLL[did],rank,include_effects=True)


def test_cooldown_unlocks_next_action():
    did,rank,bid,cmd,path=example(8)
    sid=_rank_catalog()[0][did,rank][0]['skill_id']
    a=cast_action(sid,path+[observation(bid,cmd)],name='reset')
    b=cast_action(SID,[],unit=2,name='attack')
    args=config([a,b]);args.update(members=[m(1,did,rank),m(2,1021)],events=numbered(init(1,1,[(sid,0)]),init(2,2,[(SID,3)]),events()[0]))
    out=search_team_orders(**args)
    assert out['ranked_orders']==1 and out['comparison_groups'][0]['best_orders']==[['reset','attack']]
    args['rounds']=[round_plan(args.pop('actions'),2)];args.pop('action_count')
    assert search_team_rounds(**args)['ranked_orders']==1


def test_damage_requires_fresh_enemy_observation():
    from test_team_resources import h
    did,rank,bid,cmd,path=example(1)
    base=numbered(events()[0],enemy(),*path,h(1,2,SID,target=99))
    ms=[m(1,did,rank),m(2,1021)]
    with pytest.raises(ValueError,match='미처리 이전 타격'):run(numbered(*base,observation(bid,cmd)),ms)


@pytest.mark.parametrize('op',[1,3,8])
def test_missing_state(op):
    did,rank,bid,cmd,path=example(op)
    with pytest.raises(ValueError):run(events(*path,observation(bid,cmd)),[m(1,did,rank),m(2,1021)])


@pytest.mark.parametrize('dedicated',[1025,1027])
@pytest.mark.parametrize('op',[1,3,8])
def test_dedicated_search(dedicated,op):
    from test_combat_dedicated_followup_observations import scenario,replay
    did,rank,bid,cmd,path=example(op)
    args,entries=scenario(dedicated,0);args['members'][1]=m(2,did,rank)
    sid=_rank_catalog()[0][did,rank][0]['skill_id']
    args['events']=numbered(init(1,2,[(sid,3)]),*args['events'],ally(1,2),e(1,'enemy_state_start',target_id=99,hp=1000,max_hp=1000,shield=200))
    row=observation(bid,cmd)
    if op==8:row['skill_id']=sid
    entries[0]['followups']=[dict(r,unit_id=2,**({'recipient_id':2} if r.get('recipient_id')==1 else {}),**({'source_recipient_id':2} if 'source_recipient_id' in r else {})) for r in path+[row]]
    out=search_team_rounds(**args);state=replay(args,out)
    assert state['chain_transition_observations'][0]['reference']['opcode']==op


def test_zero_damage_and_heal_and_dead_guards():
    for op in (1,3):
        did,rank,bid,cmd,path=example(op);ms=[m(1,did,rank),m(2,1021)]
        base=numbered(events()[0],enemy(),ally(1,2),*path); row=observation(bid,cmd)
        zero=dict(hp_lost=0,shield_consumed=0) if op==1 else dict(hp_recovered=0)
        assert len(run(numbered(*base,row|zero),ms)['chain_transition_observations'])==1
        if op==3:
            with pytest.raises(ValueError):run(numbered(events()[0],ally(1,2,hp=0),*path,row|dict(hp_before=0)),ms)


def test_cooldown_requires_living_recipient():
    did,rank,bid,cmd,path=example(8)
    base=numbered(init(1,2,[(SID,3)]),events()[0],ally(1,2,hp=0),*path)
    with pytest.raises(ValueError,match='생존'):run(numbered(*base,observation(bid,cmd)),[m(1,did,rank),m(2,1021)])


@pytest.mark.parametrize('legacy_first',[True,False])
def test_known_qiuhua_cooldown_paths_cannot_double_count(legacy_first):
    from test_team_resources import cast, receipt
    did,rank=1048,0
    refs=chain_references(BY_DOLL[did],rank,include_effects=True)
    bid=1048070111
    root=next(r for r in refs['roots'] if r['buff_id']==bid)
    cmd=next(r for r in refs['effects'][bid] if r['opcode']==8)
    caster,target=10480701,10480401
    base=numbered(init(1,1,[(caster,0),(target,3)]),events()[0],seed(root),cast(1,1,caster))
    outcome=receipt(1,1,'confirmed_skill_outcome',skill_id=caster,cast_occurrence=4,evidence=True)
    row=observation(bid,cmd)|dict(recipient_id=1,skill_id=target,cooldown_before=2 if legacy_first else 3,cooldown_after=1 if legacy_first else 2)
    order=[outcome,row] if legacy_first else [row,outcome]
    with pytest.raises(ValueError,match='중복'):run(numbered(*base,*order),[m(1,did,rank)])
