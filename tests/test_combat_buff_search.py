"""Declared buff transitions in independent search branches, not proc forecasts."""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import pytest
from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from gfl2tool.services.doll_combat.profile import reviewed_cast_skills
from gfl2tool.services.doll_combat.registry import BY_DOLL
from gfl2tool.services.doll_combat.team_resources import DEDICATED
from test_combat_buff_transitions import REPLAYS, batch
from test_buff_damage import event
from test_team_search import action, hit
from test_batch_search import single, round_plan, no_numbers
from test_combat_variant_casts import stream
from test_team_survival import m, start
from test_team_resources import init


def example():
    return json.loads((Path(__file__).resolve().parents[1]/'examples/team_search_SYNTHETIC.json').read_text())


def rounds(args, plans):
    return {k:v for k,v in args.items() if k not in ('actions','action_count')}|dict(rounds=plans)


def snapshot(row):
    return {(r['recipient_id'],b['buff_id']):b for r in row['snapshot']['active_buffs'] for b in r['active_buffs']}


def run(args,multi):
    return search_team_rounds(**rounds(args,[round_plan(args['actions'],args['action_count'])])) if multi else search_team_orders(**args)


def leaves(out,multi):
    if multi:return {tuple(a['action_id'] for a in r['path']):r for r in out['branches'] if len(r['path'])==2}
    return {tuple(r['action_ids']):r for r in out['branches'] if r['leaf']}


@pytest.mark.parametrize('multi',[False,True])
@pytest.mark.parametrize('kind',['observe_remove','observe_stack_delta','confirmed_duration_tick','confirmed_duration_batch'])
def test_action_expiry_order(kind,multi):
    args=example(); grant,attack=args['actions']; original_grant=grant['events'][0]
    original_grant['remaining_confirmed_ticks']=1
    args['events'].append(dict(original_grant,occurrence=4))
    e=dict(event=kind,recipient_id=2,buff_id=310203)
    if kind=='observe_stack_delta':e.update(stacks_before=1,delta=-1)
    elif kind=='confirmed_duration_batch':e=no_numbers(batch(1,(2,310203,1,1)))
    grant['events']=[e]; grant['id']='expire'
    original=deepcopy(args); result=run(args,multi); paths=leaves(result,multi)
    assert args==original and result['ranked_orders']==2
    assert paths['expire','attack']['modeled_delta']['after']==990
    assert paths['attack','expire']['modeled_delta']['after']==Decimal('1138.6')
    assert all(snapshot(r)=={} for r in paths.values())


@pytest.mark.parametrize('multi',[False,True])
def test_apply_grant_or_refresh_from_explicit_final_values(multi):
    args=example(); grant,attack=args['actions']; g=grant['events'][0]
    g.update(event='observe_apply',remaining_confirmed_ticks=3)
    args['members'].append(m(3,1024)); args['events'].insert(2,init(3,3,[(10240401,0)])); args['events'][3]['occurrence']=4
    second=deepcopy(grant);second.update(id='second',unit_id=3);second['events'][0].update(source_unit_id=3,remaining_confirmed_ticks=1)
    args['actions']=[grant,second]; original=deepcopy(args)
    out=run(args,multi);paths=leaves(out,multi)
    assert args==original and out['ranked_orders']==2
    for path,ticks,provider in [(('buff','second'),1,3),(('second','buff'),3,1)]:
        state=snapshot(paths[path])[2,310203]
        assert (state['remaining_confirmed_ticks'],state['source_unit_id'],state['stacks'])==(ticks,provider,1)
    assert len(snapshot(paths['buff','second']))==1


@pytest.mark.parametrize('multi',[False,True])
def test_replacement_affects_next_damage_only(multi):
    a=event(1,1,10410701,1,201103,1)
    b=event(2,4,10240401,0,310203,1,event='observe_replace',replaced_buff_id=201103)
    atk=action('attack',1,0,0,[hit(1,10410101)]); atk['candidate']['skill_id']=10410101
    repl=action('replace',4,0,0,[no_numbers(b)]); repl['candidate']['skill_id']=10240401
    args=example(); args.update(members=[m(1,1041),m(4,1024,0)],events=[init(1,1,[(10410101,0)]),init(2,4,[(10240401,0)]),start(3),dict(a,occurrence=4)],actions=[atk,repl])
    out=run(args,multi);paths=leaves(out,multi)
    assert out['ranked_orders']==2
    assert paths['replace','attack']['modeled_delta']['after']>paths['attack','replace']['modeled_delta']['after']
    assert all(set(snapshot(r))=={(1,310203)} for r in paths.values())


CASES=[x for x in REPLAYS if x[0] not in DEDICATED and x[2] in reviewed_cast_skills(BY_DOLL[x[0]])]
@pytest.mark.parametrize('did,rank,sid,source,j,b,grant,grant_source,grant_j',CASES)
@pytest.mark.parametrize('multi',[False,True])
def test_rank_bound_removal_in_search(did,rank,sid,source,j,b,grant,grant_source,grant_j,multi):
    a=event(3,1,grant,grant_j,b,7,source_skill_id=grant_source)
    remove=dict(event='observe_skill_remove',source_unit_id=1,recipient_id=7,buff_id=b,skill_id=sid,source_skill_id=source,command_index=j)
    args=single(did,rank,sid,[remove],extra=[a])
    if BY_DOLL[did].SKILL_TERMS.get(sid,(None,))[0]=='spend_all':args['actions'][0]['candidate']['spent_points']=None
    original=deepcopy(args)
    out=run(args,multi); assert args==original and out['ranked_orders']==1
    assert snapshot(out['branches'][0])=={}
    args['actions'][0]['events'][0]['command_index']=1024
    bad=run(args,multi);assert bad['ranked_orders']==0 and bad['branches'][0]['status']=='invalid_branch'


