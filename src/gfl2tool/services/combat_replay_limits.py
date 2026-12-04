"""Bounded replay capacity, isolated to the team replay call stack.

Standalone receipts keep their historical smaller validation limit. ContextVar
prevents concurrent workers or failed team replays leaking a larger capacity.
"""
from contextlib import contextmanager
from contextvars import ContextVar

STANDALONE_EVENT_LIMIT = 64
TEAM_EVENT_LIMIT = 512
_event_limit = ContextVar('combat_replay_event_limit', default=STANDALONE_EVENT_LIMIT)


def replay_event_limit():
    return _event_limit.get()


@contextmanager
def team_replay_scope():
    token = _event_limit.set(TEAM_EVENT_LIMIT)
    try:
        yield
    finally:
        _event_limit.reset(token)
