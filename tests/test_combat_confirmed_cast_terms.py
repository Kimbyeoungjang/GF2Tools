"""Explicit invariant resource terms: scope, provenance and replay parity."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from test_team_survival import m, start, run
from test_team_resources import init, receipt, h
from test_team_readiness import candidate, query, find, reviewed_cases
from test_batch_search import single, round_plan, tick
from test_combat_variant_casts import CASES, replace

SID=10210701


def terms(sid, cost=1, cooldown=2, **kw):
    return dict(skill_id=sid, spent_points=cost, cooldown_on_use=cooldown,
                confirmed_invariant=True) | kw


def enrolled(sid=SID, rules=None, points=4, unit=1, cd=0):
    return dict(init(1,unit,[(sid,cd)],points=points),cast_terms=rules if rules is not None else [terms(sid)])


@pytest.mark.parametrize('did,rank,sid', reviewed_cases())
def test_rank_scoped_confirmed_terms(did,rank,sid):
    spend_all=BY_DOLL[did].SKILL_TERMS.get(sid,(None,))[0]=='spend_all'
    cost=None if spend_all else 1
    es=[enrolled(sid,[terms(sid,cost,2)]),start(2),query(3,1,candidate(sid,None,None))]
    members=[m(1,did,rank)]
    before=deepcopy(es)
    out=run(es,members)
    row=find(out,sid)
    assert row['status']=='receipt_ready'
    assert row['receipt_preview']==candidate(sid,4 if spend_all else 1,2) | {'event':'confirmed_skill_cast'}
    assert row['resource_term_sources']==({'cooldown_on_use':'caller_confirmed_invariant'} if spend_all else
                                          {'spent_points':'caller_confirmed_invariant','cooldown_on_use':'caller_confirmed_invariant'})
    assert not row['source_fields']['cost_confirmed'] and not row['source_fields']['cooldown_confirmed']
    assert out['team_resource_cast_terms'][1]==es[0]['cast_terms']
    assert es==before


@pytest.mark.parametrize('did,rank,record,source,variant,raw_before,raw_after', CASES)
def test_variant_terms_are_independent(did,rank,record,source,variant,raw_before,raw_after):
    replacement=replace(rank,record,source,variant)
    rules=[terms(source,1,2),terms(source,2,3,replacement=replacement)]
    es=[enrolled(source,rules),start(2),query(3,1,candidate(source,None,None)),
        query(4,1,dict(candidate(source,None,None),replacement=replacement))]
    members=[m(1,did,rank)]
    out=run(es,members)
    assert find(out,source,0)['spent_points']==1
    row=find(out,source)
    assert row['status']=='receipt_ready' and row['spent_points']==2 and row['cooldown_on_use']==3
    assert row['receipt_preview']['replacement']==replacement
    es[0]['cast_terms'].pop()
    row=find(run(es,members),source)
    assert row['status']=='unknown' and set(row['missing'])=={'spent_points','cooldown_on_use'}


@pytest.mark.parametrize('field,wrong', [('spent_points',0),('spent_points',2),('cooldown_on_use',0),('cooldown_on_use',3)])
def test_conflicts_block_review_and_direct_cast(field,wrong):
    inputs=candidate(SID,1,2)
    inputs[field]=wrong
    es=[enrolled(),start(2),query(3,1,inputs)]
    row=find(run(es,[m(1,1021)]),SID)
    assert row['status']=='blocked' and field+'_invariant_conflict' in row['blockers']
    assert row['receipt_preview'] is None
    with pytest.raises(ValueError,match='불변'):
        run(es[:2]+[receipt(3,1,'confirmed_skill_cast',**inputs)],[m(1,1021)])


@pytest.mark.parametrize('cost,cd,missing', [(None,2,'spent_points'),(1,None,'cooldown_on_use')])
def test_partial_confirmation(cost,cd,missing):
    es=[enrolled(rules=[terms(SID,cost,cd)]),start(2),query(3,1,candidate(SID,None,None))]
    row=find(run(es,[m(1,1021)]),SID)
    assert row['status']=='unknown' and row['missing']==[missing]


def test_zero_terms_are_not_missing_and_other_requirements_remain_required():
    es=[enrolled(rules=[terms(SID,0,0)],points=0),start(2),query(3,1,candidate(SID,None,None,None)),
        query(4,1,candidate(SID,None,None)),query(5,1,candidate(SID,None,None,False))]
    out=run(es,[m(1,1021)])
    assert find(out,SID,0)['missing']==['other_requirements']
    assert find(out,SID,1)['status']=='receipt_ready'
    assert find(out,SID,1)['spent_points']==find(out,SID,1)['cooldown_on_use']==0
    assert find(out,SID,2)['status']=='blocked'


@pytest.mark.parametrize('bad', [[],[terms(SID,None,None)],[terms(SID,True,2)],[terms(SID,1,False)],
    [terms(SID,-1,2)],[terms(SID,1,1001)],[terms(SID,confirmed_invariant=False)],
    [terms(SID),terms(SID,2,3)],[terms(10010101)],[terms(SID,replacement=None)],
    [dict(skill_id=SID)],'bad',[None],[1]])
def test_invalid_terms(bad):
    with pytest.raises(ValueError):
        run([enrolled(rules=bad)],[m(1,1021)])


def test_spend_all_cannot_have_fixed_cost():
    sid=10650401
    with pytest.raises(ValueError,match='전량 소비'):
        run([enrolled(sid,[terms(sid)])],[m(1,1065)])


def test_unit_isolation_and_no_implicit_initial_cooldown():
    es=[enrolled(),init(2,2,[(SID,0)]),start(3),query(4,1,candidate(SID,None,None)),
        query(5,2,candidate(SID,None,None))]
    out=run(es,[m(1,1021),m(2,1021)])
    assert find(out,SID,0)['status']=='receipt_ready'
    assert find(out,SID)['status']=='unknown'
    es[0]['initial_cooldowns']=[]
    row=find(run(es,[m(1,1021),m(2,1021)]),SID,0)
    assert row['status']=='unknown' and row['missing']==['remaining_cooldown']


def test_search_matches_explicit_receipts_and_reuses_across_turns():
    args=single(1021,0,SID,[dict(event='confirmed_hit',hit=h(1,1,SID)['hit'])])
    args['actions'][0]['candidate'].update(spent_points=1,cooldown_on_use=1)
    implicit=deepcopy(args)
    implicit['events'][0]['cast_terms']=[terms(SID,1,1)]
    implicit['actions'][0]['candidate'].update(spent_points=None,cooldown_on_use=None)
    a,b=search_team_orders(**args),search_team_orders(**implicit)
    assert a['ranked_orders']==b['ranked_orders']==1
    assert a['branches'][0]['modeled_delta']==b['branches'][0]['modeled_delta']
    for item in (args,implicit):
        actions=item.pop('actions'); item.pop('action_count')
        item['rounds']=[round_plan(actions),round_plan(actions,before=[tick(sid=SID)])]
    a,b=search_team_rounds(**args),search_team_rounds(**implicit)
    assert a['ranked_orders']==b['ranked_orders']==1
    assert a['branches'][-1]['modeled_delta']==b['branches'][-1]['modeled_delta']
    assert a['branches'][-1]['snapshot']['resources']==b['branches'][-1]['snapshot']['resources']
    final=run(b['best_replay_events'],implicit['members'])
    assert final['team_resource_states'][1]['remaining_points']==2
    assert all(find(final,SID,i)['resource_term_sources']['spent_points']=='caller_confirmed_invariant' for i in range(2))


from test_combat_dynamic_spend_search import CASES as SPEND_CASES, scenario, multi
from test_combat_resource_variant_outcome import SPRING, variant_stream
from gfl2tool.services.doll_combat.team_resources import COMMAND_GAIN_EVENT


@pytest.mark.parametrize('did,rank,sid',SPEND_CASES)
def test_registered_cooldown_does_not_freeze_spend_all(did,rank,sid):
    args=scenario(did,rank,sid)
    args['events'][0]['cast_terms']=[terms(sid,None,1)]
    args['actions'][0]['candidate']['cooldown_on_use']=None
    out=search_team_rounds(**multi(args,[tick(sid=sid),dict(event='external_gain',unit_id=1,points=5)]))
    assert out['ranked_orders']==1
    assert [r['hit']['selection']['spent_points'] for r in out['best_replay_events'] if r['event']=='confirmed_hit']==[3,5]


@pytest.mark.parametrize('did,rank,sid,amount',SPRING)
def test_resource_only_variant_terms_and_gain(did,rank,sid,amount):
    es=variant_stream(rank,sid)
    replacement=es[2]['receipt']['replacement']
    args=single(did,rank,sid,[dict(event=COMMAND_GAIN_EVENT,command_index=1,activation_observed=True)])
    args['events'][0]=dict(es[0],cast_terms=[terms(sid,2,3),terms(sid,1,1,replacement=replacement)])
    args['actions'][0]['candidate'].update(replacement=replacement,spent_points=None,cooldown_on_use=None)
    out=search_team_rounds(**multi(args,[tick(sid=sid)]))
    assert out['ranked_orders']==1
    final=run(out['best_replay_events'],args['members'])
    assert final['team_resource_states'][1]['remaining_points']==min(6,min(6,2+amount)-1+amount)
    assert all(r['receipt']['event']=='confirmed_variant_skill_cast_gain' for r in final['team_resource_gain_links'].values())


def test_invalid_sibling_does_not_prevent_other_candidate():
    args=single(1021,0,SID,[dict(event='confirmed_hit',hit=h(1,1,SID)['hit'])])
    args['events'][0]['cast_terms']=[terms(SID,1,1)]
    valid=args['actions'][0]
    valid['candidate'].update(spent_points=None,cooldown_on_use=None)
    invalid=deepcopy(valid)
    invalid['id']='conflict'
    invalid['candidate']['spent_points']=2
    args['actions'].append(invalid)
    out=search_team_orders(**args)
    assert out['ranked_orders']==1
    assert {r['status'] for r in out['branches']}=={'replayed','blocked'}
