"""Exact single-threaded MILP-HiGHS baseline for PN-TSM (100% sparse CSC matrix)."""

from __future__ import annotations

import os
import time
import warnings
from bisect import bisect_right
from multiprocessing.connection import Connection
from typing import Any

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csc_matrix

from ..model import Edge, PNTSMInstance, Variant
from ..verifier import verify_solution
from . import BaselineResult, TaskMode
from ._spawn_runner import run_baseline_in_spawn

os.environ.setdefault("OMP_NUM_THREADS", "1")


def _prefix_cut(neg_sorted_utils: list[int], threshold: int) -> int:
    return bisect_right(neg_sorted_utils, -threshold)


def _build_sparse_milp(
    instance: PNTSMInstance,
    variant: Variant,
    mode: TaskMode,
) -> dict[str, Any]:
    """Assemble a 100% sparse scipy.sparse.csc_matrix MILP model (never dense 2D arrays)."""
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
    e_soft_blk = (
        [
            e
            for e in edges
            if (
                instance.U_M[e] - instance.theta_M[e[0]] > instance.tau_soft_M[e[0]]
                and instance.U_W[(e[1], e[0])] - instance.theta_W[e[1]] > instance.tau_soft_W[e[1]]
            )
        ]
        if mode == "OPT"
        else []
    )

    idx = 0
    x_idx: dict[Edge, int] = {}
    for e in edges:
        x_idx[e] = idx
        idx += 1

    eta_idx: dict[str, int] = {}
    for g in instance.groups:
        eta_idx[g.group_id] = idx
        idx += 1

    z_idx: dict[Edge, int] = {}
    if mode == "OPT":
        for e in e_soft_blk:
            z_idx[e] = idx
            idx += 1

    p_idx: dict[tuple[int, int], int] = {}
    for m in instance.M:
        nbrs = instance.neighbors_M(m)
        if not nbrs:
            continue
        p_idx[(m, 1)] = x_idx[(m, nbrs[0])]
        for j in range(2, len(nbrs) + 1):
            p_idx[(m, j)] = idx
            idx += 1

    q_idx: dict[tuple[int, int], int] = {}
    for w in instance.W:
        nbrs = instance.neighbors_W(w)
        if not nbrs:
            continue
        q_idx[(w, 1)] = x_idx[(nbrs[0], w)]
        for ell in range(2, len(nbrs) + 1):
            q_idx[(w, ell)] = idx
            idx += 1

    n_vars = idx
    if n_vars == 0:
        return {"empty": True, "n_vars": 0, "n_rows": 0}

    c = np.zeros(n_vars, dtype=np.float64)
    lb = np.zeros(n_vars, dtype=np.float64)
    ub = np.ones(n_vars, dtype=np.float64)
    integrality = np.zeros(n_vars, dtype=np.uint8)

    for e, vi in x_idx.items():
        integrality[vi] = 1
        if mode == "OPT":
            c[vi] = -float(instance.w[e])
    for vi in eta_idx.values():
        integrality[vi] = 1
    for e, vi in z_idx.items():
        integrality[vi] = 1
        c[vi] = float(instance.W_BP[e])

    rows: list[int] = []
    cols: list[int] = []
    vals: list[float] = []
    bl: list[float] = []
    bu: list[float] = []
    r = 0

    def add_row(entries: list[tuple[int, float]], lo: float, hi: float) -> None:
        nonlocal r
        for col, v in entries:
            rows.append(r)
            cols.append(col)
            vals.append(v)
        bl.append(lo)
        bu.append(hi)
        r += 1

    # (C1) Prefix-Order + Monogamy
    for m in instance.M:
        nbrs = instance.neighbors_M(m)
        dm = len(nbrs)
        if dm == 0:
            continue
        for j in range(2, dm + 1):
            add_row(
                [(p_idx[(m, j)], 1.0), (p_idx[(m, j - 1)], -1.0), (x_idx[(m, nbrs[j - 1])], -1.0)],
                0.0,
                0.0,
            )
        if dm >= 2:
            ub[p_idx[(m, dm)]] = 1.0

    for w in instance.W:
        nbrs = instance.neighbors_W(w)
        dw = len(nbrs)
        if dw == 0:
            continue
        for ell in range(2, dw + 1):
            add_row(
                [(q_idx[(w, ell)], 1.0), (q_idx[(w, ell - 1)], -1.0), (x_idx[(nbrs[ell - 1], w)], -1.0)],
                0.0,
                0.0,
            )
        if dw >= 2:
            ub[q_idx[(w, dw)]] = 1.0

    # (C2) Peer-norm two-way reification + admissibility
    for g in instance.groups:
        ei = eta_idx[g.group_id]
        for e in sorted(g.e_sens):
            add_row([(x_idx[e], 1.0), (ei, -1.0)], -np.inf, 0.0)

        count_edges = sorted(g.count_edges(variant))
        n_g = len(count_edges)
        k_g = g.kappa
        if k_g == 0:
            lb[ei] = 1.0
            ub[ei] = 1.0
        elif k_g > n_g:
            lb[ei] = 0.0
            ub[ei] = 0.0
        else:
            add_row([(x_idx[e], 1.0) for e in count_edges] + [(ei, -float(k_g))], 0.0, np.inf)
            add_row(
                [(x_idx[e], 1.0) for e in count_edges] + [(ei, -float(n_g - k_g + 1))],
                -np.inf,
                float(k_g - 1),
            )

    # (C3) Tier-1 Hard stability
    for e in e_hard_blk:
        m, w = e
        kh = _prefix_cut(neg_um[m], instance.U_M[e] - instance.tau_hard_M[m])
        lh = _prefix_cut(neg_uw[w], instance.U_W[(w, m)] - instance.tau_hard_W[w])
        gid = instance.gamma[e]
        entries = [(p_idx[(m, kh)], 1.0), (q_idx[(w, lh)], 1.0)]
        if gid is not None:
            entries.append((eta_idx[gid], -1.0))
            add_row(entries, 0.0, np.inf)
        else:
            add_row(entries, 1.0, np.inf)

    # Tier-2 Soft stability (OPT only)
    if mode == "OPT":
        for e in e_soft_blk:
            m, w = e
            ks = _prefix_cut(neg_um[m], instance.U_M[e] - instance.tau_soft_M[m])
            ls = _prefix_cut(neg_uw[w], instance.U_W[(w, m)] - instance.tau_soft_W[w])
            gid = instance.gamma[e]
            entries = [(p_idx[(m, ks)], 1.0), (q_idx[(w, ls)], 1.0), (z_idx[e], 1.0)]
            if gid is not None:
                entries.append((eta_idx[gid], -1.0))
                add_row(entries, 0.0, np.inf)
            else:
                add_row(entries, 1.0, np.inf)

    # (C4) Auxiliary PB constraints
    for pb in instance.pb_constraints:
        pb_entries = [(x_idx[e], float(a)) for e, a in sorted(pb.coeffs.items()) if a != 0]
        if not pb_entries:
            if pb.rhs < 0:
                return {"empty": False, "trivial_unsat": True, "n_vars": n_vars, "n_rows": r}
            continue
        add_row(pb_entries, -np.inf, float(pb.rhs))

    constraints = (
        LinearConstraint(
            csc_matrix((vals, (rows, cols)), shape=(r, n_vars), dtype=np.float64),
            np.array(bl, dtype=np.float64),
            np.array(bu, dtype=np.float64),
        )
        if r > 0
        else None
    )

    return {
        "empty": False,
        "trivial_unsat": False,
        "c": c,
        "lb": lb,
        "ub": ub,
        "integrality": integrality,
        "constraints": constraints,
        "x_idx": x_idx,
        "eta_idx": eta_idx,
        "z_idx": z_idx,
        "n_vars": n_vars,
        "n_rows": r,
        "nnz": len(vals),
    }


