"""Single-threaded O(|E|) Prefix-Order ASP-Clingo baseline with spawn hard timeout."""

from __future__ import annotations

import time
from bisect import bisect_right
from multiprocessing.connection import Connection

from ..model import Edge, PNTSMInstance, Variant
from ..verifier import verify_solution
from . import BaselineResult, TaskMode
from ._spawn_runner import run_baseline_in_spawn

try:
    import clingo  # type: ignore[import-not-found]

    CLINGO_AVAILABLE = True
    _CLINGO_VERSION = getattr(clingo, "__version__", "unknown")
except Exception:
    clingo = None  # type: ignore[assignment]
    CLINGO_AVAILABLE = False
    _CLINGO_VERSION = None


def _prefix_cut(neg_sorted_utils: list[int], threshold: int) -> int:
    return bisect_right(neg_sorted_utils, -threshold)


def _build_asp_program(
    instance: PNTSMInstance,
    variant: Variant,
    mode: TaskMode,
) -> tuple[str, dict[int, str], list[Edge]]:
    """Build an O(|E|) Prefix-Order ASP program (zero O(|E|*k) blocking expansion)."""
    lines: list[str] = []
    gid_map: dict[int, str] = {}
    edges = sorted(instance.E)

    neg_um = {m: [-instance.U_M[(m, w)] for w in instance.neighbors_M(m)] for m in instance.M}
    neg_uw = {w: [-instance.U_W[(w, m)] for m in instance.neighbors_W(w)] for w in instance.W}

    for m, w in edges:
        lines.append(f"edge({m},{w}).")
        if mode == "OPT":
            lines.append(f"wt({m},{w},{instance.w[(m, w)]}).")

    # Prefix-Order rank facts (linear O(|E|))
    for m in instance.M:
        for j, w in enumerate(instance.neighbors_M(m), start=1):
            lines.append(f"m_rank({m},{j},{w}).")
    for w in instance.W:
        for ell, m in enumerate(instance.neighbors_W(w), start=1):
            lines.append(f"w_rank({w},{ell},{m}).")

    # Peer groups
    for g_idx, g in enumerate(instance.groups):
        gid_map[g_idx] = g.group_id
        lines.append(f"group({g_idx}).")
        lines.append(f"kappa({g_idx},{g.kappa}).")
        for m, w in sorted(g.e_sens):
            lines.append(f"sens({m},{w},{g_idx}).")
        for m, w in sorted(g.count_edges(variant)):
            lines.append(f"pio_count({g_idx},{m},{w}).")

    # Linear O(|E|) stability facts pointing directly to prefix cuts (K, L)
    soft_keys: list[Edge] = []
    for m, w in edges:
        if (
            instance.U_M[(m, w)] - instance.theta_M[m] > instance.tau_hard_M[m]
            and instance.U_W[(w, m)] - instance.theta_W[w] > instance.tau_hard_W[w]
        ):
            kh = _prefix_cut(neg_um[m], instance.U_M[(m, w)] - instance.tau_hard_M[m])
            lh = _prefix_cut(neg_uw[w], instance.U_W[(w, m)] - instance.tau_hard_W[w])
            lines.append(f"hard_blk({m},{w},{kh},{lh}).")

        if mode == "OPT" and (
            instance.U_M[(m, w)] - instance.theta_M[m] > instance.tau_soft_M[m]
            and instance.U_W[(w, m)] - instance.theta_W[w] > instance.tau_soft_W[w]
        ):
            ks = _prefix_cut(neg_um[m], instance.U_M[(m, w)] - instance.tau_soft_M[m])
            ls = _prefix_cut(neg_uw[w], instance.U_W[(w, m)] - instance.tau_soft_W[w])
            lines.append(f"soft_blk({m},{w},{ks},{ls}).")
            lines.append(f"wbp({m},{w},{instance.W_BP[(m, w)]}).")
            soft_keys.append((m, w))

    # Auxiliary PB constraints
    for c_idx, pb in enumerate(instance.pb_constraints):
        lines.append(f"pb_rhs({c_idx},{pb.rhs}).")
        for (m, w), a in sorted(pb.coeffs.items()):
            if a != 0:
                lines.append(f"pb_term({c_idx},{m},{w},{a}).")

    # Linear Prefix-Order + Free AMO + Stability rules
    lines.extend(
        [
            "{ match(M,W) : edge(M,W) }.",
            "p(M,1) :- m_rank(M,1,W), match(M,W).",
            "p(M,J) :- m_rank(M,J,W), J > 1, match(M,W).",
            "p(M,J) :- m_rank(M,J,_), J > 1, p(M,J-1).",
            ":- m_rank(M,J,W), J > 1, match(M,W), p(M,J-1).",
            "q(W,1) :- w_rank(W,1,M), match(M,W).",
            "q(W,L) :- w_rank(W,L,M), L > 1, match(M,W).",
            "q(W,L) :- w_rank(W,L,_), L > 1, q(W,L-1).",
            ":- w_rank(W,L,M), L > 1, match(M,W), q(W,L-1).",
            "eta(G) :- group(G), kappa(G,K), K <= #count { M,W : pio_count(G,M,W), match(M,W) }.",
            ":- match(M,W), sens(M,W,G), not eta(G).",
            "sens_inactive(M,W) :- sens(M,W,G), not eta(G).",
            ":- hard_blk(M,W,K,L), not sens_inactive(M,W), not p(M,K), not q(W,L).",
            ":- pb_rhs(C,R), #sum { A,M,W : pb_term(C,M,W,A), match(M,W) } > R.",
        ]
    )
    if mode == "OPT":
        lines.extend(
            [
                "z(M,W) :- soft_blk(M,W,K,L), not sens_inactive(M,W), not p(M,K), not q(W,L).",
                "#maximize { Wt,1,M,W : match(M,W), wt(M,W,Wt); -Wb,2,M,W : z(M,W), wbp(M,W,Wb) }.",
            ]
        )

    lines.extend(["#show match/2.", "#show eta/1."])
    if mode == "OPT":
        lines.append("#show z/2.")

    return "\n".join(lines), gid_map, soft_keys


