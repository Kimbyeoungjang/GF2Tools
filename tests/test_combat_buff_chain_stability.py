"""Rank-bound observed stability; unclassified field30 commands are reference-only."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.buff_chains import chain_references, EFFECT_EVENT, validate_chain_event
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.profile import _rank_catalog, doll_combat_profile
from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_resources import DEDICATED
from test_combat_buff_chains import seed, events
from test_combat_buff_chain_bridges import action, run
from test_combat_buff_chain_effects import numbered
from test_team_survival import m, ally, REV
from test_team_stability import gauge
from test_team_resources import h
from test_batch_search import single, round_plan


def cases():
    for did,module in BY_DOLL.items():
        if not getattr(module,'BUFF_CHAIN_STABILITY_COMMANDS',{}):
            continue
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
                    if cmd['opcode'] in (2,4):
                        yield pytest.param(did,rank,bid,cmd,paths[bid],id=f'{did}-{rank}-{bid}-{cmd["command_index"]}')


CASES=list(cases())


def observation(bid,cmd):
    op=cmd['opcode']
    return dict(event=EFFECT_EVENT,unit_id=1,source_recipient_id=1,source_buff_id=bid,
                command_index=cmd['command_index'],opcode=op,activation_observed=True,
                recipient_id=99 if op==2 else 2,current_before=5,broken_before=False,
                current_after=0 if op==2 else 9,broken_after=op==2)


@pytest.mark.parametrize('did,rank,bid,cmd,path',CASES)
def test_every_stability_path(did,rank,bid,cmd,path):
    ms=[m(1,did,rank),m(2,1021)]
    base=numbered(events()[0],gauge(target=99,current=5),gauge(target=2,current=5),*path)
    row=observation(bid,cmd); es=numbered(*base,row); saved=deepcopy(es)
    out=run(es,ms); assert es==saved
    rec=out['chain_transition_observations'][0]
    ref=rec['reference']; change=rec['chain_stability_change']
    assert ref['raw_operands']==cmd['raw_operands'] and ref['source_grant_occurrence']==len(base)
    assert not ref['automatic_activation_confirmed'] and not ref['operand_semantics_confirmed']
    assert not change['nominal_change_confirmed'] and not change['direct_hit_confirmed']
    assert change['observed_delta']==row['current_after']-5
    assert out['stability_states'][row['recipient_id']]==dict(maximum=10,current=row['current_after'],broken=row['broken_after'])
    assert out['stability_states'][2 if row['recipient_id']==99 else 99]['current']==5
    assert out['expected_total']==dict(before=0,after=0) and not out['stability_receipts']
    for bad in (dict(current_before=4),dict(broken_before=True),dict(current_after=11),dict(current_after=True),dict(broken_after=1),dict(current_after=-1),dict(current_after=6 if cmd['opcode']==2 else 4),dict(recipient_id=2 if cmd['opcode']==2 else 99),dict(recipient_id=98),dict(source_grant_occurrence=1),dict(activation_observed=False),dict(command_index=1024),dict(unit_id=2)):
        with pytest.raises(ValueError):run(numbered(*base,row|bad),ms)
    with pytest.raises(ValueError,match='중복'):run(numbered(*base,row,row),ms)
    with pytest.raises(ValueError,match='활성 원인'):run(numbered(*base,dict(event='observe_remove',recipient_id=1,buff_id=bid),row),ms)
    for broken in (True,False):
        zero=run(numbered(*base,row|dict(current_after=5,broken_after=broken)),ms)
        assert zero['stability_states'][row['recipient_id']]['broken'] is broken
    assert not run(base,ms)['chain_transition_observations']


def example(op):
    return next(c.values for c in CASES if c.values[3]['opcode']==op and len(c.values[4])==1 and c.values[0] not in DEDICATED)


def test_scope():
    assert len(CASES)==57 and len({c.values[0] for c in CASES})==8
    assert sum(c.values[3]['opcode']==2 for c in CASES)==22


@pytest.mark.parametrize('op',[2,4])
@pytest.mark.parametrize('multi',[False,True])
def test_search(op,multi):
    did,rank,bid,cmd,path=example(op)
    sid=_rank_catalog()[0][did,rank][0]['skill_id']
    row=observation(bid,cmd)
    if op==4: row['recipient_id']=1
    args=single(did,rank,sid,path+[row],extra=[gauge(3,target=row['recipient_id'],current=5)])
    if multi:
        args['rounds']=[round_plan(args.pop('actions'))];args.pop('action_count')
        out=search_team_rounds(**args)
    else: out=search_team_orders(**args)
    assert out['ranked_orders']==1
    leaf=next(r for r in reversed(out['branches']) if r['status']=='replayed')
    assert leaf['snapshot']['chain_transition_observations'][0]['reference']['opcode']==op
    assert doll_combat_profile(revision=REV,doll_id=did,rank=rank)['buff_chain_effect_references']==chain_references(BY_DOLL[did],rank,include_effects=True)


@pytest.mark.parametrize('dedicated',[1025,1027])
@pytest.mark.parametrize('op',[2,4])
def test_dedicated_search(dedicated,op):
    from test_combat_dedicated_followup_observations import scenario,replay
    did,rank,bid,cmd,path=example(op)
    args,entries=scenario(dedicated,0);args['members'][1]=m(2,did,rank)
    row=observation(bid,cmd)
    args['events']=numbered(*args['events'],gauge(target=row['recipient_id'],current=5))
    entries[0]['followups']=[dict(r,unit_id=2,**({'recipient_id':2} if r.get('recipient_id')==1 else {}),**({'source_recipient_id':2} if 'source_recipient_id' in r else {})) for r in path+[row]]
    out=search_team_rounds(**args);state=replay(args,out)
    assert state['chain_transition_observations'][0]['reference']['opcode']==op


@pytest.mark.parametrize('op',[2,4])
def test_stale_previous_hit_and_missing_state(op):
    did,rank,bid,cmd,path=example(op);row=observation(bid,cmd);ms=[m(1,did,rank),m(2,1021)]
    base=numbered(events()[0],*path)
    with pytest.raises(ValueError,match='초기 관측'):run(numbered(*base,row),ms)
    base=numbered(*base,gauge(target=row['recipient_id'],current=5),h(1,2,10210701,target=99))
    with pytest.raises(ValueError,match='미처리 이전 타격'):run(numbered(*base,row),ms)


@pytest.mark.parametrize('did,rank',[(did,rank) for did,module in BY_DOLL.items() if getattr(module,'BUFF_CHAIN_UNRESOLVED_COMMANDS',{}) for rank in range(7)])
def test_unresolved_reference_only(did,rank):
    module=BY_DOLL[did]
    refs=chain_references(module,rank,include_effects=True)
    assert 'unresolved_effects' not in chain_references(module,rank)
    for bid,cmds in refs['unresolved_effects'].items():
        for cmd in cmds:
            assert cmd['replay_supported'] is False and cmd['operand_semantics_confirmed'] is False
            assert (cmd['command_index'],cmd['opcode'],cmd['raw_operands']) in module.BUFF_CHAIN_UNRESOLVED_COMMANDS[bid]
            assert not any(c['command_index']==cmd['command_index'] for c in refs['effects'].get(bid,()))
            with pytest.raises(ValueError):validate_chain_event(observation(bid,cmd),sequence=False)


def test_chain_break_is_available_then_stale_for_phenomena_and_equipment():
    from test_team_survival import hit
    from test_team_equipment import gear, receipt as equipment_receipt
    from test_team_phenomena import load, receipt as phenomenon_receipt
    did,rank,bid,cmd,path=example(2)
    ms=[m(1,did,rank),m(2,1022)]
    row=observation(bid,cmd)
    base=numbered(load(1,2,[40000010]),gear(u=2,ids=[2400902]),events()[0],gauge(current=5),*path,row,hit(1,2))
    hit_n=len(base)
    p=phenomenon_receipt(hit_n+1,hit_n,u=2,own={'1':{},'2':{}})
    q=equipment_receipt(hit_n+2,u=2,h=hit_n)|dict(derive_observed=True)
    es=numbered(*base,p,q)
    first=run(es,ms)['hits'][0]
    assert first['phenomenon_receipt']['state']['target_stability_broken'] is True
    assert first['equipment_receipt']['state']['target_stability_broken'] is True
    base2=numbered(*es,hit(1,2)); n=len(base2)
    p2=phenomenon_receipt(n+1,n,u=2,own={'1':{},'2':{}})
    q2=equipment_receipt(n+2,u=2,h=n)|dict(derive_observed=True)
    # A later hit must not automatically reuse the previous hit's stability observation.
    with pytest.raises(ValueError):run(numbered(*base2,p2,q2),ms)
    p2['state']['target_stability_broken']=False
    with pytest.raises(ValueError):run(numbered(*base2,p2,q2),ms)
    q2['state']['target_stability_broken']=False
    second=run(numbered(*base2,p2,q2),ms)['hits'][1]
    assert second['phenomenon_receipt']['state']['target_stability_broken'] is False
    assert second['equipment_receipt']['state']['target_stability_broken'] is False


def test_unresolved_coverage_totals():
    counts={}
    rank_counts={}
    all_dolls=0
    for did,module in BY_DOLL.items():
        if not did:
            continue
        opaque=getattr(module,'BUFF_CHAIN_UNRESOLVED_COMMANDS',{})
        if opaque:
            all_dolls+=1
        for rows in opaque.values():
            for _,op,_ in rows:
                counts[op]=counts.get(op,0)+1
        for rank in range(7):
            refs=chain_references(module,rank,include_effects=True)
            indexed=[(bid,c['command_index']) for key in ('commands','effects','unresolved_effects','extended_removals') for bid,rows in refs[key].items() for c in rows]
            assert len(indexed)==len(set(indexed))
            for rows in refs['unresolved_effects'].values():
                for c in rows:
                    op=c['opcode'];rank_counts[op]=rank_counts.get(op,0)+1
    assert all_dolls==34 and counts=={6:3,11:14,12:4,17:40,19:6,34:7,35:1,38:2,40:1,49:4}
    assert sum(rank_counts.values())==315 and rank_counts[17]==135


@pytest.mark.parametrize('op',[2,4])
def test_dead_recipient_rejected(op):
    from test_combat_buff_chain_transitions import enemy
    did,rank,bid,cmd,path=example(op);row=observation(bid,cmd);ms=[m(1,did,rank),m(2,1021)]
    dead=dict(enemy(),hp=0) if op==2 else ally(1,2,hp=0)
    base=numbered(events()[0],dead,gauge(target=row['recipient_id'],current=5),*path)
    with pytest.raises(ValueError,match='생존'):run(numbered(*base,row),ms)