def _decode_solution(
    instance: PNTSMInstance,
    model: dict[str, Any],
    sol: np.ndarray,
    variant: Variant,
    mode: TaskMode,
) -> tuple[frozenset[Edge], dict[str, bool], dict[Edge, bool] | None, int | None, bool, str | None]:
    x_idx = model["x_idx"]
    eta_idx = model["eta_idx"]
    z_idx = model["z_idx"]
    matching = frozenset(e for e, vi in x_idx.items() if sol[vi] > 0.5)
    rep_eta = {gid: bool(sol[vi] > 0.5) for gid, vi in eta_idx.items()}
    rep_z = {e: bool(sol[vi] > 0.5) for e, vi in z_idx.items()} if mode == "OPT" else None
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
    return (
        matching,
        rep_eta,
        rep_z,
        rep.true_objective if mode == "OPT" else None,
        rep.ok,
        None if rep.ok else "; ".join(rep.errors),
    )


def _highs_worker(
    instance: PNTSMInstance,
    variant: Variant,
    mode: TaskMode,
    timeout_s: float | None,
    conn: Connection,
) -> None:
    t0 = time.perf_counter()
    try:
        os.environ["OMP_NUM_THREADS"] = "1"
        model = _build_sparse_milp(instance, variant, mode)
        encode_s = time.perf_counter() - t0
        conn.send(("ENCODED", encode_s, {"n_vars": model["n_vars"], "n_rows": model["n_rows"]}))

        if model.get("empty"):
            mu_empty: frozenset[Edge] = frozenset()
            rep = verify_solution(instance, mu_empty, variant=variant)
            ok = rep.ok
            conn.send(("OK", ("SAT" if ok else "UNSAT", mu_empty if ok else None, {}, {} if mode == "OPT" else None, 0 if ok else None, ok, None), 0.0))
            return
        if model.get("trivial_unsat"):
            conn.send(("OK", ("UNSAT", None, None, None, None, True, None), 0.0))
            return

        options: dict[str, object] = {
            "mip_rel_gap": 0.0,
            "mip_abs_gap": 0.0,
            "threads": 1,
        }
        if timeout_s is not None:
            options["time_limit"] = float(timeout_s)

        t_solve = time.perf_counter()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            res = milp(
                c=model["c"],
                integrality=model["integrality"],
                bounds=Bounds(model["lb"], model["ub"]),
                constraints=model["constraints"],
                options=options,
            )
        solve_s = time.perf_counter() - t_solve

        if res.status == 2:
            conn.send(("OK", ("UNSAT", None, None, None, None, True, None), solve_s))
        elif res.status == 1:
            conn.send(("OK", ("TIMEOUT", None, None, None, None, True, None), solve_s))
        elif res.status != 0 or res.x is None:
            conn.send(("OK", ("ERROR", None, None, None, None, False, f"HiGHS status={res.status}: {res.message}"), solve_s))
        else:
            payload = _decode_solution(instance, model, res.x, variant, mode)
            conn.send(("OK", ("SAT", *payload), solve_s))
    except Exception as exc:
        elapsed = time.perf_counter() - t0
        try:
            conn.send(("ERR", f"{type(exc).__name__}: {exc}", elapsed))
        except Exception:
            pass
    finally:
        conn.close()


