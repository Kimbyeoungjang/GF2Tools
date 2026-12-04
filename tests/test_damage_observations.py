"""RC47 hit observations are strictly manual and separate from recommendations."""
from copy import deepcopy
from decimal import Decimal
import csv
import sys
from pathlib import Path

import pytest

from gfl2tool.services.damage_observation_audit import compare_damage_observations


def hit(*, normal=True, attack='100', defense='100', skill='1', fixed='0', observed=None):
    return {
        'snapshot': 'synthetic', 'final_attack': attack,
        'target_defense': defense, 'skill_multiplier': skill,
        'damage_bonus_percent': 0, 'weakness_count': '0',
        'crit_damage_percent': '150', 'cover_multiplier': '1',
        'fixed_damage': fixed, 'is_critical': '0' if normal else '1',
        'observed_damage': str(50 if normal else 75) if observed is None else str(observed),
    }


def test_community_formula_exact_normal_and_crit():
    result = compare_damage_observations([hit(), hit(normal=False)])
    assert result['status'] == 'ambiguous_multiple_hypotheses'
    assert result['hits'] == 2 and result['critical_hits'] == 1
    assert result['consistent_hypotheses'] == 3
    assert result['indistinguishable_prediction_groups']


def test_fractional_hits_discriminate_separate_ceils_from_combined_and_unrounded():
    # 100/(100+100) * 1.002 = 50.1; fixed .2
    # separate: ceil(50.1)+ceil(.2)=52; combined: ceil(50.3)=51; raw: 50.3.
    result = compare_damage_observations([hit(skill='1.002', fixed='0.2', observed='52')])
    assert result['status'] == 'one_consistent_hypothesis_not_verified'
    matches = [h['rounding'] for h in result['hypotheses'] if h['consistent']]
    assert matches == ['separate_ceil']
    values = {h['rounding']: h['measurements'][0]['predicted_damage'] for h in result['hypotheses']}
    assert values == {'separate_ceil': 52, 'combined_ceil': 51, 'unrounded': Decimal('50.3000')}


def test_fractional_critical_multiplier_uses_critical_hit_formula():
    got = compare_damage_observations([hit(normal=False, skill='1.002', fixed='0.2', observed='77')])
    # 50.1*1.5=75.15 ceil + ceil(.2)=77
    assert [h['rounding'] for h in got['hypotheses'] if h['consistent']] == ['separate_ceil']


def test_invalid_observation_must_not_be_fitted_away():
    got = compare_damage_observations([hit(observed='9999')])
    assert got['status'] == 'no_matching_hypothesis'
    assert not any(m['consistent'] for m in got['hypotheses'])


def test_tolerance_is_absolute_not_relative():
    got = compare_damage_observations([hit(observed='50.05')], tolerance='0.1')
    assert got['consistent_hypotheses'] == 3
    assert compare_damage_observations([hit(observed='50.05')], tolerance='0.01')['consistent_hypotheses'] == 0


@pytest.mark.parametrize('bad', [
    {'is_critical': 'yes'}, {'is_critical': '2'}, {'weakness_count': '1.5'},
    {'weakness_count': '3'}, {'final_attack': '0'}, {'target_defense': '-1'},
    {'observed_damage': '-1'}, {'observed_damage': 'NaN'}, {'cover_multiplier': '2'},
    {'skill_multiplier': '-1'}, {'crit_damage_percent': '90'},
    {'made_up_field': 'payload'}, {'final_attack': ''},
])
def test_invalid_fields_rejected(bad):
    sample = hit()
    sample.update(bad)
    with pytest.raises(ValueError):
        compare_damage_observations([sample])


@pytest.mark.parametrize('bad', [[], {}, 'x', [{}], [hit()] * 201])
def test_bad_collections_rejected(bad):
    with pytest.raises(ValueError):
        compare_damage_observations(bad)


@pytest.mark.parametrize('bad', ['-0.01', 'NaN', '101', True])
def test_bad_tolerance_rejected(bad):
    with pytest.raises(ValueError):
        compare_damage_observations([hit()], tolerance=bad)


def test_does_not_modify_observations_or_access_account():
    src = [hit()]
    copy = deepcopy(src)
    got = compare_damage_observations(src)
    assert src == copy
    assert 'account' not in str(got).lower()


def test_csv_cli_loader_rejects_duplicate_and_private_headers(tmp_path):
    tools = Path(__file__).resolve().parents[1] / 'tools'
    sys.path.insert(0, str(tools))
    from compare_damage_observations import read_damage_csv
    good = tmp_path/'good.csv'
    with good.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(hit()))
        writer.writeheader(); writer.writerow(hit())
    assert compare_damage_observations(read_damage_csv(good))['hits'] == 1
    bad = tmp_path/'bad.csv'
    bad.write_text('snapshot,snapshot,account_uid\na,b,c\n', encoding='utf-8')
    with pytest.raises(ValueError):
        read_damage_csv(bad)


def test_large_csv_rejected(tmp_path):
    from compare_damage_observations import read_damage_csv
    csvfile = tmp_path/'large.csv'; csvfile.write_bytes(b'x' * 131073)
    with pytest.raises(ValueError):
        read_damage_csv(csvfile)
