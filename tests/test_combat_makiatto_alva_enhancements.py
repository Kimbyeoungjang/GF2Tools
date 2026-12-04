"""Per-recipient explicit enhancement hypotheses; no activation or score inference."""
from copy import deepcopy
from fractions import Fraction
import pytest
from test_combat_makiatto_alva_targets import dual_case
from test_combat_makiatto_sequence import run

COMMANDS = {106508014: 300, 106508024: 500, 106509083: 800}
SETS = [[106508014], [106508024], [106509083], [106508014, 106509083], [106508024, 106509083]]


@pytest.mark.parametrize('rank', range(7))
@pytest.mark.parametrize('ids', SETS)
@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('cap_case', [False, True])
def test_enhancement_matrix(rank, ids, reverse, cap_case, did=1065):
    events = dual_case(rank, reverse=reverse)
    cap = 3000 if rank == 6 else 2000
    rate = Fraction(3 if rank >= 4 else 2, 10)
    # Put the recipient near the cap, or far enough away to distinguish hypotheses.
    recipient = events[6]['recipient_id']
    state = events[1 if recipient == 1 else 2]
    old = cap - 1 if cap_case else 100
    state['after'] = old
    conversion = events[6]
    conversion['before'] = old
    add = 1 + sum(Fraction(COMMANDS[i], 1000) for i in ids)
    mul = Fraction(1)
    for i in ids:
        mul *= 1 + Fraction(COMMANDS[i], 1000)
    gain = min(Fraction(cap-old), 1000*rate*mul)
    conversion['after'] = str(old+gain) if gain.denominator == 1 else float(old+gain)
    conversion['enhancement_observation'] = dict(command_buff_ids=ids, activation_observed=True)
    saved = deepcopy(events)
    out = run(events)
    row = out['observations'][6]['conversion_comparison']
    result = row['enhancement_comparison']
    for basis, value in [('offered', 1000), ('applied', 600)]:
        for mode, factor in [('additive', add), ('multiplicative', mul)]:
            prediction = min(Fraction(cap-old), value*rate*factor)
            candidate = result['candidates'][basis+'_'+mode]
            assert Fraction(candidate['exact_uncapped_gain']) == value*rate*factor
            assert Fraction(candidate['exact_capped_gain']) == prediction
            assert Fraction(candidate['exact_error']) == gain-prediction
            assert candidate['exact_match'] == (gain == prediction)
    resolution = row['candidate_resolution']
    assert 'enhanced_offered_multiplicative' in resolution['matched_candidate_ids']
    assert sum(map(len, resolution['prediction_groups'].values())) == 6
    if cap_case:
        assert resolution['status'] == 'ambiguous_match'
        assert len(resolution['prediction_groups']) == 1
    assert not resolution['runtime_confirmed'] and not result['stacking_confirmed']
    assert 'enhancement_comparison' not in out['observations'][7]['conversion_comparison']
    assert events == saved and not out['damage_scoring']


@pytest.mark.parametrize('bad', [None, {}, {'command_buff_ids': [], 'activation_observed': True},
    {'command_buff_ids': [106508014,106508024], 'activation_observed': True},
    {'command_buff_ids': [106509083,106509083], 'activation_observed': True},
    {'command_buff_ids': [106509083], 'activation_observed': False},
    {'command_buff_ids': [True], 'activation_observed': True},
    {'command_buff_ids': [106509083], 'activation_observed': 1},
    {'command_buff_ids': [106509083], 'activation_observed': True, 'extra': 1}])
def test_invalid_enhancement(bad, did=1065):
    events = dual_case(6)
    events[6]['enhancement_observation'] = bad
    with pytest.raises(ValueError):
        run(events)


def test_two_recipients_and_unmatched_observation(did=1065):
    events = dual_case(6)
    events[6]['enhancement_observation'] = dict(command_buff_ids=[106508024,106509083],activation_observed=True)
    events[7]['enhancement_observation'] = dict(command_buff_ids=[106508014],activation_observed=True)
    events[6]['after'] = 2560  # 300 * 1.5 * 1.8
    events[7]['after'] = 1333  # intentionally unmatched
    out = run(events)
    a,b = [out['observations'][i]['conversion_comparison'] for i in (6,7)]
    assert a['candidate_resolution']['matched_candidate_ids'] == ['enhanced_offered_multiplicative']
    assert a['candidate_resolution']['status'] == 'unique_match'
    assert b['candidate_resolution']['status'] == 'no_match'
    assert out['alva_bridge']['recipient_shield']['amount'] == '1333'
    assert out['alva_bridge']['provider_shield']['amount'] == '2560'


@pytest.mark.parametrize('reverse',[False,True])
def test_same_provider_attack_basis(reverse,did=1065):
    events = dual_case(6,reverse=reverse)
    events[7]['initial_attack'] = 1001
    with pytest.raises(ValueError,match='기초 공격력'):
        run(events)
    events[7]['initial_attack'] = '1000.0'
    run(events)
