"""Tests for EncodedWCNF telemetry, solve_dec, ERROR vs TIMEOUT, and Windows-safe spawn."""

from __future__ import annotations

import random
import time
from fractions import Fraction

import pytest

from pn_tsm import (
    EncoderConfig,
    PNTSMInstance,
    build_ce2a_one_way_cheat,
    build_ce2b_unsat_2k_ring,
    encode_dec,
    encode_opt,
    solve_dec,
    solve_mus,
    solve_opt,
    verify_solution,
)


def _build_hard_maxsat_instance(n: int = 40, seed: int = 7) -> PNTSMInstance:
    rng = random.Random(seed)
    m_ids = tuple(range(n))
    w_ids = tuple(range(n))
    edges = [(m, w) for m in m_ids for w in w_ids]
    u_m = {e: rng.randint(1, 100) * 100 for e in edges}
    u_w = {(w, m): rng.randint(1, 100) * 100 for m, w in edges}
    weights = {e: rng.randint(1, 50) for e in edges}
    wbp = {e: rng.randint(1, 25) for e in edges}
    return PNTSMInstance.create(
        M=m_ids,
        W=w_ids,
        E=edges,
        U_M=u_m,
        U_W=u_w,
        theta_M={m: 0 for m in m_ids},
        theta_W={w: 0 for w in w_ids},
        alpha_soft=Fraction(0),
        alpha_hard=Fraction(4),
        w=weights,
        W_BP=wbp,
    )


def test_encoded_wcnf_telemetry_fields() -> None:
    inst = build_ce2a_one_way_cheat()
    enc = encode_opt(inst, EncoderConfig.from_profile("A4_Full_DMHall", variant="A"))
    assert enc.encode_time_s >= 0.0
    assert enc.n_vars == enc.wcnf.nv
    assert enc.n_hard == len(enc.wcnf.hard)
    assert enc.n_soft == len(enc.wcnf.soft)
    expected_lits = sum(len(c) for c in enc.wcnf.hard) + sum(len(c) for c in enc.wcnf.soft)
    assert enc.n_literals == expected_lits

    enc_d = encode_dec(inst, EncoderConfig.from_profile("A4_Full_DMHall", variant="A"))
    assert enc_d.n_soft == 0
    assert not enc_d.z_vars


def test_solve_opt_dec_and_mus_with_spawn_succeed() -> None:
    inst_sat = build_ce2a_one_way_cheat()
    res = solve_opt(
        inst_sat,
        EncoderConfig.from_profile("A5_Full_DMHall_Capped", variant="A"),
        timeout_s=10.0,
    )
    assert res.status == "SAT"
    assert res.matching is not None
    assert res.encode_time_s >= 0.0
    assert res.solve_time_s >= 0.0
    assert res.spawn_overhead_s >= 0.0
    assert res.total_time_s == pytest.approx(res.encode_time_s + res.solve_time_s, rel=1e-6, abs=1e-9)
    assert res.conflicts is not None
    assert res.error_msg is None
    rep = verify_solution(
        inst_sat,
        res.matching,
        variant="A",
        reported_eta=res.reported_eta,
        reported_z=res.reported_z,
        reported_objective=res.objective,
    )
    assert rep.ok, rep.errors

    dec_res = solve_dec(
        inst_sat,
        EncoderConfig.from_profile("A5_Full_DMHall_Capped", variant="A"),
        timeout_s=10.0,
    )
    assert dec_res.status == "SAT"
    assert dec_res.matching is not None
    assert dec_res.conflicts is not None
    assert dec_res.total_time_s == pytest.approx(dec_res.encode_time_s + dec_res.solve_time_s, rel=1e-6, abs=1e-9)
    rep_d = verify_solution(inst_sat, dec_res.matching, variant="A", reported_eta=dec_res.reported_eta)
    assert rep_d.ok, rep_d.errors

    inst_unsat = build_ce2b_unsat_2k_ring(k=3, alpha_hard=0.0)
    dec_u = solve_dec(inst_unsat, EncoderConfig(variant="A"), timeout_s=10.0)
    assert dec_u.status == "UNSAT"

    mus_res = solve_mus(inst_unsat, EncoderConfig(variant="A"), timeout_s=10.0)
    assert mus_res.status == "UNSAT"
    assert len(mus_res.mus_groups) >= 1
    assert mus_res.total_time_s == pytest.approx(mus_res.encode_time_s + mus_res.solve_time_s, rel=1e-6, abs=1e-9)


