"""Confirmed resource-only replacements and rank-specific cooldown command receipts."""
from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.profile import doll_combat_profile
from gfl2tool.services.doll_combat.team_search import search_team_orders
from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
from gfl2tool.services.doll_combat.team_resources import COMMAND_GAIN_EVENT
from test_team_survival import e, m, start, run
from test_team_resources import init, cast, receipt, skill_cases
from test_batch_search import single, round_plan, tick
from test_combat_variant_casts import replace

SPRING = [(did,rank,sid,rule[1]) for did,rank,sid,rule in skill_cases('SKILL_GAINS')
          if did==1047 and sid in (10470401,10470402,10470403)]
COOLDOWNS = [(did,rank,sid,rule) for did,rank,sid,rule in skill_cases('SKILL_OUTCOMES') if did in (1048,1061)]


def variant_stream(rank,sid,points=3,cap=6):
    c=cast(3,1,sid,spent=1,cooldown=1)
    c['receipt']['replacement']=replace(rank,104704,sid,sid+10)
    g=e(4,COMMAND_GAIN_EVENT,unit_id=1,cast_occurrence=3,command_index=1,activation_observed=True)
    return [init(1,1,[(sid,0)],points=points,cap=cap),start(2),c,g]


@pytest.mark.parametrize('did,rank,sid,amount',SPRING)
@pytest.mark.parametrize('points,cap',[(1,6),(5,6),(6,9)])
def test_springfield_variant_gain(did,rank,sid,amount,points,cap):
    es=variant_stream(rank,sid,points,cap)
    original=deepcopy(es)
    out=run(es,[m(1,did,rank)])
    state=out['team_resource_states'][1]
    assert state['remaining_points']==min(cap,points-1+amount)
    assert state['wasted_gain']==max(0,points-1+amount-cap)
    assert out['expected_total']==dict(before=0,after=0)
    assert out['hits']==[] and es==original
    assert state['cooldowns']==[dict(skill_id=sid,remaining=1)]
    link=out['team_resource_gain_links'][3]
    assert link['derived_evidence']['actual_skill_id']==sid+10
    assert link['receipt']['event']=='confirmed_variant_skill_cast_gain'
    assert link['automatic_game_activation_confirmed'] is False
    assert link['resource_only'] is True and link['complete_skill_damage_confirmed'] is False
    profile=doll_combat_profile(revision='1216453',doll_id=did,rank=rank)
    assert [r for row in profile['skill_replacement_references'] for r in row['resource_only_gain_references']]==[
        dict(source_skill_id=sid,actual_skill_id=sid+10,field=17,command_index=1,nominal_gain=amount)]


@pytest.mark.parametrize('did,rank,sid,amount',SPRING)
@pytest.mark.parametrize('multi',[False,True])
def test_springfield_variant_search(did,rank,sid,amount,multi):
    es=variant_stream(rank,sid,points=3)
    args=single(did,rank,sid,[dict(event=COMMAND_GAIN_EVENT,command_index=1,activation_observed=True)])
    args['events'][0]=es[0]
    args['actions'][0]['candidate']['replacement']=es[2]['receipt']['replacement']
    if multi:
        actions=args.pop('actions');args.pop('action_count')
        args['rounds']=[round_plan(actions),round_plan(actions,before=[tick(sid=sid)])]
        out=search_team_rounds(**args)
        assert out['ranked_orders']==1
        row=out['branches'][-1]['snapshot']
        assert row['resources'][1]['points']==min(6,min(6,2+amount)-1+amount)
        assert len(row['derived_resource_gain_links'])==2
    else:
        out=search_team_orders(**args)
        assert out['ranked_orders']==1
        row=out['branches'][0]['snapshot']
        assert row['resource_states'][1]['remaining_points']==min(6,2+amount)
    assert all(link['derived_evidence']['actual_skill_id']==sid+10 for link in row['derived_resource_gain_links'].values())


@pytest.mark.parametrize('bad',['wrong_rank','wrong_variant','wrong_record','unconfirmed','wrong_command','not_observed','extra_recipient','duplicate','inherited_before','inherited_after','later_turn','no_replacement'])
def test_variant_invalid(bad):
    es=variant_stream(2,10470402)
    sel=es[2]['receipt']['replacement']['selection']
    if bad=='wrong_rank':sel['rank']=1
    elif bad=='wrong_variant':sel['skill_id']=10470411
    elif bad=='wrong_record':sel['replacement_record_id']=104707
    elif bad=='unconfirmed':sel['replacement_confirmed']=False
    elif bad=='wrong_command':es[-1]['command_index']=2
    elif bad=='not_observed':es[-1]['activation_observed']=False
    elif bad=='extra_recipient':es[-1]['confirmed_recipient_equivalence']=True
    elif bad=='duplicate':es.append(dict(es[-1],occurrence=5))
    elif bad=='later_turn':es.insert(-1,start(4,2));es[-1]['occurrence']=5
    elif bad=='no_replacement':
        es[2]['receipt'].pop('replacement')
        # A variant-only standalone receipt cannot be used on a base cast.
        es[-1]=receipt(4,1,'confirmed_variant_skill_cast_gain',skill_id=10470402,cast_occurrence=3,actual_skill_id=10470412,command_index=1)
    else:
        inherited=receipt(4 if bad=='inherited_before' else 5,1,'confirmed_skill_cast_gain',skill_id=10470402,cast_occurrence=3)
        if bad=='inherited_before':es.insert(-1,inherited);es[-1]['occurrence']=5
        else:es.append(inherited)
    with pytest.raises(ValueError):run(es,[m(1,1047,2)])


