from __future__ import annotations

import json
import math
from collections import Counter, OrderedDict, defaultdict
from functools import lru_cache
from fractions import Fraction
from itertools import combinations
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from .. import reference
from ..repository import Repository
from .dolls import DollCharacterResolver
from .formation_support_optimizer import COOP_KEYS
from .remolding_recommendation import RemoldingRecommendationService

# The current planner owns one physical equipment domain: remoldings.
FORMATION_AUTO_CATEGORIES = frozenset({"remolding"})
# Bound exact searches by actual complete assignments, not inventory size.
_MAX_EXACT_ALLOCATION_STATES = 2400
_MAX_LOCAL_METRIC_CACHE = 4096


def _hungarian_max(weights: list[list[float]], should_cancel: Callable[[], bool] | None = None) -> list[int | None]:
    """Maximum-weight rectangular assignment. Returns column per row.

    Dummy zero-score columns are appended so every row can remain unassigned.
    Invalid choices should use a large negative score.
    """
    if not weights:
        return []
    # NaN/Inf scores can poison the Hungarian cost matrix and prevent progress.
    # Fail clearly rather than leaving the optimizer thread in a nonterminating
    # loop when a user-edited weight is invalid.
    try:
        valid = all(type(weight) in (int, float) and math.isfinite(weight) for row in weights for weight in row)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("리몰딩 배치 점수에 올바르지 않은 값이 있습니다.") from exc
    if not valid:
        raise ValueError("리몰딩 배치 점수에 NaN 또는 무한대가 포함되어 있습니다.")
    if should_cancel and should_cancel():
        raise InterruptedError("작업이 취소되었습니다.")
    n = len(weights)
    real_m = max((len(r) for r in weights), default=0)
    m = max(real_m + n, n)
    padded = [list(r) + [-1e12] * (real_m - len(r)) + [0.0] * n for r in weights]
    max_w = max(0.0, max(max(r) for r in padded))
    # Hungarian implementation for min-cost assignment, n <= m.
    u = [0.0] * (n + 1)
    v = [0.0] * (m + 1)
    p = [0] * (m + 1)
    way = [0] * (m + 1)
    for i in range(1, n + 1):
        if should_cancel and should_cancel():
            raise InterruptedError("작업이 취소되었습니다.")
        p[0] = i
        j0 = 0
        minv = [math.inf] * (m + 1)
        used = [False] * (m + 1)
        while True:
            if should_cancel and should_cancel():
                raise InterruptedError("작업이 취소되었습니다.")
            used[j0] = True
            i0 = p[j0]
            delta = math.inf
            j1 = 0
            for j in range(1, m + 1):
                if used[j]:
                    continue
                cost = max_w - padded[i0 - 1][j - 1]
                cur = cost - u[i0] - v[j]
                if cur < minv[j]:
                    minv[j] = cur
                    way[j] = j0
                if minv[j] < delta:
                    delta = minv[j]
                    j1 = j
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    ans: list[int | None] = [None] * n
    for j in range(1, m + 1):
        if p[j]:
            row = p[j] - 1
            col = j - 1
            if col < real_m and padded[row][col] > 0:
                ans[row] = col
    return ans


def _piece_factor(remolding_id: int, slots: list[dict[str, Any]]) -> str | None:
    # Standard families are stable in imported inventory. Unknown/special IDs
    # fall back to the dominant factor of their rolled options.
    rid = int(remolding_id)
    prefix4 = str(rid)[:4]
    standard = {
        "9841": "bulwark", "9851": "bulwark",
        "9842": "vanguard", "9852": "vanguard",
        "9843": "support", "9853": "support",
        "9844": "sentinel", "9854": "sentinel",
    }
    if prefix4 in standard:
        return standard[prefix4]
    # Unknown/special IDs still expose the physical family through their major
    # rolled option. Minor rolls can cross families, so never infer the piece
    # family from a majority of minor-option factors when a major is known.
    options = reference.remolding_options()
    code_index = reference.remolding_code_index()
    for slot in slots:
        option_key = str(slot.get("option_key") or "")
        if not option_key:
            option_key = str(code_index.get(str(slot.get("code") or "").lower(), {}).get("option_key") or "")
        option = options.get(option_key) or {}
        if bool(option.get("isMajor")):
            factor = str(option.get("factorType") or slot.get("factor_type") or "")
            if factor:
                return factor
    factors = [s.get("factor_type") for s in slots if s.get("factor_type")]
    if not factors:
        return None
    counts = Counter(factors)
    best_count = max(counts.values())
    tied = {k for k, v in counts.items() if v == best_count}
    return next((x for x in factors if x in tied), None)


@dataclass(slots=True)
class OptimizedMember:
    doll_id: int
    remolding_uids: list[str]
    scores: dict[str, float]
    notes: dict[str, str]
    remolding_target_status: list[dict[str, Any]]


_REMOLDING_FACTORS = ("sentinel", "vanguard", "bulwark", "support")


def _raise_if_cancelled(should_cancel: Callable[[], bool] | None) -> None:
    if should_cancel and should_cancel():
        raise InterruptedError("작업이 취소되었습니다.")


@lru_cache(maxsize=32768)
def _exact_weighted_score(score: str, multiplier: str) -> Fraction:
    return Fraction(score) * Fraction(multiplier)


def _bounded_allocation_count(required: tuple[int, ...], available: int, cap: int,
                              should_cancel=None) -> int:
    """Exact count up to cap, or cap+1 if enumeration would exceed it."""
    _raise_if_cancelled(should_cancel)
    required = tuple(n for n in required if n > 0)
    demand = sum(required)
    if available >= demand:
        # Full supply forces each destination to take its entire capacity.
        count, left = 1, available
        for need in required:
            _raise_if_cancelled(should_cancel)
            count *= math.comb(left, need)
            if count > cap:
                return cap + 1
            left -= need
        return min(count, cap + 1)
    # Short supply uses every item. Count unordered groups, stopping as
    # soon as a positive partial sum establishes that the budget is exceeded.
    suffix = [0] * (len(required) + 1)
    for index in range(len(required) - 1, -1, -1):
        suffix[index] = suffix[index + 1] + required[index]

    @lru_cache(maxsize=None)
    def count_ways(index: int, left: int) -> int:
        _raise_if_cancelled(should_cancel)
        if not left:
            return 1
        if index == len(required):
            return 0
        total = 0
        for take in range(max(0, left - suffix[index + 1]), min(required[index], left) + 1):
            total += math.comb(left, take) * count_ways(index + 1, left - take)
            if total > cap:
                return cap + 1
        return total

    return min(count_ways(0, available), cap + 1)