def test_worker_crash_returns_error_not_timeout() -> None:
    inst = build_ce2a_one_way_cheat()
    # Invalid solver name raises an exception inside the spawned worker
    res_opt = solve_opt(inst, EncoderConfig(variant="A"), solver="nonexistent_solver_xyz", timeout_s=5.0)
    assert res_opt.status == "ERROR"
    assert res_opt.error_msg is not None and len(res_opt.error_msg) > 0

    res_dec = solve_dec(inst, EncoderConfig(variant="A"), solver="nonexistent_solver_xyz", timeout_s=5.0)
    assert res_dec.status == "ERROR"
    assert res_dec.error_msg is not None and len(res_dec.error_msg) > 0

    inst_u = build_ce2b_unsat_2k_ring(k=3, alpha_hard=0.0)
    res_mus = solve_mus(inst_u, EncoderConfig(variant="A"), solver="nonexistent_solver_xyz", timeout_s=5.0)
    assert res_mus.status == "ERROR"
    assert res_mus.error_msg is not None and len(res_mus.error_msg) > 0


def test_solve_opt_timeout_does_not_hang_on_windows() -> None:
    inst = _build_hard_maxsat_instance(n=40, seed=7)
    t0 = time.perf_counter()
    res = solve_opt(
        inst,
        EncoderConfig.from_profile("A2_Prefix_BiTot", variant="A"),
        timeout_s=0.2,
    )
    elapsed = time.perf_counter() - t0
    assert res.status == "TIMEOUT"
    assert res.solve_time_s == pytest.approx(0.2, abs=1e-9)
    assert res.total_time_s == pytest.approx(res.encode_time_s + 0.2, abs=1e-9)
    assert res.matching is None
    assert res.objective is None
    assert elapsed < 10.0, f"Timeout took too long: {elapsed:.2f}s"


def test_solve_mus_mid_run_timeout_does_not_hang_on_windows() -> None:
    """Interrupt a genuinely running MUSX call mid-execution using timeout_s=0.05."""
    inst = build_ce2b_unsat_2k_ring(k=401, alpha_hard=0.0)
    t0 = time.perf_counter()
    res = solve_mus(inst, EncoderConfig(variant="A"), timeout_s=0.05)
    elapsed = time.perf_counter() - t0
    assert res.status == "TIMEOUT", f"Expected mid-run TIMEOUT, got {res.status} (solve_s={res.solve_time_s})"
    assert res.solve_time_s == pytest.approx(0.05, abs=1e-9)
    assert res.mus_groups == ()
    assert elapsed < 10.0, f"MUSX timeout took too long: {elapsed:.2f}s"


