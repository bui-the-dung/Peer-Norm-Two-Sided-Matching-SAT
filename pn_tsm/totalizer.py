"""kappa-Truncated Bidirectional and Upward-Only Totalizer encodings (Family 3 & Family 4)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Sequence


@dataclass
class TotalizerStats:
    """Count of auxiliary variables and clauses emitted by a totalizer build."""

    aux_vars: int = 0
    clauses: int = 0


def _build_totalizer(
    lits: Sequence[int],
    kappa: int,
    new_var: Callable[[], int],
    clauses: list[list[int]],
    *,
    bidirectional: bool,
) -> tuple[list[int], TotalizerStats]:
    """Build a balanced binary totalizer truncated at kappa.

    Returns (out_lits, stats) where out_lits[t - 1] represents (sum(lits) >= t)
    for t in 1..min(len(lits), kappa).
    - bidirectional=True emits both (3b-Up) and (3b-Down), giving exact <-> semantics.
    - bidirectional=False emits only (3b-Up), giving sound -> semantics (used in Hall cuts).
    """
    n = len(lits)
    if n < 1:
        raise ValueError("Totalizer requires at least 1 input literal")
    if kappa < 1 or kappa > n:
        raise ValueError(f"Totalizer requires 1 <= kappa <= n={n}, got kappa={kappa}")

    stats = TotalizerStats()

    def build_node(sub_lits: Sequence[int]) -> list[int]:
        nu = len(sub_lits)
        if nu == 1:
            return [sub_lits[0]]

        mid = nu // 2
        left = build_node(sub_lits[:mid])
        right = build_node(sub_lits[mid:])

        p = len(left)
        q = len(right)
        m_u = min(p + q, kappa)

        out = [new_var() for _ in range(m_u)]
        stats.aux_vars += m_u

        # (3b-Up): for a in 0..p, b in 0..q, 1 <= a + b <= m_u:
        #   (-A[a] v -B[b] v S[a+b]), omitting -A[0], -B[0]
        for a in range(p + 1):
            b_lo = max(0, 1 - a)
            b_hi = min(q, m_u - a)
            for b in range(b_lo, b_hi + 1):
                cl: list[int] = []
                if a > 0:
                    cl.append(-left[a - 1])
                if b > 0:
                    cl.append(-right[b - 1])
                cl.append(out[a + b - 1])
                clauses.append(cl)
                stats.clauses += 1

        if bidirectional:
            # (3b-Down): for a in 0..p, b in 0..q, 1 <= a + b + 1 <= m_u:
            #   (A[a+1] v B[b+1] v -S[a+b+1]), omitting A[p+1], B[q+1]
            for a in range(p + 1):
                b_lo = 0
                b_hi = min(q, m_u - 1 - a)
                for b in range(b_lo, b_hi + 1):
                    cl = []
                    if a < p:
                        cl.append(left[a])
                    if b < q:
                        cl.append(right[b])
                    cl.append(-out[a + b])
                    clauses.append(cl)
                    stats.clauses += 1

        return out

    root = build_node(lits)
    return root, stats


def build_bidirectional_totalizer(
    lits: Sequence[int],
    kappa: int,
    new_var: Callable[[], int],
    clauses: list[list[int]],
) -> tuple[list[int], TotalizerStats]:
    """Build a kappa-truncated bidirectional totalizer (Family 3: 3b-Up + 3b-Down)."""
    return _build_totalizer(lits, kappa, new_var, clauses, bidirectional=True)


def build_upward_totalizer(
    lits: Sequence[int],
    kappa: int,
    new_var: Callable[[], int],
    clauses: list[list[int]],
) -> tuple[list[int], TotalizerStats]:
    """Build a kappa-truncated upward-only totalizer (Family 4 Hall cuts: 3b-Up only)."""
    return _build_totalizer(lits, kappa, new_var, clauses, bidirectional=False)