def test_boundary_batch_prunes_only_inconsistent_branch_and_replays():
    args=example(); grant,attack=args['actions']; grant['events'][0]['remaining_confirmed_ticks']=2
    alt=deepcopy(grant);alt.update(id='short');alt['events'][0]['remaining_confirmed_ticks']=1
    cfg=rounds(args,[round_plan([grant,alt]),round_plan([attack],before=[no_numbers(batch(1,(2,310203,2,2)))])])
    original=deepcopy(cfg);out=search_team_rounds(**cfg)
    assert cfg==original and out['declared_orders']==2 and out['ranked_orders']==1
    assert any('boundary_error' in r for r in out['branches'])
    assert out['best_orders'][0][0]['action_id']=='buff'
    witness=replay_team_sequence(**{k:v for k,v in cfg.items() if k not in ('rounds','events')},events=out['best_replay_events'])
    assert witness['team_active_buffs']==[] and witness['expected_total']['after']==990


@pytest.mark.parametrize('reverse',[False,True])
@pytest.mark.parametrize('kind',['buff_tick','buff_tick_if_active','confirmed_duration_batch'])
def test_boundary_duplicate_across_event_types(reverse,kind):
    args=example(); grant,attack=args['actions']; b=no_numbers(batch(1,(2,310203,2,1)))
    other=dict(event=kind,recipient_id=2,buff_id=310203) if kind!='confirmed_duration_batch' else deepcopy(b)
    items=[b,other];items=items[::-1] if reverse else items
    with pytest.raises(ValueError,match='중복'):search_team_rounds(**rounds(args,[round_plan([grant]),round_plan([attack],before=items)]))


@pytest.mark.parametrize('change',[dict(source_unit_id=2),dict(skill_id=10210701),dict(occurrence=5)])
def test_wrong_link_rejected_before_search(change):
    args=example(); args['actions'][0]['events'][0].update(event='observe_apply',**change)
    with pytest.raises(ValueError):search_team_orders(**args)


def test_variant_cannot_inherit_base_buff_command():
    es=stream(); args=single(1001,0,10010501,[dict(event='confirmed_hit',hit=es[3]['hit']),dict(event='team_resource_cast_hits')]);args['actions'][0]['candidate']['replacement']=es[2]['receipt']['replacement']
    args['actions'][0]['events'].append(no_numbers(event(1,1,10010501,0,80000003,1)))
    with pytest.raises(ValueError):search_team_orders(**args)


def test_apply_direct_and_dummy_preserves_declared_provenance():
    from test_combat_dummy_validation import fixture
    from test_combat_dummy_state_validation import compare, obs
    a=event(2,1,10240401,0,310203,1,event='observe_apply',remaining_confirmed_ticks=3)
    b=dict(a,occurrence=3,remaining_confirmed_ticks=1)
    es=[start(),a,b]
    args=fixture(es,[m(1,1024)])
    out=compare(args,[obs(2,'buff_remaining_ticks',3)|dict(target_id=1,buff_id=310203),obs(3,'buff_remaining_ticks',1)|dict(target_id=1,buff_id=310203)])
    assert out['matched_count']==2 and out['reviewed_transition_match_count']==0
    assert [r['provenance'] for r in out['results']]==['declared_grant','declared_refresh']


def test_multi_recipient_boundary_batch_and_optional_tick():
    args=example(); grant,attack=args['actions']; g=grant['events'][0]
    grant['events'] += [dict(g,recipient_id=1,remaining_confirmed_ticks=1),dict(g,recipient_id=3,remaining_confirmed_ticks=1)]
    cfg=rounds(args,[round_plan([grant]),round_plan([attack],before=[no_numbers(batch(1,(1,310203,1,1),(2,310203,2,1))),dict(event='buff_tick_if_active',recipient_id=3,buff_id=310203)])])
    out=search_team_rounds(**cfg)
    assert out['ranked_orders']==1
    assert set(snapshot(out['branches'][-1]))=={(2,310203)}
    assert snapshot(out['branches'][-1])[2,310203]['remaining_confirmed_ticks']==1
    assert out['branches'][-1]['modeled_delta']['after']==Decimal('1138.6')


@pytest.mark.parametrize('ticks',[None,1,3])
def test_boundary_batch_does_not_guess_previous_duration(ticks):
    args=example(); grant,attack=args['actions']; grant['events'][0]['remaining_confirmed_ticks']=ticks
    cfg=rounds(args,[round_plan([grant]),round_plan([attack],before=[no_numbers(batch(1,(2,310203,2,1)))])])
    out=search_team_rounds(**cfg)
    assert out['ranked_orders']==0 and 'boundary_error' in out['branches'][0]
