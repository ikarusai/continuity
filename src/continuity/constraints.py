"""Small, exact comparison language for explicitly supplied policy values."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fractions import Fraction

_NUMBER = re.compile(
    r"(<=|>=|==|=|<|>|≤|≥)?\s*([+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+))\s*([A-Za-zµμ%]*)"
)
_LABEL = re.compile(r"[a-zA-Z][a-zA-Z0-9_.-]*")
# Use integers and rational arithmetic so boundary comparisons have no rounding tolerance.
_TIME = {
    alias: scale
    for scale, aliases in (
        (1, ("ns", "nanosecond", "nanoseconds")),
        (1_000, ("us", "µs", "μs", "microsecond", "microseconds")),
        (1_000_000, ("ms", "millisecond", "milliseconds")),
        (1_000_000_000, ("s", "sec", "secs", "second", "seconds")),
        (60_000_000_000, ("min", "mins", "minute", "minutes")),
        (3_600_000_000_000, ("h", "hr", "hrs", "hour", "hours")),
        (86_400_000_000_000, ("d", "day", "days")),
    )
    for alias in aliases
}
_BYTES = {
    "B": 1,
    "byte": 1,
    "bytes": 1,
    "kB": 1000,
    "KB": 1000,
    "MB": 1000**2,
    "GB": 1000**3,
    "KiB": 1024,
    "MiB": 1024**2,
    "GiB": 1024**3,
}


@dataclass(frozen=True)
class Bound:
    dimension: str
    operator: str
    amount: Fraction

    def conflicts(self, other: Bound) -> bool:
        """Does the intersection contain no number? Call only for equal dimensions."""
        if self.amount == other.amount:
            same_side = self.operator[0] == other.operator[0]
            inclusive = "=" in self.operator and "=" in other.operator
            return not (same_side or inclusive)
        lo, hi = (self, other) if self.amount < other.amount else (other, self)
        return not lo.operator.startswith(">") and not hi.operator.startswith("<")


def disjoint_pairs(group: list[tuple[str, Bound]]) -> list[tuple[str, str]]:
    """Intersect lower and upper bounds, preserving original record order.

    Sort open upper bounds first at a shared endpoint. As soon as a lower bound
    fits, every later upper bound fits too. An equality contributes to both
    sides, but can only contradict another equality in one direction.
    """
    upper = sorted(
        (bound.amount, "=" in bound.operator, i)
        for i, (_, bound) in enumerate(group)
        if not bound.operator.startswith(">")
    )
    pairs = []
    for i, (_, bound) in enumerate(group):
        if bound.operator.startswith("<"):
            continue
        for _, _, j in upper:
            if not bound.conflicts(group[j][1]):
                break
            pairs.append((min(i, j), max(i, j)))
    return [(group[i][0], group[j][0]) for i, j in sorted(pairs)]


def parse(value: str) -> Bound | None:
    match = _NUMBER.fullmatch(value.strip())
    if not match:
        return None
    # Keep the fractions and decimal modules off the startup path for projects
    # with no numeric policies.
    from fractions import Fraction

    operator, number, unit = match.groups()
    operator = {"≤": "<=", "≥": ">=", "==": "="}.get(operator, operator or "=")
    amount = Fraction(number)
    if unit in ("", "%"):
        return Bound(unit or "number", operator, amount)
    if unit in _BYTES:
        return Bound("bytes", operator, amount * _BYTES[unit])
    if unit.casefold() in _TIME:
        return Bound("time", operator, amount * _TIME[unit.casefold()])
    return None


def label(value: str) -> bool:
    """Only explicit, single-token categorical values are exact choices."""
    return _LABEL.fullmatch(value.strip()) is not None
