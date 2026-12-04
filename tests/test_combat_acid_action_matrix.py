"""Independent equipment × action matrix; static damage only."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.acid_account_joint_experiments import plan_account_acid_joint_experiments
from test_combat_acid_action_search import search_fixture
from test_combat_acid_account_auto_experiments import options
from test_combat_acid_resolved_schedule import support_inventory, support_schedule, fill
from test_owned_weapons import REV


def request():
    b,s=search_fixture()
    search=s.pop('action_search')
    s.pop('confirmed_comparable_schedule')
    s.update(confirmed_static_comparison=True,resolve_nominal_hits=False,
             search=dict(domains=search['domains'],permute_turns=search['permute_turns'],
                         extra_skill_rules_by_variant={vid:deepcopy(search['extra_skill_rules']) for vid in s['variant_ids']}))
    return b,s


def plan(b,r,cases=(),*,support=False,intermediate=True,**kwargs):
    return plan_account_acid_joint_experiments(b,revision=REV,doll_ids=[1051,1021] if support else [1051],
        compare_intermediate=intermediate,auto_search=options(['weapon'],cap=4) if support else options(['weapon']),
        cases=list(cases),action_matrix=r,**kwargs)


def prepared(b,r,**kwargs):
    report=plan(b,r,**kwargs)['action_matrix']
    r['input_matrix_token']=report['matrix_token']
    return fill({},dict(report,schedule_token=report['matrix_token']))


def test_matrix_cross_product_and_totals():
    b,r=request()
    original=deepcopy(r)
    p=plan(b,r)['action_matrix']
    assert r==original and p['pair_count']==p['legal_pair_count']==8
    assert len(p['mapping'])==20
    assert [len(x['case_ids']) for x in p['pairs']]==[3,3,2,2]*2
    assert p['evaluation']['status']=='blocked_missing_predictions'
    assert p['pairs'][0]['rounds']==p['pairs'][4]['rounds']
    cases=prepared(b,r)
    result=plan(b,r,cases)
    e=result['action_matrix']['evaluation']
    assert result['planned_count']==20, result['blocked']
    assert e['status']=='evaluated_static_research_models' and len(e['models'])==27
    predictions={x['case_id']:x for x in result['research']['cases']}
    for pair in e['pairs']:
        for model,total in pair['exact_expected_totals'].items():
            ids=p['pairs'][pair['pair_id']-1]['case_ids']
            assert Fraction(total)==sum(Fraction(predictions[c]['models'][model]['exact_expected_damage']) for c in ids)
    assert not e['global_damage_optimality_confirmed'] and not p['all_battle_damage_included']
    assert not result['damage_scoring'] and not result['account_mutated']


def test_candidate_specific_attack_can_change_winner():
    b,r=request(); cases=prepared(b,r)
    p=plan(b,r)['action_matrix']
    for cid in p['pairs'][-1]['case_ids']:
        cases[cid-1]['operands']['final_attack']=100000
    e=plan(b,r,cases)['action_matrix']['evaluation']
    assert e['unanimous_best_pair_ids']==[8] and e['nondominated_pair_ids']==[8]


def test_one_gear_can_block_one_candidate():
    b,r=request()
    r['state_models'][1]['units'][0]['skills'][0]['initial_cooldown']=2
    p=plan(b,r)['action_matrix']
    assert p['pair_count']==8 and p['legal_pair_count']==5
    assert all(not x['case_ids'] for x in p['pairs'] if x['status']=='blocked')
    assert len(plan(b,r,prepared(b,r))['action_matrix']['evaluation']['pairs'])==5


def test_missing_and_unconfirmed_never_rank():
    b,r=request(); cases=prepared(b,r)
    e=plan(b,r,cases[:-1])['action_matrix']['evaluation']
    assert e['status']=='blocked_missing_predictions' and not e['pairs']
    r['confirmed_static_comparison']=False
    e=plan(b,r,cases)['action_matrix']['evaluation']
    assert e['status']=='blocked_unconfirmed_static_comparison' and not e['models']


@pytest.mark.parametrize('field,value', [('target_defense',501),('cover_reduction_permille',1),('effective_resistance_raw',100),('weakness_count',0)])
def test_target_conditions_must_match(field,value):
    b,r=request(); cases=prepared(b,r)
    cases[-1]['operands'][field]=value
    e=plan(b,r,cases)['action_matrix']['evaluation']
    assert e['status']=='blocked_inconsistent_static_target' and not e['pairs']


def test_element_specific_target_operands_may_differ():
    b,r=request(); cases=prepared(b,r)
    for c in cases:
        if c['skill_id']==10510101:
            c['operands']['effective_resistance_raw']=100
    assert plan(b,r,cases)['action_matrix']['evaluation']['status']=='evaluated_static_research_models'


@pytest.mark.parametrize('change',[lambda r:r['rounds'][0][0].update(target_ids=[1,3]),
    lambda r:r['state_models'][0]['units'][0].update(initial_points=4),
    lambda r:r['search']['extra_skill_rules_by_variant']['current'][0]['skills'][0].update(gain=1)])
def test_stale_input_token(change):
    b,r=request(); cases=prepared(b,r); change(r)
    with pytest.raises(ValueError,match='토큰'): plan(b,r,cases)


def test_formula_switch_and_input_binding():
    b,r=request(); cases=prepared(b,r)
    with pytest.raises(ValueError,match='토큰'): plan(b,r,cases,intermediate=False)
    cases[-1]['variant_id']='current'
    with pytest.raises(ValueError,match='연결'): plan(b,r,cases)


def test_canonical_variant_order():
    b,r=request(); p=plan(b,r)['action_matrix']
    r['variant_ids'].reverse(); r['state_models'].reverse()
    assert p==plan(b,r)['action_matrix']


def test_pair_budget():
    b,r=request(); r['rounds']=[deepcopy(r['rounds'][0]) for _ in range(8)]
    domain=r['search']['domains'][0]
    r['search']['domains']=[dict(domain,turn=i) for i in range(1,9)]
    with pytest.raises(ValueError,match='행렬 256'): plan(b,r)


def test_hit_budget():
    b,r=request(); r['rounds']=[deepcopy(r['rounds'][0]) for _ in range(4)]
    for turn in r['rounds']: turn[0]['target_ids']=list(range(1,17))
    r['search']['domains']=[dict(r['search']['domains'][0],turn=i) for i in range(1,5)]
    with pytest.raises(ValueError,match='타격 입력 256'): plan(b,r)


def test_nominal_support_full_coverage():
    b=support_inventory(); r=support_schedule()
    r.pop('confirmed_comparable_schedule')
    r.update(confirmed_static_comparison=True,search=dict(domains=[],permute_turns=[],
        extra_skill_rules_by_variant={v:[] for v in r['variant_ids']}))
    p=plan(b,r,support=True)['action_matrix']
    assert p['pair_count']==2 and len(p['mapping'])==16
    assert sum(x['hit_source']=='nominal_support' for x in p['mapping'])==10
    cases=prepared(b,r,support=True)
    result=plan(b,r,cases,support=True)
    assert result['planned_count']==16, result['blocked']
    assert result['action_matrix']['evaluation']['status']=='evaluated_static_research_models'
    assert plan(b,r,cases[:-1],support=True)['action_matrix']['evaluation']['status']=='blocked_missing_predictions'


def test_exclusive_schedule_and_unhandled_sleepwalking():
    b,r=request()
    with pytest.raises(ValueError,match='배타적'): plan(b,r,schedule={})
    r['state_models'][0]['mechty_sleepwalking']=True
    with pytest.raises(ValueError,match='몽유'): plan(b,r)


def test_round_totals_and_deltas():
    b,r=request(); cases=prepared(b,r)
    e=plan(b,r,cases)['action_matrix']['evaluation']
    rows={p['pair_id']:p for p in e['pairs']}
    for pid,p in rows.items():
        baseline=rows[p['candidate_id']]
        for m,total in p['exact_expected_totals'].items():
            assert Fraction(total)==sum(Fraction(x['exact_expected_totals'][m]) for x in e['round_totals'] if x['pair_id']==pid)
            assert Fraction(p['exact_delta_from_current_same_action'][m])==Fraction(total)-Fraction(baseline['exact_expected_totals'][m])
            assert Fraction(p['exact_delta_from_current_baseline'][m])==Fraction(total)-Fraction(rows[1]['exact_expected_totals'][m])
    assert len(e['round_totals'])==16


def test_no_legal_pairs():
    b,r=request()
    for m in r['state_models']:
        m['units'][0].update(initial_points=0,turn_gain=0)
        m['units'][0]['skills'][0]['cost']=6
        r['search']['extra_skill_rules_by_variant'][m['variant_id']][0]['skills'][0]['cost']=6
    p=plan(b,r)['action_matrix']
    assert p['legal_pair_count']==0 and not p['mapping']
    assert p['evaluation']['status']=='blocked_no_legal_pairs'


def test_observation_token_isolated_by_matrix():
    b,r=request(); cases=prepared(b,r)
    result=plan(b,r,cases)
    obs=result['research']['cases'][0]['observation_template']
    # Bind a valid observation to a different matrix after regenerating its forms.
    observation=dict(obs, sample_id=1, observed_critical=False, damage_offered=100,actual_operands_confirmed=True)
    r.pop('input_matrix_token')
    r['state_models'][0]['units'][0]['initial_points']=4
    cases=prepared(b,r)
    with pytest.raises(ValueError,match='실측 토큰'): plan(b,r,cases,observations=[observation])


def test_support_invalid_attack_kind():
    b=support_inventory(); r=support_schedule()
    r.pop('confirmed_comparable_schedule')
    r.update(confirmed_static_comparison=True,search=dict(domains=[],permute_turns=[],
        extra_skill_rules_by_variant={v:[] for v in r['variant_ids']}))
    cases=prepared(b,r,support=True)
    cases[3]['state']['out_of_turn']=False
    with pytest.raises(ValueError,match='턴 외'): plan(b,r,cases,support=True)


def test_nine_models():
    b,r=request(); cases=prepared(b,r,intermediate=False)
    e=plan(b,r,cases,intermediate=False)['action_matrix']['evaluation']
    assert len(e['models'])==9 and e['status']=='evaluated_static_research_models'
