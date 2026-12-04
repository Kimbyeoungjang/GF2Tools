"""Verify a one-part change without accessing private account data."""
from gfl2tool.services.costume_part_state import costume_part_choices, format_costume_parts


def test_paelin_lower_2_to_3_changes_only_middle_nibble():
    old, new = 0x321, 0x331
    assert costume_part_choices(old) == (1, 2, 3)
    assert costume_part_choices(new) == (1, 3, 3)
    assert old ^ new == 0x10
    assert (old & ~0xF0) == (new & ~0xF0)
    assert format_costume_parts(new) == '상의 1 / 하의 3 / 다리 3'


def test_invalid_extra_nibble_not_silently_decoded():
    assert costume_part_choices(0x1331) is None
    assert costume_part_choices('817') is None
