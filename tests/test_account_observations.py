"""RC49 recorded screenshot/player reports and exact 2026-11-22 CSV deltas.

Fixtures contain only minimal field values from the user's own before/after
recordings. Full private archives are intentionally not packaged with source.
"""
from gfl2tool.services.costume_part_state import costume_part_choices, format_costume_parts
from gfl2tool.services.observed_helix import analyze_skill_observation


def test_felin_three_avatar_parts_3_to_1_in_packed_nibbles():
    assert costume_part_choices(819) == (3, 3, 3)
    assert costume_part_choices(273) == (1, 1, 1)
    assert format_costume_parts(273) == '상의 1 / 하의 1 / 다리 1'


def test_costume_raw_does_not_fabricate_ambiguous_four_part_states():
    for value in (None, -1, 0, 0x1221, 0x400, 0x404, 0x1234, '273', True):
        assert costume_part_choices(value) is None
    assert '미해독' in format_costume_parts(0x1221)


def test_three_user_reported_move_strategy_pairs():
    # These raw pairs were observed immediately after the user changed the UI.
    # Hafsi's submode=2 is not equal to low byte of the combined mode=0x101.
    catalog = {
        'ai_movements': [{'id':1,'name_ko':'밸런스형'}, {'id':2,'name_ko':'방어형'},
                         {'id':3,'name_ko':'공격형'}],
        'ai_strategies': [{'id':1,'name_ko':'기본 전략'}, {'id':2,'name_ko':'우선순위 전략'},
                          {'id':3,'name_ko':'시간 순서 전략'}],
    }
    expected = ((257,2,'밸런스형','기본 전략'),
                (514,2,'방어형','우선순위 전략'),
                (771,3,'공격형','시간 순서 전략'))
    for mode, submode, movement, strategy in expected:
        state = analyze_skill_observation({'mode_raw':mode,'submode_raw':submode,'entries':[]},catalog)
        assert state['movement_label'] == movement
        assert state['strategy_label'] == strategy
    unmatched = analyze_skill_observation({'mode_raw':770,'submode_raw':3,'entries':[]},catalog)
    assert unmatched['movement_label'] is None
    assert unmatched['strategy_label'] is None


def test_hafsi_mode_low_byte_cannot_be_assumed_to_equal_submode():
    state = analyze_skill_observation({'mode_raw':257,'submode_raw':2,'entries':[]})
    assert state['mode_submode_link'] is False
    assert state['observed_mode_submode_exception'] is True
    assert state['movement_label'] == '밸런스형'
    assert state['strategy_label'] == '기본 전략'
    assert state['behavior_known'] is False
    assert state['strategy_user_report_verified'] is True
    assert state['strategy_screen_verified'] is False
