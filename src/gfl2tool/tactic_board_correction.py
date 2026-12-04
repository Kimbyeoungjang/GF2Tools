"""Deterministic, bounded manual corrections to an OCR tactic grid."""
from __future__ import annotations

from .tactics import MIN_GRID_EDGE, MAX_GRID_EDGE, TacticMarker, TacticStep


def resize_detected_grid(step: TacticStep, rows: int, cols: int, *,
                         proportional: bool = False) -> None:
    """Resize an OCR board atomically; never silently discard an object.

    Proportional mode scales positions/rectangles (e.g. 13x13 -> 8x8).
    Manual mode preserves their sizes and relocates only what no longer fits.
    Both modes keep solid pieces separate and reject impossible layouts without
    modifying the grid. Cover edges and arrows are non-solid annotations.
    """
    rows, cols = int(rows), int(cols)
    if not (MIN_GRID_EDGE <= rows <= MAX_GRID_EDGE and MIN_GRID_EDGE <= cols <= MAX_GRID_EDGE):
        raise ValueError(f"격자 크기는 {MIN_GRID_EDGE}~{MAX_GRID_EDGE}칸이어야 합니다.")
    # Both manual and proportional changes use the same atomic layout planner.
    # The old manual branch silently clipped multi-cell bosses and could put
    # units inside obstacles.  When proportional=False, keep each marker's
    # original size and move it only as far as needed to fit the new board.
    old_rows = step.rows if step.rows is not None else rows
    old_cols = step.cols if step.cols is not None else cols
    if old_rows == rows and old_cols == cols:
        step.rows, step.cols = rows, cols
        return

    def scaled(value: int, old: int, new: int) -> int:
        return max(0, min(new - 1, round((value + 0.5) * new / max(old, 1) - 0.5)))

    updates: dict[int, tuple[int, int, int, int, int | None, int | None]] = {}
    active = list(enumerate(step.markers))
    # Prefer characters, then bosses, then impassable terrain. Do not claim
    # that the first greedy choice proves the board is impossible to pack.
    priority = {"unit": 0, "summon": 0, "custom": 0, "boss": 1, "blocked": 2}
    pieces: list[tuple[int, int, int, int, int, int]] = []
    for idx, marker in sorted(((i, m) for i, m in active if m.kind in priority),
                              key=lambda it: (priority[it[1].kind], -(it[1].width * it[1].height), it[0])):
        if proportional:
            width = min(cols, max(1, round(marker.width * cols / old_cols)))
            height = min(rows, max(1, round(marker.height * rows / old_rows)))
            if marker.width == 1:
                width = 1
            if marker.height == 1:
                height = 1
            target_row = round((marker.row + marker.height / 2) * rows / old_rows - height / 2)
            target_col = round((marker.col + marker.width / 2) * cols / old_cols - width / 2)
        else:
            width, height = max(1, marker.width), max(1, marker.height)
            if width > cols or height > rows:
                raise ValueError(
                    f"{rows}×{cols} 격자에 {marker.kind} 객체의 기존 크기 "
                    f"{width}×{height}칸을 유지할 공간이 없습니다."
                )
            target_row, target_col = marker.row, marker.col
        target_row = max(0, min(rows - height, target_row))
        target_col = max(0, min(cols - width, target_col))
        pieces.append((idx, width, height, target_row, target_col, priority[marker.kind]))

    if sum(w * h for _, w, h, _, _, _ in pieces) > rows * cols:
        raise ValueError(f"{rows}×{cols} 격자에 모든 객체를 배치할 공간이 없습니다.")

    def ordered_spots(piece: tuple[int, int, int, int, int, int]):
        _, width, height, target_row, target_col, _ = piece
        return sorted(((r, c) for r in range(rows - height + 1)
                       for c in range(cols - width + 1)),
                      key=lambda rc: (abs(rc[0] - target_row) + abs(rc[1] - target_col),
                                      abs(rc[0] - target_row), abs(rc[1] - target_col), rc))

    def greedy(items):
        placed: dict[int, tuple[int, int, int, int, int | None, int | None]] = {}
        occupied: set[tuple[int, int]] = set()
        for piece in items:
            idx, width, height, *_ = piece
            for row, col in ordered_spots(piece):
                cells = {(r, c) for r in range(row, row + height) for c in range(col, col + width)}
                if not cells.isdisjoint(occupied):
                    continue
                occupied.update(cells)
                placed[idx] = (row, col, width, height, None, None)
                break
            else:
                return None
        return placed

    # The normal path preserves character placement priority. If that first
    # fit blocks a large boss despite there being enough room elsewhere,
    # explore a bounded alternative with large rectangles reserved first.
    planned = greedy(pieces)
    if planned is None:
        constrained = sorted(pieces, key=lambda piece: (-piece[1] * piece[2], piece[5], piece[0]))
        planned = greedy(constrained)
    if planned is None and len(pieces) <= 12:
        # Small puzzle fallback: bounded backtracking. It can rearrange
        # several objects at once instead of falsely declaring a valid board
        # impossible. Hard node limit prevents a sluggish GUI on dense boards.
        constrained = sorted(pieces, key=lambda piece: (-piece[1] * piece[2], piece[5], piece[0]))
        options = [(piece, ordered_spots(piece)) for piece in constrained]
        visited = 0
        occupied: set[tuple[int, int]] = set()
        current: dict[int, tuple[int, int, int, int, int | None, int | None]] = {}

        def search(depth: int) -> bool:
            nonlocal visited
            if depth == len(options):
                return True
            piece, spots = options[depth]
            idx, width, height, *_ = piece
            for row, col in spots:
                visited += 1
                if visited > 12_000:
                    return False
                cells = {(r, c) for r in range(row, row + height) for c in range(col, col + width)}
                if not cells.isdisjoint(occupied):
                    continue
                occupied.update(cells)
                current[idx] = (row, col, width, height, None, None)
                if search(depth + 1):
                    return True
                occupied.difference_update(cells)
                del current[idx]
            return False

        if search(0):
            planned = current
    if planned is None:
        raise ValueError(
            f"{rows}×{cols} 격자에 모든 객체를 겹치지 않게 배치할 공간이 없습니다. "
            "격자 크기를 늘리거나 불필요한 장애물을 정리해 주세요."
        )
    updates.update(planned)

    for idx, marker in active:
        if idx in updates:
            continue
        r = scaled(marker.row, old_rows, rows) if proportional else min(rows - 1, max(0, marker.row))
        c = scaled(marker.col, old_cols, cols) if proportional else min(cols - 1, max(0, marker.col))
        if not proportional and (marker.width > cols or marker.height > rows):
            raise ValueError(f"{rows}×{cols} 격자에 객체 크기를 유지할 공간이 없습니다.")
        w = min(cols, max(1, marker.width))
        h = min(rows, max(1, marker.height))
        # Clamp the origin to fit the whole rectangle; do not silently shrink
        # cover/annotation geometry just because it sat near the former edge.
        r = min(r, rows - h)
        c = min(c, cols - w)
        tr = (scaled(marker.to_row, old_rows, rows) if proportional else max(0, min(rows - 1, marker.to_row))) if marker.to_row is not None else None
        tc = (scaled(marker.to_col, old_cols, cols) if proportional else max(0, min(cols - 1, marker.to_col))) if marker.to_col is not None else None
        updates[idx] = (r, c, w, h, tr, tc)
    # Commit only after the full layout was proved valid.
    for idx, marker in active:
        marker.row, marker.col, marker.width, marker.height, tr, tc = updates[idx]
        if marker.kind == "arrow":
            marker.to_row, marker.to_col = tr, tc
    step.rows, step.cols = rows, cols


