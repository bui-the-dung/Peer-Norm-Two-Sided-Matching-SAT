"""Exact-integer data model for PN-TSM (Assumptions A1 & A2)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction
from typing import Literal, Mapping, Sequence

Edge = tuple[int, int]  # (m, w)
Variant = Literal["A", "B"]

Q: int = 10_000


def require_int(val: object, name: str = "value") -> int:
    """Enforce strict Python int (reject bool, float, Decimal, etc.)."""
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(
            f"Assumption A1 violated: {name} must be a strict int, got {type(val).__name__} ({val!r})"
        )
    return val


def quantize(val: int | float | Decimal | Fraction) -> int:
    """Quantize a numeric value to the exact integer domain with scale Q = 10^4."""
    if isinstance(val, bool):
        raise TypeError(f"Boolean value cannot be quantized: {val!r}")
    return int(round(val * Q))


def _to_nonneg_fraction(alpha: int | float | Decimal | Fraction, name: str = "alpha") -> Fraction:
    if isinstance(alpha, bool):
        raise TypeError(f"{name} cannot be bool: {alpha!r}")
    if isinstance(alpha, Fraction):
        frac = alpha
    elif isinstance(alpha, int):
        frac = Fraction(alpha)
    elif isinstance(alpha, (float, Decimal)):
        frac = Fraction(str(alpha))
    else:
        raise TypeError(f"{name} must be int, float, Decimal, or Fraction, got {type(alpha).__name__}")
    if frac < 0:
        raise ValueError(f"{name} must be non-negative, got {frac}")
    return frac


def compute_exact_tau(
    utilities: Sequence[int],
    alpha: int | float | Decimal | Fraction,
) -> int:
    """Compute floor(alpha * SD(utilities)) using exact integer arithmetic.

    Uses population standard deviation:
        sigma = sqrt((d * sum(u^2) - (sum(u))^2) / d^2)
    For alpha = p / q (p >= 0, q > 0):
        floor(alpha * sigma) = isqrt(p^2 * (d * S2 - S1^2)) // (q * d)
    Returns 0 when len(utilities) <= 1.
    """
    n = len(utilities)
    if n <= 1:
        return 0
    for i, u in enumerate(utilities):
        require_int(u, f"utilities[{i}]")
    frac = _to_nonneg_fraction(alpha, "alpha")
    p = frac.numerator
    q = frac.denominator
    s1 = sum(utilities)
    s2 = sum(u * u for u in utilities)
    disc = n * s2 - s1 * s1
    if disc <= 0 or p == 0:
        return 0
    return math.isqrt(p * p * disc) // (q * n)


@dataclass(frozen=True)
class PeerGroup:
    """Peer-norm group g = (E_g^pio, E_g^sens, kappa_g)."""

    group_id: str
    e_pio: frozenset[Edge]
    e_sens: frozenset[Edge]
    kappa: int

    def __post_init__(self) -> None:
        if not isinstance(self.group_id, str) or not self.group_id:
            raise ValueError("group_id must be a non-empty string")
        object.__setattr__(self, "e_pio", frozenset((require_int(m, "m"), require_int(w, "w")) for m, w in self.e_pio))
        object.__setattr__(self, "e_sens", frozenset((require_int(m, "m"), require_int(w, "w")) for m, w in self.e_sens))
        k = require_int(self.kappa, f"PeerGroup({self.group_id}).kappa")
        if k < 0:
            raise ValueError(f"PeerGroup({self.group_id}).kappa must be >= 0, got {k}")

    def count_edges(self, variant: Variant) -> frozenset[Edge]:
        """Return E_g^count for Variant A (E_pio) or Variant B (E_pio | E_sens)."""
        if variant == "A":
            return self.e_pio
        if variant == "B":
            return self.e_pio | self.e_sens
        raise ValueError(f"Unknown variant: {variant!r} (expected 'A' or 'B')")


@dataclass(frozen=True)
class PBConstraint:
    """Auxiliary linear pseudo-Boolean constraint: sum(a_{c,e} * x_e) <= rhs."""

    constraint_id: str
    coeffs: Mapping[Edge, int]
    rhs: int

    def __post_init__(self) -> None:
        if not isinstance(self.constraint_id, str) or not self.constraint_id:
            raise ValueError("constraint_id must be a non-empty string")
        clean_coeffs: dict[Edge, int] = {}
        for (m, w), a in self.coeffs.items():
            e = (require_int(m, "m"), require_int(w, "w"))
            clean_coeffs[e] = require_int(a, f"PBConstraint({self.constraint_id}).coeffs[{e}]")
        object.__setattr__(self, "coeffs", clean_coeffs)
        require_int(self.rhs, f"PBConstraint({self.constraint_id}).rhs")


@dataclass(frozen=True)
class PNTSMInstance:
    """Validated exact-integer instance of PN-TSM."""

    M: tuple[int, ...]
    W: tuple[int, ...]
    E: frozenset[Edge]
    U_M: dict[Edge, int]          # keyed by (m, w)
    U_W: dict[tuple[int, int], int]  # keyed by (w, m)
    theta_M: dict[int, int]
    theta_W: dict[int, int]
    alpha_soft: Fraction
    alpha_hard: Fraction
    tau_soft_M: dict[int, int]
    tau_hard_M: dict[int, int]
    tau_soft_W: dict[int, int]
    tau_hard_W: dict[int, int]
    groups: tuple[PeerGroup, ...]
    pb_constraints: tuple[PBConstraint, ...]
    w: dict[Edge, int]
    W_BP: dict[Edge, int]

    # Derived caches (excluded from equality/repr)
    _gamma: dict[Edge, str | None] = field(init=False, repr=False, compare=False)
    _e_core: frozenset[Edge] = field(init=False, repr=False, compare=False)
    _sorted_M: dict[int, tuple[int, ...]] = field(init=False, repr=False, compare=False)
    _sorted_W: dict[int, tuple[int, ...]] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        m_tuple = tuple(require_int(m, "M element") for m in self.M)
        w_tuple = tuple(require_int(w, "W element") for w in self.W)
        if len(set(m_tuple)) != len(m_tuple):
            raise ValueError("M contains duplicate agent IDs")
        if len(set(w_tuple)) != len(w_tuple):
            raise ValueError("W contains duplicate agent IDs")
        m_set = set(m_tuple)
        w_set = set(w_tuple)

        e_set = frozenset((require_int(m, "edge.m"), require_int(w, "edge.w")) for m, w in self.E)
        for m, w in e_set:
            if m not in m_set or w not in w_set:
                raise ValueError(f"Edge ({m}, {w}) references unknown agent")

        object.__setattr__(self, "M", m_tuple)
        object.__setattr__(self, "W", w_tuple)
        object.__setattr__(self, "E", e_set)

        # Validate alpha fractions
        a_soft = _to_nonneg_fraction(self.alpha_soft, "alpha_soft")
        a_hard = _to_nonneg_fraction(self.alpha_hard, "alpha_hard")
        if a_soft > a_hard:
            raise ValueError(f"alpha_soft ({a_soft}) must be <= alpha_hard ({a_hard})")
        object.__setattr__(self, "alpha_soft", a_soft)
        object.__setattr__(self, "alpha_hard", a_hard)

        # Validate A1 (strict ints) on all dicts
        um_clean: dict[Edge, int] = {}
        uw_clean: dict[tuple[int, int], int] = {}
        w_clean: dict[Edge, int] = {}
        wbp_clean: dict[Edge, int] = {}
        for e in e_set:
            m, w = e
            if e not in self.U_M:
                raise ValueError(f"Missing U_M for edge {e}")
            if (w, m) not in self.U_W:
                raise ValueError(f"Missing U_W for ({w}, {m})")
            if e not in self.w:
                raise ValueError(f"Missing weight w for edge {e}")
            if e not in self.W_BP:
                raise ValueError(f"Missing W_BP for edge {e}")
            um_val = require_int(self.U_M[e], f"U_M[{e}]")
            uw_val = require_int(self.U_W[(w, m)], f"U_W[{(w, m)}]")
            we_val = require_int(self.w[e], f"w[{e}]")
            wbp_val = require_int(self.W_BP[e], f"W_BP[{e}]")
            if we_val <= 0:
                raise ValueError(f"w[{e}] must be > 0, got {we_val}")
            if wbp_val <= 0:
                raise ValueError(f"W_BP[{e}] must be > 0, got {wbp_val}")
            um_clean[e] = um_val
            uw_clean[(w, m)] = uw_val
            w_clean[e] = we_val
            wbp_clean[e] = wbp_val

        theta_m_clean = {m: require_int(self.theta_M[m], f"theta_M[{m}]") for m in m_tuple}
        theta_w_clean = {w: require_int(self.theta_W[w], f"theta_W[{w}]") for w in w_tuple}

        tau_sm_clean = {m: require_int(self.tau_soft_M[m], f"tau_soft_M[{m}]") for m in m_tuple}
        tau_hm_clean = {m: require_int(self.tau_hard_M[m], f"tau_hard_M[{m}]") for m in m_tuple}
        tau_sw_clean = {w: require_int(self.tau_soft_W[w], f"tau_soft_W[{w}]") for w in w_tuple}
        tau_hw_clean = {w: require_int(self.tau_hard_W[w], f"tau_hard_W[{w}]") for w in w_tuple}

        for m in m_tuple:
            if not (0 <= tau_sm_clean[m] <= tau_hm_clean[m]):
                raise ValueError(
                    f"Must have 0 <= tau_soft_M[{m}] <= tau_hard_M[{m}], "
                    f"got {tau_sm_clean[m]}, {tau_hm_clean[m]}"
                )
        for w in w_tuple:
            if not (0 <= tau_sw_clean[w] <= tau_hw_clean[w]):
                raise ValueError(
                    f"Must have 0 <= tau_soft_W[{w}] <= tau_hard_W[{w}], "
                    f"got {tau_sw_clean[w]}, {tau_hw_clean[w]}"
                )

        # Assumption A2: Individual Rationality
        for m, w in e_set:
            if um_clean[(m, w)] < theta_m_clean[m]:
                raise ValueError(
                    f"Assumption A2 violated for m={m}, w={w}: "
                    f"U_M={um_clean[(m, w)]} < theta_M={theta_m_clean[m]}"
                )
            if uw_clean[(w, m)] < theta_w_clean[w]:
                raise ValueError(
                    f"Assumption A2 violated for w={w}, m={m}: "
                    f"U_W={uw_clean[(w, m)]} < theta_W={theta_w_clean[w]}"
                )

        # Validate peer groups: unique IDs, subsets of E, pairwise disjoint E_sens
        groups_tuple = tuple(self.groups)
        seen_gids: set[str] = set()
        gamma: dict[Edge, str | None] = {e: None for e in e_set}
        sens_union: set[Edge] = set()
        for g in groups_tuple:
            if g.group_id in seen_gids:
                raise ValueError(f"Duplicate group_id: {g.group_id!r}")
            seen_gids.add(g.group_id)
            if not g.e_pio.issubset(e_set):
                raise ValueError(f"Group {g.group_id} e_pio contains edges not in E: {g.e_pio - e_set}")
            if not g.e_sens.issubset(e_set):
                raise ValueError(f"Group {g.group_id} e_sens contains edges not in E: {g.e_sens - e_set}")
            overlap = sens_union.intersection(g.e_sens)
            if overlap:
                raise ValueError(f"Sensitive edges must be pairwise disjoint; overlap in {g.group_id}: {overlap}")
            for e in g.e_sens:
                gamma[e] = g.group_id
                sens_union.add(e)

        # Validate PB constraints: unique IDs, edges in E
        pbs_tuple = tuple(self.pb_constraints)
        seen_cids: set[str] = set()
        for c in pbs_tuple:
            if c.constraint_id in seen_cids:
                raise ValueError(f"Duplicate constraint_id: {c.constraint_id!r}")
            seen_cids.add(c.constraint_id)
            unknown = set(c.coeffs.keys()) - e_set
            if unknown:
                raise ValueError(f"PBConstraint {c.constraint_id} references unknown edges: {unknown}")

        # Precompute sorted neighbor lists: descending by utility, tie-break ascending by partner ID
        adj_m: dict[int, list[int]] = {m: [] for m in m_tuple}
        adj_w: dict[int, list[int]] = {w: [] for w in w_tuple}
        for m, w in e_set:
            adj_m[m].append(w)
            adj_w[w].append(m)

        sorted_m = {
            m: tuple(sorted(ws, key=lambda w: (-um_clean[(m, w)], w)))
            for m, ws in adj_m.items()
        }
        sorted_w = {
            w: tuple(sorted(ms, key=lambda m: (-uw_clean[(w, m)], m)))
            for w, ms in adj_w.items()
        }

        object.__setattr__(self, "U_M", um_clean)
        object.__setattr__(self, "U_W", uw_clean)
        object.__setattr__(self, "theta_M", theta_m_clean)
        object.__setattr__(self, "theta_W", theta_w_clean)
        object.__setattr__(self, "tau_soft_M", tau_sm_clean)
        object.__setattr__(self, "tau_hard_M", tau_hm_clean)
        object.__setattr__(self, "tau_soft_W", tau_sw_clean)
        object.__setattr__(self, "tau_hard_W", tau_hw_clean)
        object.__setattr__(self, "groups", groups_tuple)
        object.__setattr__(self, "pb_constraints", pbs_tuple)
        object.__setattr__(self, "w", w_clean)
        object.__setattr__(self, "W_BP", wbp_clean)
        object.__setattr__(self, "_gamma", gamma)
        object.__setattr__(self, "_e_core", frozenset(e_set - sens_union))
        object.__setattr__(self, "_sorted_M", sorted_m)
        object.__setattr__(self, "_sorted_W", sorted_w)

    @classmethod
    def create(
        cls,
        *,
        M: Sequence[int],
        W: Sequence[int],
        E: Sequence[Edge] | frozenset[Edge],
        U_M: Mapping[Edge, int],
        U_W: Mapping[tuple[int, int], int],
        theta_M: Mapping[int, int],
        theta_W: Mapping[int, int],
        alpha_soft: int | float | Decimal | Fraction = 0,
        alpha_hard: int | float | Decimal | Fraction = 0,
        groups: Sequence[PeerGroup] = (),
        pb_constraints: Sequence[PBConstraint] = (),
        w: Mapping[Edge, int] | None = None,
        W_BP: Mapping[Edge, int] | None = None,
        tau_soft_M: Mapping[int, int] | None = None,
        tau_hard_M: Mapping[int, int] | None = None,
        tau_soft_W: Mapping[int, int] | None = None,
        tau_hard_W: Mapping[int, int] | None = None,
    ) -> PNTSMInstance:
        """Construct an instance, computing exact integer tau margins unless explicitly provided."""
        m_tuple = tuple(M)
        w_tuple = tuple(W)
        e_set = frozenset(E)
        a_soft = _to_nonneg_fraction(alpha_soft, "alpha_soft")
        a_hard = _to_nonneg_fraction(alpha_hard, "alpha_hard")

        adj_m: dict[int, list[int]] = {m: [] for m in m_tuple}
        adj_w: dict[int, list[int]] = {w_id: [] for w_id in w_tuple}
        for m, w_id in e_set:
            adj_m[m].append(w_id)
            adj_w[w_id].append(m)

        tsm = (
            dict(tau_soft_M)
            if tau_soft_M is not None
            else {m: compute_exact_tau([U_M[(m, w_id)] for w_id in adj_m[m]], a_soft) for m in m_tuple}
        )
        thm = (
            dict(tau_hard_M)
            if tau_hard_M is not None
            else {m: compute_exact_tau([U_M[(m, w_id)] for w_id in adj_m[m]], a_hard) for m in m_tuple}
        )
        tsw = (
            dict(tau_soft_W)
            if tau_soft_W is not None
            else {w_id: compute_exact_tau([U_W[(w_id, m)] for m in adj_w[w_id]], a_soft) for w_id in w_tuple}
        )
        thw = (
            dict(tau_hard_W)
            if tau_hard_W is not None
            else {w_id: compute_exact_tau([U_W[(w_id, m)] for m in adj_w[w_id]], a_hard) for w_id in w_tuple}
        )

        w_map = dict(w) if w is not None else {e: 1 for e in e_set}
        wbp_map = dict(W_BP) if W_BP is not None else {e: 1 for e in e_set}

        return cls(
            M=m_tuple,
            W=w_tuple,
            E=e_set,
            U_M=dict(U_M),
            U_W=dict(U_W),
            theta_M=dict(theta_M),
            theta_W=dict(theta_W),
            alpha_soft=a_soft,
            alpha_hard=a_hard,
            tau_soft_M=tsm,
            tau_hard_M=thm,
            tau_soft_W=tsw,
            tau_hard_W=thw,
            groups=tuple(groups),
            pb_constraints=tuple(pb_constraints),
            w=w_map,
            W_BP=wbp_map,
        )

    @property
    def gamma(self) -> dict[Edge, str | None]:
        """Mapping e -> g if e in E_g^sens else None."""
        return self._gamma

    @property
    def e_core(self) -> frozenset[Edge]:
        """E^core = E \\ union_g E_g^sens."""
        return self._e_core

    def neighbors_M(self, m: int) -> tuple[int, ...]:
        """Neighbors of m sorted descending by U_M(m, w), tie-broken ascending by w."""
        return self._sorted_M[m]

    def neighbors_W(self, w: int) -> tuple[int, ...]:
        """Neighbors of w sorted descending by U_W(w, m), tie-broken ascending by m."""
        return self._sorted_W[w]

    def group_by_id(self, group_id: str) -> PeerGroup:
        for g in self.groups:
            if g.group_id == group_id:
                return g
        raise KeyError(f"Unknown group_id: {group_id!r}")