def _run_clingo_core(
    program: str,
    gid_map: dict[int, str],
    soft_keys: list[Edge],
    instance: PNTSMInstance,
    variant: Variant,
    mode: TaskMode,
    timeout_s: float | None,
) -> tuple[str, frozenset[Edge] | None, dict[str, bool] | None, dict[Edge, bool] | None, int | None, bool, str | None]:
    ctl = clingo.Control(["-t", "1", "--warn=none"])
    ctl.add("base", [], program)
    ctl.ground([("base", [])])

    best_model: tuple[frozenset[Edge], dict[str, bool], set[Edge]] | None = None
    is_optimal = False
    timed_out = False

    def on_model(model: object) -> None:
        nonlocal best_model
        symbols = model.symbols(shown=True)  # type: ignore[attr-defined]
        mu: set[Edge] = set()
        eta_true: set[int] = set()
        z_true: set[Edge] = set()
        for sym in symbols:
            if sym.name == "match" and len(sym.arguments) == 2:
                mu.add((sym.arguments[0].number, sym.arguments[1].number))
            elif sym.name == "eta" and len(sym.arguments) == 1:
                eta_true.add(sym.arguments[0].number)
            elif sym.name == "z" and len(sym.arguments) == 2:
                z_true.add((sym.arguments[0].number, sym.arguments[1].number))
        rep_eta = {gid: (idx in eta_true) for idx, gid in gid_map.items()}
        best_model = (frozenset(mu), rep_eta, z_true)

    with ctl.solve(on_model=on_model, async_=True) as handle:
        if timeout_s is None:
            res = handle.get()
        else:
            finished = handle.wait(timeout_s)
            if not finished:
                handle.cancel()
                timed_out = True
            res = handle.get()
        if not timed_out and res.satisfiable:
            is_optimal = True

    if timed_out:
        return ("TIMEOUT", None, None, None, None, True, None)
    if not is_optimal or best_model is None:
        return ("UNSAT", None, None, None, None, True, None)

    matching, rep_eta, z_true = best_model
    rep_z: dict[Edge, bool] | None = None
    rep_obj: int | None = None
    if mode == "OPT":
        rep_z = {e: (e in z_true) for e in soft_keys}
        rep_obj = sum(instance.w[e] for e in matching) - sum(
            instance.W_BP[e] for e, flag in rep_z.items() if flag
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
        "SAT",
        matching,
        rep_eta,
        rep_z,
        rep.true_objective if mode == "OPT" else None,
        rep.ok,
        None if rep.ok else "; ".join(rep.errors),
    )


