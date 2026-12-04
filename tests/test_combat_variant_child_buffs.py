"""Explicit one-hop variant child evidence and rank-bound replay/search."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.active_buffs import variant_buff_reference
from gfl2tool.services.doll_combat.skill_graph_catalog import GRAPH_NODES
from test_combat_variant_casts import CASES
from test_combat_variant_buffs import setup, template, REV
from test_combat_buff_search import run as search, snapshot
from test_team_survival import m, run, start
from test_batch_search import no_numbers

CASES_CHILD = [(did,rank,record,base,variant,field,edge,child,tag,j,bid,opcode)
    for did,rank,record,base,variant,*_ in CASES
    for field,edge,t,child,tag in GRAPH_NODES['skill',variant][0]
    if t=='skill' and child!=variant and (field==3 or field==17 and tag==13)
    for f,j,t2,bid,opcode in GRAPH_NODES.get(('skill',child),((),))[0]
    if f==17 and t2=='buff' and opcode in (5,6)]
GRANTS=[c for c in CASES_CHILD if c[-1]==5]
PARAM='did,rank,record,base,variant,field,edge,child,tag,j,bid,opcode'


def child_setup(did,rank,record,base,variant,field,edge,child,tag,j,bid,opcode):
    es,e=setup(did,rank,record,base,variant,j,bid,opcode)
    e.update(source_skill_id=child,child_activation=dict(field=field,edge_index=edge,activation_observed=True))
    return es,e


def grant_for(case):
    return next(c for c in GRANTS if c[:9]==case[:9] and c[10]==case[10])


def test_pinned_child_scope():
    assert len(CASES_CHILD)==24 and len(GRANTS)==23
    assert len({(c[0],*c[4:]) for c in CASES_CHILD})==9
    assert {c[0] for c in CASES_CHILD}=={1015,1023,1036,1051}


@pytest.mark.parametrize(PARAM,CASES_CHILD)
def test_child_reference_and_replay(did,rank,record,base,variant,field,edge,child,tag,j,bid,opcode):
    case=(did,rank,record,base,variant,field,edge,child,tag,j,bid,opcode)
    es,e=child_setup(*case)
    ref=variant_buff_reference(REV,m(1,did,rank),e,opcode)
    assert ref['child_activation']==dict(field=field,edge_index=edge,raw_tag=tag,activation_observed=True)
    assert ref['root_skill_id']==variant and ref['source_skill_id']==child and not ref['automatic_rule_confirmed']
    if opcode==6:
        _,g=child_setup(*grant_for(case));es.append(g);e['occurrence']=7
    es.append(e);original=deepcopy(es)
    out=run(es,[m(1,did,rank)])
    change=out['trace'][-1]['buff_changes'][0]
    if opcode==5:
        assert change['after']['variant_reference']==ref and change['provenance']=='declared_grant'
        with pytest.raises(ValueError,match='중복'):run(es+[dict(e,occurrence=8)],[m(1,did,rank)])
    else:
        assert change['after'] is None and change['removal_reference']['child_activation']==ref['child_activation']
        assert not out['team_active_buffs']
    assert es==original


@pytest.mark.parametrize('multi',[False,True])
@pytest.mark.parametrize(PARAM,CASES_CHILD)
def test_child_search(did,rank,record,base,variant,field,edge,child,tag,j,bid,opcode,multi):
    case=(did,rank,record,base,variant,field,edge,child,tag,j,bid,opcode)
    es,e=child_setup(*case); args=template(es,e,did,rank,base)
    if opcode==6:
        _,g=child_setup(*grant_for(case));args['actions'][0]['events'].insert(-1,no_numbers(g,'replacement','cast_occurrence'))
    original=deepcopy(args);out=search(args,multi)
    assert out['ranked_orders']==1 and args==original
    state=snapshot(out['branches'][0])
    if opcode==5:assert state[77,bid]['variant_reference']['child_activation']['raw_tag']==tag
    else:assert not state
    args['actions'][0]['events'][-1]['command_index']=1024
    assert search(args,multi)['ranked_orders']==0


@pytest.mark.parametrize('bad',['missing','false','integer','field','edge','child','root','extra','wrong_cast','stale_turn','wrong_rank','wrong_buff','no_variant','direct_with_child'])
def test_invalid_child_observation(bad):
    es,e=child_setup(*GRANTS[0]);did,rank,record,base,variant,*_=GRANTS[0]
    if bad=='missing':e.pop('child_activation')
    elif bad=='false':e['child_activation']['activation_observed']=False
    elif bad=='integer':e['child_activation']['activation_observed']=1
    elif bad=='field':e['child_activation']['field']=8
    elif bad=='edge':e['child_activation']['edge_index']=1024
    elif bad=='child':e['source_skill_id']=base
    elif bad=='root':e['skill_id']=base
    elif bad=='extra':e['child_activation']['raw_tag']=1
    elif bad=='wrong_cast':e['cast_occurrence']=2
    elif bad=='stale_turn':es.append(start(6,2));e['occurrence']=7
    elif bad=='wrong_rank':e['replacement']['selection']['rank']=6
    elif bad=='wrong_buff':e['buff_id']=99999999
    elif bad=='no_variant':e.pop('replacement');e.pop('cast_occurrence')
    elif bad=='direct_with_child':e['source_skill_id']=variant
    with pytest.raises(ValueError):run(es+[e],[m(1,did,rank)])


def test_child_dummy_provenance():
    from test_combat_dummy_validation import fixture
    from test_combat_dummy_state_validation import compare,obs
    es,e=child_setup(*GRANTS[0]);did,rank,*_=GRANTS[0]
    result=compare(fixture(es+[e],[m(1,did,rank)]),[obs(6,'buff_present',True)|dict(target_id=77,buff_id=e['buff_id'])])
    assert result['matched_count']==1 and result['reviewed_transition_match_count']==0
    assert result['results'][0]['provenance']=='declared_grant'


def test_child_distinct_recipients_and_refresh():
    es,e=child_setup(*GRANTS[0]);did,rank,*_=GRANTS[0]
    out=run(es+[e,dict(e,occurrence=7,recipient_id=78)],[m(1,did,rank)])
    assert [s['recipient_id'] for s in out['team_active_buffs']]==[77,78]
    # An explicit second cast is needed before reusing the same command and recipient.
    from test_team_resources import receipt
    c=deepcopy(es[2]); c['occurrence']=9
    out=run(es+[e,receipt(7,1,'confirmed_cooldown_set',skill_id=es[2]['receipt']['skill_id'],remaining=0),start(8,2),c,dict(e,occurrence=10,cast_occurrence=9,observed_stacks=2)],[m(1,did,rank)])
    assert out['trace'][-1]['buff_changes'][0]['provenance']=='declared_refresh'


@pytest.mark.parametrize('multi',[False,True])
def test_ksenia_grant_does_not_infer_removal(multi):
    case=next(c for c in GRANTS if c[7]==103605112 and c[10]==310901)
    es,e=child_setup(*case);did,rank,_,base,*_=case
    args=template(es,e,did,rank,base)
    out=search(args,multi)
    assert out['ranked_orders']==1 and (77,310901) in snapshot(out['branches'][0])
    # Only an explicitly supplied removal changes the outcome.
    remove=next(c for c in CASES_CHILD if c[:9]==case[:9] and c[-1]==6)
    _,r=child_setup(*remove)
    args['actions'][0]['events'].append(no_numbers(r,'replacement','cast_occurrence'))
    out=search(args,multi)
    assert out['ranked_orders']==1 and not snapshot(out['branches'][0])
    args['actions'][0]['events'][-2:]=reversed(args['actions'][0]['events'][-2:])
    assert search(args,multi)['ranked_orders']==0


def test_dushevnaya_distinct_children_shared_buff():
    a,b=[c for c in GRANTS if c[:2]==(1023,0) and c[4]==10230511]
    es,e=child_setup(*a);_,f=child_setup(*b)
    f['occurrence']=7
    out=run(es+[e,f],[m(1,1023,0)])
    assert out['trace'][-1]['buff_changes'][0]['provenance']=='declared_refresh'
    assert out['team_active_buffs'][0]['active_buffs'][0]['variant_reference']['source_skill_id']==b[7]


@pytest.mark.parametrize('multi',[False,True])
@pytest.mark.parametrize('bad',['missing','wrong_edge','false'])
def test_search_rejects_unconfirmed_child_template(multi,bad):
    case=GRANTS[0]; es,e=child_setup(*case);did,rank,_,base,*_=case
    args=template(es,e,did,rank,base);event=args['actions'][0]['events'][-1]
    if bad=='missing':event.pop('child_activation')
    elif bad=='wrong_edge':event['child_activation']['edge_index']=1024
    else:event['child_activation']['activation_observed']=False
    with pytest.raises(ValueError):search(args,multi)


def test_mechty_child_movement_scalar_not_damage():
    case=next(c for c in GRANTS if c[0]==1051);es,e=child_setup(*case)
    out=run(es+[e],[m(1,case[0],case[1])]);b=out['team_active_buffs'][0]['active_buffs'][0]
    assert b['name']=='이동 상승II' and b['scalar_subset'][0]['channel']=='movement_tiles'
    assert b['scalar_subset'][0]['value']==2
    baseline=run(es,[m(1,case[0],case[1])]);assert out['expected_total']==baseline['expected_total']
