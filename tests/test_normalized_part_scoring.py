from copy import deepcopy
from decimal import Decimal

from gf2_account_import.attachment_affixes import display_projection
from gfl2tool.services.equipment_planner import known_part_values, objective_value, suggest_parts, contribution_summary
from test_equipment_planner import fixture


def option(code, roll, cal, pos=1, uid='1'):
    value_type = 1 if code == 1 else 2
    unit, base, percent, final = display_projection(value_type, roll, cal)
    return {'uid': uid, 'position': str(pos), 'stat_code': str(code), 'value_type_code': str(value_type),
            'roll_units': str(roll), 'calibration_units_candidate': '' if cal is None else str(cal),
            'stat_unit_candidate': unit, 'base_stat_milli_candidate': str(base),
            'amplification_percent_candidate': '' if percent is None else str(percent),
            'amplified_stat_milli_candidate': '' if final is None else str(final)}


def parent(*opts, uid='1', observed=True):
    return {'uid': int(uid), 'affix_count': str(len(opts)), 'affix_reference_status': 'catalog_consistent',
            'calibration_status': 'structure_consistent_semantics_pending' if observed else 'field_absent',
            'calibration_observation_source': 'observed' if observed else 'absent', 'normalized_affixes': list(opts)}


def test_screen_values_shared_by_legacy_planner():
    row = parent(option(1,19,1800), option(9,40,700,2), option(10,50,1400,3), option(29,38,1100,4))
    expected = {1: Decimal('54'), 9: Decimal('6.8'), 10: Decimal('12'), 29: Decimal('8')}
    assert known_part_values(row) == (expected, 0)
    assert {code:objective_value(row,code) for code in expected} == expected
    assert objective_value(row,1,assume_calibration=True) == 54


def test_missing_calibration_never_falls_back_even_with_opt_in():
    row = parent(option(1,19,None), observed=False)
    row.update(packed_stats=256+99, packed_calibration=0)
    assert objective_value(row,1) is None
    assert objective_value(row,1,assume_calibration=True) is None
    assert objective_value(row,9) == 0
    assert known_part_values(row)[1] == 1


def test_malformed_structure_and_tamper_are_not_zero():
    row = parent(option(1,19,1800))
    for changed in ({'affix_count':'2'}, {'affix_reference_status':'field_absent'}, {'normalized_affixes':[]}, {'uid':2}):
        bad = {**row, **changed}
        assert objective_value(bad,1) is None
        assert objective_value(bad,9) is None
    bad = deepcopy(row)
    bad['normalized_affixes'][0]['amplified_stat_milli_candidate']='999999'
    assert objective_value(bad,1) is None
    assert known_part_values(bad)[1] == 1


def test_actual_recommendation_and_summary_use_normalized_values():
    payload, imported = fixture()
    imported['attachments_by_uid'] = {
        '1': {**imported['attachments_by_uid']['a'], **parent(option(1,19,1800))},
        '2': {**imported['attachments_by_uid']['b'], **parent(option(1,22,1800,uid='2'), uid='2')},
        '3': {**imported['attachments_by_uid']['b'], **parent(option(1,99,None,uid='3'), uid='3', observed=False)},
    }
    before=deepcopy(imported)
    rec=suggest_parts(payload,imported,1,1)
    assert rec['rows'][0]['old_value']==54
    assert rec['rows'][0]['new_uid']=='2'
    assert rec['rows'][0]['new_value']==62
    assert rec['rows'][0]['gain']==8
    assert rec['excluded_unknown']==1
    summary=contribution_summary(payload,imported,1,60)
    assert summary['parts'][1]==54 and summary['unknown_options']==0
    assert imported==before


def test_verified_initial_calibration_field_absence_and_conflicts():
    from gfl2tool.services.formation_loadouts import FormationLoadouts
    from gfl2tool.services.inventory_observations import attachment_display
    row = parent(option(1,23,None),option(9,45,None,2),option(10,45,None,3),option(29,34,None,4), observed=False)
    row['field5_observation_status']='field_absent'
    before=deepcopy(row)
    expected={1:Decimal('23'),9:Decimal('4.5'),10:Decimal('4.5'),29:Decimal('3.4')}
    assert known_part_values(row)==(expected,0)
    engine=FormationLoadouts.__new__(FormationLoadouts)
    engine.parts={'1':row}
    engine.affixes={'1':row['normalized_affixes']}
    values=engine.part_contributions('1')
    assert tuple(values[k] for k in (2,9,10,29))==(23,4.5,4.5,Decimal('3.4'))
    assert attachment_display(row)['calibration']=='0% / 0% / 0% / 0%'
    assert row==before
    for updates in ({'field5_observation_status':'observed_withheld'}, {'calibration_status':'prior_calibration_invalidated','calibration_observation_source':'invalidated'}, {'calibration_observation_source':'snapshot_unavailable'}):
        bad={**row,**updates}
        assert objective_value(bad,1) is None
        engine.parts['1']=bad
        assert engine.part_contributions('1')[2] is None
    contradictory = deepcopy(row)
    contradictory['normalized_affixes'][0] = option(1,23,1000)
    assert objective_value(contradictory,1) is None
