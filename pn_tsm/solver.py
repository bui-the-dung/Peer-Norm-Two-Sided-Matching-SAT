"""CaDiCaL195-backed RC2 / RC2Stratified MaxSAT optimizer, DEC solver, and MUSX diagnoser.

When timeout_s is provided, encodes and solves inside a Windows-safe 'spawn' subprocess
with a 2-phase handshake:
  1. Worker encodes and sends ("ENCODED", encode_time_s, meta_dict) — zero WCNF pickling!
  2. Parent then starts poll(timeout_s) strictly for the solve phase.
  3. On TIMEOUT, solve_time_s == float(timeout_s) and total_time_s == encode_time_s + timeout_s.
  4. On crash/EOFError/non-zero exitcode/exception, status == "ERROR" (never TIMEOUT).
"""

from __future__ import annotations

import multiprocessing
import time
from dataclasses import dataclass
from multiprocessing.connection import Connection
from typing import Any, Literal

from pysat.examples.musx import MUSX
from pysat.examples.rc2 import RC2, RC2Stratified
from pysat.formula import WCNF
from pysat.solvers import Solver

from .encoder import (
    EncodedWCNF,
    EncoderConfig,
    ExplainGroup,
    Mode,
    encode_dec,
    encode_mus,
    encode_opt,
)
from .model import Edge, PNTSMInstance

CADICAL_SOLVER: str = "cadical195"
SolveStatus = Literal["SAT", "UNSAT", "TIMEOUT", "ERROR"]


@dataclass(frozen=True)
class SolveResult:
    """Result of solving a PN-TSM instance in OPT mode."""

    status: SolveStatus
    matching: frozenset[Edge] | None
    reported_eta: dict[str, bool] | None
    reported_z: dict[Edge, bool] | None
    objective: int | None
    rc2_cost: int | None
    encoded: EncodedWCNF
    encode_time_s: float = 0.0
    solve_time_s: float = 0.0
    spawn_overhead_s: float = 0.0
    total_time_s: float = 0.0
    conflicts: int | None = None
    error_msg: str | None = None


@dataclass(frozen=True)
class DecResult:
    """Result of solving a PN-TSM-DEC feasibility decision instance."""

    status: SolveStatus
    matching: frozenset[Edge] | None
    reported_eta: dict[str, bool] | None
    encoded: EncodedWCNF
    encode_time_s: float = 0.0
    solve_time_s: float = 0.0
    spawn_overhead_s: float = 0.0
    total_time_s: float = 0.0
    conflicts: int | None = None
    error_msg: str | None = None


@dataclass(frozen=True)
class MUSResult:
    """Result of diagnosing an unsatisfiable PN-TSM instance in MUS mode."""

    status: SolveStatus
    mus_groups: tuple[ExplainGroup, ...]
    encoded: EncodedWCNF
    encode_time_s: float = 0.0
    solve_time_s: float = 0.0
    spawn_overhead_s: float = 0.0
    total_time_s: float = 0.0
    error_msg: str | None = None


def _encoded_meta(encoded: EncodedWCNF) -> dict[str, Any]:
    return {
        "mode": encoded.mode,
        "n_vars": encoded.n_vars,
        "n_hard": encoded.n_hard,
        "n_soft": encoded.n_soft,
        "n_literals": encoded.n_literals,
        "prefix_aux_count": encoded.prefix_aux_count,
        "n_hall_cuts": encoded.n_hall_cuts,
        "pb_encoders_used": dict(encoded.pb_encoders_used),
    }


def _empty_encoded_shell(mode: Mode, config: EncoderConfig, meta: dict[str, Any], encode_time_s: float) -> EncodedWCNF:
    return EncodedWCNF(
        mode=mode,
        config=config,
        wcnf=WCNF(),
        x_vars={},
        p_vars={},
        q_vars={},
        z_vars={},
        eta_vars={},
        eta_tilde_vars={},
        group_selector_vars={},
        soft_group_map={},
        e_hard_blk=frozenset(),
        e_soft_blk=frozenset(),
        prefix_aux_count=int(meta.get("prefix_aux_count", 0)),
        pb_encoders_used=dict(meta.get("pb_encoders_used", {})),
        encode_time_s=encode_time_s,
        n_vars=int(meta.get("n_vars", 0)),
        n_hard=int(meta.get("n_hard", 0)),
        n_soft=int(meta.get("n_soft", 0)),
        n_literals=int(meta.get("n_literals", 0)),
        n_hall_cuts=int(meta.get("n_hall_cuts", 0)),
    )


