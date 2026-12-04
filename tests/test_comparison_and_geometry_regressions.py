"""RC3 regressions: synthetic exporter-format UID, affinity mapping, safe board resize."""
import csv
import io
import zipfile

import pytest

from gfl2tool.services.account_snapshot_diff import compare_user_csv_bundles
from gfl2tool.services.affinity_item_links import AffinityItemLinkStore, CONFIRMED_RAM_IDS
from gfl2tool.tactic_board_correction import resize_detected_grid, can_resize_marker_without_overlap
from gfl2tool.tactics import TacticMarker, TacticStep


def _write_bundle(path, values):
    with zipfile.ZipFile(path, "w") as archive:
        csv_text = io.StringIO()
        writer = csv.DictWriter(csv_text, fieldnames=("uid",))
        writer.writeheader()
        writer.writerows({"uid": uid} for uid in values)
        archive.writestr("remoldings.csv", csv_text.getvalue())


def test_comparison_accepts_synthetic_exporter_u_prefixed_uid(tmp_path):
    before, after = tmp_path / "old.zip", tmp_path / "new.zip"
    _write_bundle(before, ["U1873316707752235061", "U900000000000000010"])
    _write_bundle(after, ["U1873316707752235061", "U900000000000000011"])
    result = compare_user_csv_bundles(before, after)
    assert result["rows"][1] == {"label": "리몰딩", "available": True,
                                 "before": 2, "after": 2, "added": 1, "removed": 1}


def test_comparison_rejects_invalid_and_normalized_duplicate_uids(tmp_path):
    before, after = tmp_path / "old.zip", tmp_path / "new.zip"
    _write_bundle(after, ["U2"])
    for invalid in ("U", "U0", "Uxx", "U-1", "U" + "1"*30):
        _write_bundle(before, [invalid])
        with pytest.raises(ValueError, match="uid가 올바르지"):
            compare_user_csv_bundles(before, after)
    _write_bundle(before, ["U0010", "u10"])
    with pytest.raises(ValueError, match="중복"):
        compare_user_csv_bundles(before, after)


def test_proportional_square_resize_spreads_markers_without_overlap():
    markers = [
        TacticMarker(kind="boss", row=5, col=5, width=3, height=3),
        TacticMarker(kind="unit", row=7, col=7, label="A"),
        TacticMarker(kind="unit", row=8, col=8, label="B"),
        TacticMarker(kind="blocked", row=0, col=0),
        TacticMarker(kind="arrow", row=12, col=12, to_row=0, to_col=0),
    ]
    step = TacticStep(rows=13, cols=13, markers=markers)
    resize_detected_grid(step, 8, 8, proportional=True)
    assert (step.rows, step.cols) == (8, 8)
    assert len(step.markers) == 5
    occupied = set()
    for marker in markers[:-1]:
        assert 0 <= marker.row < 8 and 0 <= marker.col < 8
        assert marker.row + marker.height <= 8 and marker.col + marker.width <= 8
        cells = {(r, c) for r in range(marker.row, marker.row + marker.height)
                 for c in range(marker.col, marker.col + marker.width)}
        assert not occupied.intersection(cells)
        occupied |= cells
    assert markers[0].width in (2, 3)
    assert markers[-1].row == 7 and markers[-1].col == 7


def test_impossible_resize_is_atomic():
    markers = [TacticMarker(kind="unit", row=i // 13, col=i % 13) for i in range(70)]
    step = TacticStep(rows=13, cols=13, markers=markers)
    original = [(m.row, m.col, m.width, m.height) for m in markers]
    with pytest.raises(ValueError, match="공간이 없습니다"):
        resize_detected_grid(step, 8, 8, proportional=True)
    assert (step.rows, step.cols) == (13, 13)
    assert [(m.row, m.col, m.width, m.height) for m in markers] == original


def test_boss_resize_blocked_by_unit_but_allows_free_space():
    boss = TacticMarker(kind="boss", row=0, col=0, width=2, height=2)
    unit = TacticMarker(kind="unit", row=1, col=2)
    step = TacticStep(rows=8, cols=8, markers=[boss, unit])
    assert can_resize_marker_without_overlap(boss, step, width=3, height=1)
    assert not can_resize_marker_without_overlap(boss, step, width=3, height=2)


def test_snapshot_gift_candidates_never_approved_without_user_action(monkeypatch):
    from gfl2tool.services.item_identity import item_identity_map
    candidates = {item_id: identity for item_id, identity in item_identity_map().items()
                  if identity.name == "외장 배터리"}
    assert candidates
    item_id = next(iter(candidates))
    records = {str(item_id): {"item_id": item_id, "quantity": 29},
               "300003": {"item_id": 300003, "quantity": 13577}}
    from gfl2tool.services.item_identity import ItemIdentity
    from gfl2tool.services import affinity_item_links
    assert AffinityItemLinkStore.screenshot_link_candidates({}, records) == {}
    monkeypatch.setattr(affinity_item_links, "item_identity_map", lambda: {item_id: ItemIdentity("외장 배터리", "visual_match_candidate")})
    assert AffinityItemLinkStore.screenshot_link_candidates({}, records)["외장 배터리"] == item_id
    assert AffinityItemLinkStore.quantities_for_links(CONFIRMED_RAM_IDS, records)[0] == {"평범한 RAM": 13577}
