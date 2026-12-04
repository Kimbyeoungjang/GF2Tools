from copy import deepcopy
from pathlib import Path

import pytest

from gf2_account_import.account_panel import _panel_from_bundle
from gf2_account_import.bundle_import import read_bundle
from gf2_account_import.panel_references import read_static_csv
from gf2_account_import.reference_data import baseline, load_index
from gfl2tool.services.support_observations import SupportObservations
from test_support_screen_reference import row
from test_v35_synthetic_integration import synthetic_bundle


@pytest.fixture(params=['baseline', 'approved'])
def support(request):
    snap = baseline() if request.param == 'baseline' else load_index(Path(__file__).parents[1] / 'src/gfl2tool/reference_data/approved_reference/reference_data.json')
    return SupportObservations({'reference_data': snap.metadata(), 'rows': {}}, snap)


def test_lightweight_grade_and_preview(support):
    a = support.special_screen_reference(row(support, 1, 2211401))
    b = support.special_screen_reference(row(support, 2, 2211401))
    assert a['basis'] == 'screen_observation' and b['basis'] == 'upgrade_preview'
    assert a['lines'] == ['공격·방어·체력 보너스 각각 +2.5%', '전속성 증폭 +75', '경량화 프로토콜 III · Lv.1', '권총 인형이 주는 피해 +5%.', '임의의 위상 타일 위에 있을 시, 주는 피해 또는 치료 +5%.']
    assert b['lines'] == ['공격·방어·체력 보너스 각각 +2.6%', '전속성 증폭 +80', '경량화 프로토콜 III · Lv.2', '권총 인형이 주는 피해 +5.3%.', '임의의 위상 타일 위에 있을 시, 주는 피해 또는 치료 +6%.']
    for m in (2201401, 2211501, 2211601):
        assert support.special_screen_reference(row(support, 1, m)) is None
    for level in range(3, 7):
        assert support.special_screen_reference(row(support, level, 2211401)) is None
    blank = dict(kind='special', model_id=2211401, amplification_reference_status='field_absent')
    original = deepcopy(blank)
    assert support.special_screen_reference(blank)['basis'] == 'unobserved_stage_reference'
    assert support.special_effect_detail(blank)['status'] == 'unknown_stage'
    assert blank == original
    assert support.special_screen_reference(dict(row(support, 1, 2211401), amplification_skill_id='123')) is None


def test_support_combat_exact_templates(support):
    raw = deepcopy(support.combat)
    for i, terms in [(50006011, ('멜트다운 지시',)), (50006021, ('멜트다운 지시',)), (50006031, ('멜트다운 지시',)), (50006041, ('멜트다운 지시',)), (50006051, ('멜트다운 지시',)), (50007013, ('좌표 교정', '약점 표식', '750 + 대열 강도 25%')), (50007023, ('좌표 교정', '약점 표식')), (50008081, ('쇄갑 선율', '925 + 대열 강도 90%')), (50008082, ('쇄갑 선율', '925 + 대열 강도 90%'))]:
        text = support.combat_screen_reference(support.combat[i])
        assert all(t in text for t in terms) and '{0}' not in text
        assert support.combat_screen_reference(dict(support.combat[i], description_ko=support.combat[i]['description_ko'] + ' changed')) is None
        assert support.combat_screen_reference(dict(support.combat[i], description_lang_id='0')) is None
    for i in (50006061, 50007033, 50001031, 50001011):
        assert support.combat_screen_reference(support.combat[i]) is None
    for record in (10601, 10701, 10808):
        details = support.unit_detail(dict(unit_id='0',skill_id=str(record),formation_position='1',slot_position='1'), developer=False)
        assert any(s['screen_description_ko'] for s in details['combat'])
    assert support.combat == raw


def test_first_helix_locked_opt_in_only(tmp_path):
    bundle = read_bundle(synthetic_bundle(tmp_path/'fixture', level=10))
    static = read_static_csv()
    def helix(**kwargs):
        return _panel_from_bundle(bundle, (None, {}), static, **kwargs)['private_results'][1008]['metrics']['attack']['base']['terms']['helix']
    assert helix()['value'] is None
    assert helix(scenario=True)['value'] is None
    with pytest.raises(ValueError, match='scenario=True'):
        helix(assume_first_helix_locked=True)
    original = deepcopy(bundle.rows)
    assert helix(scenario=True, assume_first_helix_locked=True) == {'value':'0','basis':'first_helix_locked_hypothesis','blockers':[],'status':'candidate'}
    assert bundle.rows == original
    bundle.rows['dolls.csv'][0]['level'] = '60'
    assert helix(scenario=True, assume_first_helix_locked=True)['value'] is None


def test_observed_mask_not_overridden(tmp_path):
    bundle = read_bundle(synthetic_bundle(tmp_path/'fixture', panel_ready=True))
    static = read_static_csv()
    a = _panel_from_bundle(bundle, (None, {}), static, scenario=True)
    b = _panel_from_bundle(bundle, (None, {}), static, scenario=True, assume_first_helix_locked=True)
    assert a['private_results'] == b['private_results']


def test_meltdown_same_language_records_and_remaining_gaps(support):
    reference = support.combat[50006011]
    for i in range(50006011, 50006052, 10):
        row = support.combat[i]
        assert row['description_lang_id'] == reference['description_lang_id'] == '560148'
        assert row['description_ko'] == reference['description_ko']
        assert support.combat_screen_reference(row) == support.combat_screen_reference(reference)
    for i in range(50006061, 50006102, 10):
        assert support.combat_screen_reference(support.combat[i]) is None
    import re
    from collections import Counter
    pending = Counter(r['name_ko'] for r in support.combat.values()
                      if re.search(r'\{\d+\}', support.combat_screen_reference(r) or r['description_ko']))
    assert pending == {'중화력 유탄': 8, '용융 프로토콜': 5, '전시안': 8, '키네틱 비트': 14}
