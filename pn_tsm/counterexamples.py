"""Mandatory counterexamples (CE-1, CE-2A, CE-2B, CE-3A), 3-SAT reduction, and generator."""

from __future__ import annotations

import random
from decimal import Decimal
from fractions import Fraction
from typing import Sequence

from .model import Edge, PBConstraint, PeerGroup, PNTSMInstance, Variant


def build_ce1_outside_option_guard(force_empty_via_pb: bool = False) -> PNTSMInstance:
    """CE-1 (1x1 Outside-Option Guard): U=10, theta=8, tau=3 => empty matching is feasible.

    Since U - theta = 2 <= tau = 3, edge (0, 0) must NOT enter E^{tau-blk}.
    """
    e = (0, 0)
    pbs = (PBConstraint("forbid_00", {e: 1}, 0),) if force_empty_via_pb else ()
    return PNTSMInstance.create(
        M=(0,),
        W=(0,),
        E=(e,),
        U_M={e: 10},
        U_W={e: 10},
        theta_M={0: 8},
        theta_W={0: 8},
        alpha_soft=0,
        alpha_hard=0,
        tau_soft_M={0: 3},
        tau_hard_M={0: 3},
        tau_soft_W={0: 3},
        tau_hard_W={0: 3},
        pb_constraints=pbs,
        w={e: 1},
        W_BP={e: 1},
    )


def build_ce2a_one_way_cheat() -> PNTSMInstance:
    """CE-2A (3x3 One-Way Cheat): optimal size must be 2 (not 3), eta_G must be True.

    Pioneer edge (0, 0) unlocks sensitive edge (1, 2) with U=20 > 10.
    Under one-way reification, a solver could cheat by setting eta_G=0 while matching (0, 0)
    to falsely keep {(0,0), (1,1), (2,2)} (size 3). Two-way reification forbids this.
    """
    edges = ((0, 0), (1, 1), (2, 2), (1, 2))
    u_m = {(0, 0): 10, (1, 1): 10, (2, 2): 10, (1, 2): 20}
    u_w = {(0, 0): 10, (1, 1): 10, (2, 2): 10, (2, 1): 20}
    grp = PeerGroup(
        group_id="G",
        e_pio=frozenset({(0, 0)}),
        e_sens=frozenset({(1, 2)}),
        kappa=1,
    )
    return PNTSMInstance.create(
        M=(0, 1, 2),
        W=(0, 1, 2),
        E=edges,
        U_M=u_m,
        U_W=u_w,
        theta_M={0: 0, 1: 0, 2: 0},
        theta_W={0: 0, 1: 0, 2: 0},
        alpha_soft=0,
        alpha_hard=0,
        tau_soft_M={0: 0, 1: 0, 2: 0},
        tau_hard_M={0: 0, 1: 0, 2: 0},
        tau_soft_W={0: 0, 1: 0, 2: 0},
        tau_hard_W={0: 0, 1: 0, 2: 0},
        groups=(grp,),
        w={e: 1 for e in edges},
        W_BP={e: 1 for e in edges},
    )


