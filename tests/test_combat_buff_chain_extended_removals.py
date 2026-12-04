"""Explicit category/selector removal receipts, not automatic category inference."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.buff_chains import chain_references, CHAIN_EVENT, validate_chain_event
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.profile import _rank_catalog
from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from test_combat_buff_chains import seed, chain, events
from test_combat_buff_chain_bridges import action, run
from test_team_survival import m
from test_batch_search import single, round_plan


def cases():
    for did,module in BY_DOLL.items():
        if not getattr(module,'BUFF_CHAIN_EXTENDED_REMOVALS',{}):continue
        for rank in range(7):
            refs=chain_references(module,rank,include_effects=True)
            paths={r['buff_id']:[seed(r)] for r in refs['roots']}
            todo=list(paths)
            while todo:
                bid=todo.pop(0)
                for cmd in refs['commands'][bid]:
                    if cmd['opcode']==5 and cmd['buff_id'] not in paths:
                        paths[cmd['buff_id']]=paths[bid]+[action(bid,cmd)]
                        if cmd['buff_id'] in refs['commands']:todo.append(cmd['buff_id'])
            for bid,cmds in refs['extended_removals'].items():
                for cmd in cmds:
                    yield pytest.param(did,rank,bid,cmd,paths[bid],id=f'{did}-{rank}-{bid}-{cmd["command_index"]}')


CASES=list(cases())


def receipt(bid,cmd,rows):
    return chain(bid,cmd['command_index'],6)|dict(observed_removed_stacks=rows)


def change(bid,before=4,after=2):
    return dict(buff_id=bid,stacks_before=before,stacks_after=after)


@pytest.mark.parametrize('did,rank,bid,cmd,path',CASES)
def test_every_extended_removal(did,rank,bid,cmd,path):
    assert cmd['exact_target_buff_id'] in (None,bid)
    path=[*path[:-1],dict(path[-1],observed_stacks=4)]
    row=receipt(bid,cmd,[change(bid)])
    members=[m(1,did,rank),m(2,1039)]
    es=events(*path,row);original=deepcopy(es)
    out=run(es,members);assert es==original
    ch=out['trace'][-1]['buff_changes'][0]
    assert ch['after']==dict(ch['before'],stacks=2)
    evidence=ch['chain_reference']
    assert evidence['raw_operands']==cmd['raw_operands']
    assert evidence['source_grant_occurrence']==len(path)+1
    assert not evidence['automatic_activation_confirmed'] and not evidence['target_selection_confirmed']
    assert not evidence['operand_semantics_confirmed'] and not out['hits']
    assert run(events(*path,receipt(bid,cmd,[change(bid,after=0)])),members)['trace'][-1]['buff_changes'][0]['after'] is None
    for bad in (dict(observed_removed_stacks=[]),dict(observed_removed_stacks=[change(bid,before=3)]),
                dict(observed_removed_stacks=[change(bid,after=4)]),dict(observed_removed_stacks=[change(bid,after=True)]),
                dict(observed_removed_stacks=[change(bid),change(bid)]),dict(activation_observed=False),
                dict(command_index=1024),dict(unit_id=2),dict(source_grant_occurrence=1),
                dict(observed_remaining_stacks=2),dict(observed_removed_stacks=[change(999)])):
        with pytest.raises(ValueError):run(events(*path,row|bad),members)
    with pytest.raises(ValueError,match='중복'):run(events(*path,row,receipt(bid,cmd,[change(bid,2,1)])),members)
    with pytest.raises(ValueError,match='활성 원인'):run(events(*path,dict(event='observe_remove',recipient_id=1,buff_id=bid),row),members)
    with pytest.raises(ValueError):run(events(*path,chain(bid,cmd['command_index'],6)),members)
    assert run(events(*path),members)['expected_total']==out['expected_total']==dict(before=0,after=0)


def test_scope():
    assert len(CASES)==65 and len({c.values[0] for c in CASES})==9
    assert sum(c.values[3]['exact_target_buff_id'] is not None for c in CASES)==7


def example():
    return next(c.values for c in CASES if c.values[3]['exact_target_buff_id'] is None and len(c.values[4])==1)


def test_category_multiple_and_exact_bound():
    did,rank,bid,cmd,path=next(c.values for c in CASES if c.values[:2]==(1015,1))
    refs=chain_references(BY_DOLL[did],rank,include_effects=True)
    other=next(r for r in refs['roots'] if r['buff_id']!=bid)
    prefix=[dict(path[0],observed_stacks=4),seed(other)|dict(observed_stacks=4)]
    row=receipt(bid,cmd,[change(bid,after=0),change(other['buff_id'])])
    changes=run(events(*prefix,row),[m(1,did,rank)])['trace'][-1]['buff_changes']
    assert [ch['after']['stacks'] if ch['after'] else 0 for ch in changes]==[0,2]
    with pytest.raises(ValueError):run(events(*prefix,receipt(bid,cmd,[change(bid,after=0),change(other['buff_id'],before=3)])),[m(1,did,rank)])
    # Exact-target reference cannot claim a different active buff.
    did,rank,bid,cmd,path=next(c.values for c in CASES if c.values[3]['exact_target_buff_id'] is not None)
    refs=chain_references(BY_DOLL[did],rank,include_effects=True)
    other=next(r for r in refs['roots'] if (r['auxiliary_skill_id'],r['reference_index'])!=(path[0]['auxiliary_skill_id'],path[0]['reference_index']))
    with pytest.raises(ValueError,match='대상 ID'):
        run(events(*path,seed(other)|dict(observed_stacks=4),receipt(bid,cmd,[change(other['buff_id'])])),[m(1,did,rank)])


@pytest.mark.parametrize('multi',[False,True])
def test_search(multi):
    did,rank,bid,cmd,path=example()
    sid=_rank_catalog()[0][did,rank][0]['skill_id']
    rows=[dict(path[0],observed_stacks=4),receipt(bid,cmd,[change(bid)])]
    args=single(did,rank,sid,rows)
    if multi:
        args['rounds']=[round_plan(args.pop('actions'))];args.pop('action_count')
        out=search_team_rounds(**args)
    else:out=search_team_orders(**args)
    assert out['ranked_orders']==1


@pytest.mark.parametrize('dedicated',[1025,1027])
def test_dedicated_search(dedicated):
    from test_combat_dedicated_followup_observations import scenario,replay
    did,rank,bid,cmd,path=example()
    args,entries=scenario(dedicated,0);args['members'][1]=m(2,did,rank)
    entries[0]['followups']=[dict(path[0],unit_id=2,recipient_id=2,observed_stacks=4),
        dict(receipt(bid,cmd,[change(bid)]),unit_id=2,recipient_id=2,source_recipient_id=2)]
    out=search_team_rounds(**args);state=replay(args,out)
    assert any(b['buff_id']==bid and b['stacks']==2 for row in state['team_active_buffs'] for b in row['active_buffs'])


def test_operand_evidence_is_not_value_resolution(monkeypatch):
    from pathlib import Path
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'tools'))
    from audit_chain_operands import lookup_reference, action_evidence
    indices={'BattleBuffData':{123:{}},'BattleConditionData':{123:{}},'BattleSkillData':{456:{}}}
    assert lookup_reference('#123',indices)==dict(token='#123',matching_tables=['BattleBuffData','BattleConditionData'],value_confirmed=False)
    assert lookup_reference('#999',indices)['matching_tables']==[]
    for token in ('123','#0','#123+1','##123',123):
        assert lookup_reference(token,indices) is None
    tables=indices|{'BattleBuffPerformData':{10:{16:[b'Buff_SecondAp']}}}
    result=action_evidence(10,('0','1','1','456|789'),tables)
    assert result==dict(presentation_hint='Buff_SecondAp',candidate_skill_ids=[456,789],
                        missing_candidate_skill_ids=[789],action_semantics_confirmed=False)
    assert action_evidence(11,('0','1','1',''),tables)['presentation_hint'] is None


def test_list_shape_and_legacy_event_exclusion():
    did,rank,bid,cmd,path=example()
    row=receipt(bid,cmd,[change(bid)])
    for rows in (None,{},[{}],[change(bid,before=True)],[change(bid,after=-1)],
                 [change(bid)|dict(unexpected=True)], [change(i) for i in range(1,66)]):
        with pytest.raises(ValueError):validate_chain_event(row|dict(observed_removed_stacks=rows))
    with pytest.raises(ValueError):validate_chain_event(chain(bid)|dict(observed_removed_stacks=[change(bid)]))
    with pytest.raises(ValueError):validate_chain_event(row|dict(bridge_grant_observed=True))
    # A list receipt is not an alternate entry point for an existing exact fixed removal.
    refs=chain_references(BY_DOLL[did],rank,include_effects=True)
    for b,cmds in refs['commands'].items():
        if b==bid:
            for c in cmds:
                if c['opcode']==6:
                    with pytest.raises(ValueError):run(events(*path,receipt(b,c,[change(b)])),[m(1,did,rank)])
