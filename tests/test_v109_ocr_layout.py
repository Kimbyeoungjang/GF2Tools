"""RC6: atomic OCR corrections, live Doll hints and long-session cleanup."""

from __future__ import annotations

from copy import deepcopy
import random

from PIL import Image
import pytest

from gfl2tool import reference
from gfl2tool.services import ocr_import
from gfl2tool.tactic_board_correction import resize_detected_grid
from gfl2tool.tactic_image_import import _normalize_unit_label, unit_initial_name_candidates
from gfl2tool.tactics import TacticMarker, TacticStep


def _layout(step):
    return (
        step.rows,
        step.cols,
        [(m.kind, m.row, m.col, m.width, m.height, m.to_row, m.to_col, m.label)
         for m in step.markers],
    )


def _check_solids(step):
    used = set()
    for marker in step.markers:
        assert 0 <= marker.row < step.rows
        assert 0 <= marker.col < step.cols
        assert marker.width >= 1 and marker.height >= 1
        assert marker.row + marker.height <= step.rows
        assert marker.col + marker.width <= step.cols
        if marker.to_row is not None:
            assert 0 <= marker.to_row < step.rows
        if marker.to_col is not None:
            assert 0 <= marker.to_col < step.cols
        if marker.kind in {"cover", "arrow"}:
            continue
        rectangle = {(r, c) for r in range(marker.row, marker.row + marker.height)
                     for c in range(marker.col, marker.col + marker.width)}
        assert not rectangle.intersection(used), f"collision: {marker.kind}"
        used |= rectangle


def test_manual_shrink_preserves_full_boss_footprint_and_character_priority():
    boss = TacticMarker(kind="boss", row=8, col=8, width=3, height=3)
    char = TacticMarker(kind="unit", row=9, col=9, label="네")
    blocked = TacticMarker(kind="blocked", row=10, col=10)
    arrow = TacticMarker(kind="arrow", row=12, col=12, to_row=0, to_col=11)
    step = TacticStep(rows=13, cols=13, markers=[boss, blocked, arrow, char])
    resize_detected_grid(step, 8, 8, proportional=False)
    assert (boss.width, boss.height) == (3, 3)
    assert (char.row, char.col) == (7, 7)
    assert (arrow.to_row, arrow.to_col) == (0, 7)
    _check_solids(step)


def test_manual_shrink_cannot_truncate_boss_and_is_atomic():
    boss = TacticMarker(kind="boss", row=0, col=0, width=9, height=3)
    char = TacticMarker(kind="unit", row=12, col=12)
    step = TacticStep(rows=13, cols=13, markers=[boss, char])
    before = _layout(step)
    with pytest.raises(ValueError, match="크기"):
        resize_detected_grid(step, 8, 8, proportional=False)
    assert _layout(step) == before


@pytest.mark.parametrize('proportional', [True, False])
def test_randomized_resizes_never_clip_overlap_or_partially_commit(proportional):
    rnd = random.Random(20261119)
    for _ in range(100):
        rows, cols = 13, 13
        markers = [TacticMarker(kind="unit", row=r, col=c, label="A")
                   for r, c in rnd.sample([(r, c) for r in range(13) for c in range(13)], 8)]
        # A boss might initially overlap a unit, which the planner must repair.
        markers.append(TacticMarker(kind="boss", row=rnd.randint(0, 10), col=rnd.randint(0, 10),
                                    width=3, height=3))
        markers.append(TacticMarker(kind="blocked", row=rnd.randrange(13), col=rnd.randrange(13)))
        markers.append(TacticMarker(kind="cover", row=rnd.randrange(13), col=rnd.randrange(13), edges="N"))
        markers.append(TacticMarker(kind="arrow", row=12, col=12, to_row=0, to_col=0))
        step = TacticStep(rows=rows, cols=cols, markers=markers)
        snapshot = deepcopy(_layout(step))
        destination = rnd.randint(4, 10)
        try:
            resize_detected_grid(step, destination, destination, proportional=proportional)
        except ValueError:
            assert _layout(step) == snapshot
        else:
            _check_solids(step)


def test_name_hints_include_variant_without_choosing_a_doll_id():
    names = unit_initial_name_candidates("네")
    assert "네메시스" in names
    assert any("네메시스" in name and "연광" in name for name in names)
    assert unit_initial_name_candidates("?") == ()
    assert unit_initial_name_candidates("네메시스") == ()