def build_ce2b_unsat_2k_ring(
    k: int = 3,
    alpha_hard: int | float | Decimal | Fraction = 0.0,
) -> PNTSMInstance:
    """CE-2B (UNSAT 2K-Ring): Odd K-ring (default K=3 -> 6 men, 6 women, 9 edges).

    In each gadget i in 0..K-1:
      - men a_i=2i, b_i=2i+1; women x_i=2i, y_i=2i+1; theta=0
      - core edges (a_i, x_i), (b_i, y_i) with U_M=U_W=10000
      - sensitive edge (a_i, y_i) in E_g_i^sens with U_M=U_W=20000
      - group g_{(i+1) mod K} has E_pio={(a_i, x_i), (b_i, y_i)}, kappa=2

    Implies g_{(i+1) mod K} = NOT g_i for both Variant A and Variant B at alpha_hard in [0, 1].
    Since K is odd, the instance is strictly UNSAT.
    """
    if k < 3 or k % 2 == 0:
        raise ValueError(f"CE-2B requires odd k >= 3, got k={k}")

    m_ids = tuple(range(2 * k))
    w_ids = tuple(range(2 * k))
    edges: list[Edge] = []
    u_m: dict[Edge, int] = {}
    u_w: dict[tuple[int, int], int] = {}
    groups: list[PeerGroup] = []

    for i in range(k):
        a_i, b_i = 2 * i, 2 * i + 1
        x_i, y_i = 2 * i, 2 * i + 1
        e_ax, e_by, e_ay = (a_i, x_i), (b_i, y_i), (a_i, y_i)
        edges.extend((e_ax, e_by, e_ay))
        u_m[e_ax] = 10_000
        u_w[(x_i, a_i)] = 10_000
        u_m[e_by] = 10_000
        u_w[(y_i, b_i)] = 10_000
        u_m[e_ay] = 20_000
        u_w[(y_i, a_i)] = 20_000

    for i in range(k):
        prev = (i - 1) % k
        a_p, b_p = 2 * prev, 2 * prev + 1
        x_p, y_p = 2 * prev, 2 * prev + 1
        a_i, y_i = 2 * i, 2 * i + 1
        groups.append(
            PeerGroup(
                group_id=f"g{i}",
                e_pio=frozenset({(a_p, x_p), (b_p, y_p)}),
                e_sens=frozenset({(a_i, y_i)}),
                kappa=2,
            )
        )

    return PNTSMInstance.create(
        M=m_ids,
        W=w_ids,
        E=edges,
        U_M=u_m,
        U_W=u_w,
        theta_M={m: 0 for m in m_ids},
        theta_W={w: 0 for w in w_ids},
        alpha_soft=0,
        alpha_hard=alpha_hard,
        groups=groups,
        w={e: 1 for e in edges},
        W_BP={e: 1 for e in edges},
    )


DEFAULT_UNSAT_3SAT_4CLAUSE: tuple[tuple[tuple[int, bool], ...], ...] = (
    ((0, True), (1, True), (1, True)),
    ((0, True), (1, False), (1, False)),
    ((0, False), (1, True), (1, True)),
    ((0, False), (1, False), (1, False)),
)


