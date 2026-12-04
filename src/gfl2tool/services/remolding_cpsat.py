"""Optional certified integer solver for owned remolding allocation.

The model reproduces the allocation planner's lexicographic priorities, not a
fictional game DPS formula. OR-Tools is imported lazily: a missing package must
never prevent inventory, GUI, or the original allocator from working.
"""
from __future__ import annotations

import time
from threading import Event, Thread
from dataclasses import dataclass
from decimal import Decimal
from itertools import accumulate
from heapq import nlargest
from functools import lru_cache
from typing import Any, Callable


@dataclass
class SolverResult:
    allocation: dict[str, list[dict[str, Any]]] | None
    status: str
    optimal: bool
    elapsed: float
    phases_done: int = 0
    phases_total: int = 0


def available() -> bool:
    try:
        from ortools.sat.python import cp_model  # noqa: F401
    except (ImportError, OSError):
        return False
    return True


def _level_prefix(resources, option_key, limit):
    """Prefix sums of the largest relevant nonnegative contributions."""
    levels = nlargest(limit, (max(0, int(p.get("level_contributions", {}).get(option_key, 0)))
                              for p in resources))
    return tuple(accumulate(levels, initial=0))


def solve(
    planner: Any,
    incumbent: dict[str, list[dict[str, Any]]],
    *,
    time_limit: float | None = 12.0,
    should_cancel: Callable[[], bool] | None = None,
    max_binary_variables: int = 15_000,
    on_progress: Callable[[int, int], None] | None = None,
) -> SolverResult:
    """Try exact lexicographic CP-SAT; return a *verified* feasible candidate.

    A completed OPTIMAL pass fixes that component before the next pass. When
    the time budget expires, the candidate is valid but **not** certified. The
    caller independently compares the full exact decimal-derived metric and
    must never replace a better incumbent with a worse CP-SAT solution.
    """
    t0 = time.monotonic()
    if should_cancel and should_cancel():
        raise InterruptedError("작업이 취소되었습니다.")
    try:
        from ortools.sat.python import cp_model
    except (ImportError, OSError):
        return SolverResult(None, "unavailable", False, time.monotonic() - t0)

    if not planner.keys:
        return SolverResult(incumbent, "optimal", True, time.monotonic() - t0)
    model = cp_model.CpModel()
    keys = list(planner.keys)
    factors = ("sentinel", "vanguard", "bulwark", "support")
    needed = {
        (key, f): sum(max(0, int(s.get("count") or 0)) for s in planner.characters[key].get("slotDistribution", [])
                      if str(s.get("factorType") or "") == f)
        for key in keys for f in factors
    }
    candidates = {factor: planner._equivalent_candidates(factor) for factor in factors}
    variables: dict[tuple[str, str], Any] = {}
    rows: dict[str, dict[str, Any]] = {}
    by_member: dict[str, list[tuple[str, Any]]] = {key: [] for key in keys}
    for factor in factors:
        resources = candidates[factor]
        destinations = [key for key in keys if needed[key, factor] > 0]
        for resource in resources:
            if should_cancel and should_cancel():
                raise InterruptedError("작업이 취소되었습니다.")
            uid = str(resource.get("uid") or "")
            if not uid or uid in rows:
                # Duplicate/empty physical UID: no exactness claim is safe.
                return SolverResult(None, "invalid_inventory", False, time.monotonic() - t0)
            rows[uid] = resource
            if any(uid not in planner.score_cache[key] for key in destinations):
                return SolverResult(None, "unsupported_eligibility", False, time.monotonic() - t0)
            for key in destinations:
                variables[key, uid] = model.NewBoolVar(f"piece_{len(variables)}")
                by_member[key].append((uid, variables[key, uid]))
                if len(variables) > max_binary_variables:
                    return SolverResult(None, "model_too_large", False, time.monotonic() - t0)

    for factor in factors:
        resources = candidates[factor]
        for key in keys:
            v = [variables[key, str(p["uid"])] for p in resources if (key, str(p["uid"])) in variables]
            model.Add(sum(v) <= needed[key, factor])
        for resource in resources:
            uid = str(resource["uid"])
            model.Add(sum(variables[key, uid] for key in keys if (key, uid) in variables) <= 1)
        # Exactly as the RC10 exhaustive oracle: use all available slots up to
        # demand. A negative recommendation score cannot silently drop a slot.
        demand = sum(needed[key, factor] for key in keys)
        if demand:
            model.Add(sum(variables[key, str(p["uid"])] for p in resources
                          for key in keys if (key, str(p["uid"])) in variables) == min(demand, len(resources)))

    @lru_cache(maxsize=128)
    def level_expr(key: str, field: str, token: str):
        return sum(max(0, int(rows[uid].get(field, {}).get(token, 0) or 0)) * var
                   for uid, var in by_member[key])

    max_needed = {factor: max(needed[key, factor] for key in keys) for factor in factors}

    @lru_cache(maxsize=128)
    def level_prefix(factor: str, token: str):
        return _level_prefix(candidates[factor], token, max_needed[factor])

    def reified_ge(expr: Any, threshold: int, name: str):
        b = model.NewBoolVar(name)
        model.Add(expr >= threshold).OnlyEnforceIf(b)
        model.Add(expr < threshold).OnlyEnforceIf(b.Not())
        return b

    def minimum(expr: Any, bound: int, name: str):
        var = model.NewIntVar(0, bound, name)
        model.AddMinEquality(var, [expr, bound])
        return var

    def greater_equal_stage(key: str, stage: str, req: dict[str, int], character_level: int):
        if not req or character_level < int(planner.recommendation.phenomenon_level_requirements(key).get(stage, 1)):
            return 0
        criteria = [reified_ge(level_expr(key, "factor_contributions", f), int(value),
                                f"stage_{key}_{stage}_{f}")
                    for f, value in req.items() if int(value) > 0]
        if not criteria:
            return 0
        active = model.NewBoolVar(f"active_{key}_{stage}")
        for criterion in criteria:
            model.AddImplication(active, criterion)
        model.AddBoolOr([active] + [criterion.Not() for criterion in criteria])
        return active

    pheno: dict[str, list[Any]] = {}
    target: dict[tuple[str, int], list[Any]] = {}
    stage_order = planner.recommendation.rules.get(
        "phenomenon_stage_order", ["배아", "떡잎", "꽃눈", "꽃봉오리", "꽃망울", "꽃"]
    )
    for key in keys:
        reqs = planner.recommendation.phenomenon_requirements(key)
        stages = []
        for i, stage in enumerate(stage_order):
            stages.append((i + 1) * greater_equal_stage(
                key, str(stage), reqs.get(stage, {}), planner.character_levels[key]
            ))
        highest = model.NewIntVar(0, len(stage_order), f"highest_{key}")
        model.AddMaxEquality(highest, stages or [0])
        desired_stage = planner.recommendation.phenomenon_stage_for_level(planner.character_levels[key], key)
        desired = greater_equal_stage(
            key, desired_stage, reqs.get(desired_stage, {}), planner.character_levels[key]
        )
        goal = planner.phenomenon_goal.get(key, {})
        useful_values, achieved_flags, ratios = [], [], []
        for f, need in goal.items():
            need = int(need)
            if need <= 0:
                continue
            expr = level_expr(key, "factor_contributions", f)
            useful = minimum(expr, need, f"pheno_useful_{key}_{f}")
            met = reified_ge(expr, need, f"pheno_met_{key}_{f}")
            ratio = model.NewIntVar(0, 10_000, f"ratio_{key}_{f}")
            model.AddDivisionEquality(ratio, useful * 10_000, need)
            useful_values.append(useful)
            achieved_flags.append(met)
            ratios.append(ratio)
        bottleneck: Any = 0
        if ratios:
            bottleneck = model.NewIntVar(0, 10_000, f"bottleneck_{key}")
            model.AddMinEquality(bottleneck, ratios)
        pheno[key] = [desired, bottleneck, sum(achieved_flags), highest, sum(useful_values)]

        char_targets = planner.targets.get(key, {})
        for priority in planner.priorities:
            statuses = [[], [], [], []]
            for option_key, spec in char_targets.items():
                if int(spec["priority"]) != priority:
                    continue
                wanted = int(spec["level"])
                raw = level_expr(key, "level_contributions", option_key)
                met = reified_ge(raw, wanted, f"target_met_{key}_{option_key}")
                useful = minimum(raw, wanted, f"target_useful_{key}_{option_key}")
                # True raw over-target count, *not* capped display level.
                raw_cap = 0
                for f in factors:
                    if needed[key, f]:
                        prefix = level_prefix(f, option_key)
                        raw_cap += prefix[min(needed[key, f], len(prefix) - 1)]
                excess = model.NewIntVar(0, max(0, raw_cap - wanted), f"target_excess_{key}_{option_key}")
                model.AddMaxEquality(excess, [raw - wanted, 0])
                statuses[0].append(met)
                statuses[1].append(useful * max(0, int(spec.get("weight", 100))))
                statuses[2].append(useful)
                statuses[3].append(-excess)
            target[key, priority] = [sum(a) for a in statuses]

    def total(keys_subset: Any, dataset: dict, group: Any, width: int):
        return [sum(dataset[k][i] if group is None else dataset[k, group][i]
                    for k in keys_subset) for i in range(width)]

    def pheno_objectives(selected: list[str]) -> list[Any]:
        if not selected:
            return [0]
        comps = total(selected, pheno, None, 5)
        max_progress = sum(sum(max(0, int(v)) for v in planner.phenomenon_goal.get(k, {}).values())
                           for k in selected)
        max_stage = len(stage_order) * len(selected)
        max_factors = sum(len(planner.phenomenon_goal.get(k, {})) for k in selected)
        max_bottleneck = 10_000 * len(selected)
        # An exact mixed-radix encoding compresses five sequential CP-SAT
        # solves to one, without sacrificing the lexicographic comparison.
        weights = [1]
        for bound in (max_progress, max_stage, max_factors, max_bottleneck):
            weights.append(weights[-1] * (bound + 1))
        weights.reverse()
        max_total = sum(v * w for v, w in zip(
            (len(selected), max_bottleneck, max_factors, max_stage, max_progress), weights
        ))
        if max_total >= 2**60:
            return comps  # Avoid overflowing CP-SAT's signed 64-bit objective.
        return [sum(x * w for x, w in zip(comps, weights))]

    phases: list[Any] = []
    phases.extend(pheno_objectives(keys))
    if planner.has_explicit_character_priority:
        for key in planner.character_priority_order:
            phases.extend(pheno_objectives([key]))
    if planner.priority_character_keys:
        phases.extend(pheno_objectives(sorted(planner.priority_character_keys)))

    if any(planner.targets.values()):
        for priority in planner.priorities:
            phases.extend(total(keys, target, priority, 4))
            if planner.has_explicit_character_priority:
                for key in planner.character_priority_order:
                    phases.extend(target[key, priority])
        if planner.priority_character_keys:
            for priority in planner.priorities:
                phases.extend(total(sorted(planner.priority_character_keys), target, priority, 4))

    # A score is saved with up to two decimal places; priority_multiplier may
    # be fractional. Represent the intended decimal product as an exact integer.
    multiplier = Decimal(str(planner.priority_multiplier))
    decimals = max(0, -multiplier.as_tuple().exponent) + 2
    score_scale = 10 ** min(decimals, 8)
    exact_score_precision = decimals <= 8
    if not exact_score_precision:
        return SolverResult(None, "unsupported_score_precision", False, time.monotonic() - t0)
    scores: dict[str, Any] = {}
    for key in keys:
        parts = []
        for uid, var in by_member[key]:
            base = Decimal(str(planner.score_cache[key][uid]["score"]))
            factor = rows[uid]["primary_factor"]
            bonus = multiplier if factor in planner.priority_factors.get(key, set()) and base > 0 else Decimal(1)
            scaled = base * bonus * score_scale
            rounded = int(scaled.to_integral_value())
            if scaled != rounded:
                exact_score_precision = False
            parts.append(rounded * var)
        scores[key] = sum(parts)
    if planner.has_explicit_character_priority:
        phases.extend(scores[key] for key in planner.character_priority_order)
    phases.append(sum(scores.values()))

    incumbent_uids = {key: {p["uid"] for p in incumbent.get(key, [])} for key in keys}
    for (key, uid), var in variables.items():
        model.AddHint(var, int(uid in incumbent_uids[key]))

    solutions = 0
    phases_done = 0
    candidate: dict[str, list[dict[str, Any]]] | None = None
    all_optimal = True
    status = "unknown"
    if on_progress and phases:
        on_progress(0, len(phases))
    for i, objective in enumerate(phases):
        if should_cancel and should_cancel():
            raise InterruptedError("작업이 취소되었습니다.")
        remaining = None if time_limit is None else time_limit - (time.monotonic() - t0)
        if remaining is not None and remaining < 0.04:
            all_optimal = False
            status = "time_limit"
            break
        model.Maximize(objective)
        solver = cp_model.CpSolver()
        if remaining is not None:
            solver.parameters.max_time_in_seconds = max(0.03, remaining)
        solver.parameters.num_search_workers = 2
        solver.parameters.random_seed = 1
        # Solution callback stops on user cancellation when a new solution is
        # produced; max_time_in_seconds always bounds the interval between them.
        class _Cancel(cp_model.CpSolverSolutionCallback):
            def on_solution_callback(self):
                if should_cancel and should_cancel():
                    self.StopSearch()
        # A solution callback alone cannot cancel a long proof with no new solutions.
        finished = Event()
        def watch_cancel():
            while not finished.wait(0.1):
                if should_cancel and should_cancel():
                    solver.StopSearch()
                    return
        watcher = Thread(target=watch_cancel, daemon=True) if should_cancel else None
        if watcher:
            watcher.start()
        try:
            result = solver.Solve(model, _Cancel())
        finally:
            finished.set()
            if watcher:
                watcher.join()
        if should_cancel and should_cancel():
            raise InterruptedError("작업이 취소되었습니다.")
        if result not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            all_optimal = False
            status = "no_solution" if result == cp_model.INFEASIBLE else "time_limit"
            break
        solutions += 1
        by_key: dict[str, list[dict[str, Any]]] = {key: [] for key in keys}
        for (key, uid), var in variables.items():
            if solver.Value(var):
                scored = planner._scored_resource(key, rows[uid], len(by_key[key]) + 1)
                if scored is not None:
                    by_key[key].append(scored)
        candidate = by_key
        if result != cp_model.OPTIMAL:
            all_optimal = False
            status = "feasible"
            break
        phases_done += 1
        if on_progress:
            on_progress(phases_done, len(phases))
        # Fix this optimum exactly so lower priorities can never trade it away.
        model.Add(objective == solver.Value(objective))
    else:
        status = "optimal" if exact_score_precision else "rounded_objective"
        all_optimal = exact_score_precision
    return SolverResult(candidate, status, all_optimal, time.monotonic() - t0,
                        phases_done=phases_done, phases_total=len(phases))
