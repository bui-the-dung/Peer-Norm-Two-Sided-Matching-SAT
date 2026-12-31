"""Zero-SAT independent verifier and brute-force ground-truth oracle for PN-TSM.

STRICT ISOLATION: This module must NEVER import pysat, pindakaas, encoder, solver,
totalizer, or hall. All arithmetic and comparisons are strictly on Python ints.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Literal, Mapping

from .model import Edge, PNTSMInstance, Variant, require_int


@dataclass(frozen=True)
class VerificationReport:
    """Detailed verification report produced by the zero-SAT verifier."""

    ok: bool
    errors: tuple[str, ...]
    true_g: dict[str, bool]
    true_hard_bp: frozenset[Edge]
    true_soft_bp: frozenset[Edge]
    true_objective: int


@dataclass(frozen=True)
class BruteForceResult:
    """Exhaustive ground-truth enumeration result for |E| <= 18."""

    is_sat: bool
    feasible_count: int
    optimal_objective: int | None
    optimal_matchings: tuple[frozenset[Edge], ...]
    feasible_matchings: tuple[frozenset[Edge], ...]


def compute_true_g(
    instance: PNTSMInstance,
    matching: frozenset[Edge],
    variant: Variant = "A",
) -> dict[str, bool]:
    """Compute exact peer-norm activation g_g(mu) directly from matching mu."""
    result: dict[str, bool] = {}
    for g in instance.groups:
        count_edges = g.count_edges(variant)
        count = sum(1 for e in count_edges if e in matching)
        result[g.group_id] = count >= g.kappa
    return result


def compute_admissible_edges(
    instance: PNTSMInstance,
    matching: frozenset[Edge],
    variant: Variant = "A",
    true_g: Mapping[str, bool] | None = None,
) -> frozenset[Edge]:
    """Compute E_adm(mu) = E^core U union_{g: g_g(mu)=1} E_g^sens."""
    g_map = compute_true_g(instance, matching, variant) if true_g is None else true_g
    adm = set(instance.e_core)
    for g in instance.groups:
        if g_map[g.group_id]:
            adm.update(g.e_sens)
    return frozenset(adm)


def compute_blocking_pairs(
    instance: PNTSMInstance,
    matching: frozenset[Edge],
    variant: Variant = "A",
    tier: Literal["hard", "soft"] = "hard",
    adm_edges: frozenset[Edge] | None = None,
) -> frozenset[Edge]:
    """Compute the exact set of strict tau-Margin blocking pairs in E_adm(mu) \\ mu."""
    if tier == "hard":
        tau_m = instance.tau_hard_M
        tau_w = instance.tau_hard_W
    elif tier == "soft":
        tau_m = instance.tau_soft_M
        tau_w = instance.tau_soft_W
    else:
        raise ValueError(f"Unknown tier: {tier!r} (expected 'hard' or 'soft')")

    if adm_edges is None:
        adm_edges = compute_admissible_edges(instance, matching, variant)

    u_m: dict[int, int] = dict(instance.theta_M)
    u_w: dict[int, int] = dict(instance.theta_W)
    for m, w in matching:
        if (m, w) in instance.U_M:
            u_m[m] = instance.U_M[(m, w)]
        if (w, m) in instance.U_W:
            u_w[w] = instance.U_W[(w, m)]

    bps: set[Edge] = set()
    for e in adm_edges:
        if e in matching:
            continue
        m, w = e
        if (
            instance.U_M[e] - u_m[m] > tau_m[m]
            and instance.U_W[(w, m)] - u_w[w] > tau_w[w]
        ):
            bps.add(e)
    return frozenset(bps)


def compute_objective(
    instance: PNTSMInstance,
    matching: frozenset[Edge],
    soft_bps: frozenset[Edge],
) -> int:
    """Compute exact integer objective F(mu) = sum_{e in mu} w_e - sum_{e in BP_soft} W_BP_e."""
    match_val = sum(instance.w[e] for e in matching)
    bp_penalty = sum(instance.W_BP[e] for e in soft_bps)
    return match_val - bp_penalty


def verify_solution(
    instance: PNTSMInstance,
    matching: frozenset[Edge] | set[Edge],
    variant: Variant = "A",
    reported_eta: Mapping[str, bool] | None = None,
    reported_z: Mapping[Edge, bool] | None = None,
    reported_objective: int | None = None,
) -> VerificationReport:
    """Independently verify a candidate solution against every PN-TSM requirement."""
    mu = frozenset((require_int(m, "m"), require_int(w, "w")) for m, w in matching)
    errors: list[str] = []

    unknown_edges = mu - instance.E
    if unknown_edges:
        errors.append(f"Matching contains edges not in E: {sorted(unknown_edges)}")

    # (C1) Monogamy
    seen_m: dict[int, int] = {}
    seen_w: dict[int, int] = {}
    for m, w in sorted(mu):
        if m in seen_m:
            errors.append(f"Monogamy violated for m={m}: matched to {seen_m[m]} and {w}")
        else:
            seen_m[m] = w
        if w in seen_w:
            errors.append(f"Monogamy violated for w={w}: matched to {seen_w[w]} and {m}")
        else:
            seen_w[w] = m

    # Peer-norm activation & (C2) admissibility
    true_g = compute_true_g(instance, mu, variant)
    if reported_eta is not None:
        rep_eta = dict(reported_eta)
        if rep_eta != true_g:
            errors.append(f"reported_eta mismatch: reported={rep_eta}, true_g={true_g}")

    adm_edges = compute_admissible_edges(instance, mu, variant, true_g=true_g)
    inadmissible = (mu & instance.E) - adm_edges
    if inadmissible:
        errors.append(f"Admissibility (C2) violated by edges: {sorted(inadmissible)}")

    # (C3) Tier-1 Hard stability & Tier-2 Soft blocking pairs
    true_hard_bp = compute_blocking_pairs(instance, mu, variant, tier="hard", adm_edges=adm_edges)
    if true_hard_bp:
        errors.append(f"Hard stability (C3) violated by blocking pairs: {sorted(true_hard_bp)}")

    true_soft_bp = compute_blocking_pairs(instance, mu, variant, tier="soft", adm_edges=adm_edges)
    if reported_z is not None:
        rep_z_keys = set(reported_z.keys())
        missing_bps = true_soft_bp - rep_z_keys
        if missing_bps:
            errors.append(f"reported_z is missing true soft blocking pairs: {sorted(missing_bps)}")
        for e, val in sorted(reported_z.items()):
            expected = e in true_soft_bp
            if bool(val) != expected:
                errors.append(f"reported_z[{e}] mismatch: reported={val!r}, expected={expected}")

    # (C4) Auxiliary PB constraints
    for c in instance.pb_constraints:
        lhs = sum(a for e, a in c.coeffs.items() if e in mu)
        if lhs > c.rhs:
            errors.append(f"PB constraint {c.constraint_id} violated: lhs={lhs} > rhs={c.rhs}")

    # Exact integer objective
    true_obj = compute_objective(instance, mu & instance.E, true_soft_bp)
    if reported_objective is not None:
        rep_obj = require_int(reported_objective, "reported_objective")
        if rep_obj != true_obj:
            errors.append(f"Objective mismatch: reported={rep_obj}, true={true_obj}")

    return VerificationReport(
        ok=len(errors) == 0,
        errors=tuple(errors),
        true_g=true_g,
        true_hard_bp=true_hard_bp,
        true_soft_bp=true_soft_bp,
        true_objective=true_obj,
    )


def verify_relaxed_witness(
    instance: PNTSMInstance,
    matching: frozenset[Edge] | set[Edge],
    relaxed_groups: Iterable[tuple[str, int | str]],
    variant: Variant = "A",
) -> VerificationReport:
    """Zero-SAT verification of a MUSX witness matching after relaxing relaxed_groups.

    Semantic reactivation (Theorem 2):
      - When ("PeerLock", g) is in relaxed_groups, group g is semantically unlocked
        (eta_tilde_g = 1), so E_g^sens joins the effective admissible set AND every
        edge e = (m, w) in E_g^sens MUST satisfy HardStab(m) unless ("HardStab", m)
        is also in relaxed_groups.
      - ("HardStab", m) in relaxed_groups exempts edges incident to man m from Tier-1
        hard stability checking.
      - ("PBPolicy", c) in relaxed_groups exempts PB constraint c.
    """
    mu = frozenset((require_int(m, "m"), require_int(w, "w")) for m, w in matching)
    errors: list[str] = []

    relaxed_peer: set[str] = set()
    relaxed_hard_m: set[int] = set()
    relaxed_pb: set[str] = set()

    for kind, key in relaxed_groups:
        if kind == "PeerLock":
            if not isinstance(key, str):
                raise ValueError(f"PeerLock key must be str, got {key!r}")
            relaxed_peer.add(key)
        elif kind == "HardStab":
            relaxed_hard_m.add(require_int(key, "HardStab key"))
        elif kind == "PBPolicy":
            if not isinstance(key, str):
                raise ValueError(f"PBPolicy key must be str, got {key!r}")
            relaxed_pb.add(key)
        else:
            raise ValueError(f"Unknown explainable group kind: {kind!r}")

    unknown_edges = mu - instance.E
    if unknown_edges:
        errors.append(f"Matching contains edges not in E: {sorted(unknown_edges)}")

    # (C1) Monogamy is always a hard base constraint
    seen_m: dict[int, int] = {}
    seen_w: dict[int, int] = {}
    for m, w in sorted(mu):
        if m in seen_m:
            errors.append(f"Monogamy violated for m={m}: matched to {seen_m[m]} and {w}")
        else:
            seen_m[m] = w
        if w in seen_w:
            errors.append(f"Monogamy violated for w={w}: matched to {seen_w[w]} and {m}")
        else:
            seen_w[w] = m

    # Semantic reactivation: eta_tilde_g = true_g(mu) OR (g in relaxed_peer)
    true_g = compute_true_g(instance, mu, variant)
    eff_g = {
        g.group_id: (True if g.group_id in relaxed_peer else true_g[g.group_id])
        for g in instance.groups
    }
    eff_adm = compute_admissible_edges(instance, mu, variant, true_g=eff_g)

    # (C2') Admissibility under effective admissible set
    inadmissible = (mu & instance.E) - eff_adm
    if inadmissible:
        errors.append(f"Admissibility violated under relaxed PeerLock: {sorted(inadmissible)}")

    # (C3') Hard stability on ALL effective admissible edges (including reactivated E_sens)
    #       except men whose HardStab(m) is relaxed
    all_hard_bp = compute_blocking_pairs(instance, mu, variant, tier="hard", adm_edges=eff_adm)
    active_hard_bp = frozenset(e for e in all_hard_bp if e[0] not in relaxed_hard_m)
    if active_hard_bp:
        errors.append(
            f"Hard stability violated by non-relaxed blocking pairs: {sorted(active_hard_bp)}"
        )

    # (C4') Non-relaxed PB constraints
    for c in instance.pb_constraints:
        if c.constraint_id in relaxed_pb:
            continue
        lhs = sum(a for e, a in c.coeffs.items() if e in mu)
        if lhs > c.rhs:
            errors.append(f"PB constraint {c.constraint_id} violated: lhs={lhs} > rhs={c.rhs}")

    true_soft_bp = compute_blocking_pairs(instance, mu, variant, tier="soft", adm_edges=eff_adm)
    true_obj = compute_objective(instance, mu & instance.E, true_soft_bp)

    return VerificationReport(
        ok=len(errors) == 0,
        errors=tuple(errors),
        true_g=true_g,
        true_hard_bp=active_hard_bp,
        true_soft_bp=true_soft_bp,
        true_objective=true_obj,
    )


def brute_force_solve(
    instance: PNTSMInstance,
    variant: Variant = "A",
) -> BruteForceResult:
    """Exhaustive brute-force ground-truth oracle for instances with |E| <= 18."""
    if len(instance.E) > 18:
        raise ValueError(
            f"brute_force_solve only supports |E| <= 18, got |E|={len(instance.E)}"
        )

    m_list = list(instance.M)
    adj_m: dict[int, tuple[int, ...]] = {m: instance.neighbors_M(m) for m in m_list}
    used_w: set[int] = set()
    chosen: list[Edge] = []

    feasible: list[frozenset[Edge]] = []
    optimal_matchings: list[frozenset[Edge]] = []
    best_obj: int | None = None

    def backtrack(idx: int) -> None:
        nonlocal best_obj
        if idx == len(m_list):
            mu = frozenset(chosen)
            report = verify_solution(instance, mu, variant=variant)
            if report.ok:
                feasible.append(mu)
                if best_obj is None or report.true_objective > best_obj:
                    best_obj = report.true_objective
                    optimal_matchings.clear()
                    optimal_matchings.append(mu)
                elif report.true_objective == best_obj:
                    optimal_matchings.append(mu)
            return

        m = m_list[idx]
        backtrack(idx + 1)
        for w in adj_m[m]:
            if w not in used_w:
                used_w.add(w)
                chosen.append((m, w))
                backtrack(idx + 1)
                chosen.pop()
                used_w.remove(w)

    backtrack(0)

    return BruteForceResult(
        is_sat=len(feasible) > 0,
        feasible_count=len(feasible),
        optimal_objective=best_obj,
        optimal_matchings=tuple(optimal_matchings),
        feasible_matchings=tuple(feasible),
    )