def build_ce2b_3sat_reduction(
    variant: Variant = "A",
    alpha_hard: int | float | Decimal | Fraction = 0.0,
    clauses: Sequence[tuple[tuple[int, bool], ...]] | None = None,
) -> PNTSMInstance:
    """3-SAT -> PN-TSM Theorem 2 reduction using self-negating 2K-ring kill-switch gadgets.

    Default formula is an UNSAT 4-clause 3-SAT formula on 2 variables (v0, v1).
    Each variable i has a 2x2 core cycle with exactly two tau_hard-stable matchings T_i (True)
    and F_i (False) for all alpha_hard in [0, 1].
    Each clause j has a self-negating 2x2 gadget (a_j, b_j) x (x_j, y_j) with:
      - core edges (a_j, x_j), (b_j, y_j) at U=10000
      - sensitive edge (a_j, y_j) in E_g_j^sens at U=20000
      - E_g_j^pio = union_{lit in C_j} neg_edges(lit) U {(a_j, x_j), (b_j, y_j)}
      - kappa_g_j = |E_g_j^pio|

    Satisfies Assumption A3 (E_pio disjoint from E_sens) and is provably SAT iff the 3-SAT
    formula is SAT, for both Variant A and Variant B at all alpha_hard in [0, 1].
    """
    if variant not in ("A", "B"):
        raise ValueError(f"Unknown variant: {variant!r} (expected 'A' or 'B')")

    cnf = tuple(clauses) if clauses is not None else DEFAULT_UNSAT_3SAT_4CLAUSE
    var_ids = sorted({var_idx for cl in cnf for var_idx, _ in cl})
    n_vars = (max(var_ids) + 1) if var_ids else 0

    m_list: list[int] = []
    w_list: list[int] = []
    edges: list[Edge] = []
    u_m: dict[Edge, int] = {}
    u_w: dict[tuple[int, int], int] = {}
    groups: list[PeerGroup] = []

    # Literal -> representative edge in the corresponding variable gadget
    # T_i = {(m0, w0), (m1, w1)}  (v_i = True)
    # F_i = {(m0, w1), (m1, w0)}  (v_i = False)
    lit_edges: dict[tuple[int, bool], frozenset[Edge]] = {}

    # Variable gadgets: occupy IDs 2*i, 2*i+1
    for i in range(n_vars):
        m0, m1 = 2 * i, 2 * i + 1
        w0, w1 = 2 * i, 2 * i + 1
        m_list.extend((m0, m1))
        w_list.extend((w0, w1))

        e00, e01, e10, e11 = (m0, w0), (m0, w1), (m1, w0), (m1, w1)
        edges.extend((e00, e01, e10, e11))

        # Men prefer T_i (20000 > 10000); women prefer F_i (20000 > 10000)
        u_m[e00] = 20_000
        u_m[e01] = 10_000
        u_m[e11] = 20_000
        u_m[e10] = 10_000

        u_w[(w0, m1)] = 20_000
        u_w[(w0, m0)] = 10_000
        u_w[(w1, m0)] = 20_000
        u_w[(w1, m1)] = 10_000

        # Single representative edge suffices to test v_i = True vs v_i = False
        # (since stability forces either both T_i edges or both F_i edges).
        lit_edges[(i, True)] = frozenset({e00})
        lit_edges[(i, False)] = frozenset({e01})

    # Clause kill-switch gadgets: occupy IDs starting at 2 * n_vars
    base = 2 * n_vars
    for j, cl in enumerate(cnf):
        a_j, b_j = base + 2 * j, base + 2 * j + 1
        x_j, y_j = base + 2 * j, base + 2 * j + 1
        m_list.extend((a_j, b_j))
        w_list.extend((x_j, y_j))

        e_ax, e_by, e_ay = (a_j, x_j), (b_j, y_j), (a_j, y_j)
        edges.extend((e_ax, e_by, e_ay))

        u_m[e_ax] = 10_000
        u_w[(x_j, a_j)] = 10_000
        u_m[e_by] = 10_000
        u_w[(y_j, b_j)] = 10_000
        u_m[e_ay] = 20_000
        u_w[(y_j, a_j)] = 20_000

        # Clause is falsified iff every negated literal edge AND both core edges are matched
        pio_set: set[Edge] = {e_ax, e_by}
        for var_idx, polarity in cl:
            pio_set.update(lit_edges[(var_idx, not polarity)])

        e_pio = frozenset(pio_set)
        e_sens = frozenset({e_ay})
        groups.append(
            PeerGroup(
                group_id=f"clause_{j}",
                e_pio=e_pio,
                e_sens=e_sens,
                kappa=len(e_pio),
            )
        )

    return PNTSMInstance.create(
        M=m_list,
        W=w_list,
        E=edges,
        U_M=u_m,
        U_W=u_w,
        theta_M={m: 0 for m in m_list},
        theta_W={w: 0 for w in w_list},
        alpha_soft=0,
        alpha_hard=alpha_hard,
        groups=groups,
        w={e: 1 for e in edges},
        W_BP={e: 1 for e in edges},
    )


def build_ce3a_wbp_regimes(w_bp: int) -> PNTSMInstance:
    """CE-3A (2x2 W^BP Regimes):

    - W_BP = 2 => accepts 1 soft BP on {(0,1), (1,0)}, F = 24 - 2 = 22.
    - W_BP = 5 => preserves 0-BP stability on {(0,0), (1,1)}, F = 20.
    """
    edges = ((0, 0), (0, 1), (1, 0), (1, 1))
    u_m = {(0, 0): 100, (0, 1): 80, (1, 0): 100, (1, 1): 100}
    u_w = {(0, 0): 100, (0, 1): 80, (1, 0): 100, (1, 1): 100}
    weights = {(0, 0): 10, (1, 1): 10, (0, 1): 12, (1, 0): 12}
    return PNTSMInstance.create(
        M=(0, 1),
        W=(0, 1),
        E=edges,
        U_M=u_m,
        U_W=u_w,
        theta_M={0: 0, 1: 0},
        theta_W={0: 0, 1: 0},
        alpha_soft=Fraction(1, 2),
        alpha_hard=2,
        w=weights,
        W_BP={e: w_bp for e in edges},
    )