class _RemoldingAllocationPlanner:
    """Internal staged planner for global physical-remolding allocation.

    The public contract remains :meth:`EquipmentOptimizer.allocate_remoldings`.
    This class deliberately separates input normalization, inventory decoding,
    assignment search, saturation repair and result rendering so policy changes
    can be tested one stage at a time without changing the external API.
    """

    def __init__(
        self,
        optimizer: "EquipmentOptimizer",
        character_keys: Iterable[str],
        *,
        priority_factors: dict[str, set[str]] | None,
        priority_multiplier: float,
        targets_by_character: dict[str, dict[str, Any]] | None,
        priority_character_keys: set[str] | None,
        character_priority_order: Iterable[str] | None,
        character_level_override: int | None,
        should_cancel: Callable[[], bool] | None,
        excluded_uids: set[str] | None = None,
        on_progress: Callable[[dict], None] | None = None,
        exhaustive_limit: int | None = None,
        search_mode: str = "auto",
    ) -> None:
        self.on_progress = on_progress
        if exhaustive_limit is not None and (type(exhaustive_limit) is not int or not 1 <= exhaustive_limit <= 1_000_000):
            raise ValueError("전수탐색 제한은 1~1,000,000 조합입니다.")
        if search_mode not in {"fast", "auto", "exact"} or (search_mode == "fast" and exhaustive_limit is not None):
            raise ValueError("리몰딩 계산 방식이 올바르지 않습니다.")
        self.search_mode = search_mode
        self.exhaustive_limit = exhaustive_limit
        self.optimizer = optimizer
        self.repo = optimizer.repo
        self.recommendation = optimizer.recommendation
        self.should_cancel = should_cancel
        self.excluded_uids = {str(uid) for uid in (excluded_uids or set())}
        # Do not silently drop unknown Dolls: this can produce a "successful"
        # partial formation without the character that the user requested.
        # Duplicates are also normalized so one Doll cannot reserve two sets.
        supplied = [str(k).strip() for k in character_keys if str(k).strip()]
        unknown = sorted({key for key in supplied if not self.recommendation.has_character(key)})
        if unknown:
            raise ValueError("등록되지 않은 인형 규칙: " + ", ".join(unknown[:8]))
        raw_keys = list(dict.fromkeys(supplied))
        requested_order: list[str] = []
        seen_priority: set[str] = set()
        if character_priority_order is not None:
            for raw_key in character_priority_order:
                key = str(raw_key)
                if key in raw_keys and key not in seen_priority:
                    seen_priority.add(key)
                    requested_order.append(key)
        self.has_explicit_character_priority = character_priority_order is not None
        self.character_priority_order = requested_order + [
            key for key in raw_keys if key not in seen_priority
        ]
        self.keys = (
            list(self.character_priority_order)
            if self.has_explicit_character_priority
            else raw_keys
        )
        self.character_priority_rank = {
            key: index + 1 for index, key in enumerate(self.character_priority_order)
        }
        self.characters = {key: self.recommendation.get_character(key) for key in self.keys}
        # A pre-release Doll with a known duty gets an editable provisional
        # six-slot allocation. An entirely unknown duty has *no* slot rules;
        # silently returning a zero-piece "optimal" solution would be false.
        missing_slots = [
            key for key, char in self.characters.items()
            if sum(max(0, int(spec.get("count") or 0))
                   for spec in char.get("slotDistribution", [])) != 6
        ]
        if missing_slots:
            raise ValueError("장착 칸 구성을 먼저 설정하세요: " + ", ".join(missing_slots[:8]))
        self.priority_character_keys = {
            str(k) for k in (priority_character_keys or set()) if str(k) in self.keys
        }
        self.priority_factors = {str(k): set(v) for k, v in (priority_factors or {}).items()}
        self.priority_multiplier = max(1.0, min(float(priority_multiplier), 10.0))
        self.raw_targets = {str(k): dict(v) for k, v in (targets_by_character or {}).items()}
        self.character_level_override = (
            max(0, min(60, int(character_level_override)))
            if character_level_override is not None
            else None
        )

        self.targets: dict[str, dict[str, dict[str, int]]] = {}
        self.priorities: list[int] = []
        self.importance: dict[int, float] = {}
        self.piece_rows: list[dict[str, Any]] = []
        self.pieces_by_factor: dict[str, list[dict[str, Any]]] = {factor: [] for factor in _REMOLDING_FACTORS}
        self.character_levels: dict[str, int] = {}
        self.phenomenon_goal_stage: dict[str, str] = {}
        self.phenomenon_goal: dict[str, dict[str, int]] = {}
        self.phenomenon_rules_complete = True
        self.unverified_character_keys: list[str] = []
        self.score_cache: dict[str, dict[str, dict[str, Any]]] = {}
        self._search_candidates: dict[str, list[dict[str, Any]]] | None = None

    def _report_progress(self, detail: str, done: int | None = None,
                         total: int | None = None, unit: str = '작업') -> None:
        if self.on_progress:
            event = {'detail': detail}
            if done is not None and total is not None and total > 0:
                event.update(work_done=done, work_total=total, work_unit=unit)
            self.on_progress(event)

    def run(self) -> dict[str, Any]:
        self._report_progress('리몰딩 데이터 준비')
        self._prepare_targets()
        self._prepare_inventory()
        if self.search_mode == 'exact' and self.exhaustive_limit is None and self.allocation_count(1_000_000) <= 1_000_000:
            self.exhaustive_limit = 1_000_000
        if self.exhaustive_limit is not None and self.allocation_count(self.exhaustive_limit) > self.exhaustive_limit:
            raise ValueError("전수탐색 조합 수가 지정한 한도를 초과합니다. 대상 인형을 줄이거나 일반 계산을 선택하세요.")
        self._prepare_phenomenon_goals()
        if self.search_mode == "exact" and not self.phenomenon_rules_complete:
            raise ValueError("정확 모드: 현상 발동 규칙 자료 부족으로 최적성 증명 불가")
        self._prepare_scores()
        self._search_candidates = {factor: self._equivalent_candidates(factor)
                                   for factor in _REMOLDING_FACTORS}
        self._report_progress('배치 탐색 시작')
        allocations = self._search_best_allocation()
        self._report_progress('목표 달성 재조정')
        allocations = self._saturation_rebalance(allocations)
        if self.search_mode != 'fast':
            self._report_progress('인형 간 교환 재조정')
            allocations = self._global_swap_rebalance(allocations)
        self._exact_small_proven = False
        if self.search_mode != 'fast':
            self._report_progress('소규모 전수탐색 확인')
            allocations = self._exact_small_improvement(allocations)
        if self.exhaustive_limit is not None and not self._exact_small_proven:
            raise ValueError("모든 후보의 점수를 검증하지 못해 전수탐색을 완료할 수 없습니다.")
        if not self._exact_small_proven and self.search_mode != 'fast':
            self._report_progress('현상 미달 복수 교체 탐색')
            allocations = self._paired_phenomenon_rebalance(allocations)
        if not self._valid_allocation(allocations):
            raise ValueError("리몰딩 배치 검증 실패: 보유 UID 또는 장착 수량 불일치")
        # The exhaustive oracle remains the source of truth for tiny inputs.
        # CP-SAT extends exact optimization to larger sets when installed.
        # Crucially, keep the old allocation unless the *actual existing* metric
        # verifies the returned candidate is not worse.
        from .remolding_cpsat import solve
        from .remolding_cpsat import SolverResult
        if self.search_mode == 'fast':
            solver = SolverResult(None, "heuristic_only", False, 0.0)
        elif self._exact_small_proven:
            # A completed independent proof needs no additional native solve.
            solver = SolverResult(None, "not_needed", False, 0.0)
        else:
            try:
                self._report_progress('최적화 솔버 준비')
                solver = solve(self, allocations, should_cancel=self.should_cancel,
                               time_limit=None if self.search_mode == "exact" else (30.0 if len(self.keys) == 1 else 60.0),
                               **({"max_binary_variables": 100_000} if self.search_mode == "exact" else {}),
                               on_progress=lambda done, total: self._report_progress(
                                   '정수 최적화 단계', done, total, '목표'))
            except (ValueError, TypeError, OverflowError, RuntimeError, AttributeError):
                # Solver/native-model API errors must never discard a valid plan.
                solver = SolverResult(None, "model_error", False, 0.0)
        used_solver = False
        if solver.allocation is not None and not self._valid_allocation(solver.allocation):
            solver.status = "invalid_solution"
            solver.optimal = False
        elif solver.allocation is not None:
            baseline = self._allocation_metric(allocations, *self._status_summaries(allocations))
            candidate = self._allocation_metric(solver.allocation, *self._status_summaries(solver.allocation))
            if self._exact_small_proven and candidate > baseline:
                # Independent exhaustive enumeration and solver evaluation
                # cannot both be right. Keep the independently audited oracle.
                solver.status = "oracle_mismatch"
                solver.optimal = False
            elif candidate >= baseline:
                allocations = solver.allocation
                used_solver = True
            elif solver.optimal:
                # A purported proof that contradicts our independent evaluator
                # is unsafe, including potential future objective changes.
                solver.status = "metric_mismatch"
                solver.optimal = False
        self._report_progress('리몰딩 결과 검증')
        result = self._build_result(allocations)
        # Report the engine that supplied the FINAL allocation, not merely a
        # solver we attempted. An exact exhaustive proof remains valid when
        # an optional solver is absent, rejects input, or fails to build.
        rules_complete = self.phenomenon_rules_complete
        # Solver flags are only a proof when *all* lexicographic objectives
        # were completed. Incomplete/missing candidates cannot advertise an
        # OPTIMAL result, regardless of a stale or incorrect status string.
        cp_certified = bool(
            used_solver and solver.optimal and solver.status == "optimal"
            and solver.phases_total > 0
            and solver.phases_done == solver.phases_total
        )
        certified = self._exact_small_proven or cp_certified
        displayed_status = ("optimal" if self._exact_small_proven
                            else "invalid_solution" if not used_solver and solver.status == "optimal"
                            else "feasible" if used_solver and solver.status == "optimal" and not cp_certified
                            else solver.status)
        if self.search_mode == 'exact' and not (rules_complete and certified):
            raise ValueError(f"정확 모드: 최적성 증명 실패 ({solver.status if rules_complete else 'rules_incomplete'}). 대상 인형을 줄이거나 자동 모드를 선택하세요.")
        result["solver"] = {
            "backend": ("exhaustive" if self._exact_small_proven
                        else "cp-sat" if used_solver else "heuristic"),
            "status": displayed_status,
            "search_mode": self.search_mode,
            "optimal": bool(rules_complete and certified),
            "elapsed_seconds": round(float(solver.elapsed), 3),
            "phases_done": solver.phases_done,
            "phases_total": solver.phases_total,
            "equivalent_candidates_removed": sum(
                len(self.pieces_by_factor[f]) - len(self._search_candidates[f])
                for f in _REMOLDING_FACTORS),
        }
        if solver.status not in {"unavailable", "optimal", "not_needed"}:
            # Keep diagnostic provenance without cluttering the UI.
            result["solver"]["attempt_status"] = solver.status
        if not rules_complete:
            result["solver"]["rules_complete"] = False
            result["solver"]["unverified_characters"] = list(self.unverified_character_keys)
        return result

    def _prepare_targets(self) -> None:
        targets: dict[str, dict[str, dict[str, int]]] = {}
        for key in self.keys:
            _raise_if_cancelled(self.should_cancel)
            normalized: dict[str, dict[str, int]] = {}
            requested_targets = self.raw_targets.get(key, {})
            scored_targets = self.recommendation.score_options(key, requested_targets)
            for option_key, requested in requested_targets.items():
                option_key = str(option_key)
                option = self.recommendation.options.get(option_key)
                if not option:
                    continue
                scored = scored_targets.get(option_key)
                if not scored or not scored.get("eligible"):
                    continue
                spec = self.recommendation.normalize_target_spec(
                    requested,
                    int(option.get("maxLevel") or 0),
                    int(option.get("weight") or 100),
                )
                if spec:
                    normalized[option_key] = spec
            targets[key] = normalized
        self.targets = targets

        priority_capacity: Counter[int] = Counter()
        for char_targets in targets.values():
            for spec in char_targets.values():
                priority_capacity[int(spec["priority"])] += int(spec["level"])
        self.priorities = sorted(priority_capacity)
        integer_importance: dict[int, int] = {}
        radix = 1
        for priority in reversed(self.priorities):
            integer_importance[priority] = radix
            radix *= max(2, int(priority_capacity[priority]) + 1)
        importance: dict[int, float] = {}
        if integer_importance:
            max_log = max(math.log(max(1, value)) for value in integer_importance.values())
            for priority, value in integer_importance.items():
                exponent = max(-250.0, math.log(max(1, value)) - max_log)
                importance[priority] = math.exp(exponent)
        self.importance = importance

    def _prepare_inventory(self) -> None:
        piece_rows: list[dict[str, Any]] = []
        code_index = reference.remolding_code_index()
        for row in self.repo.con.execute("SELECT uid,remolding_id,slots_json FROM remoldings"):
            _raise_if_cancelled(self.should_cancel)
            if str(row["uid"]) in self.excluded_uids:
                continue
            try:
                slots = json.loads(row["slots_json"] or "[]")
            except (TypeError, ValueError, json.JSONDecodeError):
                slots = []
            # A manually edited or damaged database may contain a JSON object
            # or scalar instead of an array. One bad entry must not crash the
            # allocator for every other owned remolding.
            if not isinstance(slots, list):
                slots = []
            slots = [slot for slot in slots if isinstance(slot, dict)]
            factor = _piece_factor(int(row["remolding_id"]), slots)
            contrib: dict[str, int] = defaultdict(int)
            factor_contrib: dict[str, int] = defaultdict(int)
            for slot in slots:
                option_key = slot.get("option_key")
                if not option_key:
                    option_key = code_index.get(str(slot.get("code", "")).lower(), {}).get("option_key")
                if option_key:
                    level = self.recommendation.slot_level_contribution(slot)
                    contrib[str(option_key)] += level
                    option = self.recommendation.options.get(str(option_key)) or {}
                    option_factor = str(option.get("factorType") or "")
                    if option_factor in _REMOLDING_FACTORS:
                        factor_contrib[option_factor] += level
            piece_rows.append({
                "uid": str(row["uid"]),
                "remolding_id": int(row["remolding_id"]),
                "slots": slots,
                "primary_factor": factor,
                "level_contributions": dict(contrib),
                "factor_contributions": dict(factor_contrib),
            })
        self.piece_rows = piece_rows
        pieces_by_factor = {factor: [] for factor in _REMOLDING_FACTORS}
        for piece in piece_rows:
            factor = str(piece.get("primary_factor") or "")
            if factor in pieces_by_factor:
                pieces_by_factor[factor].append(piece)
        self.pieces_by_factor = pieces_by_factor

    def allocation_count(self, cap: int) -> int:
        total = 1
        for factor in _REMOLDING_FACTORS:
            required = tuple(sum(max(0, int(spec.get("count") or 0))
                                 for spec in self.characters[key].get("slotDistribution", [])
                                 if str(spec.get("factorType")) == factor) for key in self.keys)
            if any(required):
                total *= _bounded_allocation_count(required, len(self.pieces_by_factor[factor]),
                                                   cap // total, self.should_cancel)
                if total > cap:
                    return cap + 1
        return total

    def _prepare_phenomenon_goals(self) -> None:
        self.character_levels = {
            key: self.optimizer.calculation_level_for_key(
                key, self.character_level_override
            )
            for key in self.keys
        }
        phenomenon_requirements = {
            key: self.recommendation.phenomenon_requirements(key) for key in self.keys
        }
        stage_order = list(self.recommendation.rules.get("phenomenon_stage_order", []))
        self.unverified_character_keys = []
        for key in self.keys:
            stage = self.recommendation.phenomenon_stage_for_level(self.character_levels[key], key)
            reqs = phenomenon_requirements.get(key, {})
            # A known threshold does not prove the provisional physical slots.
            # Avoid certifying a game-valid optimum for an unconfirmed layout.
            if (not all(bool(reqs.get(name)) for name in stage_order)
                    or self.characters[key].get("profileSource") in {"role_fallback", "user_configured", "manual_required"}):
                self.unverified_character_keys.append(key)
            if stage not in reqs and reqs:
                stage = next(reversed(reqs))
            self.phenomenon_goal_stage[key] = stage
            self.phenomenon_goal[key] = {
                str(k): int(v) for k, v in reqs.get(stage, {}).items() if int(v) > 0
            }
        self.phenomenon_rules_complete = not self.unverified_character_keys

    def _prepare_scores(self) -> None:
        score_cache: dict[str, dict[str, dict[str, Any]]] = {}
        for index, key in enumerate(self.keys, 1):
            _raise_if_cancelled(self.should_cancel)
            def piece_progress(done, total):
                self._report_progress(f'인형 {index}/{len(self.keys)} · 리몰딩 능력치',
                                      done, total, '개')
            extra = {'on_progress': piece_progress} if self.on_progress else {}
            scored_rows = self.recommendation.score_remolding_pieces(
                key,
                self.piece_rows,
                sort_results=False,
                include_details=False,
                should_cancel=self.should_cancel, **extra,
            )
            _raise_if_cancelled(self.should_cancel)
            score_cache[key] = {str(r["uid"]): r for r in scored_rows}
        self.score_cache = score_cache
        self._search_candidates = None

    def _equivalent_candidates(self, factor: str) -> list[dict[str, Any]]:
        """Keep enough physical copies of each objective-identical class.

        Every omitted UID can be replaced by an unused retained UID: at most
        the total capacity of this family can ever be selected. Eligibility,
        option/factor totals and each eligible member's exact score must match.
        Inventory and explicit physical enumeration counts remain untouched.
        """
        destinations = [key for key in self.keys if any(
            str(spec.get("factorType")) == factor and int(spec.get("count") or 0) > 0
            for spec in self.characters[key].get("slotDistribution", []))]
        demand = sum(max(0, int(spec.get("count") or 0)) for key in destinations
                     for spec in self.characters[key].get("slotDistribution", [])
                     if str(spec.get("factorType")) == factor)
        resources = self.pieces_by_factor.get(factor, [])
        if not demand or len(resources) <= demand:
            return list(resources)
        counts: Counter = Counter()
        kept = []
        for resource in resources:
            _raise_if_cancelled(self.should_cancel)
            uid = str(resource["uid"])
            scores = tuple(self.score_cache[key].get(uid) for key in destinations)
            # Leave unsupported eligibility intact; exact solver must reject it.
            if any(row is None for row in scores):
                return list(resources)
            signature = (tuple(sorted(resource["level_contributions"].items())),
                         tuple(sorted(resource["factor_contributions"].items())),
                         tuple(Fraction(str(row["score"])) for row in scores))
            if counts[signature] < demand:
                kept.append(resource)
                counts[signature] += 1
        return kept

    def _candidate_pool(self, factor: str) -> list[dict[str, Any]]:
        return (self._search_candidates if self._search_candidates is not None
                else self.pieces_by_factor).get(factor, [])

    def _exact_piece_score(self, key: str, piece: dict[str, Any]) -> Fraction:
        score = piece.get("score") or 0
        factor = str(piece.get("primary_factor") or "")
        multiplier = (self.priority_multiplier
                      if factor in self.priority_factors.get(key, set()) and score > 0 else 1)
        return _exact_weighted_score(str(piece.get("score") or 0), str(multiplier))

    @staticmethod
    def _allocated_contributions(
        pieces: list[dict[str, Any]], field: str
    ) -> dict[str, int]:
        totals: dict[str, int] = defaultdict(int)
        for piece in pieces:
            for name, value in dict(piece.get(field) or {}).items():
                totals[str(name)] += max(0, int(value or 0))
        return dict(totals)

    def _evaluate_resource(
        self,
        node: tuple[str, int],
        resource: dict[str, Any],
        factor: str,
        goal_weights: dict[str, dict[str, float]],
        phenomenon_weights: dict[str, dict[str, float]],
        *,
        allocated: list[dict[str, Any]] | None = None,
        current_totals: tuple[dict[str, int], dict[str, int]] | None = None,
        explain: bool,
    ) -> float | tuple[float, str]:
        """Score the *marginal* value of one physical remolding.

        A resource is evaluated against levels already assigned to the same
        character.  This is important because both the Lv.60 phenomenon gate
        and user option targets saturate: once a deficit is filled, later pieces
        must stop receiving credit for the same excess.  The requested
        phenomenon stage (normally Lv.60 꽃) is structural and therefore comes
        first; user option targets are optimized only inside phenomenon-safe
        choices, with the ordinary recommendation score as the final tie-break.
        """
        key, _slot = node
        scored = self.score_cache[key].get(resource["uid"])
        if not scored:
            return (-1e12, "점수 없음") if explain else -1e12

        planner = float(scored["score"])
        current_pieces = allocated or []
        if current_totals is None:
            current_options = self._allocated_contributions(current_pieces, "level_contributions")
            current_factors = self._allocated_contributions(current_pieces, "factor_contributions")
        else:
            current_options, current_factors = current_totals
        notes: list[str] | None = ["리몰딩 추천 캐릭터별 점수"] if explain else None

        char_targets = self.targets.get(key, {})
        target_score = 0.0
        labels: list[str] | None = [] if explain else None
        for option_key, spec in char_targets.items():
            contribution = int(resource.get("level_contributions", {}).get(option_key, 0))
            if contribution <= 0:
                continue
            target = max(0, int(spec["level"]))
            achieved = max(0, int(current_options.get(option_key, 0)))
            remaining = max(0, target - achieved)
            useful = min(contribution, remaining)
            if useful <= 0:
                continue
            priority = int(spec["priority"])
            dynamic = float(goal_weights.get(key, {}).get(option_key, 1.0))
            group_weight = float(self.importance.get(priority, 1.0))
            user_weight = max(0.0, float(spec.get("weight", 100))) / 100.0
            target_score += useful * dynamic * group_weight * user_weight
            if labels is not None:
                labels.append(
                    f"{option_key} +{useful}/{remaining} · 가중치 {int(spec.get('weight', 100))}"
                )

        pheno_goal = self.phenomenon_goal.get(key, {})
        pheno_score = 0.0
        pheno_labels: list[str] | None = [] if explain else None
        for factor_key, target_level in pheno_goal.items():
            contribution = int(resource.get("factor_contributions", {}).get(factor_key, 0))
            if contribution <= 0:
                continue
            target_level = max(0, int(target_level))
            achieved = max(0, int(current_factors.get(factor_key, 0)))
            remaining = max(0, target_level - achieved)
            useful = min(contribution, remaining)
            if useful <= 0:
                continue
            dynamic = float(phenomenon_weights.get(key, {}).get(factor_key, 1.0))
            # Every required phenomenon factor is a hard part of the same gate.
            # Comparing raw levels (for example Sentinel 18 vs Bulwark 5) makes
            # the numerically larger requirement dominate even though missing
            # *either* factor prevents Lv.60 꽃.  Score normalized completion
            # instead, and emphasize the currently weakest deficit.
            completion = useful / max(1.0, float(target_level))
            deficit_ratio = remaining / max(1.0, float(target_level))
            balance_boost = 1.0 + 4.0 * deficit_ratio
            pheno_score += completion * dynamic * balance_boost
            if pheno_labels is not None:
                pheno_labels.append(f"{factor_key} +{useful}/{remaining}")

        if char_targets:
            # The phenomenon gate is the equipment structure: at calculation
            # Lv.60 the six pieces should reach 꽃 before secondary option
            # targets are pursued.  Both terms are residual/saturation-aware.
            objective = pheno_score * 1e12 + target_score * 1e6 + planner
        else:
            # Keep the established non-target allocator semantics untouched.
            # This hotfix only changes characters that have explicit target
            # specs, so ordinary automatic allocations remain stable.
            objective = planner + pheno_score * 1e12
            if factor in self.priority_factors.get(key, set()) and planner > 0:
                objective = planner * self.priority_multiplier + pheno_score * 1e12

        if notes is not None and labels:
            notes.append("남은 목표 기여 " + ", ".join(labels[:4]))
        if notes is not None and pheno_labels:
            if char_targets or allocated:
                notes.append(
                    f"현상 {self.phenomenon_goal_stage.get(key)} 남은 기여 "
                    + ", ".join(pheno_labels)
                )
            else:
                plain = [part.split("/", 1)[0] for part in pheno_labels]
                notes.append(
                    f"현상 {self.phenomenon_goal_stage.get(key)} 기여 "
                    + ", ".join(plain)
                )
        if (
            notes is not None
            and not char_targets
            and factor in self.priority_factors.get(key, set())
            and planner > 0
        ):
            notes.append(f"{factor} 우선 배분 ×{self.priority_multiplier:g}")
        if key in self.priority_character_keys and objective > 0:
            objective += 1e-3
            if notes is not None:
                notes.append("즐겨찾기 우선")
        if self.has_explicit_character_priority and objective > 0:
            rank = int(self.character_priority_rank.get(key) or len(self.keys) or 1)
            # Only break otherwise-near-equal assignment choices here.  The
            # stronger ordering policy lives in _allocation_metric so the
            # existing Lv.60/target semantics remain dominant.
            strength = max(0, len(self.keys) - rank + 1)
            objective += max(1.0, abs(objective)) * strength * 1e-10
            if notes is not None:
                notes.append(f"캐릭터 배치 {rank}순위")
        if explain:
            return objective, " · ".join(notes or [])
        return objective

    def _run_assignment(
        self,
        goal_weights: dict[str, dict[str, float]],
        phenomenon_weights: dict[str, dict[str, float]],
    ) -> dict[str, list[dict[str, Any]]]:
        """Assign one slot per character at a time using residual deficits.

        A single Hungarian pass used to create several nodes for the same
        character.  Every one of those nodes saw the same empty state, so both
        phenomenon factors and option targets could be overstacked.  Assigning
        slot rounds sequentially means later slots see what earlier slots already
        satisfied and spend value on the remaining Lv.60 gate first, then on
        secondary option targets.
        """
        if not any(self.targets.values()) and not any(self.phenomenon_goal.values()):
            # Only a character set with no phenomenon table and no explicit
            # targets can use the old single-pass fast path.  Recognized dolls
            # always use residual slot rounds: phenomenon requirements saturate
            # just like option targets, so evaluating all six empty slots at once
            # can overstack one factor and miss a feasible Lv.60 gate.
            allocations: dict[str, list[dict[str, Any]]] = {k: [] for k in self.keys}
            for factor in _REMOLDING_FACTORS:
                _raise_if_cancelled(self.should_cancel)
                nodes: list[tuple[str, int]] = []
                for key in self.keys:
                    count = next(
                        (
                            int(x["count"])
                            for x in self.characters[key].get("slotDistribution", [])
                            if x["factorType"] == factor
                        ),
                        0,
                    )
                    nodes.extend((key, slot) for slot in range(count))
                resources = self._candidate_pool(factor)
                if not nodes or not resources:
                    continue
                chosen, meta = self.optimizer._assign_unique(
                    nodes,
                    resources,
                    lambda node, resource: self._evaluate_resource(
                        node, resource, factor, goal_weights, phenomenon_weights, explain=False
                    ),
                    allow_nonpositive=True,
                    detail_scorer=lambda node, resource: self._evaluate_resource(
                        node, resource, factor, goal_weights, phenomenon_weights, explain=True
                    ),
                    should_cancel=self.should_cancel,
                )
                for i, resource in chosen.items():
                    key, factor_slot = nodes[i]
                    scored = self.score_cache[key][resource["uid"]]
                    objective_score, objective_note = meta[i]
                    allocations[key].append({
                        **resource,
                        "score": scored["score"],
                        "score_detail": scored,
                        "factor_slot": factor_slot + 1,
                        "priority_applied": factor in self.priority_factors.get(key, set()),
                        "allocation_objective": objective_score,
                        "allocation_note": objective_note,
                    })
            return allocations

        allocations: dict[str, list[dict[str, Any]]] = {k: [] for k in self.keys}
        used_uids: set[str] = set()
        for factor in _REMOLDING_FACTORS:
            _raise_if_cancelled(self.should_cancel)
            slot_counts: dict[str, int] = {}
            for key in self.keys:
                slot_counts[key] = next(
                    (
                        int(x["count"])
                        for x in self.characters[key].get("slotDistribution", [])
                        if x["factorType"] == factor
                    ),
                    0,
                )
            max_count = max(slot_counts.values(), default=0)
            if max_count <= 0:
                continue

            for slot in range(max_count):
                _raise_if_cancelled(self.should_cancel)
                nodes = [(key, slot) for key in self.keys if slot_counts.get(key, 0) > slot]
                resources = [
                    piece for piece in self._candidate_pool(factor)
                    if str(piece.get("uid") or "") not in used_uids
                ]
                if not nodes or not resources:
                    continue

                totals = {
                    key: (self._allocated_contributions(allocations[key], "level_contributions"),
                          self._allocated_contributions(allocations[key], "factor_contributions"))
                    for key, _ in nodes
                }
                chosen, meta = self.optimizer._assign_unique(
                    nodes,
                    resources,
                    lambda node, resource: self._evaluate_resource(
                        node,
                        resource,
                        factor,
                        goal_weights,
                        phenomenon_weights,
                        allocated=allocations[node[0]],
                        current_totals=totals[node[0]],
                        explain=False,
                    ),
                    allow_nonpositive=True,
                    detail_scorer=lambda node, resource: self._evaluate_resource(
                        node,
                        resource,
                        factor,
                        goal_weights,
                        phenomenon_weights,
                        allocated=allocations[node[0]],
                        current_totals=totals[node[0]],
                        explain=True,
                    ),
                    should_cancel=self.should_cancel,
                )
                for i, resource in chosen.items():
                    key, factor_slot = nodes[i]
                    uid = str(resource.get("uid") or "")
                    if not uid or uid in used_uids:
                        continue
                    scored = self.score_cache[key][uid]
                    objective_score, objective_note = meta[i]
                    allocations[key].append({
                        **resource,
                        "score": scored["score"],
                        "score_detail": scored,
                        "factor_slot": factor_slot + 1,
                        "priority_applied": factor in self.priority_factors.get(key, set()),
                        "allocation_objective": objective_score,
                        "allocation_note": objective_note,
                    })
                    used_uids.add(uid)
        return allocations

    def _status_summaries(
        self, allocations: dict[str, list[dict[str, Any]]]
    ) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]]]:
        pheno_status_by_key = {
            key: self.recommendation.phenomenon_status(
                key, allocations[key], character_level=self.character_levels[key]
            )
            for key in self.keys
        }
        target_status_by_key = {
            key: self.recommendation.target_status(allocations[key], self.targets.get(key, {}))
            for key in self.keys
        }
        return pheno_status_by_key, target_status_by_key

    def _target_priority_metric(
        self,
        keys: Iterable[str],
        target_status_by_key: dict[str, list[dict[str, Any]]],
        priority: int,
    ) -> tuple[int, int, int, int]:
        """Return target progress without rewarding levels beyond the requested goal.

        ``display_level`` is capped by an option's game maximum, not by the user's
        target.  Using it for excess detection made an option such as 공격 강화
        Lv.6 look exactly satisfied even when four +3 pieces pushed the raw total
        to Lv.12.  The optimizer now evaluates only useful levels up to the target
        and treats raw levels above the target as overcap that should be replaced
        when another target can be improved.
        """
        met = 0
        weighted = 0
        capped = 0
        excess = 0
        for key in keys:
            specs = self.targets.get(key, {})
            for row in target_status_by_key.get(key, []):
                if int(row.get("priority") or 1) != int(priority):
                    continue
                target = max(0, int(row.get("target_level") or 0))
                raw = max(0, int(row.get("raw_level") or row.get("display_level") or 0))
                useful = min(raw, target)
                spec = specs.get(str(row.get("option_key") or ""), {})
                weight = max(0, int(spec.get("weight", 100) or 0))
                met += int(raw >= target and target > 0)
                weighted += useful * weight
                capped += useful
                excess += max(0, raw - target)
        return met, weighted, capped, -excess

    def _phenomenon_metric(
        self,
        keys: Iterable[str],
        pheno_status_by_key: dict[str, dict[str, Any]],
    ) -> tuple[int, int, int, int, int]:
        """Compare Lv.60/desired phenomenon progress before secondary targets.

        The bottleneck component is intentionally ahead of raw progress.  A
        character at Sentinel 18/18 and Vanguard 0/6 must prefer redistributing
        levels toward Vanguard even when a one-piece change temporarily leaves
        the same total capped progress.  This removes local-search plateaus that
        previously left a feasible Lv.60 꽃 unfinished.
        """
        desired_met = 0
        bottleneck_sum = 0
        factors_met = 0
        stage_sum = 0
        progress = 0
        for key in keys:
            status = pheno_status_by_key[key]
            desired = status.get("desired") or {}
            desired_met += int(bool(desired.get("active")))
            stage_sum += int(status.get("highest_index", -1)) + 1
            factor_levels = status.get("factor_levels") or {}
            ratios: list[int] = []
            for factor_key, need in self.phenomenon_goal.get(key, {}).items():
                need = max(1, int(need))
                level = max(0, int(factor_levels.get(factor_key, 0)))
                useful = min(level, need)
                progress += useful
                factors_met += int(level >= need)
                ratios.append((useful * 10_000) // need)
            # No factor requirement means there is no structural gate to repair.
            if ratios:
                bottleneck_sum += min(ratios)
        return desired_met, bottleneck_sum, factors_met, stage_sum, progress

    def _allocation_metric(
        self,
        allocations: dict[str, list[dict[str, Any]]],
        pheno_status_by_key: dict[str, dict[str, Any]],
        target_status_by_key: dict[str, list[dict[str, Any]]],
    ) -> tuple[Any, ...]:
        pheno_metric = self._phenomenon_metric(self.keys, pheno_status_by_key)

        # User character order is a distribution policy, not a replacement for
        # the structural Lv.60 gate.  Global phenomenon completion therefore
        # remains first.  When two allocations have the same global structural
        # quality, compare higher-priority characters one by one.  This makes a
        # scarce better piece go to rank 1 before rank 2 without needlessly
        # breaking another character's achievable Lv.60 setup.
        ordered_pheno_metric: list[int] = []
        if self.has_explicit_character_priority:
            for key in self.character_priority_order:
                ordered_pheno_metric.extend(
                    self._phenomenon_metric((key,), pheno_status_by_key)
                )

        target_priority_metric: list[int] = []
        for priority in self.priorities:
            # Keep option-target priority groups lexicographic.  Character order
            # refines distribution *within* each target priority, so a rank-1
            # character's priority-1 target can never be pushed behind another
            # character's priority-2 target.
            target_priority_metric.extend(
                self._target_priority_metric(self.keys, target_status_by_key, priority)
            )
            if self.has_explicit_character_priority:
                for key in self.character_priority_order:
                    target_priority_metric.extend(
                        self._target_priority_metric(
                            (key,), target_status_by_key, priority
                        )
                    )

        favorite_pheno_metric = (0, 0, 0, 0, 0)
        favorite_target_metric: list[int] = []
        if self.priority_character_keys:
            favorite_pheno_metric = self._phenomenon_metric(
                self.priority_character_keys,
                pheno_status_by_key,
            )
            for priority in self.priorities:
                favorite_target_metric.extend(
                    self._target_priority_metric(
                        self.priority_character_keys,
                        target_status_by_key,
                        priority,
                    )
                )

        planner_by_priority: list[Fraction] = []
        if self.has_explicit_character_priority:
            planner_by_priority = [
                sum(self._exact_piece_score(key, x) for x in allocations[key])
                for key in self.character_priority_order
            ]
        planner_total = sum(
            sum(self._exact_piece_score(key, x) for x in allocations[key]) for key in self.keys
        )
        if any(self.targets.values()):
            return (
                *pheno_metric,
                *ordered_pheno_metric,
                *favorite_pheno_metric,
                *target_priority_metric,
                *favorite_target_metric,
                *planner_by_priority,
                planner_total,
            )
        return (
            *pheno_metric,
            *ordered_pheno_metric,
            *favorite_pheno_metric,
            *planner_by_priority,
            planner_total,
        )

    def _update_dynamic_weights(
        self,
        weights: dict[str, dict[str, float]],
        pheno_weights: dict[str, dict[str, float]],
        pheno_status_by_key: dict[str, dict[str, Any]],
        target_status_by_key: dict[str, list[dict[str, Any]]],
    ) -> None:
        for key in self.keys:
            status = pheno_status_by_key[key]
            factor_levels = status.get("factor_levels") or {}
            for factor_key, target in self.phenomenon_goal.get(key, {}).items():
                target = max(1, int(target))
                achieved = int(factor_levels.get(factor_key, 0))
                # Recompute from the current normalized deficit instead of
                # multiplying history forever.  This converges faster and avoids
                # oscillation between factors with very different raw thresholds.
                deficit_ratio = max(0.0, (target - achieved) / target)
                if deficit_ratio > 0:
                    current = 1.0 + 12.0 * deficit_ratio
                else:
                    current = 0.20
                pheno_weights[key][factor_key] = current
            for row in target_status_by_key[key]:
                target = max(1, int(row["target_level"]))
                # Use the uncapped level here.  ``display_level`` cannot reveal
                # overstack once it reaches an option's max level.
                achieved = int(row.get("raw_level") or row.get("display_level") or 0)
                current = weights[key].get(row["option_key"], 1.0)
                if achieved < target:
                    current *= 1.0 + (target - achieved) / target
                elif achieved > target:
                    current *= max(0.20, target / max(1, achieved))
                else:
                    current *= 0.82
                weights[key][row["option_key"]] = max(0.05, min(current, 128.0))

    def _search_best_allocation(self) -> dict[str, list[dict[str, Any]]]:
        weights: dict[str, dict[str, float]] = {
            k: {o: 1.0 for o in self.targets.get(k, {})} for k in self.keys
        }
        pheno_weights: dict[str, dict[str, float]] = {
            key: {factor: 1.0 for factor in self.phenomenon_goal.get(key, {})}
            for key in self.keys
        }
        best_alloc: dict[str, list[dict[str, Any]]] | None = None
        best_metric: tuple[Any, ...] | None = None
        rounds = 16 if any(self.targets.values()) or any(self.phenomenon_goal.values()) else 1
        self._report_progress('리몰딩 배치 반복', 0, rounds, '회차')
        for _round in range(rounds):
            _raise_if_cancelled(self.should_cancel)
            allocations = self._run_assignment(weights, pheno_weights)
            pheno_status, target_status = self._status_summaries(allocations)
            metric = self._allocation_metric(allocations, pheno_status, target_status)
            if best_metric is None or metric > best_metric:
                best_metric, best_alloc = metric, allocations
            self._update_dynamic_weights(weights, pheno_weights, pheno_status, target_status)
            self._report_progress('리몰딩 배치 반복', _round + 1, rounds, '회차')
        return best_alloc or {k: [] for k in self.keys}

    def _local_metric(
        self,
        char_key: str,
        pieces: list[dict[str, Any]],
        cache: OrderedDict[tuple[str, tuple[str, ...]], tuple[Any, ...]],
    ) -> tuple[Any, ...]:
        signature = (
            str(char_key),
            tuple(sorted(str(x.get("uid") or "") for x in pieces)),
        )
        cached_metric = cache.get(signature)
        if cached_metric is not None:
            cache.move_to_end(signature)
            return cached_metric
        pheno = self.recommendation.phenomenon_status(
            char_key,
            pieces,
            character_level=self.character_levels[char_key],
        )
        status = self.recommendation.target_status(pieces, self.targets.get(char_key, {}))
        local_prios = sorted({int(x.get("priority") or 1) for x in status})
        status_by_key = {char_key: status}
        target_parts: list[Any] = []
        for priority in local_prios:
            target_parts.extend(
                self._target_priority_metric((char_key,), status_by_key, priority)
            )
        pheno_parts = list(
            self._phenomenon_metric((char_key,), {char_key: pheno})
        )
        parts = pheno_parts + target_parts if self.targets.get(char_key) else pheno_parts
        planner = sum(self._exact_piece_score(char_key, x) for x in pieces)
        parts.append(planner)
        result = tuple(parts)
        cache[signature] = result
        if len(cache) > _MAX_LOCAL_METRIC_CACHE:
            cache.popitem(last=False)
        return result

    def _scored_resource(
        self, char_key: str, resource: dict[str, Any], factor_slot: int
    ) -> dict[str, Any] | None:
        scored = self.score_cache.get(char_key, {}).get(str(resource.get("uid") or ""))
        if not scored:
            return None
        return {
            **resource,
            "score": scored["score"],
            "score_detail": scored,
            "factor_slot": factor_slot,
            "priority_applied": str(resource.get("primary_factor") or "") in self.priority_factors.get(char_key, set()),
            "allocation_objective": float(scored["score"]),
            "allocation_note": "목표 포화도 재조정",
        }

    def _saturation_rebalance(
        self, allocations: dict[str, list[dict[str, Any]]]
    ) -> dict[str, list[dict[str, Any]]]:
        if not any(self.targets.values()) and not any(self.phenomenon_goal.values()):
            return allocations

        owner: dict[str, str] = {}
        for owner_key, pieces in allocations.items():
            for piece in pieces:
                owner[str(piece.get("uid") or "")] = owner_key
        metric_cache: OrderedDict[tuple[str, tuple[str, ...]], tuple[Any, ...]] = OrderedDict()

        for _pass in range(2):
            _raise_if_cancelled(self.should_cancel)
            changed = False
            for index, char_key in enumerate(self.keys):
                self._report_progress(f'목표 달성 재조정 · {_pass + 1}/2회차', index, len(self.keys), '인형')
                _raise_if_cancelled(self.should_cancel)
                if not self.targets.get(char_key) and not self.phenomenon_goal.get(char_key):
                    continue
                current = list(allocations.get(char_key, []))
                if not current:
                    continue
                for factor in _REMOLDING_FACTORS:
                    indexes = [
                        i for i, piece in enumerate(current)
                        if piece.get("primary_factor") == factor
                    ]
                    if not indexes:
                        continue
                    candidates = [
                        resource
                        for resource in self._candidate_pool(factor)
                        if (
                            not owner.get(str(resource.get("uid") or ""))
                            or owner.get(str(resource.get("uid") or "")) == char_key
                        )
                        and str(resource.get("uid") or "") in self.score_cache.get(char_key, {})
                    ]
                    base_metric = self._local_metric(char_key, current, metric_cache)
                    improved = True
                    while improved:
                        improved = False
                        selected_uids = {str(x.get("uid") or "") for x in current}
                        best_trial = None
                        best_metric = base_metric
                        best_old_uid = best_new_uid = None
                        for factor_slot_index, idx in enumerate(indexes, 1):
                            old = current[idx]
                            slot = int(old.get("factor_slot") or factor_slot_index)
                            for resource in candidates:
                                _raise_if_cancelled(self.should_cancel)
                                uid = str(resource.get("uid") or "")
                                if (
                                    not uid
                                    or uid == str(old.get("uid") or "")
                                    or uid in selected_uids
                                ):
                                    continue
                                replacement = self._scored_resource(char_key, resource, slot)
                                if replacement is None:
                                    continue
                                trial = list(current)
                                trial[idx] = replacement
                                trial_metric = self._local_metric(char_key, trial, metric_cache)
                                if trial_metric > best_metric:
                                    best_metric = trial_metric
                                    best_trial = trial
                                    best_old_uid = str(old.get("uid") or "")
                                    best_new_uid = uid
                        if best_trial is not None:
                            if best_old_uid:
                                owner.pop(best_old_uid, None)
                            if best_new_uid:
                                owner[best_new_uid] = char_key
                            current = best_trial
                            base_metric = best_metric
                            improved = changed = True
                    allocations[char_key] = current
            self._report_progress(f'목표 달성 재조정 · {_pass + 1}/2회차', len(self.keys), len(self.keys), '인형')
            if not changed:
                break
        return allocations

    def _member_metric_vector(self, key, pieces):
        """One member's additive contribution to the global lexicographic metric."""
        pheno = self.recommendation.phenomenon_status(
            key, pieces, character_level=self.character_levels[key])
        targets = self.recommendation.target_status(pieces, self.targets.get(key, {}))
        ph = self._phenomenon_metric((key,), {key: pheno})
        zero_ph = (0,) * len(ph)
        values = list(ph)
        if self.has_explicit_character_priority:
            for member in self.character_priority_order:
                values.extend(ph if member == key else zero_ph)
        favorite = key in self.priority_character_keys
        values.extend(ph if favorite else zero_ph)
        if any(self.targets.values()):
            target_vectors = {priority: self._target_priority_metric((key,), {key: targets}, priority)
                              for priority in self.priorities}
            zero_target = (0, 0, 0, 0)
            for priority in self.priorities:
                target = target_vectors[priority]
                values.extend(target)
                if self.has_explicit_character_priority:
                    for member in self.character_priority_order:
                        values.extend(target if member == key else zero_target)
            for priority in self.priorities:
                if self.priority_character_keys:
                    values.extend(target_vectors[priority] if favorite else zero_target)
        score = sum(self._exact_piece_score(key, piece) for piece in pieces)
        if self.has_explicit_character_priority:
            values.extend(score if member == key else 0 for member in self.character_priority_order)
        values.append(score)
        return tuple(values)

    def _global_swap_rebalance(
        self, allocations: dict[str, list[dict[str, Any]]]
    ) -> dict[str, list[dict[str, Any]]]:
        """Repair target overstack by exchanging already-owned formation pieces.

        The earlier saturation pass can replace a piece only with an unassigned
        inventory item.  A full formation normally consumes nearly every useful
        piece, so a phenomenon- or target-friendly piece may already belong to
        another member.  This bounded same-family swap pass compares the global
        lexicographic objective: requested phenomenon activation first, then
        secondary option targets, without breaking a more important goal.
        """
        if len(self.keys) < 2 or (
            not any(self.targets.values()) and not any(self.phenomenon_goal.values())
        ):
            return allocations

        current = {key: list(allocations.get(key, [])) for key in self.keys}
        cache = OrderedDict()

        def contribution(key, pieces):
            signature = (key, tuple(sorted(str(piece.get('uid') or '') for piece in pieces)))
            if signature not in cache:
                cache[signature] = self._member_metric_vector(key, pieces)
                if len(cache) > _MAX_LOCAL_METRIC_CACHE:
                    cache.popitem(last=False)
            cache.move_to_end(signature)
            return cache[signature]

        for pass_index in range(3):
            _raise_if_cancelled(self.should_cancel)
            vectors = {key: contribution(key, current[key]) for key in self.keys}
            current_metric = tuple(map(sum, zip(*vectors.values())))
            best_metric = current_metric
            best_trial = None
            total = len(self.keys) * (len(self.keys) - 1) // 2
            done = 0
            detail = f'인형 간 교환 재조정 · {pass_index + 1}/3회차'
            self._report_progress(detail, done, total, '인형 쌍')
            for left_index, left_key in enumerate(self.keys):
                left_pieces = current[left_key]
                for right_key in self.keys[left_index + 1:]:
                    right_pieces = current[right_key]
                    unchanged = tuple(a - b - c for a, b, c in zip(
                        current_metric, vectors[left_key], vectors[right_key]))
                    for li, lp in enumerate(left_pieces):
                        factor = str(lp.get('primary_factor') or '')
                        if not factor:
                            continue
                        for ri, rp in enumerate(right_pieces):
                            _raise_if_cancelled(self.should_cancel)
                            if str(rp.get('primary_factor') or '') != factor:
                                continue
                            left = self._scored_resource(left_key, rp, int(lp.get('factor_slot') or 1))
                            right = self._scored_resource(right_key, lp, int(rp.get('factor_slot') or 1))
                            if left is None or right is None:
                                continue
                            lt, rt = list(left_pieces), list(right_pieces)
                            lt[li], rt[ri] = left, right
                            trial_metric = tuple(a + b + c for a, b, c in zip(
                                unchanged, contribution(left_key, lt), contribution(right_key, rt)))
                            if trial_metric > best_metric:
                                best_metric = trial_metric
                                best_trial = (left_key, lt, right_key, rt)
                    done += 1
                    if done == total or done % 8 == 0:
                        self._report_progress(detail, done, total, '인형 쌍')
            if best_trial is None:
                break
            left_key, lt, right_key, rt = best_trial
            current[left_key], current[right_key] = lt, rt
        return current

    def _paired_phenomenon_rebalance(
        self, allocations: dict[str, list[dict[str, Any]]],
    ) -> dict[str, list[dict[str, Any]]]:
        """Bounded two-slot repair for a missed phenomenon gate.

        Only unassigned pieces may enter. Retain up to 12 single-replacement
        candidates per slot, ranked by the existing local lexicographic metric.
        Keep different contribution signatures to avoid filling the shortlist
        with identical rolls. Accept only a strict full-objective improvement.
        This is a heuristic, never an exactness proof.
        """
        current = {key: list(pieces) for key, pieces in allocations.items()}
        pheno, targets = self._status_summaries(current)
        incumbent = self._allocation_metric(current, pheno, targets)
        for index, key in enumerate(self.keys, 1):
            _raise_if_cancelled(self.should_cancel)
            self._report_progress('현상 미달 복수 교체 탐색', index - 1, len(self.keys), '인형')
            if not self.phenomenon_goal.get(key) or (pheno[key].get("desired") or {}).get("active"):
                continue
            pieces = current[key]
            occupied = {str(p["uid"]) for rows in current.values() for p in rows}
            cache: OrderedDict[tuple[str, tuple[str, ...]], tuple[Any, ...]] = OrderedDict()
            candidates: list[list[dict[str, Any]]] = []
            for i, old in enumerate(pieces):
                ranked = []
                for resource in self._candidate_pool(old["primary_factor"]):
                    _raise_if_cancelled(self.should_cancel)
                    if resource["uid"] in occupied:
                        continue
                    replacement = self._scored_resource(key, resource, int(old["factor_slot"]))
                    if replacement is None:
                        continue
                    trial = list(pieces)
                    trial[i] = replacement
                    ranked.append((self._local_metric(key, trial, cache), replacement))
                ranked.sort(key=lambda row: row[0], reverse=True)
                shortlist = []
                seen: Counter[Any] = Counter()
                for _, replacement in ranked:
                    signature = (tuple(sorted(replacement["level_contributions"].items())), replacement["score"])
                    if seen[signature] >= 2:
                        continue
                    seen[signature] += 1
                    shortlist.append(replacement)
                    if len(shortlist) >= 12:
                        break
                candidates.append(shortlist)
            best_local = self._local_metric(key, pieces, cache)
            best = None
            for left, right in combinations(range(len(pieces)), 2):
                for a in candidates[left]:
                    for b in candidates[right]:
                        _raise_if_cancelled(self.should_cancel)
                        if a["uid"] == b["uid"]:
                            continue
                        trial = list(pieces)
                        trial[left], trial[right] = a, b
                        metric = self._local_metric(key, trial, cache)
                        if metric > best_local:
                            best_local, best = metric, trial
            if best is not None:
                trial = dict(current)
                trial[key] = best
                trial_pheno, trial_targets = self._status_summaries(trial)
                metric = self._allocation_metric(trial, trial_pheno, trial_targets)
                if metric > incumbent and self._valid_allocation(trial):
                    current, pheno, targets, incumbent = trial, trial_pheno, trial_targets, metric
        self._report_progress('현상 미달 복수 교체 탐색', len(self.keys), len(self.keys), '인형')
        return current

    def _exact_small_improvement(
        self,
        heuristic: dict[str, list[dict[str, Any]]],
    ) -> dict[str, list[dict[str, Any]]]:
        """Prove the best allocation when its entire search space is small.

        The large-inventory solver remains a bounded heuristic. For small
        inputs, enumerate unordered groups per character/factor and compare
        them using the *same* lexicographic phenomenon/target objective. This
        also handles a shortage (all available pieces are allocated), without
        accepting lower-quality outcomes or an unbounded factorial search.

        The cap counts complete candidate allocations, including all ways to
        distribute a short supply, rather than treating slot permutations as
        distinct states. This is an internal exact-search fallback, not a claim
        that large inventories have a proven global optimum.
        """
        if not self.keys:
            return heuristic
        factors: list[tuple[str, tuple[int, ...], tuple[dict[str, Any], ...], int]] = []
        total_states = 1
        limit = self.exhaustive_limit or (20_000 if len(self.keys) == 1 else _MAX_EXACT_ALLOCATION_STATES)
        for factor in _REMOLDING_FACTORS:
            required = tuple(
                sum(
                    max(0, int(spec.get("count") or 0))
                    for spec in self.characters[key].get("slotDistribution", [])
                    if str(spec.get("factorType")) == factor
                )
                for key in self.keys
            )
            if not any(required):
                continue
            resources = tuple(self.pieces_by_factor.get(factor, ()) if self.exhaustive_limit is not None
                              else self._equivalent_candidates(factor))
            # An unscorable piece cannot be used by a character; avoid
            # claiming an exhaustive proof when eligibility differs.
            if any(
                str(resource.get("uid") or "") not in self.score_cache[key]
                for resource in resources for key, need in zip(self.keys, required)
                if need
            ):
                return heuristic
            available = len(resources)
            must_use = min(available, sum(required))
            allowed_leftovers = available - must_use

            factor_states = _bounded_allocation_count(
                required, available, limit // total_states,
                self.should_cancel,
            )
            if factor_states <= 0 or total_states * factor_states > limit:
                return heuristic
            total_states *= factor_states
            factors.append((factor, required, resources, allowed_leftovers))
        if not factors:
            return heuristic

        current = {key: [] for key in self.keys}
        initial_pheno, initial_targets = self._status_summaries(heuristic)
        best_metric = self._allocation_metric(heuristic, initial_pheno, initial_targets)
        best = heuristic
        visited = 0

        # Cache repeated member states only within this fixed-input search.
        # Never cache global metrics or skip complete candidate allocations.
        @lru_cache(maxsize=512)
        def member_status(key: str, signature: tuple[str, ...]):
            pieces = current[key]
            return (self.recommendation.phenomenon_status(
                        key, pieces, character_level=self.character_levels[key]),
                    self.recommendation.target_status(pieces, self.targets.get(key, {})))

        def assign_factor_groups(
            remaining: tuple[dict[str, Any], ...],
            required: tuple[int, ...],
            allowed_leftovers: int,
            index: int = 0,
        ):
            if index == len(required):
                if len(remaining) == allowed_leftovers:
                    yield ()
                return
            later_capacity = sum(required[index + 1:])
            lower = max(0, len(remaining) - allowed_leftovers - later_capacity)
            upper = min(required[index], len(remaining) - allowed_leftovers)
            for take in range(lower, upper + 1):
                for indices in combinations(range(len(remaining)), take):
                    chosen_indices = set(indices)
                    chosen = tuple(remaining[i] for i in indices)
                    leftover = tuple(
                        piece for i, piece in enumerate(remaining) if i not in chosen_indices
                    )
                    for later in assign_factor_groups(
                        leftover, required, allowed_leftovers, index + 1
                    ):
                        yield (chosen, *later)

        self._report_progress('전수탐색', 0, total_states, '조합')
        def search(factor_index: int) -> None:
            nonlocal visited, best_metric, best
            _raise_if_cancelled(self.should_cancel)
            if factor_index == len(factors):
                visited += 1
                if visited % 64 == 0:
                    self._report_progress('전수탐색', visited, total_states, '조합')
                statuses = {key: member_status(key, tuple(str(p["uid"]) for p in current[key]))
                            for key in self.keys}
                pheno = {key: status[0] for key, status in statuses.items()}
                targets = {key: status[1] for key, status in statuses.items()}
                metric = self._allocation_metric(current, pheno, targets)
                if metric > best_metric:
                    best_metric = metric
                    best = {key: list(items) for key, items in current.items()}
                return
            _factor, required, resources, allowed_leftovers = factors[factor_index]
            for grouping in assign_factor_groups(resources, required, allowed_leftovers):
                lengths = {key: len(current[key]) for key in self.keys}
                for key, pieces in zip(self.keys, grouping):
                    for piece in pieces:
                        current[key].append(
                            self._scored_resource(key, piece, len(current[key]) + 1)
                        )
                search(factor_index + 1)
                for key, count in lengths.items():
                    del current[key][count:]
        search(0)
        self._report_progress('전수탐색', visited, total_states, '조합')
        if visited != total_states or visited > limit:
            raise RuntimeError("전수탐색 조합 수 검증 불일치")
        self._exact_small_proven = True
        return best

    def _valid_allocation(self, allocations: dict[str, list[dict[str, Any]]]) -> bool:
        """Independently validate physical UIDs, contents and fill counts.

        A solver's score/slots/factor labels must never be trusted as input:
        they must be the canonical values for the selected inventory UID.
        Without this check a malformed solver candidate could pass the UID
        uniqueness check while displaying wrong options or a forged score.
        """
        if not isinstance(allocations, dict) or set(allocations) != set(self.keys):
            return False
        originals = {str(row["uid"]): row for row in self.piece_rows}
        used: set[str] = set()
        assigned_by_factor: Counter[str] = Counter()
        required_by_factor: Counter[str] = Counter()
        for key in self.keys:
            capacities: dict[str, int] = defaultdict(int)
            for spec in self.characters[key].get("slotDistribution", []):
                factor = str(spec.get("factorType") or "")
                capacities[factor] += max(0, int(spec.get("count") or 0))
            required_by_factor.update(capacities)
            actual: dict[str, int] = defaultdict(int)
            pieces = allocations[key]
            if not isinstance(pieces, list):
                return False
            for piece in pieces:
                if not isinstance(piece, dict):
                    return False
                uid = str(piece.get("uid") or "")
                source = originals.get(uid)
                expected_score = self.score_cache.get(key, {}).get(uid)
                if not uid or uid in used or source is None or expected_score is None:
                    return False
                # Never accept altered factor families, rolled options or
                # artificial score boosts in a purported certified solution.
                for field in ("remolding_id", "primary_factor", "slots",
                              "level_contributions", "factor_contributions"):
                    if piece.get(field) != source.get(field):
                        return False
                try:
                    score = float(piece.get("score"))
                    canonical_score = float(expected_score["score"])
                except (TypeError, ValueError, OverflowError, KeyError):
                    return False
                if not math.isfinite(score) or score != canonical_score:
                    return False
                used.add(uid)
                factor = str(source.get("primary_factor") or "")
                actual[factor] += 1
                assigned_by_factor[factor] += 1
                if actual[factor] > capacities.get(factor, 0):
                    return False
        # In shortage situations, all valid eligible pieces must be consumed;
        # otherwise every requested slot must be filled. A partially populated
        # result must not be mislabeled as a complete solver solution.
        for factor in _REMOLDING_FACTORS:
            available = len(self.pieces_by_factor.get(factor, ()))
            if assigned_by_factor[factor] != min(available, required_by_factor[factor]):
                return False
        return True

    def _build_result(
        self, allocations: dict[str, list[dict[str, Any]]]
    ) -> dict[str, Any]:
        total = 0.0
        shortage_count = 0
        result_rows = []
        for key in self.keys:
            _raise_if_cancelled(self.should_cancel)
            char = self.characters[key]
            need = sum(int(x["count"]) for x in char.get("slotDistribution", []))
            pieces = sorted(
                allocations[key],
                key=lambda x: (str(x["primary_factor"]), int(x["factor_slot"])),
            )
            # Search retains only scalar scores. Rebuild detailed explanations
            # for the final physical selections, preserving the public result.
            details = self.recommendation.score_remolding_pieces(
                key, pieces, sort_results=False, should_cancel=self.should_cancel
            )
            _raise_if_cancelled(self.should_cancel)
            if len(details) != len(pieces) or any(
                detail["uid"] != piece["uid"] or detail["score"] != piece["score"]
                for piece, detail in zip(pieces, details)
            ):
                raise ValueError("리몰딩 상세 점수 검증 실패")
            pieces = [dict(piece, score_detail=detail) for piece, detail in zip(pieces, details)]
            score = sum(float(x["score"]) for x in pieces)
            total += score
            missing = max(0, need - len(pieces))
            shortage_count += missing
            target_status = self.recommendation.target_status(pieces, self.targets.get(key, {}))
            aggregate_levels = self.recommendation.aggregate_option_levels(pieces)
            character_level = int(self.character_levels.get(key, 60))
            phenomenon_status = self.recommendation.phenomenon_status(
                key, pieces, character_level=character_level
            )
            row = {
                "character_key": key,
                "character": char,
                "pieces": pieces,
                "score": score,
                "missing": missing,
                "character_level": character_level,
                "factor_levels": phenomenon_status.get("factor_levels", {}),
                "phenomenon_status": phenomenon_status,
                "desired_phenomenon_stage": phenomenon_status.get("desired_stage"),
                "priority_factors": sorted(self.priority_factors.get(key, set())),
                "targets": self.targets.get(key, {}),
                "target_status": target_status,
                "aggregate_levels": aggregate_levels,
                "targets_met": sum(1 for x in target_status if x["met"]),
                "priority_summary": {
                    str(priority): {
                        "total": sum(
                            1
                            for x in target_status
                            if int(x.get("priority") or 1) == priority
                        ),
                        "met": sum(
                            1
                            for x in target_status
                            if int(x.get("priority") or 1) == priority and x.get("met")
                        ),
                    }
                    for priority in self.priorities
                },
            }
            if self.has_explicit_character_priority:
                row["allocation_priority"] = self.character_priority_rank.get(key)
            result_rows.append(row)
        output = {
            "rows": result_rows,
            "total_score": total,
            "missing_slots": shortage_count,
            "characters": len(self.keys),
            "priority_multiplier": self.priority_multiplier,
            "targets_by_character": self.targets,
            "target_priorities": self.priorities,
        }
        if self.has_explicit_character_priority:
            output["character_priority_order"] = list(self.character_priority_order)
        return output


class EquipmentOptimizer:
    """Formation-wide unique allocator for remolding patterns.

    The planner assigns only owned remoldings. Remolding UIDs are unique only
    inside the currently optimized formation; separate plans may reuse them.
    """

    def __init__(self, repo: Repository):
        self.repo = repo
        self.master: dict[str, Any] = {}
        self.recommendation = RemoldingRecommendationService(repo)
        self._owned_doll_rows = {
            int(row["doll_id"]): dict(row)
            for row in self.repo.con.execute(
                "SELECT doll_id,name,level,favorite FROM dolls"
            )
        }
        self._doll_resolver = DollCharacterResolver(
            repo,
            recommendation=self.recommendation,
            owned_doll_rows=self._owned_doll_rows,
            master=self.master,
            master_loaded=True,
        )

    def character_key_for_doll(self, doll_id: int) -> str | None:
        return self._doll_resolver.character_key_for_doll(int(doll_id))

    def favorite_character_keys(self) -> set[str]:
        return self._doll_resolver.favorite_character_keys()

    def character_level_for_key(self, character_key: str) -> int:
        return self._doll_resolver.character_level_for_key(str(character_key))

    def calculation_level_for_key(
        self, character_key: str, global_override: int | None = None
    ) -> int:
        return self._doll_resolver.calculation_level_for_key(
            str(character_key), global_override
        )

    def _assign_unique(
        self, nodes: list[Any], resources: list[dict[str, Any]], scorer, *,
        allow_nonpositive: bool = False, detail_scorer=None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> tuple[dict[int, dict[str, Any]], dict[int, tuple[float, str]]]:
        """Assign unique resources while avoiding unused explanation work.

        ``scorer`` may return either a numeric score or ``(score, reason)``.
        Expensive optimizers can pass a numeric scorer plus ``detail_scorer``;
        detailed text is then generated only for the final selected pairs.
        """
        if not nodes or not resources:
            return {}, {}
        matrix: list[list[float]] = []
        basis: dict[tuple[int, int], str] = {}
        for i, node in enumerate(nodes):
            if should_cancel and should_cancel():
                raise InterruptedError("작업이 취소되었습니다.")
            row_weights: list[float] = []
            for j, resource in enumerate(resources):
                if j % 64 == 0:
                    _raise_if_cancelled(should_cancel)
                value = scorer(node, resource)
                if isinstance(value, tuple):
                    score, why = value
                    if detail_scorer is None:
                        basis[(i, j)] = str(why)
                else:
                    score = value
                row_weights.append(float(score))
            matrix.append(row_weights)
        if allow_nonpositive:
            finite = [x for row in matrix for x in row if x > -1e11]
            floor = (min(finite) - max(1.0, abs(min(finite)) * 0.05)) if finite else -1.0
            # Shift every valid resource score above zero while keeping the same
            # ordering. Dummy columns remain zero, so a real piece is preferred
            # whenever any eligible remoldings exist.
            shifted = [[(x - floor + 1.0) if x > -1e11 else -1e12 for x in row] for row in matrix]
            assignment = _hungarian_max(shifted, should_cancel)
        else:
            assignment = _hungarian_max(matrix, should_cancel)
        chosen: dict[int, dict[str, Any]] = {}
        meta: dict[int, tuple[float, str]] = {}
        for i, col in enumerate(assignment):
            if col is None:
                continue
            score = matrix[i][col]
            if (not allow_nonpositive and score <= 0) or score <= -1e11:
                continue
            chosen[i] = resources[col]
            if detail_scorer is not None:
                detail = detail_scorer(nodes[i], resources[col])
                why = str(detail[1]) if isinstance(detail, tuple) else ""
            else:
                why = basis.get((i, col), "")
            meta[i] = (score, why)
        return chosen, meta

    def best_remolding_set(
        self, character_key: str, *, excluded_uids: set[str] | None = None,
        character_level_override: int | None = None,
        should_cancel: Callable[[], bool] | None = None,
        on_progress: Callable[[dict], None] | None = None,
        exhaustive_limit: int | None = None,
        search_mode: str = "auto",
    ) -> dict[str, Any]:
        """Recommend six owned pieces using the SAME gates as global allocation.

        Previously this path simply took the highest individually scored pieces
        per factor, and could recommend an unactivated Lv.60 flower even when
        a feasible activated combination existed. Keep the single-character
        result contract while sharing the global planner's phenomenon and
        user-target ordering, inventory exclusion and cancellation policy.
        """
        key = str(character_key)
        targets = self.recommendation.get_target_profile(key)
        allocation = self.allocate_remoldings(
            [key],
            targets_by_character={key: targets},
            character_level_override=character_level_override,
            excluded_uids=excluded_uids,
            should_cancel=should_cancel,
            on_progress=on_progress,
            exhaustive_limit=exhaustive_limit,
            search_mode=search_mode,
        )
        row = allocation["rows"][0]
        # The single-piece UI also shows auditable option components. The
        # formation planner scores them internally but carries physical slots;
        # decorate only the six selected pieces to preserve that public view.
        detailed = {
            piece["uid"]: piece
            for piece in self.recommendation.score_remolding_pieces(
                key, row["pieces"], sort_results=False, should_cancel=should_cancel
            )
        }
        selected = [
            {**piece, "slots": detailed[piece["uid"]]["slots"]}
            if piece["uid"] in detailed else piece
            for piece in row["pieces"]
        ]
        shortages = []
        for requirement in row["character"].get("slotDistribution", []):
            factor = str(requirement.get("factorType") or "")
            need = int(requirement.get("count") or 0)
            have = sum(1 for piece in row["pieces"] if piece.get("primary_factor") == factor)
            if have < need:
                factor_name = reference.remolding_rules().get("factor_names", {}).get(factor, factor)
                shortages.append(f"{factor_name} {need - have}개 부족")
        return {
            "character_key": key,
            "character": row["character"],
            "pieces": selected,
            "total_score": row["score"],
            "shortages": shortages,
            "aggregate_levels": row["aggregate_levels"],
            "phenomenon_status": row["phenomenon_status"],
            "target_status": row["target_status"],
            "character_level": row["character_level"],
            "solver": dict(allocation.get("solver") or {}),
        }

    def estimate_remolding_allocations(self, character_keys, *, cap=10**300, should_cancel=None):
        planner = _RemoldingAllocationPlanner(
            self, character_keys, priority_factors=None, priority_multiplier=2.0,
            targets_by_character=None, priority_character_keys=None,
            character_priority_order=None, character_level_override=None, should_cancel=should_cancel)
        planner._prepare_inventory()
        return planner.allocation_count(cap)

    def allocate_remoldings(
        self,
        character_keys: Iterable[str],
        *,
        priority_factors: dict[str, set[str]] | None = None,
        priority_multiplier: float = 2.0,
        targets_by_character: dict[str, dict[str, Any]] | None = None,
        priority_character_keys: set[str] | None = None,
        character_priority_order: Iterable[str] | None = None,
        character_level_override: int | None = None,
        should_cancel: Callable[[], bool] | None = None,
        excluded_uids: set[str] | None = None,
        on_progress: Callable[[dict], None] | None = None,
        exhaustive_limit: int | None = None,
        search_mode: str = "auto",
    ) -> dict[str, Any]:
        """Allocate unique pieces; target priority is lexicographic, favorites a soft tie-break."""
        return _RemoldingAllocationPlanner(
            self,
            character_keys,
            priority_factors=priority_factors,
            priority_multiplier=priority_multiplier,
            targets_by_character=targets_by_character,
            priority_character_keys=priority_character_keys,
            character_priority_order=character_priority_order,
            character_level_override=character_level_override,
            should_cancel=should_cancel,
            excluded_uids=excluded_uids,
            on_progress=on_progress,
            exhaustive_limit=exhaustive_limit,
            search_mode=search_mode,
        ).run()

    def apply_formation_result(self, plan_id: int, result: dict[str, Any]) -> dict[str, Any]:
        """Apply a remolding preview generated by :meth:`optimize_formation` atomically."""
        from .formations import FormationService
        members = {int(k): dict(v) for k, v in (result.get("members") or {}).items()}
        return FormationService(self.repo).apply_remolding_plan(plan_id, members)

    @staticmethod
    def _validate_formation_categories(categories: set[str]) -> set[str]:
        requested = set(categories)
        unsupported = requested - FORMATION_AUTO_CATEGORIES
        if unsupported:
            raise ValueError("제대 자동 배치는 현재 리몰딩만 지원합니다.")
        if "remolding" not in requested:
            raise ValueError("자동 배치할 리몰딩을 선택하세요.")
        return {"remolding"}

    @staticmethod
    def _initial_optimized_members(members: list[dict[str, Any]]) -> dict[int, OptimizedMember]:
        return {
            int(member["position"]): OptimizedMember(
                doll_id=int(member["doll_id"]),
                remolding_uids=list(member.get("remolding_uids", [])),
                scores={},
                notes={},
                remolding_target_status=[],
            )
            for member in members
        }


    def _formation_remolding_inputs(
        self,
        members: list[dict[str, Any]],
        remolding_priority_by_position: dict[int, set[str]] | None,
        remolding_targets_by_position: dict[int, dict[str, Any]] | None,
    ) -> tuple[dict[int, str], list[str], dict[str, set[str]], dict[str, dict[str, Any]]]:
        keys_by_pos: dict[int, str] = {}
        valid_keys: list[str] = []
        for member in members:
            key = self.character_key_for_doll(int(member["doll_id"]))
            if key:
                keys_by_pos[int(member["position"])] = key
                valid_keys.append(key)

        member_by_pos = {int(member["position"]): member for member in members}
        requested_by_position = remolding_targets_by_position or {}
        priority_by_key: dict[str, set[str]] = {}
        targets_by_key: dict[str, dict[str, Any]] = {}
        for pos, key in keys_by_pos.items():
            selected = set((remolding_priority_by_position or {}).get(pos, set()))
            if selected:
                priority_by_key[key] = selected

            # The member detail UI displays the character's saved/default target
            # profile whenever this formation member has no per-member override.
            # The optimizer must resolve targets with the exact same fallback.
            # Previously imported game formations stored `{}` here, so the detail
            # screen showed Klukai's goals while automatic allocation silently ran
            # with *no targets at all* and naturally kept taking 공격 강화 pieces.
            #
            # A caller can still deliberately disable targets for one calculation
            # by explicitly supplying that position with an empty mapping.  Absence
            # of the position means "use member override, otherwise saved/default".
            if pos in requested_by_position:
                effective_targets = dict(requested_by_position.get(pos) or {})
            else:
                member_targets = dict(member_by_pos.get(pos, {}).get("remolding_targets") or {})
                effective_targets = (
                    member_targets
                    if member_targets
                    else self.recommendation.get_target_profile(key)
                )

            if not effective_targets:
                continue
            normalized_targets: dict[str, Any] = {}
            for option_key, requested in effective_targets.items():
                option = self.recommendation.options.get(str(option_key))
                if not option:
                    continue
                scored = self.recommendation.score_option(key, str(option_key))
                if not scored.get("eligible"):
                    # Formation support presets may intentionally place a team-wide
                    # elemental cooperation option on a support of another element.
                    # This is a formation-only exception: the ordinary character
                    # recommendation UI keeps its stricter element eligibility.
                    character = self.recommendation.get_character(key)
                    formation_coop_override = (
                        str(character.get("dollType") or "") == "support"
                        and str(option_key) in COOP_KEYS
                    )
                    if not formation_coop_override:
                        continue
                spec = self.recommendation.normalize_target_spec(
                    requested,
                    int(option.get("maxLevel") or 0),
                    int(option.get("weight") or 100),
                )
                if spec:
                    normalized_targets[str(option_key)] = spec
            if normalized_targets:
                targets_by_key[key] = normalized_targets
        return keys_by_pos, valid_keys, priority_by_key, targets_by_key

    def _optimize_formation_remoldings(
        self,
        members: list[dict[str, Any]],
        result: dict[int, OptimizedMember],
        *,
        remolding_priority_by_position: dict[int, set[str]] | None,
        remolding_priority_multiplier: float,
        remolding_targets_by_position: dict[int, dict[str, Any]] | None,
        character_priority_order: Iterable[str] | None,
        character_level_override: int | None,
        should_cancel: Callable[[], bool] | None,
        on_progress: Callable[[dict], None] | None = None,
        locked_positions: frozenset[int] = frozenset(),
    ) -> dict[str, Any]:
        eligible_members = [m for m in members if int(m['position']) not in locked_positions]
        keys_by_pos, valid_keys, priority_by_key, targets_by_key = self._formation_remolding_inputs(
            eligible_members,
            remolding_priority_by_position,
            remolding_targets_by_position,
        )
        # Preserve pieces belonging to locked or unlinked members. They cannot
        # be assigned again by the shared formation-wide allocator.
        reserved = {str(u) for m in members if int(m['position']) not in keys_by_pos
                    for u in m.get('remolding_uids', [])}
        if len(set(valid_keys)) != len(valid_keys):
            raise ValueError('동일 리몰딩 캐릭터가 제대에 중복되었습니다.')
        allocation = self.allocate_remoldings(
            valid_keys,
            priority_factors=priority_by_key,
            priority_multiplier=remolding_priority_multiplier,
            targets_by_character=targets_by_key,
            priority_character_keys=self.favorite_character_keys(),
            character_priority_order=character_priority_order,
            character_level_override=character_level_override,
            should_cancel=should_cancel,
            excluded_uids=reserved,
            on_progress=on_progress,
        ) if valid_keys else {'rows': [], 'solver': {'backend': 'none', 'status': 'no_candidates', 'optimal': False}}
        by_key = {row["character_key"]: row for row in allocation["rows"]}
        factor_names = reference.remolding_rules().get("factor_names", {})
        for pos, key in keys_by_pos.items():
            row = by_key.get(key)
            if not row:
                continue
            result[pos].remolding_uids = [str(x["uid"]) for x in row["pieces"]]
            result[pos].scores["remolding"] = float(row["score"])
            target_status = list(row.get("target_status", []))
            met = sum(1 for x in target_status if x.get("met"))
            target_tail = f" · 목표 {met}/{len(target_status)}개 충족" if target_status else ""
            priority_labels = [factor_names.get(factor, factor) for factor in row.get("priority_factors", [])]
            priority_tail = (
                f" · 우선 계열: {', '.join(priority_labels)}"
                if priority_labels and not target_status
                else ""
            )
            allocation_rank = int(row.get("allocation_priority") or 0)
            character_priority_tail = f" · 배치 {allocation_rank}순위" if allocation_rank else ""
            pheno = row.get("phenomenon_status") or {}
            desired = pheno.get("desired") or {}
            pheno_tail = (
                f" · 현상 {pheno.get('desired_stage', '—')} "
                f"{'달성' if desired.get('active') else '미달'} "
                f"(Lv.{int(row.get('character_level') or 60)})"
                if pheno
                else ""
            )
            result[pos].notes["remolding"] = (
                f"캐릭터별 현상 요구치를 최우선으로 {len(row['pieces'])}/6개를 "
                f"제대 내부에서 중복 없이 배치{character_priority_tail}{pheno_tail}{target_tail}{priority_tail}"
            )
            result[pos].remolding_target_status = target_status

        for member in members:
            pos = int(member["position"])
            if pos in locked_positions:
                result[pos].notes["remolding"] = "사용자 고정 · 현재 리몰딩 유지"
            elif pos not in keys_by_pos:
                result[pos].notes["remolding"] = "캐릭터와 리몰딩 추천 기준을 연결하지 못해 현재 리몰딩 유지"
        return {key: value for key, value in (allocation.get('solver') or {}).items() if key != 'elapsed_seconds'}

    @staticmethod
    def _formation_changes(
        members: list[dict[str, Any]],
        result: dict[int, OptimizedMember],
        should_cancel: Callable[[], bool] | None,
    ) -> list[dict[str, Any]]:
        changes: list[dict[str, Any]] = []
        for member in members:
            _raise_if_cancelled(should_cancel)
            pos = int(member["position"])
            new = result[pos]
            changes.append({
                "position": pos,
                "doll_id": new.doll_id,
                "category": "remolding",
                "before": list(member.get("remolding_uids", [])),
                "after": new.remolding_uids,
                "score": new.scores.get("remolding"),
                "note": new.notes.get("remolding", ""),
            })
        return changes

    def optimize_formation(
        self,
        plan_id: int,
        categories: set[str],
        *,
        remolding_priority_by_position: dict[int, set[str]] | None = None,
        remolding_priority_multiplier: float = 2.0,
        remolding_targets_by_position: dict[int, dict[str, Any]] | None = None,
        remolding_character_priority_order: Iterable[str] | None = None,
        character_level_override: int | None = None,
        should_cancel: Callable[[], bool] | None = None,
        on_progress: Callable[[dict], None] | None = None,
        locked_positions: Iterable[int] = (),
    ) -> dict[str, Any]:
        """Preview physical remolding assignment for one formation."""
        from .formations import FormationService

        _raise_if_cancelled(should_cancel)
        categories = self._validate_formation_categories(categories)
        plan = FormationService(self.repo).get(plan_id)
        members = sorted(plan["members"], key=lambda member: int(member["position"]))
        if not members:
            raise ValueError("자동 배치할 인형이 없습니다. 먼저 제대에 인형을 배치하거나 게임 제대를 가져오세요.")
        result = self._initial_optimized_members(members)

        locked_positions = tuple(locked_positions)
        if (any(type(p) is not int for p in locked_positions)
                or len(set(locked_positions)) != len(locked_positions)
                or not set(locked_positions) <= {int(m['position']) for m in members}):
            raise ValueError('리몰딩 고정 인형 오류')
        solver = self._optimize_formation_remoldings(
            members,
            result,
            remolding_priority_by_position=remolding_priority_by_position,
            remolding_priority_multiplier=remolding_priority_multiplier,
            remolding_targets_by_position=remolding_targets_by_position,
            character_priority_order=remolding_character_priority_order,
            character_level_override=character_level_override,
            should_cancel=should_cancel,
            on_progress=on_progress,
            locked_positions=frozenset(locked_positions),
        )

        changes = self._formation_changes(members, result, should_cancel)
        members_out = {
            position: {key: getattr(member, key) for key in member.__slots__}
            for position, member in result.items()
        }
        return {
            "plan": plan,
            "categories": ["remolding"],
            "members": members_out,
            "solver": solver,
            "locked_positions": list(locked_positions),
            "changes": changes,
            "remolding_priority_by_position": {
                str(key): sorted(value)
                for key, value in (remolding_priority_by_position or {}).items()
                if value
            },
            "remolding_priority_multiplier": float(remolding_priority_multiplier),
            "remolding_character_priority_order": [
                str(key) for key in (remolding_character_priority_order or [])
            ],
            "remolding_targets_by_position": {
                str(key): {
                    str(option_key): dict(spec)
                    for option_key, spec in value.items()
                    if isinstance(spec, dict)
                }
                for key, value in (remolding_targets_by_position or {}).items()
                if value
            },
        }

