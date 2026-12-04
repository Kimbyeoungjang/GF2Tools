from copy import deepcopy
from decimal import Decimal

import pytest

from gfl2tool.services.part_allocation import allocate_parts, ATTACK_ESTIMATE, CRIT_EXPECTATION
from gfl2tool.services.joint_part_audit import compare_joint_parts
from test_part_allocation import fixture


def scenario():
    p, i, part = fixture()
    i['v35_snapshot'] = {'schema': 1}
    i['attachments_by_uid'] = {'a': part(20, 0, 81), 'b': part(10, 0, 82),
                               'c': part(40, 0), 'd': part(0, 190)}
    return p, i


def measured(fixed='420', bonus='0', emblem='1', attack='421', **kw):
    return {'measured_panel': {'fixed': fixed, 'bonus_percent': bonus, 'emblem': emblem,
                               'attack': attack, **kw}}


def test_modern_requires_full_baseline_but_linear_survives():
    p, i = scenario()
    for objective in (ATTACK_ESTIMATE, CRIT_EXPECTATION):
        result = allocate_parts(p, i, [(1,60)], objective=objective)
        assert not result['rows'] and '전체 실측' in result['skipped'][0]['reason']
        assert compare_joint_parts(p, i, [(1,60),(2,60)], objective=objective)['status'] == 'skipped'
    result = allocate_parts(p, i, [(1,60)], objective=1)
    assert result['rows'][0]['rows'][0]['new_uid'] == 'c'


def test_measured_complete_changes_choice_and_retains_all_other_sources():
    p, i = scenario()
    original = deepcopy(i)
    # Legacy partial formula prefers +40 flat; actual baseline including all other
    # sources is 400, so +19% wins. Current +20 part is removed exactly once.
    legacy = {k:v for k,v in i.items() if k != 'v35_snapshot'}
    assert allocate_parts(p, legacy, [(1,60)])['rows'][0]['rows'][0]['new_uid'] == 'c'
    ctx = measured()
    ctx['additional_fixed'] = 999  # measured baseline is authoritative; no double-count
    result = allocate_parts(p, i, [(1,60)], contexts={1:ctx})['rows'][0]
    assert result['measured_basis'] and result['rows'][0]['new_uid'] == 'd'
    assert result['before'] == 421 and result['after'] == 477 and result['gain'] == 56
    assert i == original


def test_measured_includes_original_percent_and_emblem_once():
    p, i = scenario()
    i['attachments_by_uid']['a']['packed_stats'] |= (29*256+50)<<16
    result = allocate_parts(p, i, [(1,60)], contexts={1:measured('420','55','4','655')})['rows'][0]
    # Base 400 + 50% after removing current +20, +5%.
    assert result['before'] == 655
    assert result['after'] == 680  # +19%, +4 emblem, no double-counting
    assert result['rows'][0]['new_uid'] == 'd'


@pytest.mark.parametrize('ctx', [measured(attack='420.99'), measured(fixed='19', attack='20'),
                                  measured(fixed='NaN'), measured(crit_rate='40'),
                                  measured(fixed='420.0000001')])
def test_bad_measured_context_is_rejected(ctx):
    p,i = scenario()
    result = allocate_parts(p,i,[(1,60)],contexts={1:ctx})
    assert not result['rows'] and result['skipped']


def test_measured_requires_known_parts_and_no_calibration_hypothesis():
    p,i = scenario()
    assert allocate_parts(p,i,[(1,60)],contexts={1:measured()},assume_calibration=True)['skipped']
    i['attachments_by_uid']['a']['packed_calibration'] = 100
    assert allocate_parts(p,i,[(1,60)],contexts={1:measured()})['skipped']


def test_crit_from_measured_totals_not_static_doll_values():
    p,i = scenario()
    # Fixture has no static crit fields. Measured baseline supplies them.
    ctx = measured(crit_rate='40',crit_damage='175')
    row = allocate_parts(p,i,[(1,60)],objective=CRIT_EXPECTATION,contexts={1:ctx})['rows'][0]
    assert row['measured_basis'] and row['before_crit'] == 40 and row['before_crit_damage'] == 175
    assert row['before'] == Decimal('547.3') and row['after'] == Decimal('620.1')
    for bad in (measured(), measured(crit_rate='100',crit_damage='175')):
        assert allocate_parts(p,i,[(1,60)],objective=CRIT_EXPECTATION,contexts={1:bad})['skipped']


def test_independent_joint_audit_uses_same_measured_baseline():
    p,i = scenario()
    ctx = {1:measured(),2:measured('210','0','0','210')}
    result = compare_joint_parts(p,i,[(1,60),(2,60)],contexts=ctx)
    assert result['status'] == 'exact', result
    # Deliberately corrupt one measurement; cannot certify a partial score.
    ctx[2]['measured_panel']['attack'] = '211'
    assert compare_joint_parts(p,i,[(1,60),(2,60)],contexts=ctx)['status'] == 'skipped'


def test_store_projection_does_not_bypass_modern_guard(tmp_path):
    from gfl2tool.services.tactic_equipment import ImportedEquipmentStore
    from types import SimpleNamespace
    from gfl2tool.services.part_allocation import uses_modern_part_observations
    p,i = scenario()
    i['dolls']['1']['common_uids_observed'] = False
    store = ImportedEquipmentStore(SimpleNamespace(path=tmp_path/'inventory.db'))
    store.save(i)
    loaded = store.load()
    assert 'v35_snapshot' not in loaded
    assert uses_modern_part_observations(loaded)
    assert allocate_parts(p,loaded,[(1,60)])['skipped']
