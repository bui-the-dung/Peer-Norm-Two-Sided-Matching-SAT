"""Heuristic baseline solvers: Best-of-20 RTB-GS, PeerRepair-LS, and TBLS."""

from __future__ import annotations

import random
import time
from collections import deque

from ..model import Edge, PNTSMInstance, Variant
from ..verifier import (
    compute_admissible_edges,
    compute_blocking_pairs,
    compute_objective,
    compute_true_g,
    verify_solution,
)
from . import BaselineResult


def _gale_shapley_rtb(
    instance: PNTSMInstance,
    allowed_edges: frozenset[Edge],
    proposer: str,
    rng: random.Random,
) -> frozenset[Edge]:
    """Single randomized tie-breaking Gale-Shapley run on allowed_edges."""
    adj_m: dict[int, list[int]] = {m: [] for m in instance.M}
    adj_w: dict[int, list[int]] = {w: [] for w in instance.W}
    for m, w in allowed_edges:
        adj_m[m].append(w)
        adj_w[w].append(m)

    # Random tie-break keys inside equal-utility buckets
    m_pref: dict[int, list[int]] = {
        m: sorted(ws, key=lambda w: (-instance.U_M[(m, w)], rng.random()))
        for m, ws in adj_m.items()
    }
    w_pref: dict[int, list[int]] = {
        w: sorted(ms, key=lambda m: (-instance.U_W[(w, m)], rng.random()))
        for w, ms in adj_w.items()
    }

    if proposer == "M":
        w_rank = {w: {m: i for i, m in enumerate(ms)} for w, ms in w_pref.items()}
        next_idx = {m: 0 for m in instance.M}
        match_w: dict[int, int] = {}
        free = deque(m for m in instance.M if m_pref[m])
        while free:
            m = free.popleft()
            if next_idx[m] >= len(m_pref[m]):
                continue
            w = m_pref[m][next_idx[m]]
            next_idx[m] += 1
            if w not in match_w:
                match_w[w] = m
            else:
                cur = match_w[w]
                if w_rank[w][m] < w_rank[w][cur]:
                    match_w[w] = m
                    if next_idx[cur] < len(m_pref[cur]):
                        free.append(cur)
                elif next_idx[m] < len(m_pref[m]):
                    free.append(m)
        return frozenset((m, w) for w, m in match_w.items())

    # proposer == "W"
    m_rank = {m: {w: i for i, w in enumerate(ws)} for m, ws in m_pref.items()}
    next_idx_w = {w: 0 for w in instance.W}
    match_m: dict[int, int] = {}
    free_w = deque(w for w in instance.W if w_pref[w])
    while free_w:
        w = free_w.popleft()
        if next_idx_w[w] >= len(w_pref[w]):
            continue
        m = w_pref[w][next_idx_w[w]]
        next_idx_w[w] += 1
        if m not in match_m:
            match_m[m] = w
        else:
            cur = match_m[m]
            if m_rank[m][w] < m_rank[m][cur]:
                match_m[m] = w
                if next_idx_w[cur] < len(w_pref[cur]):
                    free_w.append(cur)
            elif next_idx_w[w] < len(w_pref[w]):
                free_w.append(w)
    return frozenset((m, w) for m, w in match_m.items())


def _violation_count(
    instance: PNTSMInstance,
    mu: frozenset[Edge],
    variant: Variant,
) -> tuple[int, int, int, int]:
    """Return (total_violation, inadmiss_count, hard_bp_count, pb_excess)."""
    true_g = compute_true_g(instance, mu, variant)
    adm = compute_admissible_edges(instance, mu, variant, true_g=true_g)
    inadm = len(mu - adm)
    hard_bps = compute_blocking_pairs(instance, mu, variant, tier="hard", adm_edges=adm)
    pb_exc = 0
    for c in instance.pb_constraints:
        lhs = sum(a for e, a in c.coeffs.items() if e in mu)
        if lhs > c.rhs:
            pb_exc += lhs - c.rhs
    return (inadm + len(hard_bps) + pb_exc, inadm, len(hard_bps), pb_exc)


