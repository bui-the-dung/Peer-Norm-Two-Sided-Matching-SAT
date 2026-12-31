"""Anti-inverse-crime behavioral synthetic generator for PN-TSM.

Generates continuous socioeconomic/behavioral attributes (inc, edu, att, amb, race)
with explicit WEA parameter in {0.35, 0.50, 0.65}, continuous logit utilities +
Logistic(0, sigma_eps) noise, sparse degree k in {15, 25} scaling smoothly to N=1000,
and quantized exact integers (Q = 10_000, A1-A3).
"""

from __future__ import annotations

import math
from fractions import Fraction
from typing import Literal, Mapping, Sequence

import numpy as np

from ..model import Q, Edge, PBConstraint, PeerGroup, PNTSMInstance


def _logistic_noise(rng: np.random.Generator, size: int, scale: float) -> np.ndarray:
    u = np.clip(rng.random(size), 1e-9, 1.0 - 1e-9)
    return scale * np.log(u / (1.0 - u))


def _sample_attributes(rng: np.random.Generator, n: int) -> dict[str, np.ndarray]:
    return {
        "inc": rng.normal(0.0, 1.0, size=n),
        "edu": rng.normal(0.0, 1.0, size=n),
        "att": rng.normal(0.0, 1.0, size=n),
        "amb": rng.normal(0.0, 1.0, size=n),
        "race": rng.integers(0, 4, size=n),
    }


def _logit_utilities_for_edges(
    edges: list[Edge],
    m_attr: dict[str, np.ndarray],
    w_attr: dict[str, np.ndarray],
    wea: float,
    rng: np.random.Generator,
    sigma_eps: float = 0.35,
) -> tuple[np.ndarray, np.ndarray]:
    ms = np.fromiter((e[0] for e in edges), dtype=np.int64, count=len(edges))
    ws = np.fromiter((e[1] for e in edges), dtype=np.int64, count=len(edges))

    same_edu = -np.abs(m_attr["edu"][ms] - w_attr["edu"][ws])
    same_race = (m_attr["race"][ms] == w_attr["race"][ws]).astype(np.float64)
    homophily_w = 1.6 * wea

    um_raw = (
        0.95 * w_attr["att"][ws]
        + 0.45 * w_attr["inc"][ws]
        + 0.35 * w_attr["amb"][ws]
        + homophily_w * same_edu
        + (0.55 * wea) * same_race
        + _logistic_noise(rng, len(edges), sigma_eps)
    )
    uw_raw = (
        0.85 * m_attr["inc"][ms]
        + 0.55 * m_attr["att"][ms]
        + 0.45 * m_attr["amb"][ms]
        + homophily_w * same_edu
        + (0.55 * wea) * same_race
        + _logistic_noise(rng, len(edges), sigma_eps)
    )
    return um_raw, uw_raw


def _build_sparse_edges(n: int, k: int, rng: np.random.Generator) -> list[Edge]:
    """Sample a sparse bipartite edge set of average degree ~min(k, n) in O(N*k) time."""
    deg = min(k, n)
    if deg == n:
        return [(m, w) for m in range(n) for w in range(n)]
    edges: list[Edge] = []
    for m in range(n):
        ws = rng.choice(n, size=deg, replace=False)
        for w in np.sort(ws):
            edges.append((m, int(w)))
    return edges


def _quantize_ir(
    edges: list[Edge],
    um_raw: np.ndarray,
    uw_raw: np.ndarray,
    n_m: int,
    n_w: int,
    *,
    theta_quantile: float = 0.20,
) -> tuple[dict[Edge, int], dict[tuple[int, int], int], dict[int, int], dict[int, int]]:
    um_shift = float(np.quantile(um_raw, theta_quantile))
    uw_shift = float(np.quantile(uw_raw, theta_quantile))

    u_m: dict[Edge, int] = {}
    u_w: dict[tuple[int, int], int] = {}
    theta_m = {m: 0 for m in range(n_m)}
    theta_w = {w: 0 for w in range(n_w)}

    um_q = np.rint(np.maximum(0.0, (um_raw - um_shift) * Q)).astype(np.int64)
    uw_q = np.rint(np.maximum(0.0, (uw_raw - uw_shift) * Q)).astype(np.int64)
    for i, (m, w) in enumerate(edges):
        u_m[(m, w)] = int(um_q[i])
        u_w[(w, m)] = int(uw_q[i])

    return u_m, u_w, theta_m, theta_w