def _extract_conflicts(oracle: object) -> int | None:
    try:
        stats = oracle.accum_stats()  # type: ignore[attr-defined]
        if isinstance(stats, dict) and "conflicts" in stats:
            return int(stats["conflicts"])
    except Exception:
        pass
    return None


def _run_rc2(
    wcnf: WCNF,
    solver: str,
    use_stratified: bool,
    exhaust: bool,
    minz: bool,
) -> tuple[list[int] | None, int | None, int | None]:
    if use_stratified:
        with RC2Stratified(wcnf, solver=solver, exhaust=exhaust, minz=minz) as rc2:
            model = rc2.compute()
            cost = int(rc2.cost) if model is not None else None
            conflicts = _extract_conflicts(rc2.oracle)
            return model, cost, conflicts
    with RC2(wcnf, solver=solver, exhaust=exhaust, minz=minz) as rc2:
        model = rc2.compute()
        cost = int(rc2.cost) if model is not None else None
        conflicts = _extract_conflicts(rc2.oracle)
        return model, cost, conflicts


def _opt_worker(
    instance: PNTSMInstance,
    cfg: EncoderConfig,
    solver: str,
    conn: Connection,
) -> None:
    t0 = time.perf_counter()
    try:
        encoded = encode_opt(instance, cfg)
        conn.send(("ENCODED", encoded.encode_time_s, _encoded_meta(encoded)))

        t_solve = time.perf_counter()
        model, cost, conflicts = _run_rc2(
            encoded.wcnf,
            solver,
            cfg.use_rc2_stratified,
            cfg.rc2_exhaust,
            cfg.rc2_minz,
        )
        worker_solve_s = time.perf_counter() - t_solve

        if model is None:
            conn.send(("OK", (False, None, None, None, None, conflicts), worker_solve_s))
        else:
            pos_lits = {lit for lit in model if lit > 0}
            matched = frozenset(e for e, var in encoded.x_vars.items() if var in pos_lits)
            rep_eta = {gid: (var in pos_lits) for gid, var in encoded.eta_vars.items()}
            rep_z = {e: (var in pos_lits) for e, var in encoded.z_vars.items()}
            conn.send(("OK", (True, matched, rep_eta, rep_z, cost, conflicts), worker_solve_s))
    except Exception as exc:
        elapsed = time.perf_counter() - t0
        try:
            conn.send(("ERR", f"{type(exc).__name__}: {exc}", elapsed))
        except Exception:
            pass
    finally:
        conn.close()


def _dec_worker(
    instance: PNTSMInstance,
    cfg: EncoderConfig,
    solver: str,
    conn: Connection,
) -> None:
    t0 = time.perf_counter()
    try:
        encoded = encode_dec(instance, cfg)
        conn.send(("ENCODED", encoded.encode_time_s, _encoded_meta(encoded)))

        t_solve = time.perf_counter()
        with Solver(name=solver, bootstrap_with=encoded.wcnf.hard) as slv:
            sat = slv.solve()
            model = slv.get_model() if sat else None
            conflicts = _extract_conflicts(slv)
        worker_solve_s = time.perf_counter() - t_solve

        if not sat or model is None:
            conn.send(("OK", (False, None, None, conflicts), worker_solve_s))
        else:
            pos_lits = {lit for lit in model if lit > 0}
            matched = frozenset(e for e, var in encoded.x_vars.items() if var in pos_lits)
            rep_eta = {gid: (var in pos_lits) for gid, var in encoded.eta_vars.items()}
            conn.send(("OK", (True, matched, rep_eta, conflicts), worker_solve_s))
    except Exception as exc:
        elapsed = time.perf_counter() - t0
        try:
            conn.send(("ERR", f"{type(exc).__name__}: {exc}", elapsed))
        except Exception:
            pass
    finally:
        conn.close()


