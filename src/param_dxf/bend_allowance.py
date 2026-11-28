"""Bend-allowance extension point (SPEC.md §5, §10.1).

The actual deduction method (K-factor, bend-deduction table, DIN 6935, ...)
is intentionally left unchosen. This module only defines the interface a
future method must satisfy, plus the zero-impl that gives v1 its "flat sum,
no bend allowance" behavior (SPEC.md §4.2) through the same call sites a real
method will later use.
"""

from __future__ import annotations

from typing import Protocol


class BendAllowanceMethod(Protocol):
    """Computes how much to subtract from a naive outer-dimension sum for one
    internal 90°-family bend, given the tooling constants for that bend."""

    def flange_reduction(
        self, outer_dim: float, thickness: float, radius: float, angle_deg: float = 90.0
    ) -> float: ...


class NoBendAllowance:
    """v1 default: no deduction, wired everywhere a `BendAllowanceMethod` is
    needed. `thickness`/`radius` are accepted but unused — they come from a
    not-yet-populated per-type tooling config (SPEC.md §5, §10.2)."""

    def flange_reduction(
        self, outer_dim: float, thickness: float, radius: float, angle_deg: float = 90.0
    ) -> float:
        return 0.0
