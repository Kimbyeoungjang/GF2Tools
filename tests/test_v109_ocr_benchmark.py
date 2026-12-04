from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _module():
    spec = importlib.util.spec_from_file_location("ocr_benchmark", ROOT / "tools/benchmark_tactic_ocr.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_benchmark_exact_grid_and_marker_scores():
    mod = _module()
    expected = [{"rows": 9, "cols": 9, "markers": [
        {"kind": "boss", "row": 2, "col": 2, "width": 2, "height": 2},
        {"kind": "unit", "row": 4, "col": 5, "label": "네"},
    ]}]
    actual = [{"rows": 9, "cols": 9, "markers": [
        {"kind": "boss", "row": 2, "col": 2, "width": 2, "height": 2},
        {"kind": "unit", "row": 4, "col": 5, "label": "가"},
    ]}]
    summary = mod.compare_boards(expected, actual)
    assert summary["grid_accuracy"] == 1
    assert summary["markers_correct"] == 1
    assert summary["marker_precision"] == 0.5
    assert summary["marker_recall"] == 0.5


def test_benchmark_empty_boards_and_no_expected_objects():
    mod = _module()
    summary = mod.compare_boards([{"rows": 4, "cols": 4, "markers": []}],
                                 [{"rows": 5, "cols": 4, "markers": []}])
    assert summary["grid_accuracy"] == 0
    assert summary["marker_precision"] == 1
    assert summary["marker_recall"] == 1
