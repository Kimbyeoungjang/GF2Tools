"""RC50: observations from user-controlled UI changes, without private IDs."""
from gfl2tool.services.costume_part_state import costume_part_choices, format_costume_parts
from gfl2tool.services.observed_helix import analyze_skill_observation
from gfl2tool import account_extension as ext, account_csv as csv_codec


def test_felin_mixed_avatar_part_choices_have_verified_low_to_high_order():
    assert costume_part_choices(0x321) == (1, 2, 3)
    assert format_costume_parts(0x321) == '상의 1 / 하의 2 / 다리 3'
    assert costume_part_choices(0x333) == (3, 3, 3)


def test_hafsi_time_order_switch_has_distinct_composite_code():
    ref = {'ai_movements': [{'id': 1, 'name_ko': '밸런스형'}],
           'ai_strategies': [{'id': 3, 'name_ko': '시간 순서 전략'}]}
    state = analyze_skill_observation({'mode_raw': 259, 'submode_raw': 3, 'entries': []}, ref)
    assert state['movement_label'] == '밸런스형'
    assert state['strategy_label'] == '시간 순서 전략'
    assert state['behavior_known'] is False


def test_support_special_amplification_level_contract_allows_verified_lv2():
    doc = ext.ExtensionCollector()
    # Direct validated document for the captured stage 1 -> UI Lv.2.
    doc.chunks['support_chips'] = {'normal': {}, 'special': {
        '1': {'uid': '1', 'model_id': 2211503,
              'current_player_amplification_level': 2}}}
    doc.status['support_chips'] = 'observed'
    document = doc.document()
    data = csv_codec.serialize(document)
    restored = csv_codec.deserialize(data)
    assert restored['sections']['support_chips']['special']['1']['current_player_amplification_level'] == 2
