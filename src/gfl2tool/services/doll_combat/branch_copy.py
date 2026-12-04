"""Private checkpoint graph copier; no mutable data is shared between branches."""
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
from functools import lru_cache

_ATOMIC = frozenset((str, int, bool, float, bytes, type(None), Decimal, Fraction, complex, type))


@lru_cache(maxsize=128)
def _plain_state_class(cls):
    # Only internal classes with ordinary instance-dictionary semantics.
    # Any custom construction/copy/state protocol falls back to deepcopy.
    return (cls.__module__.startswith('gfl2tool.services.')
            and cls.__new__ is object.__new__
            and cls.__getattribute__ is object.__getattribute__
            and cls.__setattr__ is object.__setattr__
            and cls.__reduce_ex__ is object.__reduce_ex__
            and cls.__reduce__ is object.__reduce__
            and getattr(cls, '__getstate__', None) is getattr(object, '__getstate__', None)
            and not any(hasattr(cls, name) for name in ('__deepcopy__', '__setstate__', '__getnewargs__', '__getnewargs_ex__'))
            and not any('__slots__' in base.__dict__ for base in cls.__mro__))


def clone_checkpoint(value, replacements=None):
    """Clone built-in containers and plain ledgers, preserving internal aliases.

    Exact immutable scalar types can safely be shared. Unknown types use the
    standard copy protocol. Callback replacement is identity-based as before.
    Tuple cycles are handled using the same post-recursion memo check as deepcopy.
    """
    memo = {} if replacements is None else dict(replacements)
    missing = object()

    def clone(obj):
        kind = type(obj)
        if kind in _ATOMIC:
            return obj
        ident = id(obj)
        prior = memo.get(ident, missing)
        if prior is not missing:
            return prior
        if kind is dict:
            out = {}
            memo[ident] = out
            # Most keys are immutable; still copy unusual keys and preserve aliases.
            for k, v in obj.items():
                out[k if type(k) in _ATOMIC else clone(k)] = clone(v)
        elif kind is list:
            out = []
            memo[ident] = out
            out.extend(clone(v) for v in obj)
        elif kind is tuple:
            parts = tuple(clone(v) for v in obj)
            if ident in memo:
                return memo[ident]
            out = obj if all(a is b for a, b in zip(obj, parts)) else parts
            memo[ident] = out
        elif kind is set:
            out = set()
            memo[ident] = out
            out.update(clone(v) for v in obj)
        elif _plain_state_class(kind) and hasattr(obj, '__dict__'):
            out = object.__new__(kind)
            memo[ident] = out
            out.__dict__ = clone(vars(obj))
        else:
            out = deepcopy(obj, memo)
        return out

    return clone(value)