def _apply_edge(mu: frozenset[Edge], edge: Edge) -> frozenset[Edge]:
    """Insert edge (m, w), removing any conflicting edges incident to m or w."""
    m, w = edge
    nxt = {e for e in mu if e[0] != m and e[1] != w}
    nxt.add(edge)
    return frozenset(nxt)


def solve_rtb_gs(
    instance: PNTSMInstance,
    *,
    variant: Variant = "A",
    n_trials: int = 20,
    seed: int = 42,
) -> BaselineResult:
    """Best-of-20 Randomized Tie-Breaking Gale-Shapley (10 M-prop + 10 W-prop)."""
    t0 = time.perf_counter()
    rng = random.Random(seed)
    half = max(1, n_trials // 2)

    best_mu: frozenset[Edge] | None = None
    best_obj: int | None = None
    best_eta: dict[str, bool] | None = None

    for trial in range(n_trials):
        proposer = "M" if trial < half else "W"
        for allowed in (instance.e_core, instance.E):
            mu = _gale_shapley_rtb(instance, allowed, proposer, rng)
            # One fixed-point re-run on E_adm(mu)
            adm = compute_admissible_edges(instance, mu, variant)
            if adm != allowed:
                mu2 = _gale_shapley_rtb(instance, adm, proposer, rng)
                candidates = (mu, mu2)
            else:
                candidates = (mu,)

            for cand in candidates:
                rep = verify_solution(instance, cand, variant=variant)
                if rep.ok and (best_obj is None or rep.true_objective > best_obj):
                    best_obj = rep.true_objective
                    best_mu = cand
                    best_eta = rep.true_g

    elapsed = time.perf_counter() - t0
    if best_mu is None:
        return BaselineResult(
            solver_name="RTB-GS",
            task="OPT",
            status="UNSAT",  # heuristic failed to find a feasible solution
            matching=None,
            reported_eta=None,
            reported_z=None,
            objective=None,
            encode_time_s=0.0,
            solve_time_s=elapsed,
            total_time_s=elapsed,
            verified_ok=True,
        )

    rep_final = verify_solution(instance, best_mu, variant=variant)
    return BaselineResult(
        solver_name="RTB-GS",
        task="OPT",
        status="SAT",
        matching=best_mu,
        reported_eta=best_eta,
        reported_z=None,
        objective=best_obj,
        encode_time_s=0.0,
        solve_time_s=elapsed,
        total_time_s=elapsed,
        verified_ok=rep_final.ok,
        error_msg=None if rep_final.ok else "; ".join(rep_final.errors),
    )


def solve_peer_repair_ls(
    instance: PNTSMInstance,
    *,
    variant: Variant = "A",
    timeout_s: float = 5.0,
    n_restarts: int = 20,
    seed: int = 42,
) -> BaselineResult:
    """Multi-start Local Search repairing peer-norm admissibility, hard BPs, and PB violations."""
    t0 = time.perf_counter()
    deadline = t0 + timeout_s
    rng = random.Random(seed)
    edges_list = sorted(instance.E)

    best_mu: frozenset[Edge] | None = None
    best_obj: int | None = None
    best_eta: dict[str, bool] | None = None

    for restart in range(n_restarts):
        if time.perf_counter() >= deadline:
            break
        proposer = "M" if restart % 2 == 0 else "W"
        if restart < 4:
            mu = _gale_shapley_rtb(instance, instance.e_core, proposer, rng)
        elif restart < 8:
            mu = _gale_shapley_rtb(instance, instance.E, proposer, rng)
        else:
            shuffled = list(edges_list)
            rng.shuffle(shuffled)
            used_m: set[int] = set()
            used_w: set[int] = set()
            init_e: list[Edge] = []
            for m, w in shuffled:
                if m not in used_m and w not in used_w and rng.random() < 0.7:
                    used_m.add(m)
                    used_w.add(w)
                    init_e.append((m, w))
            mu = frozenset(init_e)

        max_steps = max(40, min(160, 4 * len(edges_list)))
        for _ in range(max_steps):
            if time.perf_counter() >= deadline:
                break
            true_g = compute_true_g(instance, mu, variant)
            adm = compute_admissible_edges(instance, mu, variant, true_g=true_g)
            inadm_edges = sorted(mu - adm)
            hard_bps = sorted(compute_blocking_pairs(instance, mu, variant, tier="hard", adm_edges=adm))
            pb_bad = [
                c for c in instance.pb_constraints if sum(a for e, a in c.coeffs.items() if e in mu) > c.rhs
            ]

            if not inadm_edges and not hard_bps and not pb_bad:
                soft_bps = compute_blocking_pairs(instance, mu, variant, tier="soft", adm_edges=adm)
                obj = compute_objective(instance, mu, soft_bps)
                if best_obj is None or obj > best_obj:
                    best_obj = obj
                    best_mu = mu
                    best_eta = true_g
                # Try one improving soft-BP / high-weight neighbor
                candidates: list[frozenset[Edge]] = []
                for e in sorted(soft_bps)[:8]:
                    candidates.append(_apply_edge(mu, e))
                if edges_list:
                    for e in rng.sample(edges_list, min(6, len(edges_list))):
                        candidates.append(_apply_edge(mu, e))
                improved = False
                for cand in candidates:
                    rep_c = verify_solution(instance, cand, variant=variant)
                    if rep_c.ok and rep_c.true_objective > obj:
                        mu = cand
                        improved = True
                        break
                if not improved:
                    break
                continue

            # Generate repair moves
            moves: list[frozenset[Edge]] = []
            for e in inadm_edges:
                moves.append(mu - {e})
                # Also try activating the owning group's pioneer edges
                gid = instance.gamma[e]
                if gid is not None:
                    grp = instance.group_by_id(gid)
                    for pe in sorted(grp.count_edges(variant)):
                        if pe not in mu:
                            moves.append(_apply_edge(mu, pe))
            for e in hard_bps[:12]:
                moves.append(_apply_edge(mu, e))
            for c in pb_bad:
                for e, a in c.coeffs.items():
                    if a > 0 and e in mu:
                        moves.append(mu - {e})
                    elif a < 0 and e not in mu:
                        moves.append(_apply_edge(mu, e))

            if not moves:
                break

            cur_v = _violation_count(instance, mu, variant)[0]
            scored = [(_violation_count(instance, mv, variant)[0], rng.random(), mv) for mv in moves]
            scored.sort(key=lambda t: (t[0], t[1]))
            best_v, _, best_mv = scored[0]
            if best_v < cur_v or rng.random() < 0.25:
                mu = best_mv
            else:
                mu = rng.choice(moves)

    elapsed = time.perf_counter() - t0
    if best_mu is None:
        return BaselineResult(
            solver_name="PeerRepair-LS",
            task="OPT",
            status="UNSAT",
            matching=None,
            reported_eta=None,
            reported_z=None,
            objective=None,
            encode_time_s=0.0,
            solve_time_s=elapsed,
            total_time_s=elapsed,
            verified_ok=True,
        )

    rep_final = verify_solution(instance, best_mu, variant=variant)
    return BaselineResult(
        solver_name="PeerRepair-LS",
        task="OPT",
        status="SAT",
        matching=best_mu,
        reported_eta=best_eta,
        reported_z=None,
        objective=best_obj,
        encode_time_s=0.0,
        solve_time_s=elapsed,
        total_time_s=elapsed,
        verified_ok=rep_final.ok,
        error_msg=None if rep_final.ok else "; ".join(rep_final.errors),
    )


def solve_tbls(
    instance: PNTSMInstance,
    *,
    variant: Variant = "A",
    timeout_s: float = 5.0,
    n_restarts: int = 20,
    seed: int = 42,
) -> BaselineResult:
    """Blocking-pair-guided Tie-Breaking Local Search (Qiu 2024 style) adapted for PN-TSM."""
    t0 = time.perf_counter()
    deadline = t0 + timeout_s
    rng = random.Random(seed)
    edges_list = sorted(instance.E)

    best_mu: frozenset[Edge] | None = None
    best_obj: int | None = None
    best_eta: dict[str, bool] | None = None

    for restart in range(n_restarts):
        if time.perf_counter() >= deadline:
            break
        proposer = "M" if restart % 2 == 0 else "W"
        base_set = instance.e_core if restart % 3 != 2 else instance.E
        mu = _gale_shapley_rtb(instance, base_set, proposer, rng)
        tabu: deque[Edge] = deque(maxlen=max(4, len(edges_list) // 4))

        max_steps = max(40, min(160, 4 * len(edges_list)))
        for _ in range(max_steps):
            if time.perf_counter() >= deadline:
                break
            true_g = compute_true_g(instance, mu, variant)
            adm = compute_admissible_edges(instance, mu, variant, true_g=true_g)
            inadm = sorted(mu - adm)
            hard_bps = sorted(compute_blocking_pairs(instance, mu, variant, tier="hard", adm_edges=adm))
            soft_bps = sorted(compute_blocking_pairs(instance, mu, variant, tier="soft", adm_edges=adm))
            pb_bad = [
                c for c in instance.pb_constraints if sum(a for e, a in c.coeffs.items() if e in mu) > c.rhs
            ]

            if not inadm and not hard_bps and not pb_bad:
                obj = compute_objective(instance, mu, frozenset(soft_bps))
                if best_obj is None or obj > best_obj:
                    best_obj = obj
                    best_mu = mu
                    best_eta = true_g

                # Guided move on soft blocking pairs (preferring non-tabu)
                pool = [e for e in soft_bps if e not in tabu] or soft_bps
                if not pool:
                    break
                chosen_e = rng.choice(pool)
                mu = _apply_edge(mu, chosen_e)
                tabu.append(chosen_e)
                continue

            # Repair hard/inadm/pb violations guided by blocking pairs
            candidates: list[tuple[Edge | None, frozenset[Edge]]] = []
            for e in hard_bps[:12]:
                if e not in tabu:
                    candidates.append((e, _apply_edge(mu, e)))
            for e in inadm:
                candidates.append((e, mu - {e}))
            for c in pb_bad:
                for e, a in c.coeffs.items():
                    if a > 0 and e in mu:
                        candidates.append((e, mu - {e}))
                    elif a < 0 and e not in mu:
                        candidates.append((e, _apply_edge(mu, e)))

            if not candidates and hard_bps:
                e = rng.choice(hard_bps)
                candidates.append((e, _apply_edge(mu, e)))
            if not candidates:
                break

            scored = [
                (_violation_count(instance, nxt, variant)[0], rng.random(), mv_e, nxt)
                for mv_e, nxt in candidates
            ]
            scored.sort(key=lambda t: (t[0], t[1]))
            _, _, mv_e, nxt = scored[0]
            mu = nxt
            if mv_e is not None:
                tabu.append(mv_e)

    elapsed = time.perf_counter() - t0
    if best_mu is None:
        return BaselineResult(
            solver_name="TBLS",
            task="OPT",
            status="UNSAT",
            matching=None,
            reported_eta=None,
            reported_z=None,
            objective=None,
            encode_time_s=0.0,
            solve_time_s=elapsed,
            total_time_s=elapsed,
            verified_ok=True,
        )

    rep_final = verify_solution(instance, best_mu, variant=variant)
    return BaselineResult(
        solver_name="TBLS",
        task="OPT",
        status="SAT",
        matching=best_mu,
        reported_eta=best_eta,
        reported_z=None,
        objective=best_obj,
        encode_time_s=0.0,
        solve_time_s=elapsed,
        total_time_s=elapsed,
        verified_ok=rep_final.ok,
        error_msg=None if rep_final.ok else "; ".join(rep_final.errors),
    )
