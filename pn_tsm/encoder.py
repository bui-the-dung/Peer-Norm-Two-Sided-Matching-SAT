"""Six-family WCNF encoder for PN-TSM (OPT and MUS modes, ablation profiles A0-A5)."""

from __future__ import annotations

import time
from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Literal

import pindakaas
from pysat.card import CardEnc
from pysat.formula import IDPool, WCNF

from .hall import HallCut, extract_dm_hall_cuts
from .model import Edge, PBConstraint, PNTSMInstance, Variant
from .totalizer import TotalizerStats, build_bidirectional_totalizer, build_upward_totalizer

Mode = Literal["OPT", "DEC", "MUS"]
GroupKind = Literal["HardStab", "PeerLock", "PBPolicy"]
ExplainGroup = tuple[GroupKind, int | str]
PeerReification = Literal["bitot", "pb_adder"]
AblationProfile = Literal[
    "A0_Naive",
    "A0_Naive_Strat",
    "A1_Prefix",
    "A1_Prefix_Strat",
    "A2_Prefix_BiTot",
    "A3_Prefix_BiTot_RC2Opt",
    "A4_Full_DMHall",
    "A5_Full_DMHall_Capped",
]

ALL_ABLATION_PROFILES: tuple[AblationProfile, ...] = (
    "A0_Naive",
    "A0_Naive_Strat",
    "A1_Prefix",
    "A1_Prefix_Strat",
    "A2_Prefix_BiTot",
    "A3_Prefix_BiTot_RC2Opt",
    "A4_Full_DMHall",
    "A5_Full_DMHall_Capped",
)

_PROFILE_SETTINGS: dict[AblationProfile, dict[str, object]] = {
    "A0_Naive": {
        "use_prefix_order": False,
        "peer_reification": "pb_adder",
        "enable_hall_cuts": False,
        "hall_cap_limit": None,
        "use_rc2_stratified": False,
        "rc2_exhaust": False,
        "rc2_minz": False,
    },
    "A0_Naive_Strat": {
        "use_prefix_order": False,
        "peer_reification": "pb_adder",
        "enable_hall_cuts": False,
        "hall_cap_limit": None,
        "use_rc2_stratified": True,
        "rc2_exhaust": True,
        "rc2_minz": True,
    },
    "A1_Prefix": {
        "use_prefix_order": True,
        "peer_reification": "pb_adder",
        "enable_hall_cuts": False,
        "hall_cap_limit": None,
        "use_rc2_stratified": False,
        "rc2_exhaust": False,
        "rc2_minz": False,
    },
    "A1_Prefix_Strat": {
        "use_prefix_order": True,
        "peer_reification": "pb_adder",
        "enable_hall_cuts": False,
        "hall_cap_limit": None,
        "use_rc2_stratified": True,
        "rc2_exhaust": True,
        "rc2_minz": True,
    },
    "A2_Prefix_BiTot": {
        "use_prefix_order": True,
        "peer_reification": "bitot",
        "enable_hall_cuts": False,
        "hall_cap_limit": None,
        "use_rc2_stratified": False,
        "rc2_exhaust": False,
        "rc2_minz": False,
    },
    "A3_Prefix_BiTot_RC2Opt": {
        "use_prefix_order": True,
        "peer_reification": "bitot",
        "enable_hall_cuts": False,
        "hall_cap_limit": None,
        "use_rc2_stratified": True,
        "rc2_exhaust": True,
        "rc2_minz": True,
    },
    "A4_Full_DMHall": {
        "use_prefix_order": True,
        "peer_reification": "bitot",
        "enable_hall_cuts": True,
        "hall_cap_limit": None,
        "use_rc2_stratified": True,
        "rc2_exhaust": True,
        "rc2_minz": True,
    },
    "A5_Full_DMHall_Capped": {
        "use_prefix_order": True,
        "peer_reification": "bitot",
        "enable_hall_cuts": True,
        "hall_cap_limit": 15,
        "use_rc2_stratified": True,
        "rc2_exhaust": True,
        "rc2_minz": True,
    },
}