def test_name_hints_recompute_after_table_update(monkeypatch):
    monkeypatch.setattr(reference, "bundled_doll_display_names", lambda: {9001: "동일초성", 9002: "동일형태"})
    monkeypatch.setattr(reference, "program_dolls", lambda: {9003: {"name_ko": "동글이"}})
    assert unit_initial_name_candidates("동") == ("동글이", "동일초성", "동일형태")
    # Live Table has initial "벡"; previously only bundled_doll names counted.
    monkeypatch.setattr(reference, "bundled_doll_display_names", lambda: {9001: "다른이름"})
    monkeypatch.setattr(reference, "program_dolls", lambda: {9002: {"name_ko": "벡"}})
    assert "벡" in unit_initial_name_candidates("벡")
    assert _normalize_unit_label("베") == "벡"


def test_ocr_variants_release_images_after_subprocess_failure(monkeypatch):
    variants = [(Image.new("L", (120, 140)), 6), (Image.new("L", (120, 140)), 11)]
    monkeypatch.setattr(ocr_import, "find_tesseract", lambda: "/fake/tesseract")
    monkeypatch.setattr(ocr_import, "ocr_engine_status", lambda: {"languages": ["kor", "eng"]})
    monkeypatch.setattr(ocr_import, "_doll_ocr_vocabulary", lambda: ())
    monkeypatch.setattr(ocr_import, "_prepared_variants", lambda _path: variants)

    def broken(*_args, **_kwargs):
        raise RuntimeError("simulated OCR failure")

    monkeypatch.setattr(ocr_import, "_run_ocr_variant", broken)
    with pytest.raises(RuntimeError, match="simulated"):
        ocr_import.ocr_image("unused.png")
    for image, _psm in variants:
        with pytest.raises(ValueError):
            image.load()


def _board_with_labels(labels):
    from gfl2tool.tactic_image_import import DetectedBoard
    return DetectedBoard((0, 0, 200, 200), 9, 9, 0.95,
                         tuple(TacticMarker(kind="unit", row=0, col=i, label=label)
                               for i, label in enumerate(labels)))


def test_board_consensus_preserves_valid_but_rare_doll_initial():
    from gfl2tool.tactic_image_import import _refine_unit_label_consensus
    base = ["마", "로", "앨", "드", "흑"]
    boards = [_board_with_labels(base) for _ in range(4)]
    # "네" is a Table-backed initial and may represent a lineup swap.
    boards.append(_board_with_labels(["마", "로", "앨", "드", "네"]))
    boards.append(_board_with_labels(base + ["네"]))
    corrected = _refine_unit_label_consensus(tuple(boards))
    assert corrected[4].markers[-1].label == "네"
    assert corrected[4].markers[-1].kind == "unit"
    assert corrected[5].markers[-1].label == "네"
    assert corrected[5].markers[-1].kind == "unit"


def test_cycle_roster_does_not_override_valid_initial():
    from gfl2tool.tactic_image_import import _refine_unit_labels_from_cycles
    # Different existing Table initials with the same Hangul initial and vowel.
    from gfl2tool.tactic_image_import import _known_unit_initials
    assert "베" in _known_unit_initials() and "벡" in _known_unit_initials()
    boards = (_board_with_labels(["베"]),)
    result = _refine_unit_labels_from_cycles(boards, ("벡 1 · 벡 3",))
    assert result[0].markers[0].label == "베"


def test_unit_hints_do_not_modify_reference_dictionary(monkeypatch):
    data = {1000: "네모"}
    monkeypatch.setattr(reference, "bundled_doll_display_names", lambda: data)
    monkeypatch.setattr(reference, "program_dolls", lambda: {1001: {"name_ko": "네오"}})
    assert unit_initial_name_candidates("네") == ("네모", "네오")
    assert data == {1000: "네모"}


def test_ocr_variants_release_unused_images_on_success(monkeypatch):
    variants = [(Image.new("L", (120, 140)), 6), (Image.new("L", (120, 140)), 11)]
    monkeypatch.setattr(ocr_import, "find_tesseract", lambda: "/fake/tesseract")
    monkeypatch.setattr(ocr_import, "ocr_engine_status", lambda: {"languages": ["kor", "eng"]})
    monkeypatch.setattr(ocr_import, "_doll_ocr_vocabulary", lambda: ())
    monkeypatch.setattr(ocr_import, "_prepared_variants", lambda _path: variants)
    called = []
    monkeypatch.setattr(ocr_import, "_run_ocr_variant", lambda *_args, **_kwargs: called.append(1) or "완료")
    monkeypatch.setattr(ocr_import, "parse_inventory_ocr", lambda _text: ([], [object()] * 3))
    assert ocr_import.ocr_image("unused.png") == "완료"
    assert len(called) == 1
    for image, _psm in variants:
        with pytest.raises(ValueError):
            image.load()
