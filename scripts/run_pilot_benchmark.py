"""Run the recalibrated PN-TSM Pilot Benchmark with per-row CSV checkpointing."""

from __future__ import annotations

import argparse
import csv
import json
import multiprocessing
import os
import platform
import sys
import time
from fractions import Fraction
from pathlib import Path
from typing import Any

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
from pn_tsm.baselines.asp_clingo import CLINGO_AVAILABLE, _CLINGO_VERSION, solve_asp_clingo
from pn_tsm.baselines.cpsat_solver import solve_cpsat, verify_mus_with_cpsat
from pn_tsm.baselines.heuristics import solve_peer_repair_ls, solve_rtb_gs, solve_tbls
from pn_tsm.baselines.milp_highs import solve_milp_highs
from pn_tsm.data.columbia_loader import load_columbia_waves
from pn_tsm.data.synthetic_generator import (
    noisy_pair_suite,
    phase_transition,
    scale_sparse,
    unsat_bottleneck,
)
from pn_tsm.verifier import compute_blocking_pairs, compute_objective

CSV_FIELDS = [
    "exp",
    "wea_mode",
    "archetype",
    "size",
    "degree",
    "kappa_ratio",
    "noise_pct",
    "seed",
    "variant",
    "profile",
    "solver",
    "task",
    "status",
    "true_status",
    "encode_time_s",
    "solve_time_s",
    "spawn_overhead_s",
    "total_time_s",
    "par2_s",
    "n_vars",
    "n_hard",
    "n_soft",
    "n_literals",
    "n_hall_cuts",
    "conflicts",
    "objective",
    "ref_opt_obj",
    "opt_ratio",
    "mus_size",
    "self_instability",
    "true_obj_eval",
    "true_welfare_ratio",
    "verified_ok",
    "error_msg",
]

E1_PROFILES = (
    "A0_Naive",
    "A0_Naive_Strat",
    "A1_Prefix_Strat",
    "A2_Prefix_BiTot",
    "A3_Prefix_BiTot_RC2Opt",
    "A4_Full_DMHall",
    "A5_Full_DMHall_Capped",
)


def _pkg_version(name: str) -> str | None:
    try:
        mod = __import__(name)
        return str(getattr(mod, "__version__", "installed"))
    except Exception:
        return None


def _get_ram_gb() -> float | None:
    try:
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        mem = MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))
        return round(mem.ullTotalPhys / (1024**3), 2)
    except Exception:
        return None


def write_env_metadata(out_path: Path) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "os": platform.platform(),
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
        "ram_gb": _get_ram_gb(),
        "python": platform.python_version(),
        "executable": sys.executable,
        "clingo_available": CLINGO_AVAILABLE,
        "clingo_version": _CLINGO_VERSION,
        "packages": {
            "pysat": _pkg_version("pysat"),
            "pindakaas": _pkg_version("pindakaas"),
            "scipy": _pkg_version("scipy"),
            "ortools": _pkg_version("ortools"),
            "clingo": _pkg_version("clingo"),
            "numpy": _pkg_version("numpy"),
            "pandas": _pkg_version("pandas"),
            "matplotlib": _pkg_version("matplotlib"),
            "pytest": _pkg_version("pytest"),
        },
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return meta


def _par2(status: str, total_time_s: float, timeout_s: float) -> float:
    return (2.0 * timeout_s) if status == "TIMEOUT" else total_time_s


def _jaccard_dist(a: frozenset, b: frozenset) -> float:
    union = len(a | b)
    if union == 0:
        return 0.0
    return 1.0 - (len(a & b) / union)


def _append_row(writer: csv.DictWriter, fh, row: dict[str, Any]) -> None:
    writer.writerow({k: row.get(k, "") for k in CSV_FIELDS})
    fh.flush()