def _mus_worker(
    instance: PNTSMInstance,
    cfg: EncoderConfig,
    solver: str,
    conn: Connection,
) -> None:
    t0 = time.perf_counter()
    try:
        encoded = encode_mus(instance, cfg)
        conn.send(("ENCODED", encoded.encode_time_s, _encoded_meta(encoded)))

        t_solve = time.perf_counter()
        with MUSX(encoded.wcnf, solver=solver, verbosity=0) as mx:
            mus = mx.compute()
        worker_solve_s = time.perf_counter() - t_solve

        if mus is None:
            conn.send(("OK", None, worker_solve_s))
        else:
            mus_groups = tuple(encoded.soft_group_map[cid] for cid in sorted(mus))
            conn.send(("OK", mus_groups, worker_solve_s))
    except Exception as exc:
        elapsed = time.perf_counter() - t0
        try:
            conn.send(("ERR", f"{type(exc).__name__}: {exc}", elapsed))
        except Exception:
            pass
    finally:
        conn.close()


def _run_in_spawn(
    target,
    args: tuple[Any, ...],
    timeout_s: float,
    *,
    mode: Mode,
    config: EncoderConfig,
) -> tuple[SolveStatus, object, EncodedWCNF, float, float, float, str | None]:
    """Run an encode+solve worker in a Windows-safe 'spawn' subprocess.

    Returns (status, payload, encoded_shell, encode_time_s, solve_time_s, spawn_overhead_s, error_msg).
    - status == "SAT" is a placeholder when worker succeeded with tag=="OK".
    - status == "TIMEOUT" returns exact solve_time_s == float(timeout_s).
    - status == "ERROR" on exception, EOFError, or non-zero exitcode.
    """
    enc_limit = max(120.0, float(timeout_s))
    solve_limit = float(timeout_s)

    ctx = multiprocessing.get_context("spawn")
    parent_conn, child_conn = ctx.Pipe(duplex=False)
    t_spawn_start = time.perf_counter()
    proc = ctx.Process(target=target, args=(*args, child_conn))
    proc.start()
    child_conn.close()

    encode_time_s = 0.0
    spawn_overhead_s = 0.0
    meta: dict[str, Any] = {}

    try:
        # Phase 1: Wait for encoding handshake
        enc_ready = parent_conn.poll(enc_limit)
        if not enc_ready:
            if proc.is_alive():
                proc.terminate()
                proc.join()
                shell = _empty_encoded_shell(mode, config, meta, enc_limit)
                return ("TIMEOUT", None, shell, enc_limit, 0.0, 0.0, "Encode phase exceeded limit")
            proc.join()
            shell = _empty_encoded_shell(mode, config, meta, 0.0)
            return (
                "ERROR",
                None,
                shell,
                0.0,
                0.0,
                0.0,
                f"Worker exited during encode (exitcode={proc.exitcode})",
            )

        try:
            tag1, val1, payload1 = parent_conn.recv()
        except EOFError:
            proc.join()
            shell = _empty_encoded_shell(mode, config, meta, 0.0)
            return (
                "ERROR",
                None,
                shell,
                0.0,
                0.0,
                0.0,
                f"Worker pipe closed during encode (exitcode={proc.exitcode})",
            )

        t_enc_done = time.perf_counter()
        if tag1 == "ERR":
            proc.join()
            enc_s = float(payload1)
            shell = _empty_encoded_shell(mode, config, meta, enc_s)
            return ("ERROR", None, shell, enc_s, 0.0, 0.0, str(val1))
        if tag1 != "ENCODED":
            proc.join()
            shell = _empty_encoded_shell(mode, config, meta, 0.0)
            return ("ERROR", None, shell, 0.0, 0.0, 0.0, f"Unexpected phase-1 tag: {tag1!r}")

        encode_time_s = float(val1)
        meta = dict(payload1) if isinstance(payload1, dict) else {}
        spawn_overhead_s = max(0.0, (t_enc_done - t_spawn_start) - encode_time_s)
        shell = _empty_encoded_shell(mode, config, meta, encode_time_s)

        # Phase 2: Wait strictly timeout_s for the solve phase
        solve_ready = parent_conn.poll(solve_limit)
        if not solve_ready:
            if proc.is_alive():
                proc.terminate()
                proc.join()
                return ("TIMEOUT", None, shell, encode_time_s, solve_limit, spawn_overhead_s, None)
            proc.join()
            return (
                "ERROR",
                None,
                shell,
                encode_time_s,
                0.0,
                spawn_overhead_s,
                f"Worker exited unexpectedly during solve (exitcode={proc.exitcode})",
            )

        try:
            tag2, payload2, worker_solve_s = parent_conn.recv()
        except EOFError:
            proc.join()
            return (
                "ERROR",
                None,
                shell,
                encode_time_s,
                0.0,
                spawn_overhead_s,
                f"Worker pipe closed during solve (exitcode={proc.exitcode})",
            )
        proc.join()
    finally:
        parent_conn.close()

    worker_s = float(worker_solve_s)
    if tag2 == "ERR":
        return ("ERROR", None, shell, encode_time_s, worker_s, spawn_overhead_s, str(payload2))
    if proc.exitcode not in (0, None):
        return (
            "ERROR",
            None,
            shell,
            encode_time_s,
            worker_s,
            spawn_overhead_s,
            f"Worker exited with non-zero exitcode={proc.exitcode}",
        )
    return ("SAT", payload2, shell, encode_time_s, worker_s, spawn_overhead_s, None)


