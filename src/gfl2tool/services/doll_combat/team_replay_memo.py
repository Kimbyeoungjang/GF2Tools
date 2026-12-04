"""Search-local exact replay memo and bounded private prefix checkpoints.

Only successful, identical histories share results. Retain independent snapshots
and bound the cache by both entry count and retained input event count.
"""
from collections import OrderedDict
from copy import deepcopy
from decimal import Decimal, getcontext
from fractions import Fraction
from sys import getsizeof
from ..combat_replay_limits import TEAM_EVENT_LIMIT


def _freeze(value):
    kind = type(value)
    if kind in (str, int, bool, type(None)):
        return kind, value
    if kind is Decimal:
        return kind, tuple(value.as_tuple())
    if kind is float:
        return kind, value.hex()
    if kind is dict:
        return kind, tuple((_freeze(k), _freeze(v)) for k, v in value.items())
    if kind in (list, tuple):
        return kind, tuple(_freeze(v) for v in value)
    raise TypeError('unsupported replay memo value')


def _snapshot_bytes(*values):
    """Estimated retained object sizes, not a process RSS limit."""
    # Count each reference independently, including aliases, so numeric
    # memoization and object interning cannot change accounting or admission.
    def measure(obj, active):
        if isinstance(obj, type):
            return 0
        kind = type(obj)
        if kind in (str, int, bool, float, Decimal, type(None), bytes):
            return getsizeof(obj)
        if id(obj) in active:
            raise TypeError('cyclic replay snapshot')
        active.add(id(obj))
        try:
            if kind is dict:
                return getsizeof(obj) + sum(measure(k, active) + measure(v, active) for k, v in obj.items())
            if kind in (list, tuple, set, frozenset):
                return getsizeof(obj) + sum(measure(v, active) for v in obj)
            if kind is Fraction:
                return getsizeof(obj) + measure(obj.numerator, active) + measure(obj.denominator, active)
            raise TypeError('unsupported replay snapshot value')
        finally:
            active.remove(id(obj))
    return sum(measure(v, set()) for v in values)


def _branch_bytes(value):
    """Estimate the detached object graph once per identity; reject unknown types."""
    seen = set()
    pending = [value]
    total = 0
    atomic = (str, int, bool, float, Decimal, type(None), bytes, type)
    while pending:
        obj = pending.pop()
        ident = id(obj)
        if ident in seen:
            continue
        seen.add(ident)
        kind = type(obj)
        total += getsizeof(obj)
        if kind in atomic:
            continue
        if kind is dict:
            pending.extend(obj.keys())
            pending.extend(obj.values())
        elif kind in (list, tuple, set, frozenset):
            pending.extend(obj)
        elif kind is Fraction:
            pending.extend((obj.numerator, obj.denominator))
        elif kind.__module__.startswith('gfl2tool.services.') and hasattr(obj, '__dict__'):
            pending.append(vars(obj))
        else:
            raise TypeError('unsupported branch checkpoint value')
    return total


def _decimal_key():
    ctx = getcontext()
    return (ctx.prec, ctx.rounding, ctx.Emin, ctx.Emax, ctx.capitals, ctx.clamp,
            tuple(ctx.traps.items()), tuple(ctx.flags.items()))