def generate_random_instance(
    seed: int,
    *,
    n_m: int | None = None,
    n_w: int | None = None,
    max_edges: int = 16,
    allow_ties: bool = True,
    with_groups: bool = True,
    with_pb: bool = True,
    disjoint_pio_sens: bool = True,
) -> PNTSMInstance:
    """Generate a deterministic, valid exact-integer PN-TSM instance for fuzz testing.

    When disjoint_pio_sens=True (default), enforces Assumption A3: E_g^pio & E_g^sens = empty.
    """
    rng = random.Random(seed)
    nm = n_m if n_m is not None else rng.randint(2, 5)
    nw = n_w if n_w is not None else rng.randint(2, 5)
    m_ids = tuple(range(nm))
    w_ids = tuple(range(nw))

    all_pairs = [(m, w) for m in m_ids for w in w_ids]
    rng.shuffle(all_pairs)
    target_e = rng.randint(1, min(len(all_pairs), max_edges))
    edges = sorted(all_pairs[:target_e])

    theta_m = {m: rng.randint(0, 3) * 1000 for m in m_ids}
    theta_w = {w: rng.randint(0, 3) * 1000 for w in w_ids}

    val_pool = (
        [0, 1000, 1000, 2000, 3000, 5000]
        if allow_ties
        else [0, 1000, 2000, 3000, 4000, 5000, 6000]
    )
    u_m = {e: theta_m[e[0]] + rng.choice(val_pool) for e in edges}
    u_w = {(e[1], e[0]): theta_w[e[1]] + rng.choice(val_pool) for e in edges}

    alpha_choices = [
        Fraction(0),
        Fraction(1, 4),
        Fraction(1, 2),
        Fraction(1),
        Fraction(3, 2),
        Fraction(2),
    ]
    a1 = rng.choice(alpha_choices)
    a2 = rng.choice(alpha_choices)
    alpha_soft, alpha_hard = (a1, a2) if a1 <= a2 else (a2, a1)

    groups: list[PeerGroup] = []
    if with_groups and len(edges) >= 2:
        n_groups = rng.randint(1, min(3, len(edges)))
        shuffled_sens = list(edges)
        rng.shuffle(shuffled_sens)
        cursor = 0
        for g_idx in range(n_groups):
            rem = len(shuffled_sens) - cursor
            sens_sz = rng.randint(0, min(2, rem))
            e_sens = frozenset(shuffled_sens[cursor : cursor + sens_sz])
            cursor += sens_sz
            pio_pool = sorted(set(edges) - set(e_sens)) if disjoint_pio_sens else edges
            pio_sz = rng.randint(0, min(3, len(pio_pool)))
            e_pio = frozenset(rng.sample(pio_pool, pio_sz)) if pio_sz > 0 else frozenset()
            max_k = max(len(e_pio | e_sens) + 1, 2)
            kappa = rng.randint(0, max_k)
            groups.append(PeerGroup(f"g{g_idx}", e_pio, e_sens, kappa))

    pbs: list[PBConstraint] = []
    if with_pb and edges:
        n_pb = rng.randint(0, 2)
        for p_idx in range(n_pb):
            k_terms = rng.randint(1, min(4, len(edges)))
            chosen_e = rng.sample(edges, k_terms)
            coeffs = {e: rng.choice([-3, -1, 0, 1, 2, 3]) for e in chosen_e}
            pos_sum = sum(v for v in coeffs.values() if v > 0)
            neg_sum = sum(v for v in coeffs.values() if v < 0)
            rhs = rng.randint(neg_sum, pos_sum)
            pbs.append(PBConstraint(f"pb{p_idx}", coeffs, rhs))

    weights = {e: rng.randint(1, 20) for e in edges}
    wbp = {e: rng.randint(1, 10) for e in edges}

    return PNTSMInstance.create(
        M=m_ids,
        W=w_ids,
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