def solve_opt(
    instance: PNTSMInstance,
    config: EncoderConfig | None = None,
    solver: str = CADICAL_SOLVER,
    timeout_s: float | None = None,
) -> SolveResult:
    """Solve PN-TSM OPT via RC2 / RC2Stratified on CaDiCaL195."""
    if timeout_s is not None and timeout_s < 0:
        raise ValueError(f"timeout_s must be >= 0 or None, got {timeout_s}")

    cfg = config or EncoderConfig()

    if timeout_s is None:
        encoded = encode_opt(instance, cfg)
        encode_time_s = encoded.encode_time_s
        t_solve_start = time.perf_counter()
        try:
            model, cost, conflicts = _run_rc2(
                encoded.wcnf,
                solver,
                cfg.use_rc2_stratified,
                cfg.rc2_exhaust,
                cfg.rc2_minz,
            )
        except Exception as exc:
            solve_time_s = time.perf_counter() - t_solve_start
            return SolveResult(
                status="ERROR",
                matching=None,
                reported_eta=None,
                reported_z=None,
                objective=None,
                rc2_cost=None,
                encoded=encoded,
                encode_time_s=encode_time_s,
                solve_time_s=solve_time_s,
                spawn_overhead_s=0.0,
                total_time_s=encode_time_s + solve_time_s,
                conflicts=None,
                error_msg=f"{type(exc).__name__}: {exc}",
            )

        solve_time_s = time.perf_counter() - t_solve_start
        total_time_s = encode_time_s + solve_time_s

        if model is None:
            return SolveResult(
                status="UNSAT",
                matching=None,
                reported_eta=None,
                reported_z=None,
                objective=None,
                rc2_cost=None,
                encoded=encoded,
                encode_time_s=encode_time_s,
                solve_time_s=solve_time_s,
                spawn_overhead_s=0.0,
                total_time_s=total_time_s,
                conflicts=conflicts,
            )

        pos_lits = {lit for lit in model if lit > 0}
        matching = frozenset(e for e, var in encoded.x_vars.items() if var in pos_lits)
        reported_eta = {gid: (var in pos_lits) for gid, var in encoded.eta_vars.items()}
        reported_z = {e: (var in pos_lits) for e, var in encoded.z_vars.items()}
        assert cost is not None
        objective = sum(instance.w.values()) - cost

        return SolveResult(
            status="SAT",
            matching=matching,
            reported_eta=reported_eta,
            reported_z=reported_z,
            objective=objective,
            rc2_cost=cost,
            encoded=encoded,
            encode_time_s=encode_time_s,
            solve_time_s=solve_time_s,
            spawn_overhead_s=0.0,
            total_time_s=total_time_s,
            conflicts=conflicts,
        )

    status, payload, shell, encode_time_s, solve_time_s, spawn_overhead_s, error_msg = _run_in_spawn(
        _opt_worker,
        (instance, cfg, solver),
        timeout_s,
        mode="OPT",
        config=cfg,
    )
    total_time_s = encode_time_s + solve_time_s

    if status != "SAT":
        return SolveResult(
            status=status,
            matching=None,
            reported_eta=None,
            reported_z=None,
            objective=None,
            rc2_cost=None,
            encoded=shell,
            encode_time_s=encode_time_s,
            solve_time_s=solve_time_s,
            spawn_overhead_s=spawn_overhead_s,
            total_time_s=total_time_s,
            conflicts=None,
            error_msg=error_msg,
        )

    is_sat, matching, reported_eta, reported_z, cost, conflicts = payload  # type: ignore[misc]
    if not is_sat:
        return SolveResult(
            status="UNSAT",
            matching=None,
            reported_eta=None,
            reported_z=None,
            objective=None,
            rc2_cost=None,
            encoded=shell,
            encode_time_s=encode_time_s,
            solve_time_s=solve_time_s,
            spawn_overhead_s=spawn_overhead_s,
            total_time_s=total_time_s,
            conflicts=conflicts,
        )

    assert cost is not None
    objective = sum(instance.w.values()) - int(cost)
    return SolveResult(
        status="SAT",
        matching=matching,
        reported_eta=reported_eta,
        reported_z=reported_z,
        objective=objective,
        rc2_cost=int(cost),
        encoded=shell,
        encode_time_s=encode_time_s,
        solve_time_s=solve_time_s,
        spawn_overhead_s=spawn_overhead_s,
        total_time_s=total_time_s,
        conflicts=conflicts,
    )


