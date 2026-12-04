"""Window sizing in logical screen pixels, independent of Qt."""
from __future__ import annotations


def window_size_limits(
    preferred: tuple[int, int],
    minimum: tuple[int, int],
    available: tuple[int, int] | None,
) -> tuple[tuple[int, int], tuple[int, int]]:
    """Fit initial/minimum client sizes to the work area, allowing frame space.

    Do not scale by devicePixelRatio: Qt's availableGeometry is already in
    logical coordinates. A missing screen keeps the normal desktop defaults.
    Content scrolling, rather than shrinking fonts, handles small work areas.
    """
    if available is None:
        return preferred, minimum
    bounds = (max(1, available[0] - 32), max(1, available[1] - 64))
    fitted_minimum = tuple(min(low, bound) for low, bound in zip(minimum, bounds))
    fitted_preferred = tuple(max(low, min(wanted, bound)) for wanted, low, bound in
                             zip(preferred, fitted_minimum, bounds))
    return fitted_preferred, fitted_minimum
