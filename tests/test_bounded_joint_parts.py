"""Optional bounded exact search is sound even with an optimistic product bound."""
import sys
from pathlib import Path

import pytest

from gfl2tool.services.joint_part_audit import compare_joint_parts

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from compare_joint_parts import make_case  # noqa: E402


def test_opt_in_exact_can_solve_when_product_bound_overestimates():
    static, account = make_case()
    original = compare_joint_parts(static, account, [(1, 60), (2, 60)], max_assignments=4)
    solved = compare_joint_parts(static, account, [(1, 60), (2, 60)],
                                 max_assignments=4, try_bounded_search=True)
    normal = compare_joint_parts(static, account, [(1, 60), (2, 60)])
    assert original['status'] == 'skipped'
    assert solved['status'] == normal['status'] == 'exact'
    assert solved['team_total'] == normal['team_total']
    assert solved['priority_scores'] == normal['priority_scores']
    assert solved['assignment_upper_bound'] == 6
    assert solved['evaluated_assignments'] == 4
    assert solved['search_steps'] == 6


def test_bounded_budget_returns_skipped_not_partial_optimum():
    static, account = make_case()
    report = compare_joint_parts(static, account, [(1, 60), (2, 60)],
                                 try_bounded_search=True, max_search_steps=2)
    assert report['status'] == 'skipped'
    assert '최적해 미검증' in report['reason']
    assert 'team_total' not in report


def test_bounded_assignment_limit_returns_skipped_not_partial_optimum():
    static, account = make_case()
    report = compare_joint_parts(static, account, [(1, 60), (2, 60)],
                                 try_bounded_search=True, max_assignments=2)
    assert report['status'] == 'skipped'
    assert '최적해 미검증' in report['reason']


@pytest.mark.parametrize('options', [
    {'try_bounded_search': 1}, {'try_bounded_search': 'yes'},
    {'max_search_steps': 0}, {'max_search_steps': True},
])
def test_invalid_budget_rejected(options):
    static, account = make_case()
    with pytest.raises(ValueError):
        compare_joint_parts(static, account, [(1, 60), (2, 60)], **options)


def test_read_only_and_cancel_in_bounded_mode():
    static, account = make_case()
    before = dict(account['attachments_by_uid'])
    count = 0
    def cancel():
        nonlocal count
        count += 1
        return count > 5
    with pytest.raises(RuntimeError, match='계산 취소'):
        compare_joint_parts(static, account, [(1, 60), (2, 60)],
                            try_bounded_search=True, should_cancel=cancel)
    assert account['attachments_by_uid'] == before
