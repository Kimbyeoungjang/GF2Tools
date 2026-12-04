from gfl2tool.services.observed_helix import format_skill_entries
from gfl2tool.account_csv import serialize, deserialize
from test_saved_strategies import document


def test_saved_strategy_summary_not_shown_on_single_strategy():
    skill = document()['sections']['dolls']['rows']['1049']['skill_setting_raw']
    assert '저장된 다른 전략 1개' in format_skill_entries(skill)
    assert '스킬 ID 45' in format_skill_entries(skill)
    del skill['saved_variants_raw']
    assert '저장된 다른 전략' not in format_skill_entries(skill)


def test_both_csv_modules_use_identical_protocol_contract():
    from pathlib import Path
    from gfl2tool.account_csv import HEADERS
    assert 'doll_saved_strategies.csv' in HEADERS
    assert 'doll_saved_strategy_skills.csv' in HEADERS
    assert deserialize(serialize(document())) == document()