def solve_milp_highs(
    instance: PNTSMInstance,
    *,
    variant: Variant = "A",
    mode: TaskMode = "OPT",
    timeout_s: float | None = 60.0,
    use_subprocess: bool | None = None,
) -> BaselineResult:
    """Solve PN-TSM DEC or OPT exactly using single-threaded sparse HiGHS MILP."""
    run_sub = (timeout_s is not None) if use_subprocess is None else use_subprocess
    if run_sub and timeout_s is not None:
        tag, _meta, enc_s, solve_s, _spawn_s, payload, err = run_baseline_in_spawn(
            _highs_worker, (instance, variant, mode, timeout_s), timeout_s
        )
        if tag == "TIMEOUT":
            return BaselineResult(
                solver_name="MILP-HiGHS", task=mode, status="TIMEOUT",
                matching=None, reported_eta=None, reported_z=None, objective=None,
                encode_time_s=enc_s, solve_time_s=solve_s, total_time_s=enc_s + solve_s,
                verified_ok=True,
            )
        if tag == "ERROR":
            return BaselineResult(
                solver_name="MILP-HiGHS", task=mode, status="ERROR",
                matching=None, reported_eta=None, reported_z=None, objective=None,
                encode_time_s=enc_s, solve_time_s=solve_s, total_time_s=enc_s + solve_s,
                verified_ok=False, error_msg=err,
            )
        st, mu, rep_eta, rep_z, obj, v_ok, msg = payload
        return BaselineResult(
            solver_name="MILP-HiGHS", task=mode, status=st,
            matching=mu, reported_eta=rep_eta, reported_z=rep_z, objective=obj,
            encode_time_s=enc_s, solve_time_s=solve_s, total_time_s=enc_s + solve_s,
            verified_ok=bool(v_ok), error_msg=msg,
        )

    # In-process execution (fast path for unit tests / timeout_s=None)
    t_enc_start = time.perf_counter()
    os.environ["OMP_NUM_THREADS"] = "1"
    try:
        model = _build_sparse_milp(instance, variant, mode)
        encode_time_s = time.perf_counter() - t_enc_start
        if model.get("empty"):
            mu_empty: frozenset[Edge] = frozenset()
            rep = verify_solution(instance, mu_empty, variant=variant)
            ok = rep.ok
            return BaselineResult(
                solver_name="MILP-HiGHS", task=mode, status="SAT" if ok else "UNSAT",
                matching=mu_empty if ok else None, reported_eta={} if ok else None,
                reported_z={} if (ok and mode == "OPT") else None, objective=0 if ok else None,
                encode_time_s=encode_time_s, solve_time_s=0.0, total_time_s=encode_time_s,
                verified_ok=ok,
            )
        if model.get("trivial_unsat"):
            return BaselineResult(
                solver_name="MILP-HiGHS", task=mode, status="UNSAT",
                matching=None, reported_eta=None, reported_z=None, objective=None,
                encode_time_s=encode_time_s, solve_time_s=0.0, total_time_s=encode_time_s,
                verified_ok=True,
            )

        options: dict[str, object] = {
            "mip_rel_gap": 0.0,
            "mip_abs_gap": 0.0,
            "threads": 1,
        }
        if timeout_s is not None:
            options["time_limit"] = float(timeout_s)

        t_solve_start = time.perf_counter()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            res = milp(
                c=model["c"],
                integrality=model["integrality"],
                bounds=Bounds(model["lb"], model["ub"]),
                constraints=model["constraints"],
                options=options,
            )
        solve_time_s = time.perf_counter() - t_solve_start
        total_time_s = encode_time_s + solve_time_s

        if res.status == 2:
            return BaselineResult(
                solver_name="MILP-HiGHS", task=mode, status="UNSAT",
                matching=None, reported_eta=None, reported_z=None, objective=None,
                encode_time_s=encode_time_s, solve_time_s=solve_time_s, total_time_s=total_time_s,
                verified_ok=True,
            )
        if res.status == 1:
            return BaselineResult(
                solver_name="MILP-HiGHS", task=mode, status="TIMEOUT",
                matching=None, reported_eta=None, reported_z=None, objective=None,
                encode_time_s=encode_time_s, solve_time_s=solve_time_s, total_time_s=total_time_s,
                verified_ok=True,
            )
        if res.status != 0 or res.x is None:
            return BaselineResult(
                solver_name="MILP-HiGHS", task=mode, status="ERROR",
                matching=None, reported_eta=None, reported_z=None, objective=None,
                encode_time_s=encode_time_s, solve_time_s=solve_time_s, total_time_s=total_time_s,
                verified_ok=False, error_msg=f"HiGHS status={res.status}: {res.message}",
            )

        mu, rep_eta, rep_z, obj, ok, msg = _decode_solution(instance, model, res.x, variant, mode)
        return BaselineResult(
            solver_name="MILP-HiGHS", task=mode, status="SAT",
            matching=mu, reported_eta=rep_eta, reported_z=rep_z, objective=obj,
            encode_time_s=encode_time_s, solve_time_s=solve_time_s, total_time_s=total_time_s,
            verified_ok=ok, error_msg=msg,
        )
    except Exception as exc:
        elapsed = time.perf_counter() - t_enc_start
        return BaselineResult(
            solver_name="MILP-HiGHS", task=mode, status="ERROR",
            matching=None, reported_eta=None, reported_z=None, objective=None,
            encode_time_s=elapsed, solve_time_s=0.0, total_time_s=elapsed,
            verified_ok=False, error_msg=f"{type(exc).__name__}: {exc}",
        )
