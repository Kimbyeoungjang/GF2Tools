"""Exhaustive action domains, interleavings and observed death lineage."""
from copy import deepcopy
from itertools import permutations

import pytest

from gfl2tool.services.doll_combat.acid_action_search import enumerate_action_candidates, _orders
from gfl2tool.services.doll_combat.acid_joint_schedule import _compile_casts
from test_combat_acid_joint_schedule import plan, prepared
from test_combat_acid_schedule_state import schedule
from test_combat_acid_schedule_nominal import unit, rules
from test_combat_acid_resolved_schedule import expanded_fact
from test_combat_acid_vitals import direct, report, target, state, hit
from test_owned_weapons import inventory


def act(did, pos=1, kind='primary', targets=(1,)):
    return dict(doll_id=did,skill_position=pos,kind=kind,target_ids=list(targets))


def config(**kwargs):
    return dict(dict(variant_id='current',domains=[],permute_turns=[],extra_skill_rules=[]),**kwargs)


def alternative(turn=1, index=1, pos=1, fact=None, targets=(1,)):
    return dict(turn=turn,action_index=index,alternatives=[dict(skill_position=pos,target_ids=list(targets),fact=fact)])


def search_fixture():
    b,_=inventory(); s=schedule()
    s['action_search']=config(domains=[alternative(),alternative(turn=2)])
    s['action_search']['extra_skill_rules']=[dict(doll_id=1051,skills=unit(1051,[10510101])['skills'])]
    return b,s


def test_joint_search_all_candidates_and_token():
    b,s=search_fixture()
    original=deepcopy(s)
    result=plan(b,s)['joint_schedule']
    p=result['action_search']
    assert p['candidate_count']==p['legal_count']==4 and not p['damage_ranked']
    assert [r['final_state']['1051']['points'] for r in p['candidates']]==[1,3,3,5]
    assert set(p['candidates'][-1]['final_state']['1051']['cooldowns'])=={'10510101','10510501'}
    assert s==original
    del s['action_search']
    assert plan(b,s)['joint_schedule']['schedule_token']==result['schedule_token']
    cases=prepared(b,s)
    s['action_search']=original['action_search']
    assert plan(b,s,cases)['joint_evaluation']['status']=='evaluated_research_models'


def test_unused_skill_cooldown_kept_across_turns():
    b,s=search_fixture()
    s['state_models'][0]['units'][0]['skills'][0]['initial_cooldown']=2
    p=plan(b,s)['joint_schedule']['action_search']
    assert p['legal_count']==1
    assert p['candidates'][2]['blocked_action']['turn']==2
    assert p['candidates'][2]['blocked_action']['reasons']==['cooldown_active']
    assert p['candidates'][-1]['status']=='legal_under_supplied_rules'


def test_interleave_against_brute_force():
    actions=[act(1051),act(1052),act(1051,kind='extra'),act(1021),act(1052,kind='extra')]
    expected=[p for p in permutations(range(5)) if p.index(0)<p.index(2) and p.index(1)<p.index(4)]
    assert _orders(actions,True)==expected and len(expected)==30
    assert _orders(actions,False)==[tuple(range(5))]


def test_cross_doll_order_changes_cooldown_and_rebinds_facts():
    roster={1051:dict(rank=0,skills=[dict(position=3,skill_id=10510501)]),
            1052:dict(rank=0,skills=[dict(position=4,skill_id=10520401)])}
    rounds=[[act(1052,4,targets=(2,)),act(1051,3,targets=(1,))]]
    m=dict(variant_id='current',units=[unit(1051,[10510501]),unit(1052,[10520401],cooldown=1)],effects=[],
           nominal=rules(klukai_counter=2,facts=[expanded_fact(1,targets=(2,)),expanded_fact(2,targets=(1,))]))
    p=enumerate_action_candidates(config(permute_turns=[1]),rounds,m,roster,True,_compile_casts)
    assert p['candidate_count']==2 and p['legal_count']==1
    assert p['candidates'][0]['blocked_action']['reasons']==['cooldown_active']
    assert [x['original_index'] for x in p['candidates'][1]['action_origins']]==[2,1]


@pytest.mark.parametrize('change',[
    lambda c:c['domains'].append(deepcopy(c['domains'][0])),
    lambda c:c['domains'][0]['alternatives'][0].update(skill_position=3,target_ids=[1,2]),
    lambda c:c['domains'][0]['alternatives'][0].update(skill_position=99),
    lambda c:c['domains'][0]['alternatives'][0].update(fact={}),
    lambda c:c['extra_skill_rules'].clear(),
    lambda c:c['extra_skill_rules'][0]['skills'].append(deepcopy(c['extra_skill_rules'][0]['skills'][0])),
    lambda c:c.update(permute_turns=[1,1]),
    lambda c:c.update(variant_id='missing'),
])
def test_reject_invalid_search(change):
    b,s=search_fixture(); change(s['action_search'])
    with pytest.raises(ValueError): plan(b,s)


