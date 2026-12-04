"""Explicit offered-damage comparisons, never infer a stability break from zero gauge."""
from copy import deepcopy
from fractions import Fraction

import pytest

from test_combat_makiatto_trials import run, trial
from test_combat_makiatto_targets import mixed, state, values
from test_combat_makiatto_alva_targets import pro_events
from test_combat_makiatto_chain import case
from test_combat_makiatto_alva_chain import snapshot


@pytest.mark.parametrize('rank', range(7))
@pytest.mark.parametrize('alva_rank', range(7))
@pytest.mark.parametrize('critical', [False, True])
def test_gauge_cohorts(rank, alva_rank, critical):
    positive = mixed(rank, alva_rank)
    zero = mixed(rank, alva_rank)
    for es in (positive, zero):
        es[7]['damage']['critical_observed'] = critical
    zero[1]['after']['stability'] = 0
    zero[7]['target_after']['stability'] = 0
    runs = [trial(1, positive), trial(2, zero), trial(3, deepcopy(positive))]
    saved = deepcopy(runs)
    result = run(runs, rank)
    assert runs == saved
    assert result['damage_status_counts']['comparable'] == 6
    assert len(result['damage_cohorts']) == 4
    for g in result['damage_cohorts']:
        assert not g['controlled_conditions_confirmed'] and not g['stability_break_confirmed']
        assert g['sample_count'] == g['run_count'] == (2 if g['gauge_state'] == 'positive' else 1)
        for name, metrics in g['metrics'].items():
            samples = [s for s in result['damage_samples'] if s['event'] == g['event'] and s['gauge_state'] == g['gauge_state']]
            errors = [Fraction(s['exact_observed_offered'])-Fraction(s['predictions'][name]['exact_prediction']) for s in samples]
            assert Fraction(metrics['exact_mean_signed_error']) == sum(errors)/len(errors)
            assert Fraction(metrics['exact_mean_absolute_error']) == sum(map(abs, errors))/len(errors)
            assert metrics['exact_matches'] == errors.count(0)
    crossing = next(s for s in result['damage_samples'] if s['event']=='ambush_hit_confirmed')
    assert crossing['stability_before'] == 6 and crossing['stability_after'] == 0 and crossing['gauge_state']=='positive'
    assert not result['calibrated'] and not result['damage_scoring']


@pytest.mark.parametrize('rank', range(7))
@pytest.mark.parametrize('critical', [False, True])
def test_pro_explicit(rank, critical):
    es = pro_events(rank, critical=critical)
    r = trial(1, es)
    r['state']['key_ids'] += [203401, 203403]
    r['state']['vitals'] = dict(point_cap=6, initial_points=0, initial_shield=0, shield_effect_observed=False)
    out = run([r], rank)
    s = out['damage_samples'][0]
    assert s['event'] == 'pro_hit' and s['exact_observed_offered'] == '650'
    assert s['predictions']['current']['exact_prediction'] == ('975' if critical else '650')
    assert s['predictions']['current']['exact_signed_error'] == ('-325' if critical else '0')
    assert s['stability_before'] == 9


@pytest.mark.parametrize('rank', range(1, 7))
@pytest.mark.parametrize('first', [True, False, None])
def test_chain_branches(rank, first):
    es = case(rank, crit=first)
    for e in es:
        if e['event'] in ('chain_first_hit','chain_second_hit'):
            e['alva_support_snapshot'] = snapshot(e, 6)
            e['alva_support_snapshot']['damage_offered'] = 1000
    out = run([trial(1, es)], rank)
    a, b = out['damage_samples']
    assert a['gauge_state'] == b['gauge_state'] == 'unknown'
    assert a['status'] == ('unknown_critical' if first is None else 'comparable')
    assert b['status'] == ('unknown_branch' if first is None else 'comparable')
    if first is None:
        assert set(b['predictions']) == {'if_first_normal','if_first_critical','without_alva_effect_if_first_normal','without_alva_effect_if_first_critical'}
        assert not out['damage_cohorts']
    else:
        assert len(out['damage_cohorts']) == 2


def test_unknown_crit_and_capped_loss():
    out = run([trial(1, mixed())])
    counter, ambush = out['damage_samples']
    assert counter['status']=='unknown_critical' and set(counter['predictions'])=={'current_normal','current_critical'}
    assert ambush['exact_observed_offered']=='1500'  # loss was only 900
    assert len(out['damage_cohorts'])==1


def test_missing_offered_not_inferred():
    es=case(0)
    es[1]['occurrence']=3; es[2]['occurrence']=4; es[3]['occurrence']=5; es[3]['occupancy_occurrence']=4
    es.insert(1,state(2,91,values(200,0,10)))
    es[-1]['target_after']=values(100,0,5)
    out=run([trial(1,es)],0)
    sample=out['damage_samples'][0]
    assert sample['status']=='missing_offered' and sample['exact_observed_offered'] is None
    assert not sample['predictions'] and not out['damage_cohorts']


def test_incomplete_ice_excluded():
    es=case(0)
    h=es[-1]; del h['direct_effects']['passive_target_buff_id']
    h['alva_support_snapshot']=snapshot(h,6)
    h['alva_support_snapshot']['damage_offered']=1000
    out=run([trial(1,es)],0)
    assert out['damage_samples'][0]['status']=='incomplete_condition'
    assert not out['damage_samples'][0]['predictions'] and not out['damage_cohorts']


@pytest.mark.parametrize('before,after,clipped,uncapped',[(10,6,False,True),(10,0,False,False),
    (4,0,False,False),(2,0,True,False),(2,1,True,False),(0,0,True,False),(4,5,False,False)])
def test_stability_censoring(before, after, clipped, uncapped):
    es=mixed()
    es[1]['after']['stability']=before
    es[7]['target_after']['stability']=after
    out=run([trial(1,es)])
    s=out['stability_samples'][0]
    assert s['nominal_clipped'] is clipped and s['uncapped_decrease_comparable'] is uncapped
    assert s['observed_zero_after']==(after==0)
    group=out['stability_by_event']['alva_counter_damage']
    assert group['uncapped_comparable_count']==int(uncapped)
    assert group['exact_uncapped_mean_absolute_error']==('0' if uncapped else None)
