from copy import deepcopy
from fractions import Fraction as F
import json
import pytest

from gfl2tool.services.doll_combat.dummy_hit_validation import compare_dummy_hits, inspect_dummy_distribution
from gfl2tool.services.doll_combat.critical_distribution import critical_outcome_distribution
from gfl2tool.services.doll_combat.dummy_validation import prepare_dummy_plan
from test_combat_dummy_validation import fixture, compare, run
from test_team_sequence import regular, turn
from test_team_followup_mechanics import member
from test_observed_summon_callbacks import PAPA, spawn, attack
from test_observed_damage_callbacks import CTX


def obs(n=2,damage=800,critical=False,run_id=1):
    return dict(run_id=run_id,occurrence=n,damage=damage,critical=critical)


def check(args,observations):
    return compare_dummy_hits(**args,plan_token=prepare_dummy_plan(**args)['plan_token'],observations=observations)


def masses(result):
    return {r['damage']:F(r['probability_numerator'],r['probability_denominator']) for r in result['outcomes']}


def test_sparse_observations_and_mismatch_not_average():
    args=fixture()
    original=deepcopy(args)
    out=check(args,[obs(),obs(damage=1200,critical=True,run_id=2),obs(damage=850,run_id=3),obs(damage=800,critical=None,run_id=4)])
    assert out['status_counts']==dict(exact_match=2,compatible_alternative=1,damage_mismatch=1,impossible_critical_state=0,missing_model=0)
    assert out['results'][2]['nearest_absolute_error']==50
    assert out['results'][3]['possible_modeled_damage']==[800,1200]
    assert args==original and not out['full_battle_confirmed']


@pytest.mark.parametrize('bad',[obs(n=1),obs(damage=-1),obs(critical=1),obs(run_id=True),obs()|{'extra':1}])
def test_bad_input(bad):
    with pytest.raises(ValueError): check(fixture(),[bad])


def test_duplicate_and_token():
    with pytest.raises(ValueError): check(fixture(),[obs(),obs()])
    with pytest.raises(ValueError): compare_dummy_hits(**fixture(),plan_token='old',observations=[obs()])


def test_distribution_two_independent_hits():
    args=fixture([turn(),regular(2),regular(3)])
    dist=inspect_dummy_distribution(**args)['distribution']
    assert masses(dist)=={1600:F(16,25),2000:F(8,25),2400:F(1,25)}
    assert sum(k*p for k,p in masses(dist).items())==1760


def test_missing_scope_is_not_zero():
    args=fixture([turn(),spawn(),attack(damage_context=CTX)],[PAPA],damage_scope='engine_hits')
    plan=prepare_dummy_plan(**args)
    assert plan['predicted_expected'] is None and 'no_recorded_attack' in plan['coverage_flags']
    assert inspect_dummy_distribution(**args)['distribution']['status']=='no_attack'
    assert compare(args,[run(1,0)])['statistics']['predicted_expected'] is None
    with pytest.raises(ValueError): check(args,[obs(n=3)])
    args['protocol']['damage_scope']='all_recorded'
    assert check(args,[obs(n=3,damage=493)])['status_counts']['exact_match']==1


def test_missing_damage():
    args=fixture([turn(),spawn(),attack()],[PAPA])
    assert check(args,[obs(n=3)])['status_counts']['missing_model']==1
    assert inspect_dummy_distribution(**args)['distribution']['status']=='missing_damage'


def test_zero_probability_and_budget():
    args=fixture()
    args['scenario']['events'][1]['hit']['panel']['crit_rate']=0
    assert check(args,[obs(critical=True)])['status_counts']['impossible_critical_state']==1
    rows=[dict(expected_damage=F(2**i,2),normal_hit=0,critical_hit=2**i,critical_probability=F(1,2),conditional_critical=False,occurrence=i+1) for i in range(13)]
    out=critical_outcome_distribution(rows)
    assert out['status']=='budget_exceeded' and out['outcomes'] is None


def test_cli(tmp_path,capsys):
    from gfl2tool.cli import main
    args=fixture()
    path=tmp_path/'synthetic.json'
    path.write_text(json.dumps(args))
    main(['combat-team-dummy-distribution',str(path)])
    assert masses(json.loads(capsys.readouterr().out)['distribution'])=={800:F(4,5),1200:F(1,5)}
    path.write_text(json.dumps(args|dict(plan_token=prepare_dummy_plan(**args)['plan_token'],observations=[obs()])))
    main(['combat-team-dummy-hit-compare',str(path)])
    assert json.loads(capsys.readouterr().out)['status_counts']['exact_match']==1


def test_repeated_totals_between_min_max_can_be_impossible_under_hypothesis():
    args=fixture(mode='auto')
    out=compare(args,[run(1,800),run(2,1000),run(3,1200),run(4,1001,path_matches=None)])
    assert out['statistics']['minimum']==800 and out['statistics']['maximum']==1200
    diagnostic=out['critical_outcome_diagnostics']
    assert diagnostic['checked_count']==3 and diagnostic['impossible_run_ids']==[2]
    args['protocol']['coverage_confirmed']=False
    assert compare(args,[run(1,1000)])['critical_outcome_diagnostics']['status']=='unavailable'


def test_cohort_paired_residual_spread():
    from test_combat_dummy_validation import two_paths
    from gfl2tool.services.doll_combat.dummy_validation import prepare_dummy_cohort,compare_dummy_cohort
    args=dict(protocol=fixture(mode='auto')['protocol'],scenario=two_paths())
    token=prepare_dummy_cohort(**args)['cohort_token']
    runs=[]
    for i,(damage,path) in enumerate(((900,'a'),(1000,'a'),(2000,'b')),1):
        r=run(i,damage)
        r.pop('path_matches')
        runs.append(r|dict(path=[dict(turn=1,unit_id=1,action_id=path)]))
    out=compare_dummy_cohort(**args,cohort_token=token,runs=runs)
    stats=out['paired_path_residuals']
    assert stats['count']==3 and stats['mean']==-20 and stats['minimum']==-90 and stats['maximum']==20
    assert abs(stats['sample_sd']**2-3700)<F(1,10**20)
    runs[-1]['path']=None
    assert compare_dummy_cohort(**args,cohort_token=token,runs=runs)['paired_path_residuals'] is None
