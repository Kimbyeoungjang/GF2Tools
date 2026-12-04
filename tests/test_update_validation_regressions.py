"""RC7 regressions for ambiguous account snapshots, tactic packing and update security."""
from __future__ import annotations

from copy import deepcopy
import io
import json
from pathlib import Path
import stat
import zipfile
import importlib.util

import pytest

from gfl2tool.services.app_update import ApplicationUpdater
from gfl2tool.services.account_snapshot_diff import compare_user_csv_bundles, format_snapshot_diff
from gfl2tool.tactics import TacticMarker, TacticStep
from gfl2tool.tactic_board_correction import resize_detected_grid


def _zip(entries):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries:
            archive.writestr(name, content)
    return out.getvalue()


def test_updater_ignores_changed_files_and_wrong_version():
    release = {"assets": [
        {"name": "gfl2-tools-v1.0.9-RC7-changed-files.zip", "browser_download_url": "https://example.com/patch"},
        {"name": "gfl2-tools-v1.0.9-source-RC6.zip", "browser_download_url": "https://example.com/old"},
        {"name": "gfl2-tools-v1.0.9-source-RC7.zip", "browser_download_url": "https://example.com/source"},
        {"name": "GF2Tools-v1.0.9-RC7-win64.zip", "browser_download_url": "https://example.com/win64"},
    ]}
    name, url = ApplicationUpdater._select_release_asset(release, "1.0.9-RC7")
    assert name.endswith("win64.zip") and url.endswith("win64")
    release["assets"].pop()
    name, url = ApplicationUpdater._select_release_asset(release, "1.0.9-RC7")
    assert name == "gfl2-tools-v1.0.9-source-RC7.zip"
    release["assets"].pop()
    with pytest.raises(ValueError, match="버전"):
        ApplicationUpdater._select_release_asset(release, "1.0.9-RC7")


@pytest.mark.parametrize("bad_name", [
    "src/config:stream", "src/trailing.", "src/a/../b.py",
    "src//double.py", "/absolute/file", "C:/windows/system32.dll",
])
def test_update_validator_rejects_ambiguous_paths(bad_name):
    payload = _zip([(bad_name, b"1")])
    with pytest.raises(ValueError, match="안전하지 않은"):
        ApplicationUpdater.validate_release_package(payload)


def test_update_validator_rejects_casefold_duplicate_paths():
    payload = _zip([("src/app.py", b"one"), ("SRC/APP.PY", b"two")])
    with pytest.raises(ValueError, match="중복"):
        ApplicationUpdater.validate_release_package(payload)


def test_update_validator_rejects_symlink_file():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        link = zipfile.ZipInfo("src/link")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(link, "outside")
    with pytest.raises(ValueError, match="심볼릭"):
        ApplicationUpdater.validate_release_package(out.getvalue())


def test_update_validator_checks_declared_uncompressed_size(monkeypatch):
    from gfl2tool.services import app_update
    monkeypatch.setattr(app_update, "MAX_UPDATE_UNPACKED_BYTES", 8)
    payload = _zip([("a.txt", b"12345"), ("b.txt", b"67890")])
    with pytest.raises(ValueError, match="압축 해제"):
        ApplicationUpdater.validate_release_package(payload)