def _clingo_worker(
    instance: PNTSMInstance,
    variant: Variant,
    mode: TaskMode,
    timeout_s: float | None,
    conn: Connection,
) -> None:
    t0 = time.perf_counter()
    try:
        program, gid_map, soft_keys = _build_asp_program(instance, variant, mode)
        encode_s = time.perf_counter() - t0
        # Send ENCODED BEFORE ctl.ground() so slow grounding is strictly bounded by timeout_s!
        conn.send(("ENCODED", encode_s, {"program_chars": len(program)}))

        t_solve = time.perf_counter()
        payload = _run_clingo_core(program, gid_map, soft_keys, instance, variant, mode, timeout_s)
        solve_s = time.perf_counter() - t_solve
        conn.send(("OK", payload, solve_s))
    except Exception as exc:
        elapsed = time.perf_counter() - t0
        try:
            conn.send(("ERR", f"{type(exc).__name__}: {exc}", elapsed))
        except Exception:
            pass
    finally:
        conn.close()


def solve_asp_clingo(
    instance: PNTSMInstance,
    *,
    variant: Variant = "A",
    mode: TaskMode = "OPT",
    timeout_s: float | None = 60.0,
    use_subprocess: bool | None = None,
) -> BaselineResult:
    """Solve PN-TSM DEC or OPT using single-threaded Prefix-Order Clingo ASP (-t 1)."""
    if not CLINGO_AVAILABLE:
        return BaselineResult(
            solver_name="ASP-Clingo",
            task=mode,
            status="UNAVAILABLE",
            matching=None,
            reported_eta=None,
            reported_z=None,
            objective=None,
            encode_time_s=0.0,
            solve_time_s=0.0,
            total_time_s=0.0,
            verified_ok=False,
            error_msg="clingo package is not installed in this Python environment",
        )

    run_sub = (timeout_s is not None) if use_subprocess is None else use_subprocess
    if run_sub and timeout_s is not None:
        tag, _meta, enc_s, solve_s, _spawn_s, payload, err = run_baseline_in_spawn(
            _clingo_worker, (instance, variant, mode, timeout_s), timeout_s
        )
        if tag == "TIMEOUT":
            return BaselineResult(
                solver_name="ASP-Clingo", task=mode, status="TIMEOUT",
                matching=None, reported_eta=None, reported_z=None, objective=None,
                encode_time_s=enc_s, solve_time_s=solve_s, total_time_s=enc_s + solve_s,
                verified_ok=True,
            )
        if tag == "ERROR":
            return BaselineResult(
                solver_name="ASP-Clingo", task=mode, status="ERROR",
                matching=None, reported_eta=None, reported_z=None, objective=None,
                encode_time_s=enc_s, solve_time_s=solve_s, total_time_s=enc_s + solve_s,
                verified_ok=False, error_msg=err,
            )
        st, mu, rep_eta, rep_z, obj, v_ok, msg = payload
        return BaselineResult(
            solver_name="ASP-Clingo", task=mode, status=st,
            matching=mu, reported_eta=rep_eta, reported_z=rep_z, objective=obj,
            encode_time_s=enc_s, solve_time_s=solve_s, total_time_s=enc_s + solve_s,
            verified_ok=bool(v_ok), error_msg=msg,
        )

    t_enc_start = time.perf_counter()
    try:
        program, gid_map, soft_keys = _build_asp_program(instance, variant, mode)
        encode_time_s = time.perf_counter() - t_enc_start
        t_solve_start = time.perf_counter()
        st, mu, rep_eta, rep_z, obj, v_ok, msg = _run_clingo_core(
            program, gid_map, soft_keys, instance, variant, mode, timeout_s
        )
        solve_time_s = time.perf_counter() - t_solve_start
        return BaselineResult(
            solver_name="ASP-Clingo", task=mode, status=st,
            matching=mu, reported_eta=rep_eta, reported_z=rep_z, objective=obj,
            encode_time_s=encode_time_s, solve_time_s=solve_time_s,
            total_time_s=encode_time_s + solve_time_s,
            verified_ok=v_ok, error_msg=msg,
        )
    except Exception as exc:
        elapsed = time.perf_counter() - t_enc_start
        return BaselineResult(
            solver_name="ASP-Clingo", task=mode, status="ERROR",
            matching=None, reported_eta=None, reported_z=None, objective=None,
            encode_time_s=elapsed, solve_time_s=0.0, total_time_s=elapsed,
            verified_ok=False, error_msg=f"{type(exc).__name__}: {exc}",
        )