def cooldown_case(did,rank,sid):
    p=doll_combat_profile(revision='1216453',doll_id=did,rank=rank)
    s=next(row for row in p['skills'] if row['skill_id']==sid)
    ref=s['skill_outcome_command_reference']
    return s['skill_outcome_rule'],dict(source_buff_id=ref['buff_id'],command_indices=ref['command_indices'])


@pytest.mark.parametrize('did,rank,sid,rule',COOLDOWNS)
@pytest.mark.parametrize('cd',[0,1,4])
def test_cooldown_observed_commands(did,rank,sid,rule,cd):
    reviewed,commands=cooldown_case(did,rank,sid)
    targets=reviewed['target_skill_ids']
    es=[init(1,1,[(sid,0)]+[(s,cd) for s in targets]),start(2),cast(3,1,sid),
        receipt(4,1,'confirmed_skill_outcome',skill_id=sid,cast_occurrence=3,evidence=True,**commands)]
    out=run(es,[m(1,did,rank)])
    state=out['team_resource_states'][1]
    expected=0 if reviewed['operation']=='reset' else max(0,cd-1)
    assert {r['skill_id']:r['remaining'] for r in state['cooldowns']}=={sid:4,**dict.fromkeys(targets,expected)}
    assert state['remaining_points']==3
    assert state['events'][-1]['skill_receipt']['command_reference']==dict(field=30,buff_id=commands['source_buff_id'],command_indices=commands['command_indices'],activation_observed=True)


@pytest.mark.parametrize('did,rank,sid,rule',COOLDOWNS)
@pytest.mark.parametrize('multi',[False,True])
def test_cooldown_command_search(did,rank,sid,rule,multi):
    reviewed,commands=cooldown_case(did,rank,sid)
    targets=reviewed['target_skill_ids']
    tail=[dict(event='team_resource_cast_outcome',evidence=True,**commands)]
    args=single(did,rank,sid,tail)
    args['events'][0]=init(1,1,[(sid,0)]+[(s,1 if reviewed['operation']=='reduce' else 4) for s in targets],points=4)
    if multi:
        actions=args.pop('actions');args.pop('action_count')
        next_action=deepcopy(actions[0]);next_action['id']='next';next_action['candidate']['skill_id']=targets[0];next_action['events']=[]
        # Qiuhua's spend-all skill must consume the entire remaining gauge.
        if did==1048:
            next_action['candidate']['spent_points']=3
            args['rounds']=[round_plan(actions),round_plan([next_action])]
        else:
            # Balthilde's other skills do not yet have reviewed cast semantics.
            # Verify persistence across a later cast of the reviewed skill.
            next_action['candidate']['skill_id']=sid
            args['rounds']=[round_plan(actions),round_plan([next_action],before=[tick(sid=sid)])]
        out=search_team_rounds(**args)
        assert out['ranked_orders']==1
        state=out['branches'][-1]['snapshot']['resources'][1]
        assert state['points']==(0 if did==1048 else 2)
        if did==1061:
            assert all(r['remaining']==0 for r in state['cooldowns'] if r['skill_id'] in targets)
    else:
        out=search_team_orders(**args)
        assert out['ranked_orders']==1
        state=out['branches'][0]['snapshot']['resource_states'][1]
        assert all(r['remaining']==0 for r in state['cooldowns'] if r['skill_id'] in targets)


@pytest.mark.parametrize('bad',['missing_source','missing_indices','wrong_buff','partial','duplicate','reverse','bool_index','false_evidence','duplicate_outcome','stale'])
def test_cooldown_invalid(bad):
    sid=10610402
    reviewed,commands=cooldown_case(1061,6,sid)
    es=[init(1,1,[(sid,0)]+[(s,4) for s in reviewed['target_skill_ids']]),start(2),cast(3,1,sid),
        receipt(4,1,'confirmed_skill_outcome',skill_id=sid,cast_occurrence=3,evidence=True,**commands)]
    r=es[-1]['receipt']
    if bad=='missing_source':r.pop('source_buff_id')
    elif bad=='missing_indices':r.pop('command_indices')
    elif bad=='wrong_buff':r['source_buff_id']=106104014
    elif bad=='partial':r['command_indices']=[0]
    elif bad=='duplicate':r['command_indices']=[0,0]
    elif bad=='reverse':r['command_indices']=[1,0]
    elif bad=='bool_index':r['command_indices']=[False,True]
    elif bad=='false_evidence':r['evidence']=False
    elif bad=='duplicate_outcome':es.append(dict(es[-1],occurrence=5))
    else:es.insert(-1,start(4,2));es[-1]['occurrence']=5
    with pytest.raises(ValueError):run(es,[m(1,1061,6)])


def test_variant_dummy_checkpoint():
    from test_combat_dummy_validation import fixture
    from test_combat_dummy_state_validation import compare, obs
    out=compare(fixture(variant_stream(0,10470401),[m(1,1047)]),[obs(4,'points',4)])
    assert out['reviewed_transition_match_count']==1


def test_variant_template_cannot_silently_skip_receipt_or_add_attack():
    args=single(1047,0,10470401,[])
    args['actions'][0]['candidate']['replacement']=replace(0,104704,10470401,10470411)
    with pytest.raises(ValueError):search_team_orders(**args)
    args['actions'][0]['events']=[dict(event=COMMAND_GAIN_EVENT,command_index=1,activation_observed=True),dict(event='team_resource_cast_hits')]
    with pytest.raises(ValueError):search_team_orders(**args)