@dataclass(frozen=True)
class EncoderConfig:
    """Configuration for the PN-TSM WCNF encoder and ablation profiles A0-A5."""

    variant: Variant = "A"
    ablation_profile: AblationProfile | None = None
    use_prefix_order: bool = True
    peer_reification: PeerReification = "bitot"
    enable_hall_cuts: bool = True
    hall_cap_limit: int | None = None
    pb_threshold: int = 2500
    use_rc2_stratified: bool = False
    rc2_exhaust: bool = False
    rc2_minz: bool = False

    def __post_init__(self) -> None:
        if self.ablation_profile is not None:
            if self.ablation_profile not in _PROFILE_SETTINGS:
                raise ValueError(
                    f"Unknown ablation_profile: {self.ablation_profile!r} "
                    f"(expected one of {ALL_ABLATION_PROFILES})"
                )
            for key, val in _PROFILE_SETTINGS[self.ablation_profile].items():
                object.__setattr__(self, key, val)

        if self.peer_reification not in ("bitot", "pb_adder"):
            raise ValueError(f"Unknown peer_reification: {self.peer_reification!r}")
        if self.enable_hall_cuts and not self.use_prefix_order:
            raise ValueError("DM Hall cuts require use_prefix_order=True")

    @classmethod
    def from_profile(
        cls,
        profile: AblationProfile,
        *,
        variant: Variant = "A",
        pb_threshold: int = 2500,
    ) -> EncoderConfig:
        """Build an EncoderConfig preset from an ablation profile A0-A5."""
        return cls(
            variant=variant,
            ablation_profile=profile,
            pb_threshold=pb_threshold,
        )


@dataclass
class EncodedWCNF:
    """Encoded WCNF formula along with variable maps and structural diagnostics."""

    mode: Mode
    config: EncoderConfig
    wcnf: WCNF
    x_vars: dict[Edge, int]
    p_vars: dict[tuple[int, int], int]
    q_vars: dict[tuple[int, int], int]
    z_vars: dict[Edge, int]
    eta_vars: dict[str, int]
    eta_tilde_vars: dict[str, int]
    group_selector_vars: dict[ExplainGroup, int]
    soft_group_map: dict[int, ExplainGroup]
    e_hard_blk: frozenset[Edge]
    e_soft_blk: frozenset[Edge]
    prefix_aux_count: int = 0
    totalizer_stats: dict[str, TotalizerStats] = field(default_factory=dict)
    hall_cuts_added: list[tuple[str, HallCut]] = field(default_factory=list)
    pb_encoders_used: dict[str, str] = field(default_factory=dict)
    encode_time_s: float = 0.0
    n_vars: int = 0
    n_hard: int = 0
    n_soft: int = 0
    n_literals: int = 0
    n_hall_cuts: int = 0


def _prefix_cut_index(neg_sorted_utilities: list[int], threshold: int) -> int:
    """Return max j in 1..d such that sorted_utilities[j-1] >= threshold in O(log d).

    Accepts a precomputed list of negated descending utilities to avoid per-edge allocations.
    Uses bisect_right to guarantee tie-breaking invariance at the tau boundary (Theorem 1).
    """
    return bisect_right(neg_sorted_utilities, -threshold)


def _normalize_pb_constraint(c: PBConstraint) -> tuple[list[tuple[Edge, int, bool]], int]:
    """Normalize sum(a_e * x_e) <= rhs to non-negative coefficients on literals.

    Negative coefficients a < 0 are rewritten as |a| * (1 - ~x_e), adding |a| to rhs.
    Returns (terms, rhs_norm) where each term is (edge, positive_coeff, is_negated).
    """
    terms: list[tuple[Edge, int, bool]] = []
    rhs_norm = c.rhs
    for e in sorted(c.coeffs.keys()):
        a = c.coeffs[e]
        if a == 0:
            continue
        if a > 0:
            terms.append((e, a, False))
        else:
            pos_a = -a
            terms.append((e, pos_a, True))
            rhs_norm += pos_a
    return terms, rhs_norm


