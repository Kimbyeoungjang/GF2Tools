"""Actual variant commands, explicit state receipts, never proc inference."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.active_buffs import variant_buff_reference, replay_team_buffs
from gfl2tool.services.doll_combat.skill_graph_catalog import GRAPH_NODES
from gfl2tool.services.doll_combat.team_search import search_team_orders
from test_combat_variant_casts import CASES, stream
from test_combat_buff_search import run as search, snapshot
from test_team_survival import m, run, start
from test_batch_search import single, no_numbers
from test_buff_damage import event
from test_team_resources import cast

REV='1216453'
COMMANDS=[(did,rank,record,source,variant,j,bid,opcode)
          for did,rank,record,source,variant,*_ in CASES
          for f,j,t,bid,opcode in GRAPH_NODES['skill',variant][0]
          if f==17 and t=='buff' and opcode in (5,6)]
GRANTS=[c for c in COMMANDS if c[-1]==5]
REMOVALS=[c for c in COMMANDS if c[-1]==6]


def setup(did,rank,record,source,variant,j,bid,opcode=5):
    es=stream(did,rank,record,source,variant)
    e=dict(event='observe_apply' if opcode==5 else 'observe_skill_remove', occurrence=6,
           source_unit_id=1,skill_id=variant,source_skill_id=variant,command_index=j,
           recipient_id=77,buff_id=bid,replacement=deepcopy(es[2]['receipt']['replacement']),cast_occurrence=3)
    if opcode==5:e.update(observed_stacks=1,remaining_confirmed_ticks=2)
    return es,e


def template(es,e,did,rank,source):
    args=single(did,rank,source,[dict(event='confirmed_hit',hit=es[3]['hit']),dict(event='team_resource_cast_hits'),no_numbers(e,'replacement','cast_occurrence')])
    args['actions'][0]['candidate']['replacement']=es[2]['receipt']['replacement']
    return args


@pytest.mark.parametrize('did,rank,record,source,variant,j,bid,opcode',COMMANDS)
def test_direct_reference(did,rank,record,source,variant,j,bid,opcode):
    es,e=setup(did,rank,record,source,variant,j,bid,opcode)
    r=variant_buff_reference(REV,m(1,did,rank),e,opcode)
    assert r==dict(root_skill_id=variant,source_skill_id=variant,command_index=j,buff_id=bid,opcode=opcode,replaced_skill_id=source,replacement_record_id=record,cast_occurrence=3,automatic_rule_confirmed=False)
    with pytest.raises(ValueError):variant_buff_reference(REV,m(1,did,rank),e,11-opcode)


@pytest.mark.parametrize('did,rank,record,source,variant,j,bid,opcode',GRANTS)
def test_grant_replay(did,rank,record,source,variant,j,bid,opcode):
    es,e=setup(did,rank,record,source,variant,j,bid,opcode)
    es.append(e); original=deepcopy(es)
    out=run(es,[m(1,did,rank)])
    b=out['team_active_buffs'][0]['active_buffs'][0]
    assert b['buff_id']==bid and b['root_skill_id']==variant and b['variant_reference']['cast_occurrence']==3
    assert out['trace'][-1]['buff_changes'][0]['provenance']=='declared_grant' and es==original
    with pytest.raises(ValueError,match='중복'):run(es+[dict(e,occurrence=7)],[m(1,did,rank)])


@pytest.mark.parametrize('multi',[False,True])
@pytest.mark.parametrize('did,rank,record,source,variant,j,bid,opcode',GRANTS)
def test_grant_search(did,rank,record,source,variant,j,bid,opcode,multi):
    es,e=setup(did,rank,record,source,variant,j,bid,opcode)
    args=template(es,e,did,rank,source); original=deepcopy(args)
    out=search(args,multi)
    assert args==original and out['ranked_orders']==1
    assert snapshot(out['branches'][0])[77,bid]['variant_reference']['root_skill_id']==variant
    args['actions'][0]['events'][-1]['command_index']=1024
    assert search(args,multi)['ranked_orders']==0


@pytest.mark.parametrize('multi',[False,True])
@pytest.mark.parametrize('did,rank,record,source,variant,j,bid,opcode',REMOVALS)
def test_removal_search(did,rank,record,source,variant,j,bid,opcode,multi):
    es,e=setup(did,rank,record,source,variant,j,bid,opcode)
    args=template(es,e,did,rank,source)
    grants=[c for c in GRANTS if c[:5]==(did,rank,record,source,variant) and c[6]==bid]
    if grants:
        _,g=setup(*grants[0]); args['actions'][0]['events'].insert(-1,no_numbers(g,'replacement','cast_occurrence'))
        out=search(args,multi); assert out['ranked_orders']==1 and not snapshot(out['branches'][0])
    else:
        # No reviewed direct grant for this variant; do not invent active state.
        assert search(args,multi)['ranked_orders']==0


@pytest.mark.parametrize('bad',['no_cast','wrong_cast','wrong_root','wrong_source','wrong_index','wrong_buff','wrong_record','wrong_rank','wrong_unit','later_turn','missing_field','base_inheritance','ordinary_cast'])
def test_variant_link_rejects_invalid_input(bad):
    es,e=setup(*GRANTS[0]); did,rank,record,source,variant,*_=GRANTS[0]
    members=[m(1,did,rank)]
    if bad=='no_cast':es=es[:2]
    elif bad=='wrong_cast':e['cast_occurrence']=2
    elif bad=='wrong_root':e['skill_id']=source
    elif bad=='wrong_source':e['source_skill_id']=source
    elif bad=='wrong_index':e['command_index']=1024
    elif bad=='wrong_buff':e['buff_id']=99999999
    elif bad=='wrong_record':e['replacement']['selection']['replacement_record_id']=1
    elif bad=='wrong_rank':e['replacement']['selection']['rank']=6
    elif bad=='wrong_unit':e['source_unit_id']=2
    elif bad=='later_turn':es.append(start(6,2));e['occurrence']=7
    elif bad=='missing_field':e.pop('replacement')
    elif bad=='base_inheritance':
        e=event(6,1,source,0,80000003,77)
    elif bad=='ordinary_cast':es=es[:3];es[2]['receipt'].pop('replacement')
    with pytest.raises(ValueError):run(es+[e],members)


def test_variant_dummy_preserves_declared_provenance():
    from test_combat_dummy_validation import fixture
    from test_combat_dummy_state_validation import compare,obs
    es,e=setup(*GRANTS[0]); did,rank,*_=GRANTS[0]
    args=fixture(es+[e],[m(1,did,rank)])
    out=compare(args,[obs(6,'buff_present',True)|dict(target_id=77,buff_id=e['buff_id'])])
    assert out['matched_count']==1 and out['reviewed_transition_match_count']==0
    assert out['results'][0]['provenance']=='declared_grant'


def littara_example():
    from test_team_resources import init
    from test_team_search import action,hit
    case=next(c for c in GRANTS if c[4]==10380511 and c[6]==261102)
    did,rank,record,source,variant,*_=case
    es,e=setup(*case); e['recipient_id']=99
    args=template(es,e,did,rank,source)
    args['members'].append(m(2,1021)); args['events'].insert(1,init(2,2,[(10210701,0)])); args['events'][-1]['occurrence']=3
    args['actions'][0]['id']='littara'; args['actions'].append(action('attack',2,1,4,[hit(2,10210701)]));args['action_count']=2
    return args


@pytest.mark.parametrize('multi',[False,True])
def test_variant_debuff_damage_order(multi):
    from test_combat_buff_search import leaves
    args=littara_example(); out=search(args,multi); paths=leaves(out,multi)
    assert out['ranked_orders']==2
    # The second unit's 900 raw attack sees +10% incoming damage only after the grant.
    assert paths['littara','attack']['modeled_delta']['after']-paths['attack','littara']['modeled_delta']['after']==99
    assert all(snapshot(r)[99,261102]['variant_reference']['root_skill_id']==10380511 for r in paths.values())


def test_variant_multitarget_refresh_and_expiry():
    es,e=setup(*GRANTS[0]); did,rank,record,source,variant,*_=GRANTS[0]
    # Different recipients for the same command are independent.
    es.extend([e,dict(e,occurrence=7,recipient_id=78),start(8,2)])
    # Resource slot becomes ready after an explicit cooldown observation.
    from test_team_resources import receipt
    es.append(receipt(9,1,'confirmed_cooldown_set',skill_id=source,remaining=0))
    c=deepcopy(es[2]);c['occurrence']=10;es.append(c)
    es.append(dict(e,occurrence=11,cast_occurrence=10,remaining_confirmed_ticks=1))
    es.append(dict(event='confirmed_duration_tick',occurrence=12,recipient_id=77,buff_id=e['buff_id']))
    out=run(es,[m(1,did,rank)])
    assert [r['recipient_id'] for r in out['team_active_buffs']]==[78]
    assert out['trace'][-2]['buff_changes'][0]['provenance']=='declared_refresh'


def test_variant_rejects_stale_cast_after_new_cast():
    es,e=setup(*GRANTS[0]); did,rank,record,source,variant,*_=GRANTS[0]
    from test_team_resources import receipt
    es.append(receipt(6,1,'confirmed_cooldown_set',skill_id=source,remaining=0))
    c=deepcopy(es[2]);c['occurrence']=7;es.append(c)
    with pytest.raises(ValueError,match='직전 교체 시전'):run(es+[dict(e,occurrence=8)],[m(1,did,rank)])
