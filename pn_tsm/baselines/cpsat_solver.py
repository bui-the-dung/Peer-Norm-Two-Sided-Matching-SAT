"""Exact single-threaded OR-Tools CP-SAT baseline and independent MUSX verifier."""

from __future__ import annotations

import time
from bisect import bisect_right
from multiprocessing.connection import Connection
from typing import Iterable

from ortools.sat.python import cp_model

from ..encoder import ExplainGroup
from ..model import Edge, PNTSMInstance, Variant
from ..verifier import verify_relaxed_witness, verify_solution
from . import BaselineResult, MUSVerificationResult, TaskMode
from ._spawn_runner import run_baseline_in_spawn


def _prefix_cut(neg_sorted_utils: list[int], threshold: int) -> int:
    return bisect_right(neg_sorted_utils, -threshold)


def _build_cp_model(
    instance: PNTSMInstance,
    variant: Variant,
    mode: TaskMode,
) -> tuple[
    cp_model.CpModel,
    dict[Edge, cp_model.IntVar],
    dict[str, cp_model.IntVar],
    dict[Edge, cp_model.IntVar],
]:
    model = cp_model.CpModel()
    edges = sorted(instance.E)

    neg_um = {m: [-instance.U_M[(m, w)] for w in instance.neighbors_M(m)] for m in instance.M}
    neg_uw = {w: [-instance.U_W[(w, m)] for m in instance.neighbors_W(w)] for w in instance.W}

    x: dict[Edge, cp_model.IntVar] = {e: model.NewBoolVar(f"x_{e[0]}_{e[1]}") for e in edges}
    eta: dict[str, cp_model.IntVar] = {
        g.group_id: model.NewBoolVar(f"eta_{g.group_id}") for g in instance.groups
    }

    p: dict[tuple[int, int], cp_model.IntVar] = {}
    for m in instance.M:
        nbrs = instance.neighbors_M(m)
        if not nbrs:
            continue
        if len(nbrs) >= 2:
            model.AddAtMostOne(x[(m, w)] for w in nbrs)
        p[(m, 1)] = x[(m, nbrs[0])]
        for j in range(2, len(nbrs) + 1):
            pv = model.NewBoolVar(f"p_{m}_{j}")
            p[(m, j)] = pv
            model.Add(pv == p[(m, j - 1)] + x[(m, nbrs[j - 1])])

    q: dict[tuple[int, int], cp_model.IntVar] = {}
    for w in instance.W:
        nbrs = instance.neighbors_W(w)
        if not nbrs:
            continue
        if len(nbrs) >= 2:
            model.AddAtMostOne(x[(m, w)] for m in nbrs)
        q[(w, 1)] = x[(nbrs[0], w)]
        for ell in range(2, len(nbrs) + 1):
            qv = model.NewBoolVar(f"q_{w}_{ell}")
            q[(w, ell)] = qv
            model.Add(qv == q[(w, ell - 1)] + x[(nbrs[ell - 1], w)])

    for g in instance.groups:
        eg = eta[g.group_id]
        for e in sorted(g.e_sens):
            model.AddImplication(x[e], eg)

        count_edges = sorted(g.count_edges(variant))
        n_g = len(count_edges)
        k_g = g.kappa
        if k_g == 0:
            model.Add(eg == 1)
        elif k_g > n_g:
            model.Add(eg == 0)
        else:
            cnt_sum = sum(x[e] for e in count_edges)
            model.Add(cnt_sum >= k_g).OnlyEnforceIf(eg)
            model.Add(cnt_sum <= k_g - 1).OnlyEnforceIf(eg.Not())

    for e in edges:
        m, w = e
        if (
            instance.U_M[e] - instance.theta_M[m] > instance.tau_hard_M[m]
            and instance.U_W[(w, m)] - instance.theta_W[w] > instance.tau_hard_W[w]
        ):
            kh = _prefix_cut(neg_um[m], instance.U_M[e] - instance.tau_hard_M[m])
            lh = _prefix_cut(neg_uw[w], instance.U_W[(w, m)] - instance.tau_hard_W[w])
            lits = [p[(m, kh)], q[(w, lh)]]
            gid = instance.gamma[e]
            if gid is not None:
                lits.append(eta[gid].Not())
            model.AddBoolOr(lits)

    z: dict[Edge, cp_model.IntVar] = {}
    if mode == "OPT":
        for e in edges:
            m, w = e
            if (
                instance.U_M[e] - instance.theta_M[m] > instance.tau_soft_M[m]
                and instance.U_W[(w, m)] - instance.theta_W[w] > instance.tau_soft_W[w]
            ):
                ks = _prefix_cut(neg_um[m], instance.U_M[e] - instance.tau_soft_M[m])
                ls = _prefix_cut(neg_uw[w], instance.U_W[(w, m)] - instance.tau_soft_W[w])
                ze = model.NewBoolVar(f"z_{m}_{w}")
                z[e] = ze
                lits = [p[(m, ks)], q[(w, ls)], ze]
                gid = instance.gamma[e]
                if gid is not None:
                    lits.append(eta[gid].Not())
                model.AddBoolOr(lits)

    for pb in instance.pb_constraints:
        terms = [a * x[e] for e, a in sorted(pb.coeffs.items()) if a != 0]
        if not terms:
            if pb.rhs < 0:
                model.Add(0 <= pb.rhs)
        else:
            model.Add(sum(terms) <= pb.rhs)

    if mode == "OPT":
        obj_terms = [instance.w[e] * x[e] for e in edges]
        obj_terms.extend(-instance.W_BP[e] * ze for e, ze in z.items())
        if obj_terms:
            model.Maximize(sum(obj_terms))

    return model, x, eta, z