def _encode_peer_reification_pb_adder(
    count_lits: list[int],
    kappa_g: int,
    eta_g: int,
    new_var,
    hard_clauses: list[list[int]],
) -> TotalizerStats:
    """Two-way peer-norm reification via pindakaas ADDER (used by A0_Naive / A1_Prefix).

    Encodes:
        eta_g -> (sum(count_lits) >= kappa_g)
        (-eta_g) -> (sum(count_lits) <= kappa_g - 1)
    Requires 1 <= kappa_g <= len(count_lits) and len(count_lits) >= 2.
    """
    pb_cnf = pindakaas.CNF()
    local_to_global: dict[int, int] = {}
    local_vars: list[pindakaas.Lit] = []

    for g_lit in count_lits:
        lv = pb_cnf.new_var()
        local_vars.append(lv)
        local_to_global[int(lv)] = g_lit

    eta_local = pb_cnf.new_var()
    local_to_global[int(eta_local)] = eta_g

    lin = None
    for lv in local_vars:
        term = 1 * lv
        lin = term if lin is None else lin + term

    assert lin is not None
    pb_cnf.add_encoding((lin >= kappa_g).implied_by(eta_local), encoder=pindakaas.Encoder.ADDER)
    pb_cnf.add_encoding((lin <= kappa_g - 1).implied_by(~eta_local), encoder=pindakaas.Encoder.ADDER)

    aux_count = 0
    clause_count = 0
    for cl in pb_cnf.clauses():
        gcl: list[int] = []
        for lit in cl:
            raw = int(lit)
            lvar = abs(raw)
            gvar = local_to_global.get(lvar)
            if gvar is None:
                gvar = new_var()
                local_to_global[lvar] = gvar
                aux_count += 1
            gcl.append(gvar if raw > 0 else -gvar)
        hard_clauses.append(gcl)
        clause_count += 1

    return TotalizerStats(aux_vars=aux_count, clauses=clause_count)


def _encode_pb_pindakaas(
    c: PBConstraint,
    x_vars: dict[Edge, int],
    new_var,
    hard_clauses: list[list[int]],
    pb_threshold: int,
    selector_var: int | None,
) -> str:
    """Encode normalized PB constraint using pindakaas adaptive encoder selection.

    Uses TOTALIZER when m_PB * B <= pb_threshold, else ADDER.
    In MUS mode (selector_var is not None), guards the constraint with selector_var -> (PB).
    """
    terms, rhs_norm = _normalize_pb_constraint(c)

    if rhs_norm < 0:
        if selector_var is None:
            hard_clauses.append([])
        else:
            hard_clauses.append([-selector_var])
        return "infeasible"

    total_lhs = sum(a for _, a, _ in terms)
    if total_lhs <= rhs_norm:
        return "trivial"

    m_pb = len(terms)
    product = m_pb * rhs_norm
    if product <= pb_threshold:
        encoder = pindakaas.Encoder.TOTALIZER
        enc_name = "totalizer"
    else:
        encoder = pindakaas.Encoder.ADDER
        enc_name = "adder"

    pb_cnf = pindakaas.CNF()
    local_to_global: dict[int, int] = {}
    edge_to_local: dict[Edge, pindakaas.Lit] = {}

    for e, _, _ in terms:
        if e not in edge_to_local:
            lv = pb_cnf.new_var()
            edge_to_local[e] = lv
            local_to_global[int(lv)] = x_vars[e]

    s_local: pindakaas.Lit | None = None
    if selector_var is not None:
        s_local = pb_cnf.new_var()
        local_to_global[int(s_local)] = selector_var

    # Always wrap via coeff * lit so single-term coeff=1 constraints produce a LinExp
    lin = None
    for e, coeff, is_neg in terms:
        lit = ~edge_to_local[e] if is_neg else edge_to_local[e]
        term = coeff * lit
        lin = term if lin is None else lin + term

    assert lin is not None
    con = lin <= rhs_norm
    if s_local is not None:
        con = con.implied_by(s_local)

    try:
        pb_cnf.add_encoding(con, encoder=encoder)
    except pindakaas.Unsatisfiable:
        if selector_var is None:
            hard_clauses.append([])
        else:
            hard_clauses.append([-selector_var])
        return f"{enc_name}-unsat"

    # Translate local pindakaas literals to global IDPool variables
    for cl in pb_cnf.clauses():
        gcl: list[int] = []
        for lit in cl:
            raw = int(lit)
            lvar = abs(raw)
            gvar = local_to_global.get(lvar)
            if gvar is None:
                gvar = new_var()
                local_to_global[lvar] = gvar
            gcl.append(gvar if raw > 0 else -gvar)
        hard_clauses.append(gcl)

    return enc_name


