"""Explicit leap special bases, source chains, and backward-compatible blocking."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.acid_schedule_special import compile_special_schedule
from test_combat_acid_special_schedule_validation import event, setup
from test_combat_acid_resolved_schedule import klukai_plan, fill


def compile_events(events, did=1052, rank=0, equipped=True, sid=None, variants=1):
    sid = sid or (10520401 if did==1052 else 10510101)
    ids = ['current','swap'][:variants]
    replay = dict(actions=[dict(turn=1,action_index=1,doll_id=did,resolved_skill_id=sid,
        nominal_state=dict(mechty_dream_remaining=0))],round_boundaries=[dict(turn=1)],status='legal_under_supplied_rules')
    roster = {did:dict(rank=rank,loadout=dict(other_key_ids=[921052 if did==1052 else 921051] if equipped else []))}
    mapping = [dict(variant_id=v,turn=1,action_index=1,doll_id=did,skill_id=sid,target_id=1,
        hit_source='declared_cast',cast_executed_under_rules=True) for v in ids]
    config = dict(declared_complete=True,variants=[dict(variant_id=v,events=deepcopy(events)) for v in ids])
    return compile_special_schedule(config,{v:replay for v in ids},{v:roster for v in ids},mapping,1)


def tusk_events():
    start = event(1,'tusk_initial',counter=0)
    start['after_action']=0
    return [start,
        event(2,'acid_grant',target_id=1,source_id=1,trigger='own_active_damage',stacks_before=0,stacks_after=1),
        event(3,'acid_tick',target_id=1,action_id=1,attack=1000,stacks_observed=1,raw_operands=None,observed_basis=None),
        event(4,'tusk_counter',source_occurrence=3,counter_after=1),
        event(5,'tusk_cast',child_skill_id=105209081,counter_observed=1,attack='1001',
            candidates=[dict(target_id=i,distance=i) for i in range(1,5)],
            hits=[dict(target_id=i,observed_basis=None) for i in range(1,4)])]


def test_tusk_exact_basis_and_nearest_three():
    r=compile_events(tusk_events(),variants=2)
    assert r['all_bases_available'] and not r['damage_scoring'] and not r['automatic_activation']
    for v in r['variants']:
        assert v['final_tusk_counter']==1
        rows=[h for h in v['rows'] if h['kind']=='tusk_cast']
        assert [h['target_id'] for h in rows]==[1,2,3]
        assert all(h['exact_nominal_basis']=='11011/10' for h in rows)
        assert Fraction(v['exact_known_basis_totals']['1'])==120+Fraction(11011,10)*3


@pytest.mark.parametrize('mode',['no_key','wrong_counter','counter_source','duplicate_counter','far_target','missing_target','unreviewed_child','basic_source','missing_counter','mixed_legacy','actual_input'])
def test_tusk_rejects_invalid_paths(mode):
    es=tusk_events()
    kwargs={}
    if mode=='no_key':
        kwargs['equipped']=False
    elif mode=='wrong_counter':
        es[-1]['receipt']['counter_observed']=2
    elif mode=='counter_source':
        es[-2]['receipt']['source_occurrence']=2
    elif mode=='duplicate_counter':
        es.insert(-1,event(5,'tusk_counter',source_occurrence=3,counter_after=2))
        es[-1]['receipt']['occurrence']=6
    elif mode=='far_target':
        es[-1]['receipt']['hits'][-1]['target_id']=4
    elif mode=='missing_target':
        es[-1]['receipt']['hits'].pop()
    elif mode=='unreviewed_child':
        es[-1]['receipt']['child_skill_id']=105209082
    elif mode=='basic_source':
        kwargs['sid']=10520101
    elif mode=='missing_counter':
        es.pop(-2)
    elif mode=='mixed_legacy':
        es.append(event(6,'tusk',target_id=2,attack=None))
    elif mode=='actual_input':
        es[-1]['receipt']['hits'][0]['observed_basis']=1101
    with pytest.raises(ValueError):
        compile_events(es,**kwargs)


def test_missing_counter_receipt_blocks_completeness():
    r=compile_events(tusk_events()[:3])
    assert not r['all_bases_available']
    assert r['variants'][0]['missing_tusk_counter_sources']==[3]


def grenade_events(stacks=2):
    return [event(i,'mechty_leap_cast',attack_index=i,attack_variant='basic' if i%2 else 'dream_burst',
            sweet_sleep_stacks=stacks,attack='1001',target_ids=[1] if i%2 else [1,2]) for i in range(1,stacks+1)]


@pytest.mark.parametrize('rank',range(7))
def test_grenade_rank_and_alternating_bases(rank):
    stacks=2 if rank<3 else 3
    r=compile_events(grenade_events(stacks),did=1051,rank=rank)
    assert r['all_bases_available']
    rows=r['variants'][0]['rows']
    assert len(rows)==stacks+1 and all(h['exact_nominal_basis']=='13013/10' and not h['runtime_skill_id_confirmed'] for h in rows)


@pytest.mark.parametrize('mode',['no_key','wrong_order','same_variant','wrong_stack','too_many','duplicate_target','basic_multi','mixed_legacy','empty_targets'])
def test_grenade_rejects_invalid_paths(mode):
    es=grenade_events()
    kwargs={}
    if mode=='no_key':
        kwargs['equipped']=False
    elif mode=='wrong_order':
        es[0]['receipt']['attack_index']=2
    elif mode=='same_variant':
        es[-1]['receipt']['attack_variant']='basic'
    elif mode=='wrong_stack':
        es[-1]['receipt']['sweet_sleep_stacks']=1
    elif mode=='too_many':
        es=grenade_events(3)
    elif mode=='duplicate_target':
        es[-1]['receipt']['target_ids']=[1,1]
    elif mode=='basic_multi':
        es[0]['receipt']['target_ids']=[1,2]
    elif mode=='mixed_legacy':
        es.append(event(3,'mechty_leap',target_id=1,attack=None))
    elif mode=='empty_targets':
        es[0]['receipt']['target_ids']=[]
    with pytest.raises(ValueError):
        compile_events(es,did=1051,**kwargs)


def test_missing_grenade_blocks_completeness():
    r=compile_events(grenade_events()[:1],did=1051)
    assert not r['all_bases_available']
    assert r['variants'][0]['missing_grenade_casts']==[(1,1,1)]


def test_legacy_schedule_still_blocks_total_ranking():
    b,s=setup()
    r=klukai_plan(b,s,fill(s,klukai_plan(b,s)['joint_schedule']))
    assert r['joint_evaluation']['status']=='blocked_special_damage_formula'
    assert r['joint_schedule']['special_damage']['combined_nominal_round_totals']


def test_automatic_counter_matches_explicit_receipts():
    manual=compile_events(tusk_events())['variants'][0]
    es=tusk_events()
    es[0]['receipt']['auto_counter']=True
    es.pop(-2)
    auto=compile_events(es)['variants'][0]
    assert auto['complete'] and auto['automatic_tusk_counter_under_declared_rules']
    assert auto['exact_known_basis_totals']==manual['exact_known_basis_totals']
    assert auto['tusk_counter_transitions']==[dict(source_occurrence=3,counter_before=0,counter_after=1,automatic=True)]


def test_automatic_counter_death_and_saturation():
    es=tusk_events()[:3]
    es[0]['receipt'].update(counter=99998,auto_counter=True)
    es.extend([event(4,'toxic_grant',target_id=1,source_id=1,buff_id=340701),
               event(5,'toxic_burst',target_id=1,source_id=1,trigger='death',skill_id=None,attack=1000,
                     candidates=[dict(target_id=1,distance=0),dict(target_id=2,distance=1)],
                     hits=[dict(target_id=2,observed_basis=None)])])
    r=compile_events(es)['variants'][0]
    assert r['complete'] and r['final_tusk_counter']==99999
    assert [c['counter_after'] for c in r['tusk_counter_transitions']]==[99999,99999]


def test_automatic_counter_disallows_duplicate_manual_transition():
    es=tusk_events()
    es[0]['receipt']['auto_counter']=True
    with pytest.raises(ValueError):
        compile_events(es)


def test_grenade_automatic_alternation_after_first_cast():
    es=grenade_events(3)
    for e in es[1:]:
        e['receipt']['attack_variant']='alternate'
    r=compile_events(es,did=1051,rank=3)['variants'][0]
    assert r['complete']
    assert [h['attack_variant'] for h in r['rows']]==['basic','dream_burst','dream_burst','basic']
    es[0]['receipt']['attack_variant']='alternate'
    with pytest.raises(ValueError):
        compile_events(es,did=1051,rank=3)


def test_tusk_provider_death_blocks_cast():
    es=tusk_events()
    es.insert(-1,event(5,'provider_death'))
    es[-1]['receipt']['occurrence']=6
    with pytest.raises(ValueError):
        compile_events(es)