def _cpsat_worker(
    instance: PNTSMInstance,
    variant: Variant,
    mode: TaskMode,
    timeout_s: float | None,
    conn: Connection,
) -> None:
    t0 = time.perf_counter()
    try:
        model, x, eta, z = _build_cp_model(instance, variant, mode)
        encode_s = time.perf_counter() - t0
        conn.send(("ENCODED", encode_s, {"n_vars": len(x) + len(eta) + len(z)}))

        solver = cp_model.CpSolver()
        solver.parameters.num_search_workers = 1
        if timeout_s is not None:
            solver.parameters.max_time_in_seconds = float(timeout_s)

        t_solve = time.perf_counter()
        st = solver.Solve(model)
        solve_s = time.perf_counter() - t_solve

        if st == cp_model.INFEASIBLE:
            conn.send(("OK", ("UNSAT", None, None, None, None, True, None), solve_s))
            return

        is_sat = (st == cp_model.OPTIMAL) if mode == "OPT" else (st in (cp_model.OPTIMAL, cp_model.FEASIBLE))
        if not is_sat:
            conn.send(("OK", ("TIMEOUT", None, None, None, None, True, None), solve_s))
            return

        matching = frozenset(e for e, var in x.items() if solver.Value(var) == 1)
        rep_eta = {gid: (solver.Value(var) == 1) for gid, var in eta.items()}
        rep_z = {e: (solver.Value(var) == 1) for e, var in z.items()} if mode == "OPT" else None
        rep_obj = (
            sum(instance.w[e] for e in matching)
            - sum(instance.W_BP[e] for e, flag in rep_z.items() if flag)
            if (mode == "OPT" and rep_z is not None)
            else None
        )
        rep = verify_solution(
            instance,
            matching,
            variant=variant,
            reported_eta=rep_eta,
            reported_z=rep_z if mode == "OPT" else None,
            reported_objective=rep_obj,
        )
        conn.send(
            (
                "OK",
                (
                    "SAT",
                    matching,
                    rep_eta,
                    rep_z,
                    rep.true_objective if mode == "OPT" else None,
                    rep.ok,
                    None if rep.ok else "; ".join(rep.errors),
                ),
                solve_s,
            )
        )
    except Exception as exc:
        elapsed = time.perf_counter() - t0
        try:
            conn.send(("ERR", f"{type(exc).__name__}: {exc}", elapsed))
        except Exception:
            pass
    finally:
        conn.close()