def test_search_rejects_excessive_interleavings():
    with pytest.raises(ValueError,match='256'):
        _orders([act(i) for i in range(7)],True)


def test_search_rejects_excessive_product():
    b,s=search_fixture()
    s['rounds']=[deepcopy(s['rounds'][0]) for _ in range(9)]
    s['action_search']['domains']=[alternative(turn=t) for t in range(1,10)]
    with pytest.raises(ValueError,match='256'): plan(b,s)


def test_after_action_effect_rejected():
    b,s=search_fixture()
    s['state_models'][0]['effects']=[dict(turn=1,after_action=1,source_id=1,doll_id=1051,point_gain=1,cooldown_reductions=[],extra_grants=0)]
    with pytest.raises(ValueError,match='행동 종료'): plan(b,s)


def test_observed_two_generation_death_chain():
    a=direct()
    special=dict(variants=[dict(variant_id='current',rows=[
        dict(turn=1,after_action=1,occurrence=4,target_id=2,kind='toxic_burst'),
        dict(turn=1,after_action=1,occurrence=5,target_id=3,kind='toxic_burst')],signature=[
        dict(turn=1,after_action=1,receipt=dict(event='toxic_burst',trigger='death',occurrence=i,target_id=t)) for i,t in [(4,1),(5,2)]])])
    receipts=[hit(a,state(100),state(0),100),dict(kind='death',occurrence=4,target_id=1),
        hit(dict(kind='special',occurrence=4,target_id=2),state(100),state(0),100),
        dict(kind='death',occurrence=5,target_id=2),hit(dict(kind='special',occurrence=5,target_id=3),state(100),state(0),100)]
    p=report([a],[target(i) for i in (1,2,3)],receipts,special)
    assert p['complete']
    assert [d['parent_death_id'] for d in p['observed_deaths']]==[None,1,2]
    assert [d['linked_death_burst_occurrence'] for d in p['observed_deaths']]==[4,5,None]
    assert p['unlinked_death_ids']==[3] and not p['death_burst_eligibility_inferred']


def test_external_death_is_not_assigned_to_direct_hit():
    a=direct(tid=2)
    receipts=[dict(kind='external',before_index=1,target_id=1,reason='external_damage',before=state(100),after=state(0)),hit(a,state(100),state(90),10)]
    p=report([a],[target(1),target(2)],receipts)
    assert p['observed_deaths'][0]['cause']['kind']=='external'
    assert p['unlinked_death_ids']==[1]


def test_exact_candidate_budget():
    b,s=search_fixture()
    s['rounds']=[deepcopy(s['rounds'][0]) for _ in range(8)]
    s['action_search']['domains']=[alternative(turn=t) for t in range(1,9)]
    p=plan(b,s)['joint_schedule']['action_search']
    assert p['candidate_count']==256 and len(p['candidates'])==256
    assert p['candidates'][0]['rounds']==s['rounds']
    assert all(a[0]['skill_position']==1 for a in p['candidates'][-1]['rounds'])


def test_nominal_alternative_requires_new_facts():
    roster={1051:dict(rank=0,skills=[dict(position=1,skill_id=10510101),dict(position=3,skill_id=10510501)])}
    rounds=[[act(1051,3)]]
    m=dict(variant_id='current',units=[unit(1051,[10510501])],effects=[],
           nominal=rules(mechty_dream_remaining=1,facts=[expanded_fact(1)]))
    cfg=config(domains=[alternative()],extra_skill_rules=[dict(doll_id=1051,skills=unit(1051,[10510101])['skills'])])
    with pytest.raises(ValueError,match='명중 조건'): enumerate_action_candidates(cfg,rounds,m,roster,True,_compile_casts)
    cfg['domains'][0]['alternatives'][0]['fact']={k:v for k,v in expanded_fact(1).items() if k not in ('turn','action_index')}
    p=enumerate_action_candidates(cfg,rounds,m,roster,True,_compile_casts)
    assert p['legal_count']==2 and p['candidates'][1]['final_state']['1051']['points']==1


def test_no_death_from_initial_zero_or_nonlethal_hits():
    a=direct(tid=2)
    dead=target(1); dead['initial']=state(0)
    p=report([a],[dead,target(2)],[hit(a,state(100),state(1),99)])
    assert p['observed_deaths']==[] and p['unlinked_death_ids']==[]
