"""RC4: unambiguous zero inventory and character-first OCR corrections."""
import pytest

from gfl2tool.services.affinity_item_links import (
    UNRESOLVED_GIFT_GROUPS,
    AffinityItemLinkStore,
    unambiguous_zero_gift_quantities,
)
from gfl2tool.tactic_board_correction import (
    first_available_marker_cell,
    can_place_marker_without_overlap,
    markers_for_editor,
    resize_detected_grid,
)
from gfl2tool.tactics import TacticMarker, TacticStep


def _all_zero_stock():
    return {
        str(item_id): {"item_id": item_id, "quantity": 0}
        for ids, _names in UNRESOLVED_GIFT_GROUPS
        for item_id in ids
    }


def test_all_zero_unknown_gifts_are_zero_without_guessing_names():
    items = _all_zero_stock()
    result = unambiguous_zero_gift_quantities(items, {})
    assert len(result) == 7
    assert set(result.values()) == {0}
    assert set(result) == {name for _, names in UNRESOLVED_GIFT_GROUPS for name in names}


def test_ambiguous_gift_with_positive_quantity_never_guessed():
    items = _all_zero_stock()
    items['300007']['quantity'] = 2
    result = unambiguous_zero_gift_quantities(items, {})
    assert '최신형 통신기' not in result and '게임기' not in result
    assert len(result) == 5


def test_missing_or_malformed_stock_not_interpreted_as_zero():
    items = _all_zero_stock()
    del items['300015']
    items['300017']['quantity'] = -1
    assert unambiguous_zero_gift_quantities(items, {}) == {
        '최신형 통신기': 0, '게임기': 0,
    }
    items['300015'] = {'item_id': 300015, 'quantity': 0}
    items['300017']['quantity'] = 'garbage'
    assert len(unambiguous_zero_gift_quantities(items, {})) == 4


def test_explicit_link_not_overridden_or_contradicted():
    items = _all_zero_stock()
    assert unambiguous_zero_gift_quantities(items, {'최신형 통신기': 300006})['게임기'] == 0
    assert '최신형 통신기' not in unambiguous_zero_gift_quantities(items, {'최신형 통신기': 300006})
    assert '게임기' not in unambiguous_zero_gift_quantities(items, {'외장 배터리': 300006})


def test_characters_precede_boss_when_shrinking_board():
    char = TacticMarker(kind='unit', row=6, col=6, label='A')
    boss = TacticMarker(kind='boss', row=5, col=5, width=3, height=3)
    blocked = TacticMarker(kind='blocked', row=8, col=8)
    cover = TacticMarker(kind='cover', row=6, col=6, edges='N')
    step = TacticStep(rows=13, cols=13, markers=[boss, blocked, cover, char])
    resize_detected_grid(step, 8, 8, proportional=True)
    assert (char.row, char.col) == (4, 4)
    assert not (boss.row <= char.row < boss.row + boss.height and
                boss.col <= char.col < boss.col + boss.width)
    assert cover.edges == 'N'
    assert [m.kind for m in markers_for_editor(step.markers)] == ['unit','boss','blocked','cover']


def test_editor_order_does_not_rearrange_stored_marker_list():
    markers = [TacticMarker(kind=k) for k in ('cover','blocked','boss','unit','summon','custom','arrow')]
    result = markers_for_editor(markers)
    assert [m.kind for m in result] == ['unit','summon','custom','boss','blocked','cover','arrow']
    assert [m.kind for m in markers] == ['cover','blocked','boss','unit','summon','custom','arrow']


def test_new_marker_does_not_overlap_existing_and_full_grid_returns_none():
    step = TacticStep(rows=4, cols=4, markers=[TacticMarker(kind='unit',row=0,col=0),
                  TacticMarker(kind='boss',row=0,col=1,width=3,height=1),
                  TacticMarker(kind='cover', row=1,col=0,edges='W')])
    assert first_available_marker_cell(step) == (1,0)
    step.markers=[TacticMarker(kind='boss',row=0,col=0,width=4,height=4)]
    assert first_available_marker_cell(step) is None


def test_manual_solid_moves_reject_overlap_and_out_of_bounds():
    boss = TacticMarker(kind='boss', row=1, col=1, width=2, height=2)
    char = TacticMarker(kind='unit', row=0, col=0)
    cover = TacticMarker(kind='cover', row=0, col=0, edges='N')
    step = TacticStep(rows=8, cols=8, markers=[boss, char, cover])
    assert not can_place_marker_without_overlap(char, step, row=1, col=1, width=1, height=1)
    assert can_place_marker_without_overlap(char, step, row=0, col=1, width=1, height=1)
    assert not can_place_marker_without_overlap(boss, step, row=7, col=7, width=2, height=2)
    assert can_place_marker_without_overlap(cover, step, row=1, col=1, width=1, height=1)