def solve_cpsat(
    instance: PNTSMInstance,
    *,
    variant: Variant = "A",
    mode: TaskMode = "OPT",
    timeout_s: float | None = 60.0,
    use_subprocess: bool | None = None,
) -> BaselineResult:
    """Solve PN-TSM DEC or OPT exactly using single-threaded OR-Tools CP-SAT."""
    run_sub = (timeout_s is not None) if use_subprocess is None else use_subprocess
    if run_sub and timeout_s is not None:
        tag, _meta, enc_s, solve_s, _spawn_s, payload, err = run_baseline_in_spawn(
            _cpsat_worker, (instance, variant, mode, timeout_s), timeout_s
        )
        if tag == "TIMEOUT":
            return BaselineResult(
                solver_name="CP-SAT", task=mode, status="TIMEOUT",
                matching=None, reported_eta=None, reported_z=None, objective=None,
                encode_time_s=enc_s, solve_time_s=solve_s, total_time_s=enc_s + solve_s,
                verified_ok=True,
            )
        if tag == "ERROR":
            return BaselineResult(
                solver_name="CP-SAT", task=mode, status="ERROR",
                matching=None, reported_eta=None, reported_z=None, objective=None,
                encode_time_s=enc_s, solve_time_s=solve_s, total_time_s=enc_s + solve_s,
                verified_ok=False, error_msg=err,
            )
        st, mu, rep_eta, rep_z, obj, v_ok, msg = payload
        return BaselineResult(
            solver_name="CP-SAT", task=mode, status=st,
            matching=mu, reported_eta=rep_eta, reported_z=rep_z, objective=obj,
            encode_time_s=enc_s, solve_time_s=solve_s, total_time_s=enc_s + solve_s,
            verified_ok=bool(v_ok), error_msg=msg,
        )

    t_enc_start = time.perf_counter()
    try:
        model, x, eta, z = _build_cp_model(instance, variant, mode)
        encode_time_s = time.perf_counter() - t_enc_start

        solver = cp_model.CpSolver()
        solver.parameters.num_search_workers = 1
        if timeout_s is not None:
            solver.parameters.max_time_in_seconds = float(timeout_s)

        t_solve_start = time.perf_counter()
        st = solver.Solve(model)
        solve_time_s = time.perf_counter() - t_solve_start
        total_time_s = encode_time_s + solve_time_s

        if st == cp_model.INFEASIBLE:
            return BaselineResult(
                solver_name="CP-SAT", task=mode, status="UNSAT",
                matching=None, reported_eta=None, reported_z=None, objective=None,
                encode_time_s=encode_time_s, solve_time_s=solve_time_s, total_time_s=total_time_s,
                verified_ok=True,
            )

        is_sat = (st == cp_model.OPTIMAL) if mode == "OPT" else (st in (cp_model.OPTIMAL, cp_model.FEASIBLE))
        if not is_sat:
            return BaselineResult(
                solver_name="CP-SAT", task=mode, status="TIMEOUT",
                matching=None, reported_eta=None, reported_z=None, objective=None,
                encode_time_s=encode_time_s, solve_time_s=solve_time_s, total_time_s=total_time_s,
                verified_ok=True,
            )

        matching = frozenset(e for e, var in x.items() if solver.Value(var) == 1)
        rep_eta = {gid: (solver.Value(var) == 1) for gid, var in eta.items()}
        rep_z = {e: (solver.Value(var) == 1) for e, var in z.items()} if mode == "OPT" else None
        rep_obj = (
            sum(instance.w[e] for e in matching)
            - sum(instance.W_BP[e] for e, flag in rep_z.items() if flag)
            if (mode == "OPT" and rep_z is not None)
            else None
        )

        rep = verify_solution(
            instance,
            matching,
            variant=variant,
            reported_eta=rep_eta,
            reported_z=rep_z if mode == "OPT" else None,
            reported_objective=rep_obj,
        )
        return BaselineResult(
            solver_name="CP-SAT", task=mode, status="SAT",
            matching=matching, reported_eta=rep_eta, reported_z=rep_z,
            objective=rep.true_objective if mode == "OPT" else None,
            encode_time_s=encode_time_s, solve_time_s=solve_time_s, total_time_s=total_time_s,
            verified_ok=rep.ok, error_msg=None if rep.ok else "; ".join(rep.errors),
        )
    except Exception as exc:
        elapsed = time.perf_counter() - t_enc_start
        return BaselineResult(
            solver_name="CP-SAT", task=mode, status="ERROR",
            matching=None, reported_eta=None, reported_z=None, objective=None,
            encode_time_s=elapsed, solve_time_s=0.0, total_time_s=elapsed,
            verified_ok=False, error_msg=f"{type(exc).__name__}: {exc}",
        )