def test_scale_benchmark_resume_skips_completed_and_tracks_timeout(tmp_path) -> None:
    """Verify --resume never re-invokes _run_solver_job on completed keys and triggers skip."""
    import argparse
    import csv
    import sys
    from pathlib import Path

    scripts_dir = str(Path(__file__).resolve().parent.parent / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import run_scale_benchmark as rsb

    csv_path = tmp_path / "scale_resume.csv"
    profiles = ["A3_Prefix_BiTot_RC2Opt", "A5_Full_DMHall_Capped"]
    lbl_a3 = rsb._canonical_solver_label("A3_Prefix_BiTot_RC2Opt", "OPT", profiles)
    lbl_a5 = rsb._canonical_solver_label("A5_Full_DMHall_Capped", "OPT", profiles)

    # Pre-populate CSV:
    #  - A3 at N=50: seed=0 SAT, seed=1 TIMEOUT (so N=100 MUST run for A3!)
    #  - A5 at N=50: seed=0 TIMEOUT, seed=1 TIMEOUT (so N=100 MUST be SKIPPED_AFTER_TIMEOUT!)
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=rsb.CSV_FIELDS)
        w.writeheader()
        for slv_lbl, prof, s0, s1 in (
            (lbl_a3, "A3_Prefix_BiTot_RC2Opt", "SAT", "TIMEOUT"),
            (lbl_a5, "A5_Full_DMHall_Capped", "TIMEOUT", "TIMEOUT"),
        ):
            for seed, st in ((0, s0), (1, s1)):
                w.writerow(
                    {
                        "exp": "Scale-Exp1", "size": 50, "degree": 15, "seed": seed,
                        "variant": "A", "profile": prof, "solver": slv_lbl, "task": "OPT",
                        "status": st, "encode_time_s": 0.01, "solve_time_s": 1.0,
                        "spawn_overhead_s": 0.0, "total_time_s": 1.01, "par2_s": 2.0,
                        "verified_ok": True,
                    }
                )

    called_keys: list[tuple[int, int, int, str, str, str]] = []

    def spy_run_job(size, degree, seed, variant, solver_name, task, timeout_s, profiles=()):
        canonical = rsb._canonical_solver_label(solver_name, task, profiles)
        called_keys.append((size, degree, seed, variant, canonical, task))
        return {
            "exp": "Scale-Exp1", "size": size, "degree": degree, "seed": seed,
            "variant": variant, "profile": solver_name if solver_name in profiles else "",
            "solver": canonical, "task": task, "status": "SAT",
            "encode_time_s": 0.01, "solve_time_s": 0.02, "spawn_overhead_s": 0.0,
            "total_time_s": 0.03, "par2_s": 0.03, "n_vars": 10, "n_hard": 20,
            "n_literals": 40, "n_hall_cuts": 0, "conflicts": 0, "objective": 100,
            "verified_ok": True, "error_msg": "",
        }

    args = argparse.Namespace(
        sizes=[50, 100],
        degrees=[15],
        seeds_small=2,
        seeds_large=2,
        large_threshold=500,
        timeout=5.0,
        variants=["A"],
        profiles=profiles,
        tasks=["OPT"],
        output=str(csv_path),
        resume=True,
        skip_after_all_timeout=True,
    )
    rsb.run_scale_grid(args, run_job_fn=spy_run_job, out_path=csv_path)

    # NONE of the pre-populated N=50 keys (A3, A5) may be re-executed
    assert (50, 15, 0, "A", lbl_a3, "OPT") not in called_keys
    assert (50, 15, 1, "A", lbl_a3, "OPT") not in called_keys
    assert (50, 15, 0, "A", lbl_a5, "OPT") not in called_keys
    assert (50, 15, 1, "A", lbl_a5, "OPT") not in called_keys
    # A3 at N=100 MUST run (since seed=0 at N=50 was SAT)
    assert (100, 15, 0, "A", lbl_a3, "OPT") in called_keys
    assert (100, 15, 1, "A", lbl_a3, "OPT") in called_keys
    # A5 at N=100 MUST be skipped (since 100% of N=50 seeds were TIMEOUT in resumed CSV)
    assert (100, 15, 0, "A", lbl_a5, "OPT") not in called_keys
    assert (100, 15, 1, "A", lbl_a5, "OPT") not in called_keys

    # Confirm SKIPPED_AFTER_TIMEOUT rows were persisted with canonical label
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    skipped = [
        r for r in rows
        if r["size"] == "100" and r["solver"] == lbl_a5 and r["status"] == "SKIPPED_AFTER_TIMEOUT"
    ]
    assert len(skipped) == 2