def _surplus_weights(
    edges: Sequence[Edge],
    u_m: Mapping[Edge, int],
    u_w: Mapping[tuple[int, int], int],
    theta_m: Mapping[int, int],
    theta_w: Mapping[int, int],
    *,
    w_base: int = 20,
    surplus_scale: int = 15,
    wbp_ratio: float = 0.55,
    fine_granularity: bool = False,
) -> tuple[dict[Edge, int], dict[Edge, int]]:
    """Compute surplus-aligned integer weights w_e and blocking penalty W_BP.

    Standard mode (fine_granularity=False) produces compact integers (e.g. 20..35)
    directly tied to total pair surplus (U_M - theta_M) + (U_W - theta_W), avoiding
    fine-granularity RC2 core fragmentation. Fine mode (fine_granularity=True) is
    reserved for Failure Anatomy stress tests.
    """
    if not edges:
        return {}, {}

    surpluses = [
        (u_m[e] - theta_m[e[0]]) + (u_w[(e[1], e[0])] - theta_w[e[1]])
        for e in edges
    ]
    s_min = min(surpluses)
    s_max = max(surpluses)
    span = s_max - s_min

    w: dict[Edge, int] = {}
    for idx, (e, s_e) in enumerate(zip(edges, surpluses)):
        s_norm = 0.5 if span == 0 else (s_e - s_min) / span
        if fine_granularity:
            w[e] = w_base * 100 + int(round(surplus_scale * 100 * s_norm)) + (idx % 97)
        else:
            w[e] = w_base + int(round(surplus_scale * s_norm))

    mean_w = sum(w.values()) / len(w)
    wbp_val = max(1, int(round(wbp_ratio * mean_w)))
    wbp = {e: wbp_val for e in edges}
    return w, wbp