def test_update_helper_rechecks_zip_before_unpacking(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "rc7_updater_helper", Path(__file__).resolve().parents[1] / "tools" / "apply_program_update.py")
    assert spec and spec.loader
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    package = tmp_path / "update.zip"
    package.write_bytes(_zip([("src/a.py", b"a"), ("SRC/A.PY", b"b")]))
    with pytest.raises(RuntimeError, match="중복"):
        helper._extract_archive(package, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_layout_retries_valid_but_greedy_blocked_puzzle():
    # Four characters occupy two rows of the original 8x8 board, while a
    # 4x3 boss fits in a 4x4 board only if the characters share the last row.
    markers = [TacticMarker(kind="unit", row=r, col=c, label=str(i))
               for i, (r, c) in enumerate(((0, 0), (0, 3), (3, 0), (3, 3)))]
    markers.append(TacticMarker(kind="boss", row=0, col=0, width=4, height=3))
    step = TacticStep(rows=8, cols=8, markers=markers)
    resize_detected_grid(step, 4, 4, proportional=False)
    assert sorted((m.row, m.col) for m in step.markers if m.kind == "unit") == [(3, c) for c in range(4)]
    assert step.markers[-1].height == 3 and step.markers[-1].width == 4


def test_layout_cannot_fit_is_atomic_even_after_fallback():
    # The board area is smaller than total solid occupancy.
    markers = [TacticMarker(kind="unit", row=i // 8, col=i % 8) for i in range(12)]
    markers.append(TacticMarker(kind="boss", row=0, col=0, width=4, height=4))
    step = TacticStep(rows=8, cols=8, markers=markers)
    previous = deepcopy(step)
    with pytest.raises(ValueError, match="공간"):
        resize_detected_grid(step, 4, 4, proportional=False)
    assert step == previous


def test_snapshot_missing_item_is_unknown_not_zero(tmp_path):
    old = tmp_path / "old.zip"
    new = tmp_path / "new.zip"
    old.write_bytes(_zip([("items.csv", "item_id,quantity\n10,5\n11,4\n")]))
    new.write_bytes(_zip([("items.csv", "item_id,quantity\n10,1\n12,100\n")]))
    result = compare_user_csv_bundles(old, new)
    assert result["item_changes"] == [{"item_id": 10, "before": 5, "after": 1, "change": -4}]
    assert result["item_only_before"] == [11]
    assert result["item_only_after"] == [12]
    assert "수량 변화 미산정" in format_snapshot_diff(result)


def test_snapshot_rejects_duplicate_items_csv(tmp_path):
    old = tmp_path / "old.zip"
    new = tmp_path / "new.zip"
    # ZIP allows duplicate names; picking the last one would hide a bad export.
    with pytest.warns(UserWarning, match="Duplicate name: "):
        old.write_bytes(_zip([("items.csv", "item_id,quantity\n1,5\n"),
                              ("items.csv", "item_id,quantity\n1,99\n")]))
    new.write_bytes(_zip([("items.csv", "item_id,quantity\n1,8\n")]))
    with pytest.raises(ValueError, match="중복"):
        compare_user_csv_bundles(old, new)


def test_rc_update_can_discover_github_prerelease(monkeypatch, tmp_path):
    import gfl2tool.services.app_update as module
    monkeypatch.setattr(module, "__version__", "1.0.9-RC6")
    calls = []
    releases = [
        {"tag_name": "v1.0.8", "assets": [
            {"name": "GF2Tools-v1.0.8-win64.zip", "browser_download_url": "https://example.com/old"}]},
        {"tag_name": "v1.0.9-RC7", "prerelease": True, "assets": [
            {"name": "gfl2-tools-v1.0.9-RC7-changed-files.zip", "browser_download_url": "https://example.com/patch"},
            {"name": "gfl2-tools-v1.0.9-source-RC7.zip", "browser_download_url": "https://example.com/rc7"}]},
        {"tag_name": "v1.0.9-RC9", "draft": True, "assets": [
            {"name": "GF2Tools-v1.0.9-RC9-win64.zip", "browser_download_url": "https://example.com/draft"}]},
    ]
    updater = ApplicationUpdater(tmp_path)
    def fake_download(url, **kwargs):
        calls.append(url)
        return json.dumps(releases).encode()
    monkeypatch.setattr(updater, "_download", fake_download)
    result = updater._latest_release("https://github.com/example/gfl2tools/releases")
    assert calls == ["https://api.github.com/repos/example/gfl2tools/releases?per_page=30"]
    assert result["version"] == "1.0.9-RC7"
    assert result["download_url"].endswith("rc7")


def test_stable_update_uses_stable_latest_endpoint(monkeypatch, tmp_path):
    import gfl2tool.services.app_update as module
    monkeypatch.setattr(module, "__version__", "1.0.8")
    updater = ApplicationUpdater(tmp_path)
    seen = []
    def fake_download(url, **kwargs):
        seen.append(url)
        return json.dumps({"tag_name": "v1.0.9", "assets": [
            {"name": "gfl2-tools-v1.0.9-source.zip", "browser_download_url": "https://example.com/source"}]}).encode()
    monkeypatch.setattr(updater, "_download", fake_download)
    assert updater._latest_release("https://github.com/example/gfl2tools")['version'] == '1.0.9'
    assert seen == ['https://api.github.com/repos/example/gfl2tools/releases/latest']


def test_source_overlay_manifest_preserves_existing_font_without_shipping_it():
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("rc7_packager", root / "tools" / "package_release.py")
    assert spec and spec.loader
    packager = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(packager)
    files = [path for path in root.rglob("*") if path.is_file() and not packager.ignored(path)
             and path.suffix.lower() not in {".ttf", ".otf", ".ttc"}]
    manifest = json.loads(packager.source_manifest("1.0.9-RC7", files))
    font = "src/gfl2tool/resources/fonts/PretendardVariable.ttf"
    assert font in manifest["owned"]
    assert font not in manifest["files"]
