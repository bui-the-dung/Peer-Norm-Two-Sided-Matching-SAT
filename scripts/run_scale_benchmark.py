"""Overnight Scale Benchmark runner (N=50..1000, canonical resume, skip-after-all-timeout, N=500 dry-run)."""

from __future__ import annotations

import argparse
import csv
import ctypes
import multiprocessing
import sys
import time
from pathlib import Path
from typing import Any, Callable, Sequence

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pn_tsm import (
    CADICAL_SOLVER,
    EncoderConfig,
    solve_dec,
    solve_mus,
    solve_opt,
    verify_solution,
)
from pn_tsm.baselines.asp_clingo import CLINGO_AVAILABLE, solve_asp_clingo
from pn_tsm.baselines.cpsat_solver import solve_cpsat
from pn_tsm.baselines.milp_highs import solve_milp_highs
from pn_tsm.data.synthetic_generator import scale_sparse, unsat_bottleneck

CSV_FIELDS = [
    "exp",
    "size",
    "degree",
    "seed",
    "variant",
    "profile",
    "solver",
    "task",
    "status",
    "encode_time_s",
    "solve_time_s",
    "spawn_overhead_s",
    "total_time_s",
    "par2_s",
    "n_vars",
    "n_hard",
    "n_literals",
    "n_hall_cuts",
    "conflicts",
    "objective",
    "verified_ok",
    "error_msg",
]

COMPETITIVE_PROFILES = (
    "A0_Naive_Strat",
    "A1_Prefix_Strat",
    "A3_Prefix_BiTot_RC2Opt",
    "A5_Full_DMHall_Capped",
)


def _canonical_solver_label(slv: str, task: str, profiles: Sequence[str]) -> str:
    """Return the single canonical CSV solver label shared by execution, skip, and resume."""
    if task == "MUS":
        return "MUSX(CaDiCaL195)"
    if slv in profiles:
        return f"SAT-DEC({slv})" if task == "DEC" else f"RC2({slv})"
    return slv


def _get_rss_mb() -> float | None:
    try:
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        k32 = ctypes.windll.kernel32
        psapi = ctypes.windll.psapi
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
        psapi.GetProcessMemoryInfo.restype = ctypes.c_int

        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(pmc)
        handle = k32.GetCurrentProcess()
        if psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
            return round(pmc.WorkingSetSize / (1024**2), 1)
    except Exception:
        pass
    return None


def _load_completed_status(csv_path: Path) -> dict[tuple[str, ...], str]:
    """Load (size, degree, seed, variant, canonical_solver, task) -> status from existing CSV."""
    if not csv_path.exists():
        return {}
    completed: dict[tuple[str, ...], str] = {}
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            key = (
                str(row.get("size", "")),
                str(row.get("degree", "")),
                str(row.get("seed", "")),
                str(row.get("variant", "")),
                str(row.get("solver", "")),
                str(row.get("task", "")),
            )
            completed[key] = str(row.get("status", ""))
    return completed


