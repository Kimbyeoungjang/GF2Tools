"""Evaluate GF2Tools tactic image recognition against user-annotated ground truth.

Example manifest (paths relative to manifest directory):
{
  "cases": [{
    "image": "tactic-01.png",
    "boards": [{"rows": 9, "cols": 9, "markers": [
      {"kind": "boss", "row": 2, "col": 3, "width": 2, "height": 2},
      {"kind": "unit", "row": 5, "col": 1, "label": "네"}
    ]}]
  }]
}

An empty board is a legitimate labeled board. All marker kinds/coordinates
must match for exact precision/recall; labels are compared for unit/summon.
This tool is opt-in, reads only local images, and does not change game data.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from time import perf_counter
from typing import Any


def marker_signature(marker: dict[str, Any]) -> tuple[str, int, int, int, int, str]:
    kind = str(marker.get("kind") or "")
    if kind not in {"unit", "summon", "boss", "blocked", "cover", "arrow"}:
        raise ValueError(f"unknown marker kind: {kind}")
    return (
        kind, int(marker.get("row", 0)), int(marker.get("col", 0)),
        int(marker.get("width", 1)), int(marker.get("height", 1)),
        str(marker.get("label") or "").strip() if kind in {"unit", "summon"} else "",
    )


def compare_boards(expected: list[dict[str, Any]], actual: list[dict[str, Any]]) -> dict[str, Any]:
    grid_correct = 0
    expected_markers: Counter = Counter()
    actual_markers: Counter = Counter()
    for idx, board in enumerate(expected):
        if idx < len(actual):
            got = actual[idx]
            grid_correct += int(
                int(board["rows"]) == int(got["rows"])
                and int(board["cols"]) == int(got["cols"])
            )
        for marker in board.get("markers", []):
            expected_markers[(idx, marker_signature(marker))] += 1
    for idx, board in enumerate(actual):
        for marker in board.get("markers", []):
            actual_markers[(idx, marker_signature(marker))] += 1
    true_positive = sum((expected_markers & actual_markers).values())
    expected_count = sum(expected_markers.values())
    actual_count = sum(actual_markers.values())
    return {
        "boards_expected": len(expected), "boards_found": len(actual),
        "grid_correct": grid_correct,
        "grid_accuracy": round(grid_correct / len(expected), 4) if expected else None,
        "markers_expected": expected_count, "markers_found": actual_count,
        "markers_correct": true_positive,
        "marker_precision": round(true_positive / actual_count, 4) if actual_count else (1.0 if not expected_count else 0.0),
        "marker_recall": round(true_positive / expected_count, 4) if expected_count else (1.0 if not actual_count else 0.0),
    }


def evaluate(manifest: Path) -> dict[str, Any]:
    root = manifest.resolve().parent
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    cases = payload.get("cases") if isinstance(payload, dict) else None
    if not isinstance(cases, list) or not cases:
        raise ValueError("manifest needs a nonempty cases array")
    # Import application dependencies only when running actual image evaluation;
    # pure comparison tests can execute without OCR/Tesseract/Qt installed.
    from gfl2tool.tactic_image_import import import_tactic_image
    report = []
    for case in cases:
        if not isinstance(case, dict) or not isinstance(case.get("boards"), list):
            raise ValueError("every case needs image and boards")
        path = (root / str(case.get("image") or "")).resolve()
        if not path.is_file() or not path.is_relative_to(root):
            raise ValueError("test image must be a local file beside the manifest")
        start = perf_counter()
        try:
            result = import_tactic_image(path)
            actual = [
                {
                    "rows": board.rows,
                    "cols": board.cols,
                    "markers": [dict(marker.__dict__) for marker in board.markers],
                }
                for board in result.boards
            ]
            score = compare_boards(case["boards"], actual)
            score["reported_confidence"] = result.confidence
            score["error"] = None
        except (OSError, ValueError, RuntimeError) as exc:
            score = {"error": str(exc), "boards_expected": len(case["boards"]), "boards_found": 0}
        score["image"] = path.name
        score["elapsed_seconds"] = round(perf_counter() - start, 3)
        report.append(score)
    return {"cases": report, "total": len(report), "failures": sum(bool(row["error"]) for row in report)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate tactic image recognition against labeled images")
    parser.add_argument("manifest", type=Path, help="JSON ground truth and local image filenames")
    parser.add_argument("--output", type=Path, help="optional JSON results file")
    args = parser.parse_args(argv)
    data = evaluate(args.manifest)
    printed = json.dumps(data, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(printed + "\n", encoding="utf-8")
    else:
        print(printed)
    return int(data["failures"] > 0)


if __name__ == "__main__":
    sys.exit(main())
