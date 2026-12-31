"""Shared Windows-safe 2-phase 'spawn' subprocess runner for exact baseline solvers.

Protocol:
  1. Worker encodes the model inside the child process and sends ("ENCODED", encode_s, meta).
     Parent waits up to max(120.0, timeout_s) for encoding so spawn startup & large models
     cannot deadlock or eat into the solve timeout budget.
  2. Parent then starts poll(timeout_s) strictly for the solve phase.
  3. On timeout: terminate(), join(), and report solve_time_s = float(timeout_s).
  4. On EOFError / non-zero exitcode / ("ERR", ...): report status="ERROR" (never TIMEOUT).
"""

from __future__ import annotations

import multiprocessing
import time
from typing import Any, Callable


def run_baseline_in_spawn(
    worker_fn: Callable[..., None],
    args: tuple[Any, ...],
    timeout_s: float,
    *,
    encode_timeout_s: float | None = None,
) -> tuple[str, dict[str, Any], float, float, float, Any, str | None]:
    """Run a baseline worker in a spawn subprocess with 2-phase ENCODED -> SOLVE timeout.

    Returns (tag, meta, encode_time_s, solve_time_s, spawn_overhead_s, payload, error_msg)
    where tag is one of {"OK", "TIMEOUT", "ERROR"}.
    """
    enc_limit = float(encode_timeout_s if encode_timeout_s is not None else max(120.0, timeout_s))
    solve_limit = float(timeout_s)

    ctx = multiprocessing.get_context("spawn")
    parent_conn, child_conn = ctx.Pipe(duplex=False)
    t_spawn_start = time.perf_counter()
    proc = ctx.Process(target=worker_fn, args=(*args, child_conn))
    proc.start()
    child_conn.close()

    encode_time_s = 0.0
    spawn_overhead_s = 0.0
    meta: dict[str, Any] = {}

    try:
        # Phase 1: Wait for ("ENCODED", encode_s, meta) or early ("ERR", msg, elapsed)
        enc_ready = parent_conn.poll(enc_limit)
        if not enc_ready:
            if proc.is_alive():
                proc.terminate()
                proc.join()
                return ("TIMEOUT", meta, enc_limit, 0.0, 0.0, None, "Encode phase exceeded limit")
            proc.join()
            return (
                "ERROR",
                meta,
                0.0,
                0.0,
                0.0,
                None,
                f"Worker exited during encode (exitcode={proc.exitcode})",
            )

        try:
            tag1, val1, payload1 = parent_conn.recv()
        except EOFError:
            proc.join()
            return (
                "ERROR",
                meta,
                0.0,
                0.0,
                0.0,
                None,
                f"Worker pipe closed during encode (exitcode={proc.exitcode})",
            )

        t_enc_done = time.perf_counter()
        if tag1 == "ERR":
            proc.join()
            return ("ERROR", meta, float(payload1), 0.0, 0.0, None, str(val1))
        if tag1 != "ENCODED":
            proc.join()
            return ("ERROR", meta, 0.0, 0.0, 0.0, None, f"Unexpected phase-1 tag: {tag1!r}")

        encode_time_s = float(val1)
        meta = dict(payload1) if isinstance(payload1, dict) else {}
        spawn_overhead_s = max(0.0, (t_enc_done - t_spawn_start) - encode_time_s)

        # Phase 2: Strict solve-phase timeout measured AFTER encoding completes
        solve_ready = parent_conn.poll(solve_limit)
        if not solve_ready:
            if proc.is_alive():
                proc.terminate()
                proc.join()
                return ("TIMEOUT", meta, encode_time_s, solve_limit, spawn_overhead_s, None, None)
            proc.join()
            return (
                "ERROR",
                meta,
                encode_time_s,
                0.0,
                spawn_overhead_s,
                None,
                f"Worker exited unexpectedly during solve (exitcode={proc.exitcode})",
            )

        try:
            tag2, payload2, worker_solve_s = parent_conn.recv()
        except EOFError:
            proc.join()
            return (
                "ERROR",
                meta,
                encode_time_s,
                0.0,
                spawn_overhead_s,
                None,
                f"Worker pipe closed during solve (exitcode={proc.exitcode})",
            )
        proc.join()
    finally:
        parent_conn.close()

    if tag2 == "ERR":
        return ("ERROR", meta, encode_time_s, float(worker_solve_s), spawn_overhead_s, None, str(payload2))
    if proc.exitcode not in (0, None):
        return (
            "ERROR",
            meta,
            encode_time_s,
            float(worker_solve_s),
            spawn_overhead_s,
            None,
            f"Worker exited with non-zero exitcode={proc.exitcode}",
        )
    return ("OK", meta, encode_time_s, float(worker_solve_s), spawn_overhead_s, payload2, None)