def _run_columbia_section(
    writer: csv.DictWriter,
    fh,
    cfg_a5: EncoderConfig,
    verify_failures: list[str],
    discrepancies: list[str],
    timeout_s: float = 15.0,
) -> int:
    waves = load_columbia_waves(
        ROOT / "data" / "speed_dating.csv",
        arff_path=ROOT / "data" / "dataset_40536.arff",
        download=False,
        max_waves=None,
    )
    if not waves:
        print("  Columbia Speed Dating dataset unavailable locally; skipped cleanly.")
        return 0

    print(f"  running Columbia Speed Dating on {len(waves)} real wave(s): {sorted(waves.keys())}")
    for w_id, w_inst in sorted(waves.items()):
        exact_ref: dict[str, tuple[str, int | None]] = {}
        wave_rows: list[dict[str, Any]] = []

        # RC2(A5)
        rc = solve_opt(w_inst, cfg_a5, solver=CADICAL_SOLVER, timeout_s=timeout_s)
        v_ok = rc.status != "ERROR"
        err = rc.error_msg or ""
        if rc.status == "SAT" and rc.matching is not None:
            rep = verify_solution(
                w_inst, rc.matching, variant="A",
                reported_eta=rc.reported_eta, reported_z=rc.reported_z,
                reported_objective=rc.objective,
            )
            v_ok = rep.ok
            if not rep.ok:
                err = "; ".join(rep.errors)
                verify_failures.append(f"E4-Columbia wave={w_id} RC2(A5): {err}")
        if rc.status in ("SAT", "UNSAT"):
            exact_ref["RC2(A5)"] = (rc.status, rc.objective)
        wave_rows.append(
            {
                "exp": "Pilot-E4-Columbia", "size": len(w_inst.M),
                "degree": f"{len(w_inst.M)}x{len(w_inst.W)}",
                "seed": w_id, "variant": "A", "profile": "A5_Full_DMHall_Capped",
                "solver": "RC2(A5)", "task": "OPT", "status": rc.status,
                "encode_time_s": round(rc.encode_time_s, 6),
                "solve_time_s": round(rc.solve_time_s, 6),
                "spawn_overhead_s": round(rc.spawn_overhead_s, 6),
                "total_time_s": round(rc.total_time_s, 6),
                "par2_s": round(_par2(rc.status, rc.total_time_s, timeout_s), 6),
                "n_vars": rc.encoded.n_vars, "n_hard": rc.encoded.n_hard,
                "n_soft": rc.encoded.n_soft, "n_literals": rc.encoded.n_literals,
                "n_hall_cuts": rc.encoded.n_hall_cuts,
                "conflicts": "" if rc.conflicts is None else rc.conflicts,
                "objective": "" if rc.objective is None else rc.objective,
                "verified_ok": v_ok, "error_msg": err,
            }
        )

        # MILP-HiGHS & CP-SAT
        for br in (
            solve_milp_highs(w_inst, variant="A", mode="OPT", timeout_s=timeout_s),
            solve_cpsat(w_inst, variant="A", mode="OPT", timeout_s=timeout_s),
        ):
            if not br.verified_ok:
                verify_failures.append(f"E4-Columbia wave={w_id} {br.solver_name}: {br.error_msg}")
            if br.status in ("SAT", "UNSAT"):
                exact_ref[br.solver_name] = (br.status, br.objective)
            wave_rows.append(
                {
                    "exp": "Pilot-E4-Columbia", "size": len(w_inst.M),
                    "degree": f"{len(w_inst.M)}x{len(w_inst.W)}",
                    "seed": w_id, "variant": "A", "profile": "",
                    "solver": br.solver_name, "task": "OPT", "status": br.status,
                    "encode_time_s": round(br.encode_time_s, 6),
                    "solve_time_s": round(br.solve_time_s, 6),
                    "spawn_overhead_s": 0.0,
                    "total_time_s": round(br.total_time_s, 6),
                    "par2_s": round(_par2(br.status, br.total_time_s, timeout_s), 6),
                    "objective": "" if br.objective is None else br.objective,
                    "verified_ok": br.verified_ok, "error_msg": br.error_msg or "",
                }
            )

        if len(set(exact_ref.values())) > 1:
            discrepancies.append(f"E4-Columbia wave={w_id}: {exact_ref}")

        true_status = "UNKNOWN"
        ref_obj: int | None = None
        if exact_ref:
            true_status, ref_obj = next(iter(exact_ref.values()))

        # RTB-GS heuristic
        hr = solve_rtb_gs(w_inst, variant="A", n_trials=20, seed=42 + w_id)
        if not hr.verified_ok:
            verify_failures.append(f"E4-Columbia wave={w_id} RTB-GS: {hr.error_msg}")
        opt_ratio: Any = ""
        if true_status == "SAT" and ref_obj not in (None, 0) and hr.status == "SAT" and hr.objective is not None:
            opt_ratio = round(hr.objective / ref_obj, 6)
        wave_rows.append(
            {
                "exp": "Pilot-E4-Columbia", "size": len(w_inst.M),
                "degree": f"{len(w_inst.M)}x{len(w_inst.W)}",
                "seed": w_id, "variant": "A", "profile": "",
                "solver": "RTB-GS", "task": "OPT", "status": hr.status,
                "encode_time_s": 0.0,
                "solve_time_s": round(hr.solve_time_s, 6),
                "spawn_overhead_s": 0.0,
                "total_time_s": round(hr.total_time_s, 6),
                "par2_s": round(_par2(hr.status, hr.total_time_s, timeout_s), 6),
                "objective": "" if hr.objective is None else hr.objective,
                "opt_ratio": opt_ratio,
                "verified_ok": hr.verified_ok, "error_msg": hr.error_msg or "",
            }
        )

        for row in wave_rows:
            row["true_status"] = true_status
            row["ref_opt_obj"] = "" if ref_obj is None else ref_obj
            _append_row(writer, fh, row)
        print(f"    wave {w_id:2d} ({len(w_inst.M)}x{len(w_inst.W)}, |E|={len(w_inst.E):3d}) -> {true_status} obj={ref_obj}")
    return len(waves)


