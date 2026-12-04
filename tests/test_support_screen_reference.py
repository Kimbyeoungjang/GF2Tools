from copy import deepcopy
from pathlib import Path
import pytest
from gf2_account_import.reference_data import baseline, load_index
from gfl2tool.services.support_observations import SupportObservations


@pytest.fixture(params=['baseline', 'approved'])
def view(request):
    snap = baseline() if request.param == 'baseline' else load_index(Path(__file__).parents[1] / 'src/gfl2tool/reference_data/approved_reference/reference_data.json')
    return SupportObservations({'reference_data': snap.metadata(), 'rows': {}}, snap)


def row(view, stage=1, model=2211506):
    r = view.special_stages[model, stage]
    return dict(kind='special', model_id=model, player_amplification_level=stage,
                amplification_reference_status='catalog_consistent_explicit_stage',
                amplification_break_record_id=r['break_record_id'],
                amplification_skill_group_id=r['skill_group_id'], amplification_skill_id=r['skill_id'])


def test_observed_and_preview_are_distinct(view):
    first = view.special_screen_reference(row(view))
    second = view.special_screen_reference(row(view, 2))
    assert first['basis'] == 'screen_observation' and second['basis'] == 'upgrade_preview'
    assert first['lines'][:2] == ['공격·방어·체력 보너스 각각 +2.5%', '전속성 증폭 +150']
    assert second['lines'][:2] == ['공격·방어·체력 보너스 각각 +2.7%', '전속성 증폭 +160']
    assert '+5%' in first['lines'][3] and '+5.3%' in second['lines'][3]
    assert '+2.2%, 최대 +11%' in second['lines'][4]
    assert '+5.5%' in second['lines'][-1]
    for stage in range(3, 7):
        assert view.special_screen_reference(row(view, stage)) is None


def test_absent_stage_not_promoted_to_current_stage(view):
    r = dict(kind='special', model_id=2211506, player_amplification_level='', amplification_reference_status='field_absent')
    saved = deepcopy(r)
    assert view.special_screen_reference(r)['basis'] == 'unobserved_stage_reference'
    assert view.special_effect_detail(r) == {'status': 'unknown_stage', 'effects': []}
    assert r == saved
    assert view.special_screen_reference(dict(r, amplification_break_record_id='343')) is None
    assert view.special_screen_reference(dict(r, amplification_reference_status='unrecognized_model_or_stage')) is None


def test_grade_and_reference_mismatch_never_display_screen_text(view):
    for m in (2211406, 2211606, 2201506):
        assert view.special_screen_reference(row(view, model=m)) is None
    for k in ('amplification_break_record_id','amplification_skill_group_id','amplification_skill_id'):
        assert view.special_screen_reference(dict(row(view), **{k: '999'})) is None
    view.special_links.clear()
    assert view.special_screen_reference(row(view)) is None


def test_reference_identity_required(view):
    class OtherSnapshot:
        def metadata(self):
            return {'sha256': '0' * 64}
    view.snapshot = OtherSnapshot()
    assert view.special_screen_reference(row(view)) is None


def test_screen_grade_disambiguation():
    from gf2_account_import.panel_references import read_static_csv
    _, _, refs, *_ = read_static_csv()
    matches = [m for m in (2211406, 2211506, 2211606)
               if refs[m, 1][2] == (25, 25, 25, 0) and refs[m, 2][2] == (27, 27, 27, 0)
               and refs[m, 1][3] == ((301, 150),) and refs[m, 2][3] == ((301, 160),)]
    assert matches == [2211506]
