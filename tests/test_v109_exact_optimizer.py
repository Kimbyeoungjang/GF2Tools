"""RC10 small-instance exhaustive oracle, shortage, priorities and dirty rows."""
from __future__ import annotations

from itertools import combinations
import random

import pytest

from gfl2tool.models import Remolding, RemoldingSlot
from gfl2tool.repository import Repository
from gfl2tool.services import optimizer as module
from gfl2tool.services.optimizer import EquipmentOptimizer, _RemoldingAllocationPlanner


def _piece(uid: str, factor: str, choices: list[tuple[str, int]]) -> Remolding:
    return Remolding(
        uid,
        985401 if factor == "sentinel" else 985201,
        "",
        [RemoldingSlot("x", key, option_key=key, factor_type=key.split("_")[0],
                      level_contribution=level) for key, level in choices],
    )


def _seeded_inventory(seed: int) -> list[Remolding]:
    rng = random.Random(seed)
    result = []
    for factor in ("sentinel", "vanguard"):
        pool = [f"{factor}_{x}" for x in (1, 2, 3, 5)] + ["bulwark_14", "support_5"]
        for i in range(6):
            selected = rng.sample(pool, 3)
            choices = [(key, rng.randint(1, 3)) for key in selected]
            result.append(_piece(f"{factor[0]}{i}", factor, choices))
    return result


def _planner(repo: Repository, *, priority_factors=None):
    optimizer = EquipmentOptimizer(repo)
    planner = _RemoldingAllocationPlanner(
        optimizer,
        ["nemesis", "daiyan"],
        priority_factors=priority_factors,
        priority_multiplier=3.0,
        targets_by_character={
            "nemesis": {"sentinel_1": {"level": 6, "priority": 1}},
            "daiyan": {"vanguard_1": {"level": 6, "priority": 1}},
        },
        priority_character_keys=None,
        character_priority_order=None,
        character_level_override=60,
        should_cancel=None,
    )
    planner._prepare_targets()
    planner._prepare_inventory()
    planner._prepare_phenomenon_goals()
    planner._prepare_scores()
    return planner


def _metric(planner, allocation):
    return planner._allocation_metric(allocation, *planner._status_summaries(allocation))


def _heuristic(planner):
    result = planner._search_best_allocation()
    result = planner._saturation_rebalance(result)
    return planner._global_swap_rebalance(result)


def test_exact_small_search_matches_independent_bruteforce_and_fixes_greedy_gap(tmp_path):
    with Repository(tmp_path / "seed9.db") as repo:
        repo.replace_remoldings(_seeded_inventory(9))
        planner = _planner(repo)
        heuristic = _heuristic(planner)
        exact = planner._exact_small_improvement(heuristic)
        assert _metric(planner, exact) > _metric(planner, heuristic)

        # Independent enumeration: both Dolls must receive six physical pieces
        # (Nemesis: S4+V2; Daiyan: S2+V4). Compare the full metric, not just
        # the ordinary sum of per-piece scores.
        sentinels = planner.pieces_by_factor["sentinel"]
        vanguards = planner.pieces_by_factor["vanguard"]
        assert len(sentinels) == len(vanguards) == 6
        all_metrics = []
        for sidx in combinations(range(6), 4):
            sleft = set(sidx)
            for vidx in combinations(range(6), 2):
                vleft = set(vidx)
                allocations = {
                    "nemesis": [
                        planner._scored_resource("nemesis", p, i + 1)
                        for i, p in enumerate(
                            [sentinels[j] for j in sidx] + [vanguards[j] for j in vidx]
                        )
                    ],
                    "daiyan": [
                        planner._scored_resource("daiyan", p, i + 1)
                        for i, p in enumerate(
                            [sentinels[j] for j in range(6) if j not in sleft]
                            + [vanguards[j] for j in range(6) if j not in vleft]
                        )
                    ],
                }
                all_metrics.append(_metric(planner, allocations))
        assert len(all_metrics) == 225
        assert _metric(planner, exact) == max(all_metrics)
        assert len({p["uid"] for pieces in exact.values() for p in pieces}) == 12

        # Same physical inventory / same requested goals through the public API.
        public = EquipmentOptimizer(repo).allocate_remoldings(
            ["nemesis", "daiyan"],
            targets_by_character={
                "nemesis": {"sentinel_1": {"level": 6, "priority": 1}},
                "daiyan": {"vanguard_1": {"level": 6, "priority": 1}},
            },
            character_level_override=60,
        )
        from_public = {row["character_key"]: row["pieces"] for row in public["rows"]}
        assert _metric(planner, from_public) == max(all_metrics)


def test_exact_search_handles_shortage_and_keeps_unique_uids(tmp_path):
    pieces = [
        _piece(f"s{i}", "sentinel", [("sentinel_1", 3)]) for i in range(3)
    ] + [
        _piece(f"v{i}", "vanguard", [("vanguard_1", 3)]) for i in range(3)
    ]
    with Repository(tmp_path / "short.db") as repo:
        repo.replace_remoldings(pieces)
        rows = EquipmentOptimizer(repo).allocate_remoldings(["nemesis", "daiyan"])
        uids = [p["uid"] for row in rows["rows"] for p in row["pieces"]]
        assert rows["missing_slots"] == 6
        assert len(uids) == 6
        assert len(set(uids)) == 6


def test_exact_search_skips_intractable_cases(tmp_path, monkeypatch):
    with Repository(tmp_path / "cap.db") as repo:
        repo.replace_remoldings(_seeded_inventory(9))
        planner = _planner(repo)
        heuristic = _heuristic(planner)
        monkeypatch.setattr(module, "_MAX_EXACT_ALLOCATION_STATES", 20)
        assert planner._exact_small_improvement(heuristic) is heuristic