def main() -> None:
    parser = argparse.ArgumentParser(description="PN-TSM Pilot Benchmark")
    parser.add_argument("--columbia-only", action="store_true")
    args = parser.parse_args()

    t_global = time.perf_counter()
    results_dir = ROOT / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    meta = write_env_metadata(results_dir / "env_metadata.json")
    print(f"[env] Python {meta['python']} | CPUs={meta['cpu_count']} | RAM={meta['ram_gb']}GB | clingo={CLINGO_AVAILABLE}")

    csv_path = results_dir / "pilot_benchmark.csv"
    discrepancies: list[str] = []
    verify_failures: list[str] = []

    if args.columbia_only:
        preserved: list[dict[str, str]] = []
        if csv_path.exists():
            with csv_path.open("r", encoding="utf-8", newline="") as fh:
                for row in csv.DictReader(fh):
                    if row.get("exp") != "Pilot-E4-Columbia":
                        preserved.append(row)
        print(f"\n=== Pilot-E4: Columbia Speed Dating ONLY (preserving {len(preserved)} existing rows) ===")
        cfg_a5 = EncoderConfig.from_profile("A5_Full_DMHall_Capped", variant="A")
        with csv_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
            writer.writeheader()
            for r in preserved:
                _append_row(writer, fh, r)
            _run_columbia_section(writer, fh, cfg_a5, verify_failures, discrepancies, timeout_s=15.0)
        elapsed_total = time.perf_counter() - t_global
        print(f"\n[DONE] Columbia benchmark finished in {elapsed_total:.2f}s -> {csv_path}")
        print(f"[CHECK] verify_failures={len(verify_failures)}, exact_discrepancies={len(discrepancies)}")
        if verify_failures or discrepancies:
            for msg in (verify_failures + discrepancies)[:10]:
                print("  ISSUE:", msg)
            sys.exit(1)
        return

    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        fh.flush()

        # ------------------------------------------------------------------
        # Pilot-E1: Separated Ablation (Encoding vs Stratification vs DM-Hall)
        # ------------------------------------------------------------------
        print("\n=== Pilot-E1: Ablation (Balanced & WEA-Bottleneck) ===")
        e1_timeout = 8.0
        e1_grid = [
            ("asymmetric_wea", 15, 5, E1_PROFILES),
            ("asymmetric_wea", 25, 5, E1_PROFILES),
            ("balanced", 15, 3, ("A0_Naive_Strat", "A1_Prefix_Strat", "A3_Prefix_BiTot_RC2Opt", "A5_Full_DMHall_Capped")),
            ("asymmetric_wea", 40, 3, ("A0_Naive_Strat", "A1_Prefix_Strat", "A3_Prefix_BiTot_RC2Opt", "A4_Full_DMHall", "A5_Full_DMHall_Capped")),
        ]
        for wea_mode, n, n_seeds, profiles in e1_grid:
            asym = wea_mode == "asymmetric_wea"
            for seed in range(n_seeds):
                inst = scale_sparse(
                    n=n,
                    k=10,
                    n_groups=4,
                    kappa_ratio=0.35,
                    alpha_soft=Fraction(1, 4),
                    alpha_hard=Fraction(1, 2),
                    asymmetric_wea=asym,
                    seed=100 * n + seed + (50 if asym else 0),
                )
                exact_objs: dict[str, tuple[str, int | None]] = {}
                for profile in profiles:
                    cfg = EncoderConfig.from_profile(profile, variant="A")  # type: ignore[arg-type]
                    res = solve_opt(inst, cfg, solver=CADICAL_SOLVER, timeout_s=e1_timeout)
                    v_ok = True
                    err = res.error_msg or ""
                    if res.status == "SAT" and res.matching is not None:
                        rep = verify_solution(
                            inst, res.matching, variant="A",
                            reported_eta=res.reported_eta, reported_z=res.reported_z,
                            reported_objective=res.objective,
                        )
                        v_ok = rep.ok
                        if not rep.ok:
                            err = "; ".join(rep.errors)
                            verify_failures.append(f"E1 {wea_mode} N={n} s={seed} {profile}: {err}")
                    elif res.status == "ERROR":
                        v_ok = False
                    if res.status in ("SAT", "UNSAT"):
                        exact_objs[profile] = (res.status, res.objective)

                    _append_row(
                        writer, fh,
                        {
                            "exp": "Pilot-E1", "wea_mode": wea_mode, "size": n, "degree": 10,
                            "kappa_ratio": 0.35, "seed": seed, "variant": "A", "profile": profile,
                            "solver": f"RC2({profile})", "task": "OPT", "status": res.status,
                            "encode_time_s": round(res.encode_time_s, 6),
                            "solve_time_s": round(res.solve_time_s, 6),
                            "spawn_overhead_s": round(res.spawn_overhead_s, 6),
                            "total_time_s": round(res.total_time_s, 6),
                            "par2_s": round(_par2(res.status, res.total_time_s, e1_timeout), 6),
                            "n_vars": res.encoded.n_vars, "n_hard": res.encoded.n_hard,
                            "n_soft": res.encoded.n_soft, "n_literals": res.encoded.n_literals,
                            "n_hall_cuts": res.encoded.n_hall_cuts,
                            "conflicts": "" if res.conflicts is None else res.conflicts,
                            "objective": "" if res.objective is None else res.objective,
                            "verified_ok": v_ok, "error_msg": err,
                        },
                    )
                if len(set(exact_objs.values())) > 1:
                    discrepancies.append(f"E1 {wea_mode} N={n} s={seed}: {exact_objs}")
            print(f"  done E1 {wea_mode} N={n} ({time.perf_counter() - t_global:.1f}s elapsed)")

        # ------------------------------------------------------------------
        # Pilot-E2: Exact vs Heuristics across calibrated phase transition
        #   rho in (0.4, 0.5, 0.7) -> ~90% -> ~60% -> ~10% SAT
        # ------------------------------------------------------------------
        print("\n=== Pilot-E2: Exact vs Heuristics (Calibrated Phase Transition) ===")
        e2_timeout = 8.0
        for n in (15, 25):
            for rho in (0.4, 0.5, 0.7):
                for seed in range(5):
                    inst = phase_transition(n=n, k=10, kappa_ratio=rho, seed=1000 * n + seed)
                    exact_ref: dict[str, tuple[str, int | None]] = {}
                    e2_rows: list[dict[str, Any]] = []

                    # RC2(A5)
                    cfg_a5 = EncoderConfig.from_profile("A5_Full_DMHall_Capped", variant="A")
                    r_rc2 = solve_opt(inst, cfg_a5, solver=CADICAL_SOLVER, timeout_s=e2_timeout)
                    v_ok = True
                    err = r_rc2.error_msg or ""
                    if r_rc2.status == "SAT" and r_rc2.matching is not None:
                        rep = verify_solution(
                            inst, r_rc2.matching, variant="A",
                            reported_eta=r_rc2.reported_eta, reported_z=r_rc2.reported_z,
                            reported_objective=r_rc2.objective,
                        )
                        v_ok = rep.ok
                        if not rep.ok:
                            err = "; ".join(rep.errors)
                            verify_failures.append(f"E2 N={n} rho={rho} s={seed} RC2: {err}")
                    elif r_rc2.status == "ERROR":
                        v_ok = False
                    if r_rc2.status in ("SAT", "UNSAT"):
                        exact_ref["RC2(A5)"] = (r_rc2.status, r_rc2.objective)
                    e2_rows.append(
                        {
                            "exp": "Pilot-E2", "size": n, "degree": 10, "kappa_ratio": rho,
                            "seed": seed, "variant": "A", "profile": "A5_Full_DMHall_Capped",
                            "solver": "RC2(A5)", "task": "OPT", "status": r_rc2.status,
                            "encode_time_s": round(r_rc2.encode_time_s, 6),
                            "solve_time_s": round(r_rc2.solve_time_s, 6),
                            "spawn_overhead_s": round(r_rc2.spawn_overhead_s, 6),
                            "total_time_s": round(r_rc2.total_time_s, 6),
                            "par2_s": round(_par2(r_rc2.status, r_rc2.total_time_s, e2_timeout), 6),
                            "n_vars": r_rc2.encoded.n_vars, "n_hard": r_rc2.encoded.n_hard,
                            "n_soft": r_rc2.encoded.n_soft, "n_literals": r_rc2.encoded.n_literals,
                            "n_hall_cuts": r_rc2.encoded.n_hall_cuts,
                            "conflicts": "" if r_rc2.conflicts is None else r_rc2.conflicts,
                            "objective": "" if r_rc2.objective is None else r_rc2.objective,
                            "verified_ok": v_ok, "error_msg": err,
                        }
                    )

                    # Exact baselines (all single-threaded inside spawn timeout)
                    for br in (
                        solve_milp_highs(inst, variant="A", mode="OPT", timeout_s=e2_timeout),
                        solve_cpsat(inst, variant="A", mode="OPT", timeout_s=e2_timeout),
                        solve_asp_clingo(inst, variant="A", mode="OPT", timeout_s=e2_timeout),
                    ):
                        if br.status == "UNAVAILABLE":
                            continue
                        if not br.verified_ok:
                            verify_failures.append(f"E2 N={n} rho={rho} s={seed} {br.solver_name}: {br.error_msg}")
                        if br.status in ("SAT", "UNSAT"):
                            exact_ref[br.solver_name] = (br.status, br.objective)
                        e2_rows.append(
                            {
                                "exp": "Pilot-E2", "size": n, "degree": 10, "kappa_ratio": rho,
                                "seed": seed, "variant": "A", "profile": "",
                                "solver": br.solver_name, "task": "OPT", "status": br.status,
                                "encode_time_s": round(br.encode_time_s, 6),
                                "solve_time_s": round(br.solve_time_s, 6),
                                "spawn_overhead_s": 0.0,
                                "total_time_s": round(br.total_time_s, 6),
                                "par2_s": round(_par2(br.status, br.total_time_s, e2_timeout), 6),
                                "objective": "" if br.objective is None else br.objective,
                                "verified_ok": br.verified_ok, "error_msg": br.error_msg or "",
                            }
                        )

                    if len(set(exact_ref.values())) > 1:
                        discrepancies.append(f"E2 N={n} rho={rho} s={seed}: {exact_ref}")

                    true_status = "UNKNOWN"
                    ref_obj: int | None = None
                    if exact_ref:
                        first_st, first_obj = next(iter(exact_ref.values()))
                        true_status = first_st
                        ref_obj = first_obj

                    # Heuristics
                    for hr in (
                        solve_rtb_gs(inst, variant="A", n_trials=20, seed=42 + seed),
                        solve_peer_repair_ls(inst, variant="A", timeout_s=2.0, n_restarts=12, seed=42 + seed),
                        solve_tbls(inst, variant="A", timeout_s=2.0, n_restarts=12, seed=42 + seed),
                    ):
                        if not hr.verified_ok:
                            verify_failures.append(f"E2 N={n} rho={rho} s={seed} {hr.solver_name}: {hr.error_msg}")
                        opt_ratio: Any = ""
                        if (
                            true_status == "SAT"
                            and ref_obj not in (None, 0)
                            and hr.status == "SAT"
                            and hr.objective is not None
                        ):
                            opt_ratio = round(hr.objective / ref_obj, 6)
                        e2_rows.append(
                            {
                                "exp": "Pilot-E2", "size": n, "degree": 10, "kappa_ratio": rho,
                                "seed": seed, "variant": "A", "profile": "",
                                "solver": hr.solver_name, "task": "OPT", "status": hr.status,
                                "encode_time_s": 0.0,
                                "solve_time_s": round(hr.solve_time_s, 6),
                                "spawn_overhead_s": 0.0,
                                "total_time_s": round(hr.total_time_s, 6),
                                "par2_s": round(_par2(hr.status, hr.total_time_s, e2_timeout), 6),
                                "objective": "" if hr.objective is None else hr.objective,
                                "opt_ratio": opt_ratio,
                                "verified_ok": hr.verified_ok, "error_msg": hr.error_msg or "",
                            }
                        )

                    for row in e2_rows:
                        row["true_status"] = true_status
                        row["ref_opt_obj"] = "" if ref_obj is None else ref_obj
                        _append_row(writer, fh, row)
                print(f"  done E2 N={n} rho={rho} ({time.perf_counter() - t_global:.1f}s elapsed)")

        # ------------------------------------------------------------------
        # Pilot-E3: 15 UNSAT instances (5 per Archetype 1-3 across N=20,40,60)
        # ------------------------------------------------------------------
        print("\n=== Pilot-E3: 3-Archetype UNSAT Bottleneck (DEC + DM-Hall + MUSX) ===")
        e3_timeout = 8.0
        sizes_cycle = (20, 40, 60, 20, 40)
        for arch in (1, 2, 3):
            for idx, n in enumerate(sizes_cycle):
                seed = idx
                inst = unsat_bottleneck(n=n, k=10, archetype=arch, seed=seed)  # type: ignore[arg-type]
                dec_statuses: dict[str, str] = {}

                for profile in ("A3_Prefix_BiTot_RC2Opt", "A5_Full_DMHall_Capped"):
                    cfg = EncoderConfig.from_profile(profile, variant="A")
                    dr = solve_dec(inst, cfg, solver=CADICAL_SOLVER, timeout_s=e3_timeout)
                    v_ok = dr.status != "ERROR"
                    if dr.status == "SAT" and dr.matching is not None:
                        rep = verify_solution(inst, dr.matching, variant="A", reported_eta=dr.reported_eta)
                        v_ok = rep.ok
                        if not rep.ok:
                            verify_failures.append(f"E3 arch={arch} N={n} s={seed} DEC({profile}): {rep.errors}")
                    if dr.status in ("SAT", "UNSAT"):
                        dec_statuses[profile] = dr.status
                    _append_row(
                        writer, fh,
                        {
                            "exp": "Pilot-E3", "archetype": arch, "size": n, "degree": 10,
                            "seed": seed, "variant": "A", "profile": profile,
                            "solver": f"SAT-DEC({profile})", "task": "DEC", "status": dr.status,
                            "encode_time_s": round(dr.encode_time_s, 6),
                            "solve_time_s": round(dr.solve_time_s, 6),
                            "spawn_overhead_s": round(dr.spawn_overhead_s, 6),
                            "total_time_s": round(dr.total_time_s, 6),
                            "par2_s": round(_par2(dr.status, dr.total_time_s, e3_timeout), 6),
                            "n_vars": dr.encoded.n_vars, "n_hard": dr.encoded.n_hard,
                            "n_soft": dr.encoded.n_soft, "n_literals": dr.encoded.n_literals,
                            "n_hall_cuts": dr.encoded.n_hall_cuts,
                            "conflicts": "" if dr.conflicts is None else dr.conflicts,
                            "verified_ok": v_ok, "error_msg": dr.error_msg or "",
                        },
                    )

                for br in (
                    solve_milp_highs(inst, variant="A", mode="DEC", timeout_s=e3_timeout),
                    solve_cpsat(inst, variant="A", mode="DEC", timeout_s=e3_timeout),
                ):
                    if br.status in ("SAT", "UNSAT"):
                        dec_statuses[br.solver_name] = br.status
                    if not br.verified_ok:
                        verify_failures.append(f"E3 arch={arch} N={n} s={seed} {br.solver_name}: {br.error_msg}")
                    _append_row(
                        writer, fh,
                        {
                            "exp": "Pilot-E3", "archetype": arch, "size": n, "degree": 10,
                            "seed": seed, "variant": "A", "profile": "",
                            "solver": f"{br.solver_name}-DEC", "task": "DEC", "status": br.status,
                            "encode_time_s": round(br.encode_time_s, 6),
                            "solve_time_s": round(br.solve_time_s, 6),
                            "spawn_overhead_s": 0.0,
                            "total_time_s": round(br.total_time_s, 6),
                            "par2_s": round(_par2(br.status, br.total_time_s, e3_timeout), 6),
                            "verified_ok": br.verified_ok, "error_msg": br.error_msg or "",
                        },
                    )

                if len(set(dec_statuses.values())) > 1:
                    discrepancies.append(f"E3-DEC arch={arch} N={n} s={seed}: {dec_statuses}")

                mr = solve_mus(
                    inst,
                    EncoderConfig.from_profile("A5_Full_DMHall_Capped", variant="A"),
                    solver=CADICAL_SOLVER,
                    timeout_s=e3_timeout,
                )
                mv_ok = mr.status != "ERROR"
                mv_err = mr.error_msg or ""
                if mr.status == "UNSAT" and idx == 0:
                    chk = verify_mus_with_cpsat(inst, mr.mus_groups, variant="A", timeout_s=15.0)
                    mv_ok = chk.is_unsat and chk.is_minimal and chk.all_witnesses_verified
                    if not mv_ok:
                        mv_err = "; ".join(chk.errors)
                        verify_failures.append(f"E3-MUS arch={arch} N={n} s={seed}: {mv_err}")
                _append_row(
                    writer, fh,
                    {
                        "exp": "Pilot-E3", "archetype": arch, "size": n, "degree": 10,
                        "seed": seed, "variant": "A", "profile": "A5_Full_DMHall_Capped",
                        "solver": "MUSX(CaDiCaL195)", "task": "MUS", "status": mr.status,
                        "encode_time_s": round(mr.encode_time_s, 6),
                        "solve_time_s": round(mr.solve_time_s, 6),
                        "spawn_overhead_s": round(mr.spawn_overhead_s, 6),
                        "total_time_s": round(mr.total_time_s, 6),
                        "par2_s": round(_par2(mr.status, mr.total_time_s, e3_timeout), 6),
                        "n_vars": mr.encoded.n_vars, "n_hard": mr.encoded.n_hard,
                        "n_soft": mr.encoded.n_soft, "n_literals": mr.encoded.n_literals,
                        "n_hall_cuts": mr.encoded.n_hall_cuts,
                        "mus_size": len(mr.mus_groups) if mr.status == "UNSAT" else "",
                        "verified_ok": mv_ok, "error_msg": mv_err,
                    },
                )
            print(f"  done E3 archetype={arch} ({time.perf_counter() - t_global:.1f}s elapsed)")

        # ------------------------------------------------------------------
        # Pilot-E4: Paired-seed Noise Robustness (single clean market per seed)
        # ------------------------------------------------------------------
        print("\n=== Pilot-E4: Paired-Seed Noise Robustness & Columbia ===")
        e4_timeout = 8.0
        cfg_a5 = EncoderConfig.from_profile("A5_Full_DMHall_Capped", variant="A")
        for seed in range(10):
            inst_clean_raw, inst_clean_eb, noisy_by_lvl = noisy_pair_suite(
                n=20,
                k=8,
                noise_levels=(0.10, 0.20),
                eb_lambda=0.70,
                alpha_soft=Fraction(1, 4),
                alpha_hard=Fraction(1, 2),
                seed=4000 + seed,
            )
            r_clean_raw = solve_opt(inst_clean_raw, cfg_a5, timeout_s=e4_timeout)
            r_clean_eb = solve_opt(inst_clean_eb, cfg_a5, timeout_s=e4_timeout)
            if (
                r_clean_raw.status != "SAT"
                or r_clean_eb.status != "SAT"
                or r_clean_raw.matching is None
                or r_clean_eb.matching is None
                or not r_clean_eb.objective
            ):
                continue
            mu_clean_raw = r_clean_raw.matching
            mu_clean_eb = r_clean_eb.matching
            opt_true_obj = r_clean_eb.objective

            for noise_pct in (0.10, 0.20):
                inst_raw, inst_eb = noisy_by_lvl[noise_pct]
                for label, cand_inst, clean_mu in (
                    ("Raw-alpha0", inst_raw, mu_clean_raw),
                    ("PN-TSM-EB", inst_eb, mu_clean_eb),
                ):
                    rc = solve_opt(cand_inst, cfg_a5, timeout_s=e4_timeout)
                    v_ok = True
                    s_instab: Any = ""
                    t_eval: Any = ""
                    t_ratio: Any = ""
                    err = rc.error_msg or ""
                    if rc.status == "SAT" and rc.matching is not None:
                        rep = verify_solution(
                            cand_inst, rc.matching, variant="A",
                            reported_eta=rc.reported_eta, reported_z=rc.reported_z,
                            reported_objective=rc.objective,
                        )
                        v_ok = rep.ok
                        if not rep.ok:
                            err = "; ".join(rep.errors)
                            verify_failures.append(f"E4 noise={noise_pct} s={seed} {label}: {err}")
                        s_instab = round(_jaccard_dist(clean_mu, rc.matching), 6)
                        true_soft_bps = compute_blocking_pairs(inst_clean_eb, rc.matching, variant="A", tier="soft")
                        t_eval = compute_objective(inst_clean_eb, rc.matching, true_soft_bps)
                        t_ratio = round(t_eval / opt_true_obj, 6)
                    _append_row(
                        writer, fh,
                        {
                            "exp": "Pilot-E4-Noise", "size": 20, "degree": 8,
                            "noise_pct": noise_pct, "seed": seed, "variant": "A",
                            "profile": "A5_Full_DMHall_Capped", "solver": label,
                            "task": "OPT", "status": rc.status,
                            "encode_time_s": round(rc.encode_time_s, 6),
                            "solve_time_s": round(rc.solve_time_s, 6),
                            "spawn_overhead_s": round(rc.spawn_overhead_s, 6),
                            "total_time_s": round(rc.total_time_s, 6),
                            "par2_s": round(_par2(rc.status, rc.total_time_s, e4_timeout), 6),
                            "objective": "" if rc.objective is None else rc.objective,
                            "ref_opt_obj": opt_true_obj,
                            "self_instability": s_instab,
                            "true_obj_eval": t_eval,
                            "true_welfare_ratio": t_ratio,
                            "verified_ok": v_ok, "error_msg": err,
                        },
                    )
        print(f"  done E4 10 paired seeds ({time.perf_counter() - t_global:.1f}s elapsed)")

        _run_columbia_section(writer, fh, cfg_a5, verify_failures, discrepancies, timeout_s=15.0)

    elapsed_total = time.perf_counter() - t_global
    print(f"\n[DONE] Pilot benchmark finished in {elapsed_total:.2f}s -> {csv_path}")
    print(f"[CHECK] verify_failures={len(verify_failures)}, exact_discrepancies={len(discrepancies)}")
    if verify_failures:
        for msg in verify_failures[:10]:
            print("  VERIFY FAIL:", msg)
        sys.exit(1)
    if discrepancies:
        for msg in discrepancies[:10]:
            print("  DISCREPANCY:", msg)
        sys.exit(1)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
