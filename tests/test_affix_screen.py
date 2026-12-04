from collections import Counter
from fractions import Fraction as F
import pytest
from gf2_account_import.attachment_affixes import display_projection
from gf2_account_import.panel_equipment import observed_affix_display
from gfl2tool.services.inventory_observations import affix_display


def option(code, roll, kind, cal):
    unit, base, percent, final = display_projection(kind, roll, cal)
    return dict(stat_code=str(code), roll_units=str(roll), value_type_code=str(kind),
                calibration_units_candidate='' if cal is None else str(cal), stat_unit_candidate=unit,
                base_stat_milli_candidate=str(base), amplification_percent_candidate='' if percent is None else str(percent),
                amplified_stat_milli_candidate='' if final is None else str(final))


# Only option arithmetic, no account/instance IDs. Observed screenshot values.
OPTIONS = (((29,38,2,1100),(1,19,1,1800),(9,40,2,700),(10,50,2,1400)),
           ((1,17,1,1000),(29,30,2,1400),(9,45,2,1200)),
           ((1,23,1,1100),(29,34,2,1600),(9,45,2,1500)),
           ((29,38,2,1500),(9,40,2,1300),(1,17,1,1300)))


def test_single_muzzle_screen():
    results = {code: observed_affix_display(option(code, roll, kind, cal))[2]
               for code, roll, kind, cal in OPTIONS[0]}
    assert results == {1:54,9:F('6.8'),10:12,29:8}
    for developer in (False, True):
        assert affix_display(option(1,19,1,1800), developer=developer)['final'] == '54'
        assert affix_display(option(29,38,2,1100), developer=developer)['final'] == '8%'


def test_four_slot_screen_base_and_increment():
    base, total = Counter(), Counter()
    for part in OPTIONS:
        for code, roll, kind, cal in part:
            b, _, f = observed_affix_display(option(code, roll, kind, cal))
            base[code] += b
            total[code] += f
    assert base == {1:76,9:17,10:5,29:14}
    assert total == {1:177,9:F('37.2'),10:12,29:F('33.6')}
    assert total-base == {1:101,9:F('20.2'),10:7,29:F('19.6')}


def test_absent_calibration_stays_unknown():
    r = option(1,19,1,None)
    assert observed_affix_display(r) == (19,None,None)
    assert affix_display(r,developer=False)['final'] == '미확인'
    assert affix_display(r,developer=False)['base'] == '19'


@pytest.mark.parametrize('field,value', [('stat_unit_candidate','flat'),('amplified_stat_milli_candidate','7990'),
    ('base_stat_milli_candidate','3801'),('amplification_percent_candidate','100'),('calibration_units_candidate','0'),('stat_code','999')])
def test_bad_projection_not_verified(field,value):
    r = option(29,38,2,1100)
    r[field] = value
    assert observed_affix_display(r) is None
    assert '(후보)' in affix_display(r)['final']


@pytest.mark.parametrize('model,crit', [('901044',1),('901044',10),('901070',10)])
def test_confirmed_key_combination_in_normal_formation(model,crit):
    from gf2_account_import.reference_data import current
    from gfl2tool.services.formation_loadouts import FormationLoadouts
    engine = FormationLoadouts.__new__(FormationLoadouts)
    engine.snapshot = current()
    engine.keys = {'test': dict(key_id=model, key_type='2', evolution_observation_status='structure_candidate',
        evolution_option_count_candidate='3', evolution_stat_code_1='29', evolution_stage_candidate_1='10',
        evolution_stat_code_2='10', evolution_stage_candidate_2='10', evolution_stat_code_3='9',
        evolution_stage_candidate_3=str(crit))}
    values = engine.key_contributions('test')
    assert (values[29],values[10],values[9]) == (5,5,F(crit,2))
    engine.keys['test']['evolution_stage_candidate_3']='9'
    values = engine.key_contributions('test')
    assert {f for f,v in values.items() if v is None} == {29,10,9}
    assert all(v == 0 for f,v in values.items() if f not in (29,10,9))