def verify_mus_with_cpsat(
    instance: PNTSMInstance,
    mus_groups: Iterable[ExplainGroup],
    *,
    variant: Variant = "A",
    timeout_s: float = 30.0,
) -> MUSVerificationResult:
    """Independently verify a CaDiCaL195 MUSX core using single-threaded CP-SAT."""
    mus_tuple = tuple(mus_groups)
    mus_set = set(mus_tuple)
    errors: list[str] = []

    edges = sorted(instance.E)
    neg_um = {m: [-instance.U_M[(m, w)] for w in instance.neighbors_M(m)] for m in instance.M}
    neg_uw = {w: [-instance.U_W[(w, m)] for m in instance.neighbors_W(w)] for w in instance.W}

    e_hard_blk = [
        e
        for e in edges
        if (
            instance.U_M[e] - instance.theta_M[e[0]] > instance.tau_hard_M[e[0]]
            and instance.U_W[(e[1], e[0])] - instance.theta_W[e[1]] > instance.tau_hard_W[e[1]]
        )
    ]
    active_m = {e[0] for e in e_hard_blk}

    def build_and_solve(active_groups: set[ExplainGroup]):
        model = cp_model.CpModel()
        x = {e: model.NewBoolVar(f"x_{e[0]}_{e[1]}") for e in edges}
        eta = {g.group_id: model.NewBoolVar(f"eta_{g.group_id}") for g in instance.groups}
        eta_tilde = {g.group_id: model.NewBoolVar(f"etat_{g.group_id}") for g in instance.groups}
        sel: dict[ExplainGroup, cp_model.IntVar] = {}

        p: dict[tuple[int, int], cp_model.IntVar] = {}
        for m in instance.M:
            nbrs = instance.neighbors_M(m)
            if not nbrs:
                continue
            if len(nbrs) >= 2:
                model.AddAtMostOne(x[(m, w)] for w in nbrs)
            p[(m, 1)] = x[(m, nbrs[0])]
            for j in range(2, len(nbrs) + 1):
                pv = model.NewBoolVar(f"p_{m}_{j}")
                p[(m, j)] = pv
                model.Add(pv == p[(m, j - 1)] + x[(m, nbrs[j - 1])])

        q: dict[tuple[int, int], cp_model.IntVar] = {}
        for w in instance.W:
            nbrs = instance.neighbors_W(w)
            if not nbrs:
                continue
            if len(nbrs) >= 2:
                model.AddAtMostOne(x[(m, w)] for m in nbrs)
            q[(w, 1)] = x[(nbrs[0], w)]
            for ell in range(2, len(nbrs) + 1):
                qv = model.NewBoolVar(f"q_{w}_{ell}")
                q[(w, ell)] = qv
                model.Add(qv == q[(w, ell - 1)] + x[(nbrs[ell - 1], w)])

        for g in instance.groups:
            gid = g.group_id
            key: ExplainGroup = ("PeerLock", gid)
            s_peer = model.NewBoolVar(f"s_peer_{gid}")
            sel[key] = s_peer
            if key in active_groups:
                model.Add(s_peer == 1)

            model.AddBoolOr([eta[gid].Not(), eta_tilde[gid]])
            model.AddBoolOr([s_peer, eta_tilde[gid]])
            model.AddBoolOr([eta_tilde[gid].Not(), eta[gid], s_peer.Not()])

            for e in sorted(g.e_sens):
                model.AddImplication(x[e], eta_tilde[gid])

            count_edges = sorted(g.count_edges(variant))
            n_g = len(count_edges)
            k_g = g.kappa
            if k_g == 0:
                model.Add(eta[gid] == 1)
            elif k_g > n_g:
                model.Add(eta[gid] == 0)
            else:
                cnt_sum = sum(x[e] for e in count_edges)
                model.Add(cnt_sum >= k_g).OnlyEnforceIf(eta[gid])
                model.Add(cnt_sum <= k_g - 1).OnlyEnforceIf(eta[gid].Not())

        for m in sorted(active_m):
            key = ("HardStab", m)
            s_hs = model.NewBoolVar(f"s_hs_{m}")
            sel[key] = s_hs
            if key in active_groups:
                model.Add(s_hs == 1)

        for e in e_hard_blk:
            m, w = e
            kh = _prefix_cut(neg_um[m], instance.U_M[e] - instance.tau_hard_M[m])
            lh = _prefix_cut(neg_uw[w], instance.U_W[(w, m)] - instance.tau_hard_W[w])
            lits = [p[(m, kh)], q[(w, lh)], sel[("HardStab", m)].Not()]
            gid = instance.gamma[e]
            if gid is not None:
                lits.append(eta_tilde[gid].Not())
            model.AddBoolOr(lits)

        for pb in instance.pb_constraints:
            key = ("PBPolicy", pb.constraint_id)
            s_pb = model.NewBoolVar(f"s_pb_{pb.constraint_id}")
            sel[key] = s_pb
            if key in active_groups:
                model.Add(s_pb == 1)
            terms = [a * x[e] for e, a in sorted(pb.coeffs.items()) if a != 0]
            if not terms:
                if pb.rhs < 0:
                    model.Add(s_pb == 0)
            else:
                model.Add(sum(terms) <= pb.rhs).OnlyEnforceIf(s_pb)

        solver = cp_model.CpSolver()
        solver.parameters.num_search_workers = 1
        solver.parameters.max_time_in_seconds = float(timeout_s)
        st = solver.Solve(model)
        return st, solver, x, sel

    st_full, _, _, _ = build_and_solve(mus_set)
    is_unsat = st_full == cp_model.INFEASIBLE
    if not is_unsat:
        errors.append(f"Expected INFEASIBLE for full MUS, got status={st_full}")

    is_minimal = True
    all_witnesses_ok = True
    checked = 0
    for g_drop in mus_tuple:
        checked += 1
        kept = mus_set - {g_drop}
        st_red, slv_red, x_red, sel_red = build_and_solve(kept)
        if st_red not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            is_minimal = False
            all_witnesses_ok = False
            errors.append(f"Removing {g_drop} did not yield SAT witness (status={st_red})")
            continue

        mu = frozenset(e for e, var in x_red.items() if slv_red.Value(var) == 1)
        relaxed = {g for g, var in sel_red.items() if slv_red.Value(var) == 0}
        if not kept.isdisjoint(relaxed):
            all_witnesses_ok = False
            errors.append(f"Witness violated kept groups: {kept & relaxed}")
            continue

        rep = verify_relaxed_witness(instance, mu, relaxed, variant=variant)
        if not rep.ok:
            all_witnesses_ok = False
            errors.append(f"verify_relaxed_witness failed after dropping {g_drop}: {rep.errors}")

    return MUSVerificationResult(
        is_unsat=is_unsat,
        is_minimal=is_minimal,
        all_witnesses_verified=all_witnesses_ok,
        checked_groups=checked,
        errors=tuple(errors),
    )