def solve_dec(
    instance: PNTSMInstance,
    config: EncoderConfig | None = None,
    solver: str = CADICAL_SOLVER,
    timeout_s: float | None = None,
) -> DecResult:
    """Solve PN-TSM-DEC feasibility decision problem (hard Families 1, 2a, 3, 4 only)."""
    if timeout_s is not None and timeout_s < 0:
        raise ValueError(f"timeout_s must be >= 0 or None, got {timeout_s}")

    cfg = config or EncoderConfig()

    if timeout_s is None:
        encoded = encode_dec(instance, cfg)
        encode_time_s = encoded.encode_time_s
        t_solve_start = time.perf_counter()
        try:
            with Solver(name=solver, bootstrap_with=encoded.wcnf.hard) as slv:
                sat = slv.solve()
                model = slv.get_model() if sat else None
                conflicts = _extract_conflicts(slv)
        except Exception as exc:
            solve_time_s = time.perf_counter() - t_solve_start
            return DecResult(
                status="ERROR",
                matching=None,
                reported_eta=None,
                encoded=encoded,
                encode_time_s=encode_time_s,
                solve_time_s=solve_time_s,
                spawn_overhead_s=0.0,
                total_time_s=encode_time_s + solve_time_s,
                conflicts=None,
                error_msg=f"{type(exc).__name__}: {exc}",
            )

        solve_time_s = time.perf_counter() - t_solve_start
        total_time_s = encode_time_s + solve_time_s

        if not sat or model is None:
            return DecResult(
                status="UNSAT",
                matching=None,
                reported_eta=None,
                encoded=encoded,
                encode_time_s=encode_time_s,
                solve_time_s=solve_time_s,
                spawn_overhead_s=0.0,
                total_time_s=total_time_s,
                conflicts=conflicts,
            )

        pos_lits = {lit for lit in model if lit > 0}
        matching = frozenset(e for e, var in encoded.x_vars.items() if var in pos_lits)
        reported_eta = {gid: (var in pos_lits) for gid, var in encoded.eta_vars.items()}
        return DecResult(
            status="SAT",
            matching=matching,
            reported_eta=reported_eta,
            encoded=encoded,
            encode_time_s=encode_time_s,
            solve_time_s=solve_time_s,
            spawn_overhead_s=0.0,
            total_time_s=total_time_s,
            conflicts=conflicts,
        )

    status, payload, shell, encode_time_s, solve_time_s, spawn_overhead_s, error_msg = _run_in_spawn(
        _dec_worker,
        (instance, cfg, solver),
        timeout_s,
        mode="DEC",
        config=cfg,
    )
    total_time_s = encode_time_s + solve_time_s

    if status != "SAT":
        return DecResult(
            status=status,
            matching=None,
            reported_eta=None,
            encoded=shell,
            encode_time_s=encode_time_s,
            solve_time_s=solve_time_s,
            spawn_overhead_s=spawn_overhead_s,
            total_time_s=total_time_s,
            conflicts=None,
            error_msg=error_msg,
        )

    is_sat, matching, reported_eta, conflicts = payload  # type: ignore[misc]
    return DecResult(
        status="SAT" if is_sat else "UNSAT",
        matching=matching if is_sat else None,
        reported_eta=reported_eta if is_sat else None,
        encoded=shell,
        encode_time_s=encode_time_s,
        solve_time_s=solve_time_s,
        spawn_overhead_s=spawn_overhead_s,
        total_time_s=total_time_s,
        conflicts=conflicts,
    )