def _make_disjoint_groups(
    edges: list[Edge],
    n_groups: int,
    kappa_ratio: float,
    rng: np.random.Generator,
    *,
    boost_edges: bool = False,
    u_m: dict[Edge, int] | None = None,
    u_w: dict[tuple[int, int], int] | None = None,
) -> list[PeerGroup]:
    if not edges or n_groups <= 0:
        return []

    n_e = len(edges)
    eff_g = min(n_groups, max(1, n_e // 4))
    perm = rng.permutation(n_e)

    total_sens = max(eff_g, min(n_e // 3, int(round(0.08 * n_e))))
    sens_pool = [edges[int(i)] for i in perm[:total_sens]]
    pio_pool = [edges[int(i)] for i in perm[total_sens:]]
    if not pio_pool:
        return []

    total_pio = max(eff_g, min(len(pio_pool), int(round(0.25 * n_e))))
    selected_pio = pio_pool[:total_pio]

    groups: list[PeerGroup] = []
    for g_idx in range(eff_g):
        s_slice = sens_pool[g_idx::eff_g]
        p_slice = selected_pio[g_idx::eff_g]
        if not p_slice:
            continue
        e_sens = frozenset(s_slice)
        e_pio = frozenset(p_slice)
        if boost_edges and u_m is not None and u_w is not None:
            for e in e_sens:
                m, w = e
                u_m[e] = u_m[e] + 8_000
                u_w[(w, m)] = u_w[(w, m)] + 8_000
        kappa = max(1, min(len(e_pio), int(round(kappa_ratio * len(e_pio)))))
        groups.append(PeerGroup(f"g{g_idx}", e_pio, e_sens, kappa))
    return groups


def _inject_asymmetric_wea_hall_block(
    n: int,
    k: int,
    rng: np.random.Generator,
    wea: float,
    alpha_soft: Fraction | float | int,
    alpha_hard: Fraction | float | int,
    n_groups: int,
    kappa_ratio: float,
    *,
    fine_granularity: bool = False,
) -> PNTSMInstance:
    """Create a sparse market with a high-WEA female cohort causing genuine DM-Hall deficiency."""
    cohort_w = max(4, min(n // 4, 12))
    cap_m = max(1, cohort_w // 3)
    w_wea = list(range(cohort_w))
    m_hub = list(range(cap_m))
    m_sens_pool = list(range(cap_m, min(n, cap_m + cohort_w)))
    bg_m_start = cap_m

    edge_set: set[Edge] = set()
    sens_wea: set[Edge] = set()

    # Core edges for w in W_wea connect ONLY to m_hub (size cap_m < cohort_w -> DM-Hall deficiency!)
    for w in w_wea:
        for m in m_hub:
            edge_set.add((m, w))
        # Sensitive edges connect w in W_wea to m_sens_pool (unlocked only when g_wea activates)
        for m in m_sens_pool[: min(2, len(m_sens_pool))]:
            e = (m, w)
            edge_set.add(e)
            sens_wea.add(e)

    # Background sparse edges strictly avoid adding extra core edges to W_wea
    bg_w = list(range(cohort_w, n))
    deg_bg = min(k, len(bg_w)) if bg_w else 0
    for m in range(bg_m_start, n):
        if deg_bg > 0:
            ws = rng.choice(bg_w, size=deg_bg, replace=False)
            for w in ws:
                edge_set.add((m, int(w)))

    edges = sorted(edge_set)
    m_attr = _sample_attributes(rng, n)
    w_attr = _sample_attributes(rng, n)
    um_raw, uw_raw = _logit_utilities_for_edges(edges, m_attr, w_attr, wea, rng)
    u_m, u_w, theta_m, theta_w = _quantize_ir(edges, um_raw, uw_raw, n, n, theta_quantile=0.15)

    bg_edges = [e for e in edges if e[1] >= cohort_w]
    groups: list[PeerGroup] = []
    if sens_wea and bg_edges:
        pio_sz = min(len(bg_edges), max(3, n // 4))
        pio_idx = rng.choice(len(bg_edges), size=pio_sz, replace=False)
        e_pio_wea = frozenset(bg_edges[int(i)] for i in pio_idx)
        k_wea = max(1, min(len(e_pio_wea), int(round(kappa_ratio * len(e_pio_wea)))))
        groups.append(PeerGroup("g_wea_hall", e_pio_wea, frozenset(sens_wea), k_wea))

    # Remaining peer groups on background edges only (disjoint from sens_wea)
    if len(bg_edges) >= 8 and n_groups > 1:
        extra = _make_disjoint_groups(
            bg_edges, n_groups - 1, kappa_ratio, rng, boost_edges=False, u_m=u_m, u_w=u_w
        )
        for i, g in enumerate(extra):
            groups.append(PeerGroup(f"g_bg_{i}", g.e_pio, g.e_sens, g.kappa))

    weights, wbp = _surplus_weights(
        edges, u_m, u_w, theta_m, theta_w, fine_granularity=fine_granularity
    )

    pbs: list[PBConstraint] = []
    if len(bg_edges) >= 6:
        s_idx = rng.choice(len(bg_edges), size=min(10, len(bg_edges)), replace=False)
        pb_e = {bg_edges[int(i)]: 1 for i in s_idx}
        pbs.append(PBConstraint("pb_quota", pb_e, max(1, len(pb_e) // 2 + 1)))

    return PNTSMInstance.create(
        M=range(n),
        W=range(n),
        E=edges,
        U_M=u_m,
        U_W=u_w,
        theta_M=theta_m,
        theta_W=theta_w,
        alpha_soft=alpha_soft,
        alpha_hard=alpha_hard,
        groups=groups,
        pb_constraints=pbs,
        w=weights,
        W_BP=wbp,
    )


def scale_sparse(
    n: int,
    k: int = 15,
    n_groups: int = 4,
    kappa_ratio: float = 0.35,
    *,
    wea: float = 0.50,
    alpha_soft: Fraction | float | int = Fraction(1, 4),
    alpha_hard: Fraction | float | int = Fraction(1, 2),
    asymmetric_wea: bool = False,
    fine_granularity: bool = False,
    seed: int = 0,
) -> PNTSMInstance:
    """Sparse behavioral instance generator supporting smooth scaling up to N=1000.

    When asymmetric_wea=True, embeds a high-WEA female cohort whose locked graph H_g
    exhibits genuine Dulmage-Mendelsohn Hall deficiency (so A4/A5 emit n_hall_cuts >= 1).
    """
    rng = np.random.default_rng(seed)
    if asymmetric_wea and n >= 8:
        return _inject_asymmetric_wea_hall_block(
            n,
            k,
            rng,
            wea,
            alpha_soft,
            alpha_hard,
            n_groups,
            kappa_ratio,
            fine_granularity=fine_granularity,
        )

    m_attr = _sample_attributes(rng, n)
    w_attr = _sample_attributes(rng, n)
    edges = _build_sparse_edges(n, k, rng)
    um_raw, uw_raw = _logit_utilities_for_edges(edges, m_attr, w_attr, wea, rng)
    u_m, u_w, theta_m, theta_w = _quantize_ir(edges, um_raw, uw_raw, n, n, theta_quantile=0.15)
    groups = _make_disjoint_groups(
        edges, n_groups, kappa_ratio, rng, boost_edges=False, u_m=u_m, u_w=u_w
    )

    weights, wbp = _surplus_weights(
        edges, u_m, u_w, theta_m, theta_w, fine_granularity=fine_granularity
    )

    pbs: list[PBConstraint] = []
    if len(edges) >= 6:
        sample_idx = rng.choice(len(edges), size=min(10, len(edges)), replace=False)
        pb_edges = {edges[int(i)]: 1 for i in sample_idx}
        pbs.append(PBConstraint("pb_quota", pb_edges, max(1, len(pb_edges) // 2 + 1)))

    return PNTSMInstance.create(
        M=range(n),
        W=range(n),
        E=edges,
        U_M=u_m,
        U_W=u_w,
        theta_M=theta_m,
        theta_W=theta_w,
        alpha_soft=alpha_soft,
        alpha_hard=alpha_hard,
        groups=groups,
        pb_constraints=pbs,
        w=weights,
        W_BP=wbp,
    )


def phase_transition(
    n: int,
    k: int = 15,
    kappa_ratio: float = 0.50,
    *,
    wea: float = 0.50,
    n_groups: int = 4,
    alpha_soft: Fraction | float | int = Fraction(1, 4),
    alpha_hard: Fraction | float | int = Fraction(1, 2),
    fine_granularity: bool = False,
    seed: int = 0,
) -> PNTSMInstance:
    """Calibrated phase-transition generator crossing SAT -> transition -> UNSAT smoothly.

    Pioneer edges are drawn from a vertex-disjoint matching so max matchable pioneers
    equals |E_pio|. Varying kappa_ratio smoothly controls whether the sensitive cohort
    is unlocked (needed to satisfy the PB policy constraint).
    """
    rng = np.random.default_rng(seed)
    m_attr = _sample_attributes(rng, n)
    w_attr = _sample_attributes(rng, n)
    edges_set = set(_build_sparse_edges(n, k, rng))

    # Reserve a disjoint matching of pioneer edges: (0,0), (1,1), ..., (p_sz-1, p_sz-1)
    p_sz = max(4, min(10, n // 2))
    pio_edges: list[Edge] = [(i, i) for i in range(p_sz)]
    for e in pio_edges:
        edges_set.add(e)

    # Reserve sensitive edges on agents starting after pioneers (disjoint from E_pio)
    s_start = p_sz
    s_sz = max(2, min(4, n - s_start))
    sens_edges: list[Edge] = [(s_start + i, s_start + i) for i in range(s_sz)]
    for e in sens_edges:
        edges_set.add(e)

    edges = sorted(edges_set)
    um_raw, uw_raw = _logit_utilities_for_edges(edges, m_attr, w_attr, wea, rng, sigma_eps=0.25)
    u_m, u_w, theta_m, theta_w = _quantize_ir(edges, um_raw, uw_raw, n, n, theta_quantile=0.10)

    # Give pioneer edges competitive utilities so ~50-65% are naturally matched in stable solutions
    for i, e in enumerate(pio_edges):
        m, w = e
        bonus = int(rng.integers(2_000, 14_000))
        u_m[e] = max(u_m[e], bonus)
        u_w[(w, m)] = max(u_w[(w, m)], bonus)

    # Give sensitive edges high utility so once unlocked they are strongly preferred
    for e in sens_edges:
        m, w = e
        u_m[e] = u_m[e] + 15_000
        u_w[(w, m)] = u_w[(w, m)] + 15_000

    kappa = max(1, min(len(pio_edges), int(round(kappa_ratio * len(pio_edges)))))
    groups: list[PeerGroup] = [
        PeerGroup("g_phase", frozenset(pio_edges), frozenset(sens_edges), kappa)
    ]

    # PB constraint: require at least 1 sensitive edge matched (forces g_phase to activate!)
    pbs: list[PBConstraint] = []
    if sens_edges:
        pbs.append(PBConstraint("pb_require_sens", {e: -1 for e in sens_edges}, -1))

    weights, wbp = _surplus_weights(
        edges, u_m, u_w, theta_m, theta_w, fine_granularity=fine_granularity
    )

    return PNTSMInstance.create(
        M=range(n),
        W=range(n),
        E=edges,
        U_M=u_m,
        U_W=u_w,
        theta_M=theta_m,
        theta_W=theta_w,
        alpha_soft=alpha_soft,
        alpha_hard=alpha_hard,
        groups=groups,
        pb_constraints=pbs,
        w=weights,
        W_BP=wbp,
    )


def _add_bistable_cycle(
    base_m: int,
    base_w: int,
    edges: list[Edge],
    u_m: dict[Edge, int],
    u_w: dict[tuple[int, int], int],
) -> tuple[Edge, Edge]:
    """Add a 2x2 cycle with exactly two tau_hard-stable matchings (T and F) for alpha_hard <= 1.

    Returns (t_edge, f_edge) representing True and False states.
    """
    m0, m1 = base_m, base_m + 1
    w0, w1 = base_w, base_w + 1
    e00, e01, e10, e11 = (m0, w0), (m0, w1), (m1, w0), (m1, w1)
    edges.extend((e00, e01, e10, e11))
    u_m[e00], u_m[e01], u_m[e11], u_m[e10] = 20_000, 10_000, 20_000, 10_000
    u_w[(w0, m1)], u_w[(w0, m0)], u_w[(w1, m0)], u_w[(w1, m1)] = 20_000, 10_000, 20_000, 10_000
    return e00, e01


def _add_background_market(
    start_idx: int,
    n: int,
    k: int,
    wea: float,
    rng: np.random.Generator,
    edges: list[Edge],
    u_m: dict[Edge, int],
    u_w: dict[tuple[int, int], int],
) -> list[Edge]:
    bg_n = n - start_idx
    if bg_n <= 0:
        return []
    m_attr = _sample_attributes(rng, bg_n)
    w_attr = _sample_attributes(rng, bg_n)
    raw_bg = _build_sparse_edges(bg_n, min(k, bg_n), rng)
    um_raw, uw_raw = _logit_utilities_for_edges(raw_bg, m_attr, w_attr, wea, rng)
    u_mb, u_wb, _, _ = _quantize_ir(raw_bg, um_raw, uw_raw, bg_n, bg_n, theta_quantile=0.15)
    bg_edges: list[Edge] = []
    for lm, lw in raw_bg:
        e = (lm + start_idx, lw + start_idx)
        edges.append(e)
        bg_edges.append(e)
        u_m[e] = u_mb[(lm, lw)]
        u_w[(e[1], e[0])] = u_wb[(lw, lm)]
    return bg_edges


def unsat_bottleneck(
    n: int,
    k: int = 15,
    *,
    archetype: Literal[1, 2, 3] = 1,
    wea: float = 0.65,
    fine_granularity: bool = False,
    seed: int = 0,
) -> PNTSMInstance:
    """UNSAT multi-layer bottleneck with 3 distinct structural CDCL-nontrivial archetypes:

      - Archetype 1: Hall-WEA x Multi-PeerLock x PB (emits DM-Hall cuts >= 1, forces branching).
      - Archetype 2: Pioneer Contention Cycle x HardStab (odd ring of bi-stable gadgets).
      - Archetype 3: Two-Tier HardStab x Stratified PB (multi-stable cycles vs competing PBs).
    """
    if archetype not in (1, 2, 3):
        raise ValueError(f"Unknown archetype: {archetype!r} (expected 1, 2, or 3)")
    rng = np.random.default_rng(seed)

    edges: list[Edge] = []
    u_m: dict[Edge, int] = {}
    u_w: dict[tuple[int, int], int] = {}
    groups: list[PeerGroup] = []
    pbs: list[PBConstraint] = []

    if archetype == 1:
        # Archetype 1: Hall-WEA cohort (W={2..7}) has core edges only to M={0, 1} (cap=2, def=4)
        # Sensitive edges connect W={2..7} to M={2..7} under g_hall.
        # g_hall requires >= 3 True choices among 4 bi-stable cycles, while PB caps True <= 2!
        if n < 16:
            raise ValueError(f"archetype=1 requires n >= 16, got n={n}")
        w_wea = list(range(2, 8))
        m_hub = [0, 1]
        sens_hall: set[Edge] = set()
        for w in w_wea:
            for m in m_hub:
                e = (m, w)
                edges.append(e)
                u_m[e] = 10_000
                u_w[(w, m)] = 10_000
            e_s = (w, w)
            edges.append(e_s)
            sens_hall.add(e_s)
            u_m[e_s] = 20_000
            u_w[(w, w)] = 20_000

        t_edges: list[Edge] = []
        for i in range(4):
            bm = 8 + 2 * i
            te, _fe = _add_bistable_cycle(bm, bm, edges, u_m, u_w)
            t_edges.append(te)

        # g_hall needs >= 3 of the 4 bi-stable cycles True (disjoint from sens_hall)
        groups.append(PeerGroup("g_hall_wea", frozenset(t_edges), frozenset(sens_hall), kappa=3))
        # PB 1 forces >= 3 women in W_wea matched (impossible without g_hall, because cap_m=2!)
        hall_match_edges = {e: -1 for e in edges if e[1] in w_wea}
        pbs.append(PBConstraint("pb_wea_quota", hall_match_edges, -3))
        # PB 2 caps True states among the 4 bi-stable cycles to <= 2 (blocks g_hall!)
        pbs.append(PBConstraint("pb_pio_cap", {e: 1 for e in t_edges}, 2))

        _add_background_market(16, n, k, wea, rng, edges, u_m, u_w)

    elif archetype == 2:
        # Archetype 2: Odd ring (K=3 or K=5) of bi-stable 2x2 cycles with pioneer contention
        # Zero level-0 unit propagation on the bi-stable cycles -> genuine CDCL branching!
        ring_k = 3 if (seed % 2 == 0 or n < 20) else 5
        if n < 2 * ring_k:
            raise ValueError(f"archetype=2 with ring_k={ring_k} requires n >= {2 * ring_k}, got n={n}")

        # Each node i has a bi-stable 2x2 cycle (T_i, F_i) AND a sensitive kill-switch edge (not needed:
        # couple via peer groups asserting t_{i+1} forbidden unless t_i = False? Better: add 1 sensitive
        # edge per gadget with a PB pair forcing T_{i+1} = NOT T_i across the odd ring).
        t_list: list[Edge] = []
        f_list: list[Edge] = []
        for i in range(ring_k):
            te, fe = _add_bistable_cycle(2 * i, 2 * i, edges, u_m, u_w)
            t_list.append(te)
            f_list.append(fe)

        # Pairwise constraints around odd cycle: T_i + T_{i+1} <= 1 AND F_i + F_{i+1} <= 1
        # Enforce via PeerLock + HardStab kill-switch pairs so MUS spans multiple PeerLock + PB groups
        for i in range(ring_k):
            j = (i + 1) % ring_k
            # Either both F (forbidden by pb_no_both_f) OR both T (forbidden by pb_no_both_t)
            pbs.append(PBConstraint(f"pb_diff_t_{i}", {t_list[i]: 1, t_list[j]: 1}, 1))
            pbs.append(PBConstraint(f"pb_diff_f_{i}", {f_list[i]: 1, f_list[j]: 1}, 1))

        # Add an auxiliary PeerLock group coupled to background edges for realistic mixed market
        bg_edges = _add_background_market(2 * ring_k, n, k, wea, rng, edges, u_m, u_w)
        if len(bg_edges) >= 4:
            groups.append(
                PeerGroup("g_aux_contention", frozenset(bg_edges[:2]), frozenset(bg_edges[2:3]), kappa=1)
            )

    else:
        # Archetype 3: Multi-stable 5 or 6 bi-stable cycles vs two-tier HardStab + competing PBs + PeerLock
        n_cycles = 5 if (seed % 2 == 0 or n < 16) else 6
        if n < 2 * n_cycles + 2:
            raise ValueError(f"archetype=3 requires n >= {2 * n_cycles + 2}, got n={n}")

        t_list = []
        f_list = []
        for i in range(n_cycles):
            te, fe = _add_bistable_cycle(2 * i, 2 * i, edges, u_m, u_w)
            t_list.append(te)
            f_list.append(fe)

        # Sensitive bridge edge unlocked iff at least 3 cycles are True
        s_idx = 2 * n_cycles
        e_bridge = (s_idx, s_idx)
        edges.append(e_bridge)
        u_m[e_bridge] = 20_000
        u_w[(s_idx, s_idx)] = 20_000
        groups.append(
            PeerGroup("g_strat_bridge", frozenset(t_list), frozenset({e_bridge}), kappa=3)
        )
        # Competing PB constraints: require >= 3 True cycles AND forbid bridge edge!
        pbs.append(PBConstraint("pb_min_true", {e: -1 for e in t_list}, -3))
        pbs.append(PBConstraint("pb_ban_bridge", {e_bridge: 1}, 0))
        # Plus a second constraint tying F states to keep branching non-trivial
        pbs.append(PBConstraint("pb_max_false_cap", {e: 1 for e in f_list}, n_cycles))

        _add_background_market(2 * n_cycles + 1, n, k, wea, rng, edges, u_m, u_w)

    theta_m = {m: 0 for m in range(n)}
    theta_w = {w: 0 for w in range(n)}
    weights, wbp = _surplus_weights(
        edges, u_m, u_w, theta_m, theta_w, fine_granularity=fine_granularity
    )

    return PNTSMInstance.create(
        M=range(n),
        W=range(n),
        E=edges,
        U_M=u_m,
        U_W=u_w,
        theta_M=theta_m,
        theta_W=theta_w,
        alpha_soft=Fraction(1, 4),
        alpha_hard=Fraction(1, 2),
        groups=groups,
        pb_constraints=pbs,
        w=weights,
        W_BP=wbp,
    )


def noisy_pair_suite(
    n: int,
    k: int = 15,
    noise_levels: Sequence[float] = (0.10, 0.20),
    eb_lambda: float = 0.70,
    *,
    wea: float = 0.50,
    alpha_soft: Fraction | float | int = Fraction(1, 4),
    alpha_hard: Fraction | float | int = Fraction(1, 2),
    fine_granularity: bool = False,
    seed: int = 0,
) -> tuple[
    PNTSMInstance,
    PNTSMInstance,
    dict[float, tuple[PNTSMInstance, PNTSMInstance]],
]:
    """Generate ONE fixed clean market per seed, then perturb it across all noise_levels.

    Empirical-Bayes shrinkage shrinks noisy utilities toward the observable-attribute
    Ridge regression prior fit ONLY on the noisy sample (zero hidden-variable leakage):
        u_eb = eb_lambda * u_det_hat + (1 - eb_lambda) * u_obs
    Surplus-aligned weights (w_e, W_BP) are computed independently from each instance's
    own quantized utilities via _surplus_weights.
    """
    rng = np.random.default_rng(seed)
    m_attr = _sample_attributes(rng, n)
    w_attr = _sample_attributes(rng, n)
    edges = _build_sparse_edges(n, k, rng)
    um_true_raw, uw_true_raw = _logit_utilities_for_edges(edges, m_attr, w_attr, wea, rng, sigma_eps=0.25)

    um_base = np.maximum(0.0, um_true_raw - float(np.quantile(um_true_raw, 0.15))) + 0.5
    uw_base = np.maximum(0.0, uw_true_raw - float(np.quantile(uw_true_raw, 0.15))) + 0.5

    # Standard normal unit draws reused across noise levels (common random numbers)
    z_m = rng.normal(0.0, 1.0, size=len(edges))
    z_w = rng.normal(0.0, 1.0, size=len(edges))

    # Observable-attribute design matrices (no hidden shocks or measurement noise)
    ms = np.fromiter((e[0] for e in edges), dtype=np.int64, count=len(edges))
    ws = np.fromiter((e[1] for e in edges), dtype=np.int64, count=len(edges))
    same_edu = -np.abs(m_attr["edu"][ms] - w_attr["edu"][ws])
    same_race = (m_attr["race"][ms] == w_attr["race"][ws]).astype(np.float64)
    ones = np.ones(len(edges), dtype=np.float64)

    X_m = np.column_stack([ones, w_attr["att"][ws], w_attr["inc"][ws], w_attr["amb"][ws], same_edu, same_race])
    X_w = np.column_stack([ones, m_attr["inc"][ms], m_attr["att"][ms], m_attr["amb"][ms], same_edu, same_race])

    groups = _make_disjoint_groups(edges, n_groups=3, kappa_ratio=0.35, rng=rng)
    theta_m = {m: 0 for m in range(n)}
    theta_w = {w: 0 for w in range(n)}

    def to_inst(um_arr: np.ndarray, uw_arr: np.ndarray, a_s, a_h) -> PNTSMInstance:
        u_m_d = {e: int(round(float(um_arr[i]) * Q)) for i, e in enumerate(edges)}
        u_w_d = {(e[1], e[0]): int(round(float(uw_arr[i]) * Q)) for i, e in enumerate(edges)}
        w_d, wbp_d = _surplus_weights(
            edges, u_m_d, u_w_d, theta_m, theta_w, fine_granularity=fine_granularity
        )
        return PNTSMInstance.create(
            M=range(n),
            W=range(n),
            E=edges,
            U_M=u_m_d,
            U_W=u_w_d,
            theta_M=theta_m,
            theta_W=theta_w,
            alpha_soft=a_s,
            alpha_hard=a_h,
            groups=groups,
            w=w_d,
            W_BP=wbp_d,
        )

    def _ridge_predict(X: np.ndarray, y: np.ndarray, lam: float = 1.0) -> np.ndarray:
        d = X.shape[1]
        reg = lam * np.eye(d, dtype=np.float64)
        reg[0, 0] = 0.0  # do not shrink intercept
        beta = np.linalg.solve(X.T @ X + reg, X.T @ y)
        return X @ beta

    def eb_shrink(um_obs: np.ndarray, uw_obs: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        um_det_hat = _ridge_predict(X_m, um_obs)
        uw_det_hat = _ridge_predict(X_w, uw_obs)
        um_eb = np.maximum(0.0, eb_lambda * um_det_hat + (1.0 - eb_lambda) * um_obs)
        uw_eb = np.maximum(0.0, eb_lambda * uw_det_hat + (1.0 - eb_lambda) * uw_obs)
        return um_eb, uw_eb

    inst_clean_raw = to_inst(um_base, uw_base, 0, 0)
    inst_clean_eb = to_inst(um_base, uw_base, alpha_soft, alpha_hard)

    noisy_by_level: dict[float, tuple[PNTSMInstance, PNTSMInstance]] = {}
    for p in noise_levels:
        um_obs = np.maximum(0.0, um_base * (1.0 + p * z_m))
        uw_obs = np.maximum(0.0, uw_base * (1.0 + p * z_w))
        um_eb, uw_eb = eb_shrink(um_obs, uw_obs)
        noisy_by_level[float(p)] = (
            to_inst(um_obs, uw_obs, 0, 0),
            to_inst(um_eb, uw_eb, alpha_soft, alpha_hard),
        )

    return inst_clean_raw, inst_clean_eb, noisy_by_level


def noisy_pair(
    n: int,
    k: int = 15,
    noise_pct: float = 0.10,
    eb_lambda: float = 0.70,
    *,
    wea: float = 0.50,
    alpha_soft: Fraction | float | int = Fraction(1, 4),
    alpha_hard: Fraction | float | int = Fraction(1, 2),
    fine_granularity: bool = False,
    seed: int = 0,
) -> tuple[PNTSMInstance, PNTSMInstance, PNTSMInstance]:
    """Backward-compatible wrapper returning (inst_true, inst_obs_raw, inst_obs_eb)."""
    _clean_raw, clean_eb, by_lvl = noisy_pair_suite(
        n,
        k=k,
        noise_levels=(noise_pct,),
        eb_lambda=eb_lambda,
        wea=wea,
        alpha_soft=alpha_soft,
        alpha_hard=alpha_hard,
        fine_granularity=fine_granularity,
        seed=seed,
    )
    obs_raw, obs_eb = by_lvl[float(noise_pct)]
    return clean_eb, obs_raw, obs_eb