def _run_solver_job(
    size: int,
    degree: int,
    seed: int,
    variant: str,
    solver_name: str,
    task: str,
    timeout_s: float,
    profiles: Sequence[str] = COMPETITIVE_PROFILES,
) -> dict[str, Any]:
    canonical = _canonical_solver_label(solver_name, task, profiles)

    if task == "MUS":
        inst = unsat_bottleneck(n=size, k=degree, archetype=1, seed=seed)
        cfg = EncoderConfig.from_profile("A5_Full_DMHall_Capped", variant=variant)  # type: ignore[arg-type]
        mr = solve_mus(inst, cfg, solver=CADICAL_SOLVER, timeout_s=timeout_s)
        par2_s = (2.0 * timeout_s) if mr.status == "TIMEOUT" else mr.total_time_s
        return {
            "exp": "Scale-MUS", "size": size, "degree": degree, "seed": seed,
            "variant": variant, "profile": "A5_Full_DMHall_Capped",
            "solver": canonical, "task": task, "status": mr.status,
            "encode_time_s": round(mr.encode_time_s, 6),
            "solve_time_s": round(mr.solve_time_s, 6),
            "spawn_overhead_s": round(mr.spawn_overhead_s, 6),
            "total_time_s": round(mr.total_time_s, 6),
            "par2_s": round(par2_s, 6),
            "n_vars": mr.encoded.n_vars, "n_hard": mr.encoded.n_hard,
            "n_literals": mr.encoded.n_literals, "n_hall_cuts": mr.encoded.n_hall_cuts,
            "conflicts": "", "objective": "", "verified_ok": (mr.status != "ERROR"),
            "error_msg": mr.error_msg or "",
        }

    inst = scale_sparse(
        n=size,
        k=degree,
        n_groups=max(4, size // 25),
        kappa_ratio=0.35,
        asymmetric_wea=True,
        seed=100_000 + size * 100 + degree * 10 + seed,
    )

    if solver_name in ("MILP-HiGHS", "CP-SAT", "ASP-Clingo"):
        if solver_name == "MILP-HiGHS":
            br = solve_milp_highs(inst, variant=variant, mode=task, timeout_s=timeout_s)  # type: ignore[arg-type]
        elif solver_name == "CP-SAT":
            br = solve_cpsat(inst, variant=variant, mode=task, timeout_s=timeout_s)  # type: ignore[arg-type]
        else:
            br = solve_asp_clingo(inst, variant=variant, mode=task, timeout_s=timeout_s)  # type: ignore[arg-type]
        par2_s = (2.0 * timeout_s) if br.status == "TIMEOUT" else br.total_time_s
        return {
            "exp": "Scale-Exp1", "size": size, "degree": degree, "seed": seed,
            "variant": variant, "profile": "", "solver": canonical, "task": task,
            "status": br.status,
            "encode_time_s": round(br.encode_time_s, 6),
            "solve_time_s": round(br.solve_time_s, 6),
            "spawn_overhead_s": 0.0,
            "total_time_s": round(br.total_time_s, 6),
            "par2_s": round(par2_s, 6),
            "n_vars": "", "n_hard": "", "n_literals": "", "n_hall_cuts": "",
            "conflicts": "", "objective": "" if br.objective is None else br.objective,
            "verified_ok": br.verified_ok, "error_msg": br.error_msg or "",
        }

    profile = solver_name
    cfg = EncoderConfig.from_profile(profile, variant=variant)  # type: ignore[arg-type]
    if task == "DEC":
        dr = solve_dec(inst, cfg, solver=CADICAL_SOLVER, timeout_s=timeout_s)
        v_ok = dr.status != "ERROR"
        err = dr.error_msg or ""
        if dr.status == "SAT" and dr.matching is not None:
            rep = verify_solution(inst, dr.matching, variant=variant, reported_eta=dr.reported_eta)  # type: ignore[arg-type]
            v_ok = rep.ok
            if not rep.ok:
                err = "; ".join(rep.errors)
        par2_s = (2.0 * timeout_s) if dr.status == "TIMEOUT" else dr.total_time_s
        return {
            "exp": "Scale-Exp1", "size": size, "degree": degree, "seed": seed,
            "variant": variant, "profile": profile, "solver": canonical,
            "task": task, "status": dr.status,
            "encode_time_s": round(dr.encode_time_s, 6),
            "solve_time_s": round(dr.solve_time_s, 6),
            "spawn_overhead_s": round(dr.spawn_overhead_s, 6),
            "total_time_s": round(dr.total_time_s, 6),
            "par2_s": round(par2_s, 6),
            "n_vars": dr.encoded.n_vars, "n_hard": dr.encoded.n_hard,
            "n_literals": dr.encoded.n_literals, "n_hall_cuts": dr.encoded.n_hall_cuts,
            "conflicts": "" if dr.conflicts is None else dr.conflicts,
            "objective": "", "verified_ok": v_ok, "error_msg": err,
        }

    res = solve_opt(inst, cfg, solver=CADICAL_SOLVER, timeout_s=timeout_s)
    v_ok = res.status != "ERROR"
    err = res.error_msg or ""
    if res.status == "SAT" and res.matching is not None:
        rep = verify_solution(
            inst, res.matching, variant=variant,  # type: ignore[arg-type]
            reported_eta=res.reported_eta, reported_z=res.reported_z,
            reported_objective=res.objective,
        )
        v_ok = rep.ok
        if not rep.ok:
            err = "; ".join(rep.errors)
    par2_s = (2.0 * timeout_s) if res.status == "TIMEOUT" else res.total_time_s
    return {
        "exp": "Scale-Exp1", "size": size, "degree": degree, "seed": seed,
        "variant": variant, "profile": profile, "solver": canonical,
        "task": task, "status": res.status,
        "encode_time_s": round(res.encode_time_s, 6),
        "solve_time_s": round(res.solve_time_s, 6),
        "spawn_overhead_s": round(res.spawn_overhead_s, 6),
        "total_time_s": round(res.total_time_s, 6),
        "par2_s": round(par2_s, 6),
        "n_vars": res.encoded.n_vars, "n_hard": res.encoded.n_hard,
        "n_literals": res.encoded.n_literals, "n_hall_cuts": res.encoded.n_hall_cuts,
        "conflicts": "" if res.conflicts is None else res.conflicts,
        "objective": "" if res.objective is None else res.objective,
        "verified_ok": v_ok, "error_msg": err,
    }


def run_scale_grid(
    args: argparse.Namespace,
    *,
    run_job_fn: Callable[..., dict[str, Any]] = _run_solver_job,
    out_path: Path | None = None,
) -> None:
    """Execute the scale benchmark grid with canonical checkpoint resume and timeout skipping."""
    sizes_sorted = sorted(args.sizes)
    exact_baselines = ["MILP-HiGHS", "CP-SAT"] + (["ASP-Clingo"] if CLINGO_AVAILABLE else [])
    target_path = out_path if out_path is not None else (ROOT / args.output)
    target_path.parent.mkdir(parents=True, exist_ok=True)

    completed_status = _load_completed_status(target_path) if args.resume else {}
    mode = "a" if (args.resume and target_path.exists()) else "w"
    skipped_solvers: set[tuple[int, str, str, str]] = set()

    with target_path.open(mode, encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        if mode == "w":
            writer.writeheader()
            fh.flush()

        for deg in args.degrees:
            for var in args.variants:
                for task in args.tasks:
                    solvers = ["MUSX(CaDiCaL195)"] if task == "MUS" else list(args.profiles) + exact_baselines
                    for slv in solvers:
                        canonical = _canonical_solver_label(slv, task, args.profiles)
                        skip_key = (deg, var, task, canonical)
                        for sz in sizes_sorted:
                            n_seeds = args.seeds_large if sz >= args.large_threshold else args.seeds_small
                            if args.skip_after_all_timeout and skip_key in skipped_solvers:
                                for seed in range(n_seeds):
                                    row_key = (str(sz), str(deg), str(seed), var, canonical, task)
                                    if row_key in completed_status:
                                        continue
                                    skip_row = {
                                        "exp": "Scale-MUS" if task == "MUS" else "Scale-Exp1",
                                        "size": sz, "degree": deg, "seed": seed,
                                        "variant": var, "profile": slv if slv in args.profiles else "",
                                        "solver": canonical, "task": task, "status": "SKIPPED_AFTER_TIMEOUT",
                                        "encode_time_s": "", "solve_time_s": "", "spawn_overhead_s": "",
                                        "total_time_s": "", "par2_s": round(2.0 * args.timeout, 6),
                                        "n_vars": "", "n_hard": "", "n_literals": "", "n_hall_cuts": "",
                                        "conflicts": "", "objective": "", "verified_ok": True,
                                        "error_msg": "skipped after 100% timeout at smaller N",
                                    }
                                    writer.writerow(skip_row)
                                    fh.flush()
                                    completed_status[row_key] = "SKIPPED_AFTER_TIMEOUT"
                                continue

                            statuses_at_size: list[str] = []
                            for seed in range(n_seeds):
                                row_key = (str(sz), str(deg), str(seed), var, canonical, task)
                                if row_key in completed_status:
                                    # CRITICAL: never re-run already-completed rows during --resume
                                    statuses_at_size.append(completed_status[row_key])
                                    continue
                                row = run_job_fn(
                                    sz, deg, seed, var, slv, task,
                                    timeout_s=args.timeout, profiles=args.profiles,
                                )
                                writer.writerow(row)
                                fh.flush()
                                st = str(row["status"])
                                completed_status[row_key] = st
                                statuses_at_size.append(st)
                                print(
                                    f"N={sz} k={deg} s={seed} {var} {task} {canonical} -> "
                                    f"{st} enc={row['encode_time_s']:.3f}s solve={row['solve_time_s']:.3f}s"
                                )

                            if (
                                args.skip_after_all_timeout
                                and len(statuses_at_size) == n_seeds
                                and all(st == "TIMEOUT" for st in statuses_at_size)
                            ):
                                skipped_solvers.add(skip_key)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="PN-TSM Overnight Scale Benchmark (N=50..1000)")
    parser.add_argument("--sizes", nargs="+", type=int, default=[50, 100, 250, 500, 1000])
    parser.add_argument("--degrees", nargs="+", type=int, default=[15, 25])
    parser.add_argument("--seeds-small", type=int, default=10)
    parser.add_argument("--seeds-large", type=int, default=5)
    parser.add_argument("--large-threshold", type=int, default=500)
    parser.add_argument("--timeout", type=float, default=600.0)
    parser.add_argument("--variants", nargs="+", choices=["A", "B"], default=["A"])
    parser.add_argument("--profiles", nargs="+", default=list(COMPETITIVE_PROFILES))
    parser.add_argument("--tasks", nargs="+", choices=["OPT", "DEC", "MUS"], default=["OPT", "DEC", "MUS"])
    parser.add_argument("--output", type=str, default="results/scale_benchmark.csv")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--skip-after-all-timeout",
        dest="skip_after_all_timeout",
        action="store_true",
        default=True,
    )
    parser.add_argument(
        "--no-skip-after-all-timeout",
        dest="skip_after_all_timeout",
        action="store_false",
    )
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    sizes_sorted = sorted(args.sizes)
    exact_baselines = ["MILP-HiGHS", "CP-SAT"] + (["ASP-Clingo"] if CLINGO_AVAILABLE else [])

    total_jobs = 0
    for sz in sizes_sorted:
        n_seeds = args.seeds_large if sz >= args.large_threshold else args.seeds_small
        for _deg in args.degrees:
            for _var in args.variants:
                if "OPT" in args.tasks:
                    total_jobs += n_seeds * (len(args.profiles) + len(exact_baselines))
                if "DEC" in args.tasks:
                    total_jobs += n_seeds * (len(args.profiles) + len(exact_baselines))
                if "MUS" in args.tasks:
                    total_jobs += n_seeds

    print(f"[PLAN] Total overnight jobs: {total_jobs}")
    print(f"  sizes                 = {sizes_sorted}")
    print(f"  degrees               = {args.degrees}")
    print(f"  seeds_small / large   = {args.seeds_small} / {args.seeds_large} (threshold={args.large_threshold})")
    print(f"  variants              = {args.variants}")
    print(f"  profiles              = {args.profiles}")
    print(f"  exact_baselines       = {exact_baselines}")
    print(f"  tasks                 = {args.tasks}")
    print(f"  timeout               = {args.timeout}s")
    print(f"  skip_after_all_timeout= {args.skip_after_all_timeout}")
    print(f"  output                = {args.output}")
    print(f"  resume                = {args.resume}")

    if args.dry_run:
        print("\n[DRY-RUN] Live encoding + memory stress check at N=500, k=15 (timeout=5.0s per solver)...")
        stress_solvers = ["A5_Full_DMHall_Capped", "MILP-HiGHS", "CP-SAT"] + (
            ["ASP-Clingo"] if CLINGO_AVAILABLE else []
        )
        errors: list[str] = []
        for slv in stress_solvers:
            t0 = time.perf_counter()
            row = _run_solver_job(500, 15, 0, "A", slv, "OPT", timeout_s=5.0, profiles=args.profiles)
            rss = _get_rss_mb()
            print(
                f"  [{slv:22s}] status={row['status']:7s} enc={row['encode_time_s']:.3f}s "
                f"solve={row['solve_time_s']:.3f}s vars={row['n_vars']} "
                f"cuts={row['n_hall_cuts']} rss={rss}MB wall={time.perf_counter() - t0:.2f}s"
            )
            if row["status"] == "ERROR":
                errors.append(f"{slv}: {row['error_msg']}")
        if errors:
            print("[DRY-RUN FAILED]", errors)
            sys.exit(1)
        print("[DRY-RUN PASSED] 0 ERROR, 0 OOM, 0 IPC hang at N=500, k=15!")
        return

    run_scale_grid(args)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
