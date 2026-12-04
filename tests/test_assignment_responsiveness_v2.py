"""Cancellation checkpoints must not change optimal results or caller drafts."""
from copy import deepcopy

import pytest

from gfl2tool.services.formation_attachment_optimizer import (
    AssignmentCancelled, _maximum_assignment, optimize_attachments,
)
from gfl2tool.services.formation_key_optimizer import optimize_keys
from gfl2tool.qtui import theme
from test_formation_attachment_optimizer_v2 import synthetic as attachment_fixture
from test_formation_key_optimizer_v2 import synthetic as key_fixture


def test_hungarian_cancel_inside_augmentation():
    calls = 0

    def check():
        nonlocal calls
        calls += 1
        if calls == 4:
            raise AssignmentCancelled('cancelled')

    matrix = [[1] * 6 for _ in range(4)]
    with pytest.raises(AssignmentCancelled):
        _maximum_assignment(matrix, check_cancel=check)
    assert calls == 4
    assert _maximum_assignment(matrix, check_cancel=lambda: None) == _maximum_assignment(matrix)


def test_key_candidate_progress_and_cancel(monkeypatch):
    engine, draft = key_fixture(monkeypatch)
    original = deepcopy(draft)
    progress = []
    result = optimize_keys(engine, draft, 29, progress=progress.append, should_cancel=lambda: False)
    assert result == optimize_keys(engine, draft, 29)
    assert progress[0].startswith('후보 평가 0/')
    assert progress[-1] == '공용키 배정 중…'
    assert draft == original
    for stage in ('후보 평가', '공용키 배정'):
        events = []
        with pytest.raises(AssignmentCancelled):
            optimize_keys(engine, draft, 29, progress=events.append,
                          should_cancel=lambda: any(e.startswith(stage) for e in events))
        assert draft == original


def test_attachment_cancel_during_assignment(monkeypatch):
    engine, draft = attachment_fixture()
    original = deepcopy(draft)
    import gfl2tool.services.formation_attachment_optimizer as module
    solve = module._maximum_assignment
    active = False

    def wrapped(scores, **kwargs):
        nonlocal active
        active = True
        return solve(scores, **kwargs)

    monkeypatch.setattr(module, '_maximum_assignment', wrapped)
    with pytest.raises(AssignmentCancelled):
        optimize_attachments(engine, draft, 2, should_cancel=lambda: active)
    assert draft == original


def test_grid_and_header_boundaries_all_themes():
    original = theme.active_theme()
    try:
        for key, _ in theme.theme_choices():
            theme.set_active_theme(key)
            css = theme.stylesheet()
            assert f'gridline-color: {theme.MUTED};' in css
            assert f'border-bottom: 1px solid {theme.MUTED};' in css
            assert f'border-right: 1px solid {theme.MUTED};' in css
    finally:
        theme.set_active_theme(original)