def can_place_marker_without_overlap(marker: TacticMarker, step: TacticStep, *,
                                      row: int, col: int, width: int, height: int) -> bool:
    """Check a solid marker placement without modifying the original object."""
    rows, cols = step.rows or 12, step.cols or 12
    if width < 1 or height < 1 or row < 0 or col < 0 or row + height > rows or col + width > cols:
        return False
    # Arrow endpoints and cover edges deliberately do not occupy a full tile.
    if marker.kind in {"arrow", "cover"}:
        return True
    for other in step.markers:
        if other is marker or other.kind in {"arrow", "cover"}:
            continue
        if not (col + width <= other.col or other.col + other.width <= col
                or row + height <= other.row or other.row + other.height <= row):
            return False
    return True


def can_resize_marker_without_overlap(marker: TacticMarker, step: TacticStep, *,
                                      width: int, height: int) -> bool:
    return can_place_marker_without_overlap(marker, step, row=marker.row, col=marker.col,
                                           width=width, height=height)


def correct_marker_geometry(marker: TacticMarker, rows: int, cols: int, *,
                            row: int, col: int, width: int, height: int) -> None:
    """Place and resize an OCR object with inclusive, 0-based coordinates."""
    rows, cols = int(rows), int(cols)
    if not (MIN_GRID_EDGE <= rows <= MAX_GRID_EDGE and MIN_GRID_EDGE <= cols <= MAX_GRID_EDGE):
        raise ValueError("유효하지 않은 격자 크기입니다.")
    row, col, width, height = map(int, (row, col, width, height))
    if not (0 <= row < rows and 0 <= col < cols):
        raise ValueError("지정한 위치가 격자 밖입니다.")
    if width < 1 or height < 1:
        raise ValueError("객체 크기는 최소 1칸이어야 합니다.")
    marker.row, marker.col = row, col
    marker.width = min(width, cols - col)
    marker.height = min(height, rows - row)
    if marker.kind == "arrow":
        if marker.to_row is not None:
            marker.to_row = max(0, min(rows - 1, int(marker.to_row)))
        if marker.to_col is not None:
            marker.to_col = max(0, min(cols - 1, int(marker.to_col)))


# UI ordering does not mutate OCR source marker order or shared step exports.
MARKER_DISPLAY_PRIORITY = {
    "unit": 0, "summon": 0, "custom": 0,
    "boss": 1, "blocked": 2, "cover": 3, "arrow": 4,
}


def markers_for_editor(markers: list[TacticMarker]) -> list[TacticMarker]:
    """Show characters, bosses and obstacles in stable order."""
    return sorted(markers, key=lambda m: MARKER_DISPLAY_PRIORITY.get(m.kind, 5))


def first_available_marker_cell(step: TacticStep) -> tuple[int, int] | None:
    """Choose a free cell for a newly added solid marker, or reject a full grid."""
    rows, cols = step.rows or 12, step.cols or 12
    occupied = {
        (r, c)
        for marker in step.markers if marker.kind not in {"arrow", "cover"}
        for r in range(max(0, marker.row), min(rows, marker.row + marker.height))
        for c in range(max(0, marker.col), min(cols, marker.col + marker.width))
    }
    return next(((r, c) for r in range(rows) for c in range(cols)
                 if (r, c) not in occupied), None)