class TeamReplayMemo:
    """One scenario evaluation owns this memo; never shared across workers."""

    def __init__(self, max_entries=64, max_events=4096, max_history=TEAM_EVENT_LIMIT, max_bytes=32 * 1024 * 1024, *, max_branch_bytes=8 * 1024 * 1024, max_branches=0, branch_stride=1):
        self.max_branch_bytes = max_branch_bytes
        self.max_branches = max_branches
        self.branch_stride = max(1, branch_stride)
        self.branches = OrderedDict()
        self.branch_bytes = self.peak_branch_bytes = 0
        self.branch_hits = self.branch_saved_events = self.branch_stores = 0
        self.max_entries = max_entries
        self.max_events = max_events
        self.max_history = max_history
        self.max_bytes = max_bytes
        self.retained_bytes = self.peak_bytes = 0
        self.plan = None
        self.inactive_cycles = OrderedDict()
        self.inactive_cycle_bytes = self.inactive_cycle_hits = 0
        self.long_seen = OrderedDict()
        self.plan_bytes = self.plan_hits = 0
        self.entries = OrderedDict()
        self.retained_events = 0
        self.requests = self.calls = self.hits = self.saved_events = self.evictions = 0
        self.peak_entries = self.peak_events = 0

    def replay(self, execute, base, events):
        self.requests += 1
        key = None
        if self.max_entries > 0 and self.max_bytes > 0 and len(events) <= min(self.max_events, self.max_history):
            try:
                key = (execute, _freeze(base), _freeze(events))
                hash(key)
            except TypeError:
                key = None
        if key is not None and key in self.entries:
            self.entries.move_to_end(key)
            self.hits += 1
            self.saved_events += len(events)
            return deepcopy(self.entries[key][2])
        self.calls += 1
        state = (self._execute(execute, base, events, key) if self.max_branches > 0
                 else execute(**base, events=events))
        weight = len(events)
        if key is not None and weight > 24:
            # Only repeated long histories are worth the copy and storage cost.
            # A hash collision can admit an extra entry, never return a wrong result.
            token = hash(key)
            repeated = token in self.long_seen
            self.long_seen[token] = None
            self.long_seen.move_to_end(token)
            if len(self.long_seen) > 256:
                self.long_seen.popitem(last=False)
            if not repeated or len(self.entries) >= self.max_entries or sum(v[0]>24 for v in self.entries.values()) >= 16:
                key = None
        if key is not None:
            try:
                snapshot = deepcopy(state)
                size = _snapshot_bytes(key[1:], snapshot) + 256
            except TypeError:
                size = self.max_bytes + 1
            fits = (size <= self.max_bytes - self.plan_bytes if weight <= 24 else
                    self.retained_bytes + self.plan_bytes + size <= self.max_bytes
                    and self.retained_events + weight <= self.max_events)
            if fits:
                self._make_room(size, weight)
                self.entries[key] = (weight, size, snapshot)
                self.retained_events += weight
                self.retained_bytes += size
                self.peak_entries = max(self.peak_entries, len(self.entries))
                self.peak_events = max(self.peak_events, self.retained_events)
                self.peak_bytes = max(self.peak_bytes, self.retained_bytes + self.plan_bytes)
        return state

    def _execute(self, execute, base, events, key):
        from .team_sequence import replay_team_sequence, _replay_search_branch
        if (key is None or execute is not replay_team_sequence or self.max_branches <= 0
                or self.max_branch_bytes <= 0 or len(events) < 12
                or set(base) != {'revision', 'members', 'model', 'tololo_initial'}
                or any(type(e) is not dict or e.get('event') == 'mirage_observed' for e in events)):
            return execute(**base, events=events)
        context = _decimal_key()
        history = key[2][1]
        chosen = None
        for candidate in self.branches:
            base_key, ctx, prefix = candidate
            if base_key == key[1] and ctx == context and len(prefix) < len(history) and history[:len(prefix)] == prefix:
                if chosen is None or len(prefix) > len(chosen[2]):
                    chosen = candidate
        branch = None if chosen is None else (len(chosen[2]), self.branches[chosen][1])
        pending = []
        def capture(snapshot):
            # Do not resume across a prefix with observable decimal context
            # side effects. The ordinary complete replay remains available.
            if _decimal_key() == context:
                pending.append(snapshot)
        store = chosen is None or len(history) - len(chosen[2]) >= self.branch_stride
        state = _replay_search_branch(**base, events=events, _branch=branch, _capture=capture if store else None)
        if chosen is not None:
            self.branches.move_to_end(chosen)
            self.branch_hits += 1
            self.branch_saved_events += branch[0]
        if pending:
            branch_key = (key[1], context, history)
            try:
                size = _branch_bytes((branch_key, pending[0])) + 256
            except TypeError:
                size = self.max_branch_bytes + 1
            if size <= self.max_branch_bytes:
                if branch_key in self.branches:
                    self.branch_bytes -= self.branches.pop(branch_key)[0]
                while self.branches and (len(self.branches) >= self.max_branches
                        or self.branch_bytes + size > self.max_branch_bytes):
                    _, (old, _) = self.branches.popitem(last=False)
                    self.branch_bytes -= old
                self.branches[branch_key] = (size, pending[0])
                self.branch_bytes += size
                self.branch_stores += 1
                self.peak_branch_bytes = max(self.peak_branch_bytes, self.branch_bytes)
        return state

    def _make_room(self, size, weight):
        while self.entries and (len(self.entries) >= self.max_entries
                or self.retained_events + weight > self.max_events
                or self.retained_bytes + self.plan_bytes + size > self.max_bytes):
            victim = next((k for k, v in self.entries.items() if v[0] > 24), None)
            if victim is None:
                _, (old_weight, old_size, _) = self.entries.popitem(last=False)
            else:
                old_weight, old_size, _ = self.entries.pop(victim)
            self.retained_events -= old_weight
            self.retained_bytes -= old_size
            self.evictions += 1

    def inactive_cycle_key(self, base, stream, primary, config):
        # Only the unused followup choice and the display action ID are omitted.
        if self.max_entries <= 0 or self.max_bytes <= 0 or len(stream) > self.max_history:
            return None
        try:
            return (_freeze(base), _freeze(stream), _freeze({k:v for k,v in primary.items() if k!='id'}),
                    _freeze(config), _decimal_key())
        except TypeError:
            return None

    def inactive_cycle_get(self, key):
        if key is None or key not in self.inactive_cycles:
            return None
        self.inactive_cycles.move_to_end(key)
        self.inactive_cycle_hits += 1
        return deepcopy(self.inactive_cycles[key][1])

    def inactive_cycle_store(self, key, suffix):
        # Store events, never a mutable combat state. Revalidate by replay on use.
        if key is None or key[-1] != _decimal_key() or key in self.inactive_cycles:
            return
        limit = min(1024*1024, self.max_bytes//32)
        try:
            size = _snapshot_bytes(key[:-1], suffix) + 512
        except TypeError:
            return
        if size > limit:
            return
        while self.inactive_cycles and (len(self.inactive_cycles)>=16 or self.inactive_cycle_bytes+size>limit):
            _, (old, _) = self.inactive_cycles.popitem(last=False)
            self.inactive_cycle_bytes -= old
        self.inactive_cycles[key] = (size, deepcopy(suffix))
        self.inactive_cycle_bytes += size

    def prepare(self, execute, rounds, roster, library, selected_only):
        """Reuse one validated plan within the same scenario, never a path."""
        try:
            key = (execute, _freeze((rounds, roster, library, selected_only)))
        except TypeError:
            key = None
        if key is not None and self.plan is not None and key == self.plan[0]:
            self.plan_hits += 1
            return deepcopy(self.plan[1])
        result = execute(rounds, roster, library, selected_only)
        if key is not None and self.max_entries > 0 and self.max_bytes > 0:
            try:
                snapshot = deepcopy(result)
                size = _snapshot_bytes(key[1], snapshot) + 256
            except TypeError:
                size = self.max_bytes + 1
            if size <= self.max_bytes // 4:
                self.plan = None
                self.plan_bytes = 0
                self._make_room(size, 0)
                self.plan = (key, snapshot)
                self.plan_bytes = size
                self.peak_bytes = max(self.peak_bytes, self.retained_bytes + size)
        return result

    def stats(self):
        return dict(requests=self.requests, actual_replays=self.calls, cache_hits=self.hits,
                    avoided_event_replays=self.saved_events, evictions=self.evictions,
                    peak_entries=self.peak_entries, peak_retained_events=self.peak_events,
                    peak_estimated_bytes=self.peak_bytes, plan_cache_hits=self.plan_hits,
                    branch_hits=self.branch_hits, branch_avoided_events=self.branch_saved_events,
                    branch_stores=self.branch_stores, peak_branch_estimated_bytes=self.peak_branch_bytes,
                    **({"inactive_cycle_hits":self.inactive_cycle_hits, "inactive_cycle_retained_bytes":self.inactive_cycle_bytes} if self.inactive_cycles or self.inactive_cycle_hits else {}))