def test_exact_search_honors_cancellation(tmp_path):
    with Repository(tmp_path / "cancel.db") as repo:
        repo.replace_remoldings(_seeded_inventory(9))
        planner = _planner(repo)
        heuristic = _heuristic(planner)
        planner.should_cancel = lambda: True
        with pytest.raises(InterruptedError, match="취소"):
            planner._exact_small_improvement(heuristic)


def test_optimizer_ignores_malformed_owned_slots_json(tmp_path):
    with Repository(tmp_path / "broken.db") as repo:
        repo.replace_remoldings([
            _piece("bad", "sentinel", [("sentinel_1", 3)]),
            _piece("good", "vanguard", [("vanguard_1", 3)]),
        ])
        repo.con.execute("UPDATE remoldings SET slots_json=? WHERE uid=?", ('{"invalid":1}', 'bad'))
        repo.con.commit()
        result = EquipmentOptimizer(repo).allocate_remoldings(["nemesis"])
        assert result["rows"]
        assert any(p["uid"] == "good" for p in result["rows"][0]["pieces"])


def test_factor_preference_applies_to_final_metric_not_only_first_pass(tmp_path):
    with Repository(tmp_path / "priority.db") as repo:
        repo.replace_remoldings(_seeded_inventory(9))
        planner = _planner(repo, priority_factors={"nemesis": {"sentinel"}})
        pieces = planner.pieces_by_factor["sentinel"]
        scored = planner._scored_resource("nemesis", pieces[0], 1)
        assert scored["priority_applied"] is True
        from fractions import Fraction
        score = Fraction(str(scored["score"]))
        assert planner._exact_piece_score("nemesis", scored) == (score * 3 if score > 0 else score)
        assert planner._exact_piece_score("daiyan", scored) == score


def test_local_metric_cache_is_bounded_and_evicted_result_is_identical(tmp_path, monkeypatch):
    from collections import OrderedDict
    with Repository(tmp_path / 'metric-cache.db') as repo:
        repo.replace_remoldings(_seeded_inventory(9))
        planner = _planner(repo)
        monkeypatch.setattr(module, '_MAX_LOCAL_METRIC_CACHE', 2)
        cache = OrderedDict()
        pieces = [planner._scored_resource('nemesis', p, 1)
                  for p in planner.pieces_by_factor['sentinel'][:3]]
        expected = planner._local_metric('nemesis', [pieces[0]], cache)
        planner._local_metric('nemesis', [pieces[1]], cache)
        assert planner._local_metric('nemesis', [pieces[0]], cache) == expected
        planner._local_metric('nemesis', [pieces[2]], cache)
        assert len(cache) == 2
        assert ('nemesis', (pieces[1]['uid'],)) not in cache
        planner._local_metric('nemesis', [pieces[1]], cache)
        assert planner._local_metric('nemesis', [pieces[0]], cache) == expected
        assert len(cache) == 2


def test_equivalent_inventory_reduction_proves_large_duplicate_pool(tmp_path, monkeypatch):
    from gfl2tool.services import remolding_cpsat
    with Repository(tmp_path / 'duplicates.db') as repo:
        repo.replace_remoldings([
            _piece(f'{f}{i}', f, [(f'{f}_1', 3)])
            for f in ('sentinel', 'vanguard') for i in range(20)
        ])
        planner = _planner(repo)
        assert planner.allocation_count(1_000_000) == 1_000_001
        assert len(planner._equivalent_candidates('sentinel')) == 6
        assert len(planner._equivalent_candidates('vanguard')) == 6
        assert len(planner.piece_rows) == 40
        def forbidden(*args, **kwargs):
            pytest.fail('completed exhaustive proof must not invoke CP-SAT')
        monkeypatch.setattr(remolding_cpsat, 'solve', forbidden)
        result = EquipmentOptimizer(repo).allocate_remoldings(['nemesis', 'daiyan'])
        assert result['solver']['backend'] == 'exhaustive'
        assert result['solver']['optimal'] is True
        assert result['solver']['equivalent_candidates_removed'] == 28
        uids = [p['uid'] for row in result['rows'] for p in row['pieces']]
        assert len(uids) == len(set(uids)) == 12
        assert repo.con.execute('SELECT count(*) FROM remoldings').fetchone()[0] == 40


def test_equivalent_candidates_preserve_member_specific_score_and_options(tmp_path):
    with Repository(tmp_path / 'signature.db') as repo:
        repo.replace_remoldings([_piece(f's{i}', 'sentinel', [('sentinel_1', 3)])
                                 for i in range(9)] +
                                [_piece('different', 'sentinel', [('sentinel_2', 3)])])
        planner = _planner(repo)
        planner.score_cache['daiyan']['s8']['score'] += 0.01
        kept = {p['uid'] for p in planner._equivalent_candidates('sentinel')}
        assert len(kept) == 8
        assert {'s8', 'different'} <= kept
        del planner.score_cache['daiyan']['s7']
        assert len(planner._equivalent_candidates('sentinel')) == 10


def test_exact_score_order_is_independent_of_float_addition_order(tmp_path):
    from fractions import Fraction
    with Repository(tmp_path / 'score.db') as repo:
        planner = _planner(repo, priority_factors={'nemesis': {'sentinel'}})
        planner.priority_multiplier = 1.1
        pieces = [{'score': x, 'primary_factor': 'sentinel'} for x in (0.1, 0.2, 0.3)]
        forward = sum(planner._exact_piece_score('nemesis', p) for p in pieces)
        backward = sum(planner._exact_piece_score('nemesis', p) for p in reversed(pieces))
        assert forward == backward == Fraction(66, 100)