def solve_mus(
    instance: PNTSMInstance,
    config: EncoderConfig | None = None,
    solver: str = CADICAL_SOLVER,
    timeout_s: float | None = None,
) -> MUSResult:
    """Diagnose an unsatisfiable PN-TSM instance via group MUSX on CaDiCaL195."""
    if timeout_s is not None and timeout_s < 0:
        raise ValueError(f"timeout_s must be >= 0 or None, got {timeout_s}")

    cfg = config or EncoderConfig()

    if timeout_s is None:
        encoded = encode_mus(instance, cfg)
        encode_time_s = encoded.encode_time_s
        t_solve_start = time.perf_counter()
        try:
            with MUSX(encoded.wcnf, solver=solver, verbosity=0) as mx:
                mus = mx.compute()
        except Exception as exc:
            solve_time_s = time.perf_counter() - t_solve_start
            return MUSResult(
                status="ERROR",
                mus_groups=(),
                encoded=encoded,
                encode_time_s=encode_time_s,
                solve_time_s=solve_time_s,
                spawn_overhead_s=0.0,
                total_time_s=encode_time_s + solve_time_s,
                error_msg=f"{type(exc).__name__}: {exc}",
            )

        solve_time_s = time.perf_counter() - t_solve_start
        total_time_s = encode_time_s + solve_time_s
        if mus is None:
            return MUSResult(
                status="SAT",
                mus_groups=(),
                encoded=encoded,
                encode_time_s=encode_time_s,
                solve_time_s=solve_time_s,
                spawn_overhead_s=0.0,
                total_time_s=total_time_s,
            )
        mus_groups = tuple(encoded.soft_group_map[cid] for cid in sorted(mus))
        return MUSResult(
            status="UNSAT",
            mus_groups=mus_groups,
            encoded=encoded,
            encode_time_s=encode_time_s,
            solve_time_s=solve_time_s,
            spawn_overhead_s=0.0,
            total_time_s=total_time_s,
        )

    status, payload, shell, encode_time_s, solve_time_s, spawn_overhead_s, error_msg = _run_in_spawn(
        _mus_worker,
        (instance, cfg, solver),
        timeout_s,
        mode="MUS",
        config=cfg,
    )
    total_time_s = encode_time_s + solve_time_s

    if status != "SAT":
        return MUSResult(
            status=status,
            mus_groups=(),
            encoded=shell,
            encode_time_s=encode_time_s,
            solve_time_s=solve_time_s,
            spawn_overhead_s=spawn_overhead_s,
            total_time_s=total_time_s,
            error_msg=error_msg,
        )

    if payload is None:
        return MUSResult(
            status="SAT",
            mus_groups=(),
            encoded=shell,
            encode_time_s=encode_time_s,
            solve_time_s=solve_time_s,
            spawn_overhead_s=spawn_overhead_s,
            total_time_s=total_time_s,
        )

    return MUSResult(
        status="UNSAT",
        mus_groups=tuple(payload),  # type: ignore[arg-type]
        encoded=shell,
        encode_time_s=encode_time_s,
        solve_time_s=solve_time_s,
        spawn_overhead_s=spawn_overhead_s,
        total_time_s=total_time_s,
    )
