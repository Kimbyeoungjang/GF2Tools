"""Pair-local nominal buff research and pre-replay search budget checks."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat import acid_action_search
from gfl2tool.services.doll_combat.acid_account_joint_experiments import plan_account_acid_joint_experiments
from test_combat_acid_action_matrix import plan, prepared, request
from test_combat_acid_account_auto_experiments import options
from test_combat_acid_resolved_schedule import (support_inventory, support_schedule, expanded_fact, klukai_inventory)
from test_combat_acid_joint_schedule import action
from test_combat_acid_schedule_nominal import unit, rules
from test_combat_acid_schedule_state import schedule
from test_owned_weapons import REV


def matrix(s, *, permute=()):
    s.pop('confirmed_comparable_schedule')
    s.update(confirmed_static_comparison=True, search=dict(domains=[],permute_turns=list(permute),
        extra_skill_rules_by_variant={v:[] for v in s['variant_ids']}))
    return s


def cfg(pid, zeal=None, **kwargs):
    return dict(dict(pair_id=pid,initial_zeal=zeal,boss_hits=[],support_movement=[],acid_debuff_counts=[]),**kwargs)


def support_fixture(leap=False,rank=0):
    b=support_inventory(rank)
    r=matrix(support_schedule(leap))
    if not leap:
        for m in r['state_models']:
            m['nominal']['facts'][0]['support_hit_targets']=[[1],[2],[3]]
    p=plan(b,r,support=True)['action_matrix']
    rows=[]
    for pair in p['pairs']:
        hits=[h for h in p['mapping'] if h['pair_id']==pair['pair_id']]
        rows.append(cfg(pair['pair_id'],support_movement=[dict(turn=1,support_index=i,remaining_movement=i) for i in range(1,3 if leap else 4)],
            acid_debuff_counts=[dict(case_id=h['case_id'],debuff_count=h['target_id']) for h in hits if h['skill_id']==102109081]))
    r['attack_buff_plan']=dict(pairs=rows)
    return b,r


@pytest.mark.parametrize('rank',range(7))
def test_support_terms_all_ranks(rank):
    b,r=support_fixture(rank=rank)
    p=plan(b,r,support=True)['action_matrix']
    assert not p['attack_buffs']['unresolved_case_ids']
    cases=prepared(b,r,support=True)
    out=plan(b,r,cases,support=True)
    assert out['action_matrix']['evaluation']['status']=='evaluated_static_research_models'
    supports=[x for x in out['research']['cases'] if x['account_provenance']['doll_id']==1021]
    assert len(supports)==6
    bid=102108013 if rank<5 else 102108023 if rank<6 else 102108033
    assert [x['account_provenance']['nominal_attack_buff_terms'] for x in supports]==[[dict(buff_id=bid,scalar='hit_damage',raw_permille=n*100)] for n in (1,2,3)*2]
    old=deepcopy(r); old.pop('attack_buff_plan'); old.pop('input_matrix_token')
    base=plan(b,old,prepared(b,old,support=True),support=True)
    assert Fraction(supports[0]['models']['additive_floor']['exact_normal_hit'])>Fraction(base['research']['cases'][3]['models']['additive_floor']['exact_normal_hit'])


def test_unresolved_leap_blocks_all_winners():
    b,r=support_fixture(True)
    p=plan(b,r,support=True)['action_matrix']
    assert p['attack_buffs']['unresolved_case_ids']==[6,7,8,14,15,16]
    out=plan(b,r,prepared(b,r,support=True),support=True)
    assert out['planned_count']==10
    e=out['action_matrix']['evaluation']
    assert e['status']=='blocked_unresolved_attack_buffs' and not e['models'] and not e['pairs']


@pytest.mark.parametrize('change',[lambda p:p.pop(),lambda p:p.append(deepcopy(p[0])),lambda p:p[1].update(pair_id=1),lambda p:p[0].update(pair_id=True),lambda p:p[0]['support_movement'].pop(),lambda p:p[0].update(initial_zeal=1)])
def test_invalid_pair_facts(change):
    b,r=support_fixture(); change(r['attack_buff_plan']['pairs'])
    with pytest.raises(ValueError): plan(b,r,support=True)


def test_duplicate_and_stale_buff_plan():
    b,r=support_fixture(); cases=prepared(b,r,support=True)
    cases[0]['other_damage_terms']=[dict(buff_id=102108013,scalar='hit_damage',raw_permille=100)]
    with pytest.raises(ValueError,match='중복'): plan(b,r,cases,support=True)
    cases[0]['other_damage_terms']=[]
    r['attack_buff_plan']['pairs'][0]['support_movement'][0]['remaining_movement']=0
    with pytest.raises(ValueError,match='토큰'): plan(b,r,cases,support=True)


def test_unresolved_mode_requires_opt_in():
    b,r=request(); r['attack_buff_plan']=dict(pairs=[])
    with pytest.raises(ValueError,match='명목 타격'): plan(b,r)


def klukai_fixture():
    b=klukai_inventory(); r=matrix(schedule(),permute=[1])
    r['resolve_nominal_hits']=True
    r['rounds']=[[action([1],doll_id=1051,skill_position=3),action([2],doll_id=1052,skill_position=2)]]
    for m in r['state_models']:
        m['units']=[unit(1051,[10510501]),unit(1052,[10520401])]
        m['nominal']=rules(klukai_counter=0,facts=[expanded_fact(1,(1,)),expanded_fact(2,(2,))])
    return b,r


def kplan(b,r,cases=()):
    return plan_account_acid_joint_experiments(b,revision=REV,doll_ids=[1051,1052],compare_intermediate=True,
        auto_search=options(['weapon'],cap=4),cases=list(cases),action_matrix=r)


def test_zeal_each_candidate_starts_independently():
    b,r=klukai_fixture()
    p=kplan(b,r)['action_matrix']
    assert p['pair_count']==4
    r['attack_buff_plan']=dict(pairs=[cfg(x['pair_id'],3) for x in p['pairs']])
    p=kplan(b,r)['action_matrix']
    assert [x['initial_zeal'] for x in p['attack_buffs']['pairs']]==[3]*4
    assert [x['final_zeal'] for x in p['attack_buffs']['pairs']]==[4]*4
    assert [x['case_id'] for x in p['attack_buffs']['cases']]==list(range(1,9))
    assert [t['raw_permille'] for x in p['attack_buffs']['cases'] for t in x['terms'] if t['buff_id']==10520801]==[150]*4
    r['attack_buff_plan']['pairs'][1]['initial_zeal']=2
    with pytest.raises(ValueError,match='초기 호승심'): kplan(b,r)


def test_budget_rejected_before_replay(monkeypatch):
    b,r=request(); r['rounds']=[deepcopy(r['rounds'][0]) for _ in range(8)]
    d=r['search']['domains'][0]
    r['search']['domains']=[dict(d,turn=i) for i in range(1,9)]
    def fail(*args,**kwargs):
        pytest.fail('oversized matrix must not replay')
    monkeypatch.setattr(acid_action_search,'_replay',fail)
    with pytest.raises(ValueError,match='행렬 256'): plan(b,r)


def test_interleaving_precount_limit():
    actions=[dict(doll_id=d) for d in [1,2,1,2,3]]
    assert len(acid_action_search._orders(actions,True,30))==30
    with pytest.raises(ValueError,match='256'): acid_action_search._orders(actions,True,29)


def test_rank_two_zeal_changes_with_order():
    b,r=klukai_fixture()
    next(x for x in b.rows['dolls.csv'] if x['doll_id']=='1052')['rank']='2'
    p=kplan(b,r)['action_matrix']
    r['attack_buff_plan']=dict(pairs=[cfg(x['pair_id'],3) for x in p['pairs']])
    p=kplan(b,r)['action_matrix']
    assert [x['final_zeal'] for x in p['attack_buffs']['pairs']]==[5]*4
    assert [t['raw_permille'] for x in p['attack_buffs']['cases'] for t in x['terms'] if t['buff_id']==10520802]==[200,150]*2
    r['input_matrix_token']=p['matrix_token']
    from test_combat_acid_resolved_schedule import fill
    cases=fill({},dict(p,schedule_token=p['matrix_token']))
    out=kplan(b,r,cases)
    assert out['action_matrix']['evaluation']['status']=='evaluated_static_research_models', out['blocked']
    # Same gear, target and cast. Only the preceding ally hit differs.
    klukai=[x for x in out['research']['cases'] if x['account_provenance']['doll_id']==1052]
    assert Fraction(klukai[0]['models']['additive_floor']['exact_expected_damage'])>Fraction(klukai[1]['models']['additive_floor']['exact_expected_damage'])


def test_illegal_pairs_do_not_require_buff_config():
    b,r=klukai_fixture()
    r['state_models'][0]['units'][1]['skills'][0]['initial_cooldown']=1
    p=kplan(b,r)['action_matrix']
    assert p['legal_pair_count']==2
    r['attack_buff_plan']=dict(pairs=[cfg(x['pair_id'],3) for x in p['pairs'] if x['status']=='legal_under_supplied_rules'])
    p=kplan(b,r)['action_matrix']
    assert [x['pair_id'] for x in p['attack_buffs']['pairs']]==[3,4]
    assert len(p['attack_buffs']['cases'])==4
