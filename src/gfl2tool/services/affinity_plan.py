"""Bounded affinity item planner independent of Qt and imported CSV layout.

Objective: reach the requested points with the smallest overfill; among equal
points, minimize consumed items.  No inventory is ever mutated by this service.
"""
from __future__ import annotations

from array import array
from collections import deque
from dataclasses import dataclass
from math import gcd
from typing import Sequence

MAX_PLAN_POINTS = 150_000
INFINITY = 1_000_000_000


@dataclass(frozen=True)
class AffinityPlan:
    quantities: tuple[int, ...]
    points: int
    requested: int

    @property
    def remaining(self) -> int:
        return max(0, self.requested - self.points)

    @property
    def excess(self) -> int:
        return max(0, self.points - self.requested)

    @property
    def complete(self) -> bool:
        return self.points >= self.requested

    @property
    def item_count(self) -> int:
        return sum(self.quantities)


def optimal_affinity_plan(
    required: int, effective_points: Sequence[int], owned_counts: Sequence[int],
) -> AffinityPlan:
    """Return a reproducible, inventory-bounded optimal allocation.

    When inventory is insufficient, all usable stock is selected and the
    unmet requirement is reported.  A zero-point item is never consumed.
    This method is deliberately bounded to game-scale inputs; callers should
    never run it on arbitrary untrusted giant requirements on the GUI thread.
    """
    if type(required) is not int or not 0 <= required <= MAX_PLAN_POINTS:
        raise ValueError("필요 결합도가 지원하는 범위를 벗어났습니다.")
    if len(effective_points) != len(owned_counts) or len(effective_points) > 100:
        raise ValueError("선물 종류와 보유 수량 정보가 맞지 않습니다.")
    points = []
    stocks = []
    for value, count in zip(effective_points, owned_counts):
        if type(value) is not int or type(count) is not int or not 0 <= value <= 10_000 or count < 0:
            raise ValueError("결합도와 수량은 0 이상의 정수여야 합니다.")
        points.append(value)
        stocks.append(count if value > 0 else 0)
    empty = tuple(0 for _ in points)
    if not required or not any(stocks):
        return AffinityPlan(empty, 0, required)

    available = sum(value * count for value, count in zip(points, stocks))
    if available < required:
        return AffinityPlan(tuple(stocks), available, required)

    # Any minimal satisfying combination can be reduced until its overfill is
    # strictly below the highest single item value.
    limit = min(available, required + max(value for value, stock in zip(points, stocks) if stock) - 1)
    # Reachable totals are multiples of the GCD of usable item values.
    # Compress the DP without changing the original score or tie order.
    scale = gcd(*(value for value, stock in zip(points, stocks) if stock))
    scaled_required = (required + scale - 1) // scale
    limit //= scale
    scaled_points = [value // scale if stock else 0 for value, stock in zip(points, stocks)]
    previous = array('i', [INFINITY]) * (limit + 1)
    previous[0] = 0
    choices: list[array | None] = []
    for value, stock in zip(scaled_points, stocks):
        if not value or not stock:
            choices.append(None)
            continue
        stock = min(stock, limit // value)
        current = array('i', [INFINITY]) * (limit + 1)
        used = array('I', [0]) * (limit + 1)
        for residue in range(min(value, limit + 1)):
            window: deque[tuple[int, int]] = deque()
            steps = (limit - residue) // value
            for k in range(steps + 1):
                pos = residue + k * value
                old = previous[pos]
                if old < INFINITY:
                    score = old - k
                    while window and score < window[-1][0]:
                        window.pop()
                    window.append((score, k))
                while window and window[0][1] < k - stock:
                    window.popleft()
                if window:
                    current[pos] = window[0][0] + k
                    used[pos] = k - window[0][1]
        choices.append(used)
        previous = current
    chosen_points = next((total for total in range(scaled_required, limit + 1)
                          if previous[total] < INFINITY), None)
    if chosen_points is None:
        # This cannot happen when available >= required, but signal an error
        # rather than displaying a false '0 remaining' result.
        raise RuntimeError("선물 조합 계산 결과가 일치하지 않습니다.")
    allocation = [0] * len(points)
    cursor = chosen_points
    for index in range(len(points) - 1, -1, -1):
        used = choices[index]
        quantity = used[cursor] if used is not None else 0
        allocation[index] = quantity
        cursor -= quantity * scaled_points[index]
    if cursor != 0 or any(q > cap for q, cap in zip(allocation, stocks)):
        raise RuntimeError("선물 조합 검증에 실패했습니다.")
    return AffinityPlan(tuple(allocation), chosen_points * scale, required)


@dataclass(frozen=True)
class AffinityUseRow:
    name: str
    category: str
    points_per_item: int
    quantity: int

    @property
    def points(self) -> int:
        return self.points_per_item * self.quantity


def planned_affinity_rows(items: Sequence[object], effective_points: Sequence[int],
                          planned_counts: Sequence[int]) -> tuple[AffinityUseRow, ...]:
    """Describe the currently selected plan, independently of the remaining goal."""
    if not (len(items) == len(effective_points) == len(planned_counts)):
        raise ValueError('선물 사용 계획 길이가 맞지 않습니다.')
    result = []
    for item, points, count in zip(items, effective_points, planned_counts):
        if type(points) is not int or points < 0 or type(count) is not int or count < 0:
            raise ValueError('선물 사용 계획 값이 올바르지 않습니다.')
        if count:
            result.append(AffinityUseRow(str(item.name), str(item.category_label), points, count))
    return tuple(result)