def _encode(instance: PNTSMInstance, config: EncoderConfig, mode: Mode) -> EncodedWCNF:
    t_start = time.perf_counter()

    pool = IDPool()
    hard_clauses: list[list[int]] = []
    soft_clauses: list[tuple[list[int], int]] = []

    def new_var() -> int:
        return pool.id(("aux", pool.top + 1))

    # Decision variables x_e for e in E
    x_vars: dict[Edge, int] = {e: pool.id(("x", e)) for e in sorted(instance.E)}

    # ------------------------------------------------------------------
    # Family 1: Prefix-Order + Free AMO (Lemma 1) OR CardEnc AMO (A0)
    # ------------------------------------------------------------------
    p_vars: dict[tuple[int, int], int] = {}
    q_vars: dict[tuple[int, int], int] = {}
    prefix_aux_count = 0

    if config.use_prefix_order:
        for m in instance.M:
            nbrs = instance.neighbors_M(m)
            dm = len(nbrs)
            if dm == 0:
                continue
            p_vars[(m, 1)] = x_vars[(m, nbrs[0])]
            for j in range(2, dm + 1):
                xj = x_vars[(m, nbrs[j - 1])]
                pj_prev = p_vars[(m, j - 1)]
                pj = pool.id(("p", m, j))
                p_vars[(m, j)] = pj
                prefix_aux_count += 1
                # (1a) (-x_j v p_j)
                hard_clauses.append([-xj, pj])
                # (1b) (-p_{j-1} v p_j)
                hard_clauses.append([-pj_prev, pj])
                # (1c) (-p_j v p_{j-1} v x_j)
                hard_clauses.append([-pj, pj_prev, xj])
                # (1d) (-x_j v -p_{j-1})  [Free AMO]
                hard_clauses.append([-xj, -pj_prev])

        for w in instance.W:
            nbrs = instance.neighbors_W(w)
            dw = len(nbrs)
            if dw == 0:
                continue
            q_vars[(w, 1)] = x_vars[(nbrs[0], w)]
            for ell in range(2, dw + 1):
                xl = x_vars[(nbrs[ell - 1], w)]
                ql_prev = q_vars[(w, ell - 1)]
                ql = pool.id(("q", w, ell))
                q_vars[(w, ell)] = ql
                prefix_aux_count += 1
                # (1a) (-x_l v q_l)
                hard_clauses.append([-xl, ql])
                # (1b) (-q_{l-1} v q_l)
                hard_clauses.append([-ql_prev, ql])
                # (1c) (-q_l v q_{l-1} v x_l)
                hard_clauses.append([-ql, ql_prev, xl])
                # (1d) (-x_l v -q_{l-1})  [Free AMO]
                hard_clauses.append([-xl, -ql_prev])
    else:
        # A0_Naive: CardEnc.atmost(..., bound=1) for AMO without prefix variables
        for m in instance.M:
            nbrs = instance.neighbors_M(m)
            if len(nbrs) >= 2:
                amo = CardEnc.atmost(
                    lits=[x_vars[(m, w)] for w in nbrs],
                    bound=1,
                    vpool=pool,
                )
                hard_clauses.extend(amo.clauses)
        for w in instance.W:
            nbrs = instance.neighbors_W(w)
            if len(nbrs) >= 2:
                amo = CardEnc.atmost(
                    lits=[x_vars[(m, w)] for m in nbrs],
                    bound=1,
                    vpool=pool,
                )
                hard_clauses.extend(amo.clauses)

    # ------------------------------------------------------------------
    # Family 3: Endogenous Peer-Norm Two-Way Reification (Lemma 2)
    #   (Allocated before Family 2/4 so eta_eff is available.)
    # ------------------------------------------------------------------
    eta_vars: dict[str, int] = {}
    eta_tilde_vars: dict[str, int] = {}
    eta_eff_vars: dict[str, int] = {}
    group_selector_vars: dict[ExplainGroup, int] = {}
    totalizer_stats: dict[str, TotalizerStats] = {}

    for g in instance.groups:
        gid = g.group_id
        eta_g = pool.id(("eta", gid))
        eta_vars[gid] = eta_g

        if mode == "MUS":
            eta_t = pool.id(("eta_tilde", gid))
            s_peer = pool.id(("s_peer", gid))
            eta_tilde_vars[gid] = eta_t
            group_selector_vars[("PeerLock", gid)] = s_peer
            # Tseitin reactivation (17): eta_tilde <-> (eta_g v -s_PeerLock(g))
            hard_clauses.append([-eta_g, eta_t])
            hard_clauses.append([s_peer, eta_t])
            hard_clauses.append([-eta_t, eta_g, -s_peer])
            eta_eff_g = eta_t
        else:
            eta_eff_g = eta_g

        eta_eff_vars[gid] = eta_eff_g

        # (3a) Admissibility: for e in E_g^sens: (-x_e v eta_eff_g)
        for e in sorted(g.e_sens):
            hard_clauses.append([-x_vars[e], eta_eff_g])

        # Exact two-way reification of eta_g <-> (sum_{e in E_g^count} x_e >= kappa_g)
        count_edges = sorted(g.count_edges(config.variant))
        n_g = len(count_edges)
        kappa_g = g.kappa

        if kappa_g == 0:
            hard_clauses.append([eta_g])
            totalizer_stats[gid] = TotalizerStats(0, 1)
        elif kappa_g > n_g:
            hard_clauses.append([-eta_g])
            totalizer_stats[gid] = TotalizerStats(0, 1)
        elif n_g == 1 and kappa_g == 1:
            x1 = x_vars[count_edges[0]]
            hard_clauses.append([-eta_g, x1])
            hard_clauses.append([eta_g, -x1])
            totalizer_stats[gid] = TotalizerStats(0, 2)
        else:
            lits = [x_vars[e] for e in count_edges]
            if config.peer_reification == "bitot":
                root, tstats = build_bidirectional_totalizer(lits, kappa_g, new_var, hard_clauses)
                # (3c) Root equivalence: (-eta_g v o_{r_g, kappa_g}) and (eta_g v -o_{r_g, kappa_g})
                rk = root[kappa_g - 1]
                hard_clauses.append([-eta_g, rk])
                hard_clauses.append([eta_g, -rk])
                tstats.clauses += 2
                totalizer_stats[gid] = tstats
            else:
                tstats = _encode_peer_reification_pb_adder(
                    lits, kappa_g, eta_g, new_var, hard_clauses
                )
                totalizer_stats[gid] = tstats

    # ------------------------------------------------------------------
    # Family 2: Guarded Two-Tier tau-Margin Semi-Order Stability
    # ------------------------------------------------------------------
    # Precompute negated sorted utility arrays ONCE for O(log d) binary search
    neg_sorted_um: dict[int, list[int]] = {
        m: [-instance.U_M[(m, w)] for w in instance.neighbors_M(m)]
        for m in instance.M
    }
    neg_sorted_uw: dict[int, list[int]] = {
        w: [-instance.U_W[(w, m)] for m in instance.neighbors_W(w)]
        for w in instance.W
    }

    e_hard_blk_set: set[Edge] = set()
    e_soft_blk_set: set[Edge] = set()
    for e in sorted(instance.E):
        m, w = e
        if (
            instance.U_M[e] - instance.theta_M[m] > instance.tau_hard_M[m]
            and instance.U_W[(w, m)] - instance.theta_W[w] > instance.tau_hard_W[w]
        ):
            e_hard_blk_set.add(e)
        if (
            instance.U_M[e] - instance.theta_M[m] > instance.tau_soft_M[m]
            and instance.U_W[(w, m)] - instance.theta_W[w] > instance.tau_soft_W[w]
        ):
            e_soft_blk_set.add(e)

    e_hard_blk = frozenset(e_hard_blk_set)
    e_soft_blk = frozenset(e_soft_blk_set)

    # O(|E|) HardStab selector allocation in MUS mode
    if mode == "MUS":
        active_m = {e[0] for e in e_hard_blk}
        for m in instance.M:
            if m in active_m:
                group_selector_vars[("HardStab", m)] = pool.id(("s_hard_stab", m))

    # (2a) Tier-1 Hard stability
    for e in sorted(e_hard_blk):
        m, w = e
        k_hard = _prefix_cut_index(neg_sorted_um[m], instance.U_M[e] - instance.tau_hard_M[m])
        l_hard = _prefix_cut_index(neg_sorted_uw[w], instance.U_W[(w, m)] - instance.tau_hard_W[w])
        cl: list[int] = []
        gid = instance.gamma[e]
        if gid is not None:
            cl.append(-eta_eff_vars[gid])
        if config.use_prefix_order:
            cl.append(p_vars[(m, k_hard)])
            cl.append(q_vars[(w, l_hard)])
        else:
            nbrs_m = instance.neighbors_M(m)
            nbrs_w = instance.neighbors_W(w)
            cl.extend(x_vars[(m, w2)] for w2 in nbrs_m[:k_hard])
            cl.extend(x_vars[(m2, w)] for m2 in nbrs_w[:l_hard] if m2 != m)
        if mode == "MUS":
            cl.append(-group_selector_vars[("HardStab", m)])
        hard_clauses.append(cl)

    # (2b) Tier-2 Soft stability (OPT mode only)
    z_vars: dict[Edge, int] = {}
    if mode == "OPT":
        for e in sorted(e_soft_blk):
            m, w = e
            k_soft = _prefix_cut_index(neg_sorted_um[m], instance.U_M[e] - instance.tau_soft_M[m])
            l_soft = _prefix_cut_index(neg_sorted_uw[w], instance.U_W[(w, m)] - instance.tau_soft_W[w])
            ze = pool.id(("z", e))
            z_vars[e] = ze
            cl = []
            gid = instance.gamma[e]
            if gid is not None:
                cl.append(-eta_eff_vars[gid])
            if config.use_prefix_order:
                cl.append(p_vars[(m, k_soft)])
                cl.append(q_vars[(w, l_soft)])
            else:
                nbrs_m = instance.neighbors_M(m)
                nbrs_w = instance.neighbors_W(w)
                cl.extend(x_vars[(m, w2)] for w2 in nbrs_m[:k_soft])
                cl.extend(x_vars[(m2, w)] for m2 in nbrs_w[:l_soft] if m2 != m)
            cl.append(ze)
            hard_clauses.append(cl)

    # ------------------------------------------------------------------
    # Family 4: Conditional Dulmage-Mendelsohn Hall Cuts & Adaptive PB
    # ------------------------------------------------------------------
    hall_cuts_added: list[tuple[str, HallCut]] = []
    if config.enable_hall_cuts:
        for g in instance.groups:
            if not g.e_sens:
                continue
            gid = g.group_id
            eta_eff_g = eta_eff_vars[gid]
            locked_edges = instance.E - g.e_sens
            w_cut, m_cut = extract_dm_hall_cuts(instance.M, instance.W, locked_edges)

            if w_cut is not None:
                l_hall = [
                    q_vars[(w, len(instance.neighbors_W(w)))]
                    for w in sorted(w_cut.deficient_set)
                    if len(instance.neighbors_W(w)) >= 1
                ]
                if len(l_hall) > w_cut.cap and (
                    config.hall_cap_limit is None or w_cut.cap <= config.hall_cap_limit
                ):
                    root, _ = build_upward_totalizer(l_hall, w_cut.cap + 1, new_var, hard_clauses)
                    hard_clauses.append([eta_eff_g, -root[w_cut.cap]])
                    hall_cuts_added.append((gid, w_cut))

            if m_cut is not None:
                l_hall = [
                    p_vars[(m, len(instance.neighbors_M(m)))]
                    for m in sorted(m_cut.deficient_set)
                    if len(instance.neighbors_M(m)) >= 1
                ]
                if len(l_hall) > m_cut.cap and (
                    config.hall_cap_limit is None or m_cut.cap <= config.hall_cap_limit
                ):
                    root, _ = build_upward_totalizer(l_hall, m_cut.cap + 1, new_var, hard_clauses)
                    hard_clauses.append([eta_eff_g, -root[m_cut.cap]])
                    hall_cuts_added.append((gid, m_cut))

    pb_encoders_used: dict[str, str] = {}
    for c in instance.pb_constraints:
        sel_var: int | None = None
        if mode == "MUS":
            sel_var = pool.id(("s_pb", c.constraint_id))
            group_selector_vars[("PBPolicy", c.constraint_id)] = sel_var
        enc_name = _encode_pb_pindakaas(
            c, x_vars, new_var, hard_clauses, config.pb_threshold, sel_var
        )
        pb_encoders_used[c.constraint_id] = enc_name

    # ------------------------------------------------------------------
    # Family 5 (OPT) & Family 6 (MUS) Soft Clauses (none in DEC mode)
    # ------------------------------------------------------------------
    soft_group_map: dict[int, ExplainGroup] = {}
    if mode == "OPT":
        for e in sorted(instance.E):
            soft_clauses.append(([x_vars[e]], instance.w[e]))
        for e in sorted(e_soft_blk):
            soft_clauses.append(([-z_vars[e]], instance.W_BP[e]))
    elif mode == "MUS":
        for idx, (grp_key, s_var) in enumerate(group_selector_vars.items(), start=1):
            soft_clauses.append(([s_var], 1))
            soft_group_map[idx] = grp_key

    # Assemble WCNF (ensuring wcnf.nv covers every allocated variable)
    wcnf = WCNF()
    wcnf.nv = pool.top
    for cl in hard_clauses:
        wcnf.append(cl)
    for cl, wt in soft_clauses:
        wcnf.append(cl, weight=wt)

    n_vars = wcnf.nv
    n_hard = len(wcnf.hard)
    n_soft = len(wcnf.soft)
    n_literals = sum(len(cl) for cl in wcnf.hard) + sum(len(cl) for cl in wcnf.soft)
    encode_time_s = time.perf_counter() - t_start

    return EncodedWCNF(
        mode=mode,
        config=config,
        wcnf=wcnf,
        x_vars=x_vars,
        p_vars=p_vars,
        q_vars=q_vars,
        z_vars=z_vars,
        eta_vars=eta_vars,
        eta_tilde_vars=eta_tilde_vars,
        group_selector_vars=group_selector_vars,
        soft_group_map=soft_group_map,
        e_hard_blk=e_hard_blk,
        e_soft_blk=e_soft_blk,
        prefix_aux_count=prefix_aux_count,
        totalizer_stats=totalizer_stats,
        hall_cuts_added=hall_cuts_added,
        pb_encoders_used=pb_encoders_used,
        encode_time_s=encode_time_s,
        n_vars=n_vars,
        n_hard=n_hard,
        n_soft=n_soft,
        n_literals=n_literals,
        n_hall_cuts=len(hall_cuts_added),
    )


def encode_opt(instance: PNTSMInstance, config: EncoderConfig | None = None) -> EncodedWCNF:
    """Encode a PN-TSM instance into a Weighted Partial MaxSAT WCNF (Families 1-5)."""
    return _encode(instance, config or EncoderConfig(), mode="OPT")


def encode_dec(instance: PNTSMInstance, config: EncoderConfig | None = None) -> EncodedWCNF:
    """Encode a PN-TSM feasibility decision instance (hard Families 1, 2a, 3, 4 only)."""
    return _encode(instance, config or EncoderConfig(), mode="DEC")


def encode_mus(instance: PNTSMInstance, config: EncoderConfig | None = None) -> EncodedWCNF:
    """Encode a PN-TSM instance into a group-MUSX WCNF with semantic reactivation (Family 6)."""
    return _encode(instance, config or EncoderConfig(), mode="MUS")
