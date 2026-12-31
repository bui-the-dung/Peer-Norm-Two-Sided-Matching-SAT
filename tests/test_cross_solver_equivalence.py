"""Cross-solver equivalence across RC2(A4), MILP-HiGHS, CP-SAT, ASP-Clingo, and MUSX verification."""

from __future__ import annotations

import pandas as pd
import pytest

from pn_tsm import (
    CADICAL_SOLVER,
    EncoderConfig,
    PBConstraint,
    PeerGroup,
    PNTSMInstance,
    generate_random_instance,
    solve_dec,
    solve_mus,
    solve_opt,
    verify_solution,
)
from pn_tsm.baselines.asp_clingo import CLINGO_AVAILABLE, solve_asp_clingo
from pn_tsm.baselines.cpsat_solver import solve_cpsat, verify_mus_with_cpsat
from pn_tsm.baselines.heuristics import solve_peer_repair_ls, solve_rtb_gs, solve_tbls
from pn_tsm.baselines.milp_highs import solve_milp_highs
from pn_tsm.data.columbia_loader import normalize_preference_scales
from pn_tsm.data.synthetic_generator import (
    noisy_pair,
    noisy_pair_suite,
    phase_transition,
    scale_sparse,
    unsat_bottleneck,
)
from pn_tsm.baselines.milp_highs import _build_sparse_milp
from scipy.sparse import issparse


@pytest.mark.parametrize("seed", range(30))
def test_cross_solver_opt_equivalence(seed: int) -> None:
    """30 random instances (15 Variant A + 15 Variant B): exact solvers must agree 100%."""
    variant = "A" if seed < 15 else "B"
    inst = generate_random_instance(
        seed=500 + seed,
        max_edges=14,
        allow_ties=True,
        with_groups=True,
        with_pb=True,
        disjoint_pio_sens=True,
    )
    cfg = EncoderConfig.from_profile("A4_Full_DMHall", variant=variant)  # type: ignore[arg-type]

    r_rc2 = solve_opt(inst, cfg)
    r_highs = solve_milp_highs(inst, variant=variant, mode="OPT", timeout_s=None)  # type: ignore[arg-type]
    r_cp = solve_cpsat(inst, variant=variant, mode="OPT", timeout_s=None)  # type: ignore[arg-type]

    assert r_rc2.status in ("SAT", "UNSAT")
    assert r_highs.status == r_rc2.status, f"seed={seed}: HiGHS={r_highs.status} vs RC2={r_rc2.status}"
    assert r_cp.status == r_rc2.status, f"seed={seed}: CP-SAT={r_cp.status} vs RC2={r_rc2.status}"
    assert r_highs.verified_ok, r_highs.error_msg
    assert r_cp.verified_ok, r_cp.error_msg

    if r_rc2.status == "SAT":
        assert r_rc2.matching is not None
        rep = verify_solution(
            inst,
            r_rc2.matching,
            variant=variant,  # type: ignore[arg-type]
            reported_eta=r_rc2.reported_eta,
            reported_z=r_rc2.reported_z,
            reported_objective=r_rc2.objective,
        )
        assert rep.ok, rep.errors
        assert r_highs.objective == r_rc2.objective, (
            f"seed={seed}: HiGHS obj={r_highs.objective} != RC2 obj={r_rc2.objective}"
        )
        assert r_cp.objective == r_rc2.objective, (
            f"seed={seed}: CP-SAT obj={r_cp.objective} != RC2 obj={r_rc2.objective}"
        )

    if CLINGO_AVAILABLE:
        r_asp = solve_asp_clingo(inst, variant=variant, mode="OPT", timeout_s=None)  # type: ignore[arg-type]
        assert r_asp.status == r_rc2.status, f"seed={seed}: Clingo={r_asp.status} vs RC2={r_rc2.status}"
        assert r_asp.verified_ok, r_asp.error_msg
        if r_rc2.status == "SAT":
            assert r_asp.objective == r_rc2.objective, (
                f"seed={seed}: Clingo obj={r_asp.objective} != RC2 obj={r_rc2.objective}"
            )


@pytest.mark.parametrize("seed", range(20))
def test_cross_solver_dec_equivalence(seed: int) -> None:
    """20 random instances: solve_dec, HiGHS(DEC), and CP-SAT(DEC) must agree 100%."""
    variant = "A" if seed % 2 == 0 else "B"
    inst = generate_random_instance(
        seed=800 + seed,
        max_edges=14,
        allow_ties=True,
        with_groups=True,
        with_pb=True,
        disjoint_pio_sens=True,
    )
    cfg = EncoderConfig.from_profile("A4_Full_DMHall", variant=variant)  # type: ignore[arg-type]

    r_dec = solve_dec(inst, cfg)
    r_highs = solve_milp_highs(inst, variant=variant, mode="DEC", timeout_s=None)  # type: ignore[arg-type]
    r_cp = solve_cpsat(inst, variant=variant, mode="DEC", timeout_s=None)  # type: ignore[arg-type]

    assert r_dec.status == r_highs.status == r_cp.status
    assert r_highs.verified_ok
    assert r_cp.verified_ok
    if r_dec.status == "SAT":
        assert r_dec.matching is not None
        assert verify_solution(inst, r_dec.matching, variant=variant, reported_eta=r_dec.reported_eta).ok  # type: ignore[arg-type]


def _mixed_unsat_instances() -> list[tuple[str, PNTSMInstance, str]]:
    cases = [
        (
            "m1_locked_vs_pb",
            PNTSMInstance.create(
                M=(0, 1, 2), W=(0, 1, 2), E=((0, 0), (1, 1), (2, 2)),
                U_M={(0, 0): 10, (1, 1): 20, (2, 2): 15},
                U_W={(0, 0): 10, (1, 1): 20, (2, 2): 15},
                theta_M={0: 0, 1: 0, 2: 0}, theta_W={0: 0, 1: 0, 2: 0},
                groups=(PeerGroup("G1", frozenset({(0, 0)}), frozenset({(1, 1)}), kappa=2),),
                pb_constraints=(PBConstraint("need_11", {(1, 1): -1}, -1),),
            ),
            "A",
        ),
        (
            "m2_hardstab_vs_pb_B",
            PNTSMInstance.create(
                M=(0, 1, 2), W=(0, 1, 2), E=((0, 0), (1, 1), (2, 2)),
                U_M={(0, 0): 10, (1, 1): 20, (2, 2): 15},
                U_W={(0, 0): 10, (1, 1): 20, (2, 2): 15},
                theta_M={0: 0, 1: 0, 2: 0}, theta_W={0: 0, 1: 0, 2: 0},
                groups=(PeerGroup("G2", frozenset({(0, 0)}), frozenset({(1, 1)}), kappa=2),),
                pb_constraints=(PBConstraint("forbid_00", {(0, 0): 1}, 0),),
            ),
            "B",
        ),
        (
            "m3_reactivation_trap",
            PNTSMInstance.create(
                M=(0, 1, 2), W=(0, 1, 2), E=((0, 0), (1, 1), (1, 2), (2, 2)),
                U_M={(0, 0): 10, (1, 1): 20, (1, 2): 10, (2, 2): 10},
                U_W={(0, 0): 10, (1, 1): 20, (2, 1): 10, (2, 2): 10},
                theta_M={0: 0, 1: 0, 2: 0}, theta_W={0: 0, 1: 0, 2: 0},
                groups=(PeerGroup("G3", frozenset({(0, 0)}), frozenset({(1, 1)}), kappa=1),),
                pb_constraints=(
                    PBConstraint("force_00", {(0, 0): -1}, -1),
                    PBConstraint("ban_11", {(1, 1): 1}, 0),
                ),
            ),
            "A",
        ),
        (
            "m4_chain_neg_pb",
            PNTSMInstance.create(
                M=(0, 1, 2, 3), W=(0, 1, 2, 3), E=((0, 0), (1, 1), (2, 2), (3, 3)),
                U_M={(0, 0): 10, (1, 1): 15, (2, 2): 20, (3, 3): 12},
                U_W={(0, 0): 10, (1, 1): 15, (2, 2): 20, (3, 3): 12},
                theta_M={i: 0 for i in range(4)}, theta_W={i: 0 for i in range(4)},
                groups=(
                    PeerGroup("G4a", frozenset({(0, 0)}), frozenset({(1, 1)}), kappa=1),
                    PeerGroup("G4b", frozenset({(1, 1)}), frozenset({(2, 2)}), kappa=1),
                ),
                pb_constraints=(PBConstraint("mix_neg", {(0, 0): -2, (2, 2): 3, (3, 3): 1}, -1),),
            ),
            "A",
        ),
        (
            "m5_unsat_bottleneck_bg",
            unsat_bottleneck(n=16, k=8, seed=1),
            "A",
        ),
    ]
    return cases


@pytest.mark.parametrize(
    "name,inst,variant",
    _mixed_unsat_instances(),
    ids=[c[0] for c in _mixed_unsat_instances()],
)
def test_verify_mus_with_independent_cpsat(name: str, inst: PNTSMInstance, variant: str) -> None:
    mus_res = solve_mus(inst, EncoderConfig(variant=variant), solver=CADICAL_SOLVER)  # type: ignore[arg-type]
    assert mus_res.status == "UNSAT", f"{name}: expected UNSAT"
    assert len(mus_res.mus_groups) >= 1

    v = verify_mus_with_cpsat(inst, mus_res.mus_groups, variant=variant, timeout_s=30.0)  # type: ignore[arg-type]
    assert v.is_unsat, f"{name}: CP-SAT did not confirm MUS UNSAT: {v.errors}"
    assert v.is_minimal, f"{name}: CP-SAT did not confirm MUS minimality: {v.errors}"
    assert v.all_witnesses_verified, f"{name}: CP-SAT witness failed verifier: {v.errors}"


def test_heuristics_and_data_generators() -> None:
    inst = scale_sparse(n=15, k=8, n_groups=3, kappa_ratio=0.35, seed=12)
    for g in inst.groups:
        assert g.e_pio.isdisjoint(g.e_sens)

    for fn in (solve_rtb_gs, solve_peer_repair_ls, solve_tbls):
        r = fn(inst, variant="A", seed=42)
        assert r.verified_ok, f"{r.solver_name}: {r.error_msg}"

    pt = phase_transition(n=15, k=8, kappa_ratio=0.5, seed=3)
    assert len(pt.M) == 15

    ub = unsat_bottleneck(n=16, k=8, seed=5)
    mus_ub = solve_mus(ub, EncoderConfig(variant="A"))
    assert mus_ub.status == "UNSAT"
    assert len(mus_ub.mus_groups) >= 3

    t_inst, raw_inst, eb_inst = noisy_pair(n=15, k=8, noise_pct=0.10, seed=9)
    assert t_inst.E == raw_inst.E == eb_inst.E

    # Large sparse generation speed sanity check (N=200, k=15)
    big = scale_sparse(n=200, k=15, n_groups=6, seed=1)
    assert len(big.E) == 200 * 15

    # Offline Columbia scale-separation check:
    #   - wave 1: 100-pt scale -> w1_5_10_21_100pt
    #   - wave 6: raw 1-10 scale (row_max<=10, row_sum<=60) -> w6_9_1to10
    #   - wave 7: pre-rescaled 100-pt (like OpenML 40536, MUST NOT clip at 10!) -> w6_9_rescaled_100pt
    sample_df = pd.DataFrame(
        {
            "wave": [1, 6, 7],
            "attr1_1": [50.0, 8.0, 40.0],
            "sinc1_1": [10.0, 8.0, 20.0],
            "intel1_1": [10.0, 8.0, 15.0],
            "fun1_1": [10.0, 8.0, 10.0],
            "amb1_1": [10.0, 8.0, 10.0],
            "shar1_1": [10.0, 8.0, 5.0],
        }
    )
    norm_df = normalize_preference_scales(sample_df)
    assert list(norm_df["scale_regime"]) == [
        "w1_5_10_21_100pt",
        "w6_9_1to10",
        "w6_9_rescaled_100pt",
    ]
    assert norm_df.loc[0, "attr1_1_norm"] == pytest.approx(0.5)
    assert norm_df.loc[1, "attr1_1_norm"] == pytest.approx(1.0 / 6.0)
    assert norm_df.loc[2, "attr1_1_norm"] == pytest.approx(0.4)


def test_columbia_arff_20_waves_and_cross_solver() -> None:
    """Verify real OpenML 40536 ARFF loads 20/21 balanced waves and exact solvers agree 100%."""
    from pathlib import Path
    from pn_tsm.data.columbia_loader import load_columbia_waves

    arff_path = Path(__file__).resolve().parent.parent / "data" / "dataset_40536.arff"
    if not arff_path.exists():
        pytest.skip("data/dataset_40536.arff not present")

    waves = load_columbia_waves(arff_path=arff_path, download=False)
    expected_waves = [w for w in range(1, 22) if w != 5]
    assert sorted(waves.keys()) == expected_waves, f"Got {sorted(waves.keys())}"

    for w_id, inst in waves.items():
        # Surplus weights must be compact integers (NOT constant w=10, W_BP=5)
        assert all(20 <= val <= 35 for val in inst.w.values()), f"wave {w_id}: bad w range"
        assert len(set(inst.w.values())) >= 2, f"wave {w_id}: weights should vary with surplus"
        # Disjoint peer groups (Assumption A3)
        for g in inst.groups:
            assert g.e_pio.isdisjoint(g.e_sens)

    # Cross-solver exact equivalence on Wave 6 (5x5) and Wave 1 (10x10)
    for w_id in (6, 1):
        inst = waves[w_id]
        r_rc2 = solve_opt(inst, EncoderConfig.from_profile("A5_Full_DMHall_Capped", variant="A"))
        r_highs = solve_milp_highs(inst, variant="A", mode="OPT", timeout_s=None)
        r_cp = solve_cpsat(inst, variant="A", mode="OPT", timeout_s=None)
        assert r_rc2.status == r_highs.status == r_cp.status
        assert r_highs.verified_ok and r_cp.verified_ok
        if r_rc2.status == "SAT":
            assert r_rc2.objective == r_highs.objective == r_cp.objective
            assert r_rc2.matching is not None
            rep = verify_solution(
                inst, r_rc2.matching, variant="A",
                reported_eta=r_rc2.reported_eta, reported_z=r_rc2.reported_z,
                reported_objective=r_rc2.objective,
            )
            assert rep.ok, rep.errors


def test_sparse_milp_and_audit_patch_invariants() -> None:
    """Verify sparse CSC MILP, asymmetric DM-Hall cuts, 3 UNSAT archetypes, and paired noisy suite."""
    # 1. MILP HiGHS uses 100% sparse CSC matrix at N=100, k=15
    big = scale_sparse(n=100, k=15, asymmetric_wea=True, seed=7)
    model = _build_sparse_milp(big, variant="A", mode="OPT")
    assert model["constraints"] is not None
    assert issparse(model["constraints"].A)
    assert model["constraints"].A.format == "csc"

    # 2. scale_sparse(asymmetric_wea=True) genuinely triggers DM-Hall cuts on A4/A5
    e_a4 = solve_dec(big, EncoderConfig.from_profile("A4_Full_DMHall"))
    e_a5 = solve_dec(big, EncoderConfig.from_profile("A5_Full_DMHall_Capped"))
    assert e_a4.encoded.n_hall_cuts >= 1
    assert e_a5.encoded.n_hall_cuts >= 1

    # 3. All 3 UNSAT archetypes produce UNSAT with conflicts > 0 and diverse MUS sizes
    mus_sizes: set[int] = set()
    for arch in (1, 2, 3):
        u_inst = unsat_bottleneck(n=24, k=10, archetype=arch, seed=0)  # type: ignore[arg-type]
        d3 = solve_dec(u_inst, EncoderConfig.from_profile("A3_Prefix_BiTot_RC2Opt"))
        m = solve_mus(u_inst, EncoderConfig.from_profile("A5_Full_DMHall_Capped"))
        assert d3.status == "UNSAT"
        assert d3.conflicts is not None and d3.conflicts > 0
        assert m.status == "UNSAT"
        assert len(m.mus_groups) >= 3
        mus_sizes.add(len(m.mus_groups))
        if arch == 1:
            d5 = solve_dec(u_inst, EncoderConfig.from_profile("A5_Full_DMHall_Capped"))
            assert d5.encoded.n_hall_cuts >= 1
    assert len(mus_sizes) >= 2, f"Expected diverse MUS sizes across archetypes, got {mus_sizes}"

    # 4. noisy_pair_suite uses ONE fixed clean market across ±10% and ±20%, compact surplus weights,
    #    and computes (w, W_BP) from each instance's own utilities (no shared random weights).
    c_raw, c_eb, by_lvl = noisy_pair_suite(n=15, k=8, noise_levels=(0.10, 0.20), seed=33)
    assert c_raw.E == c_eb.E == by_lvl[0.10][0].E == by_lvl[0.20][0].E
    assert all(20 <= val <= 35 for val in c_raw.w.values())
    assert all(20 <= val <= 35 for val in c_eb.w.values())
    assert by_lvl[0.10][0].w != c_raw.w or by_lvl[0.20][0].w != c_raw.w
    assert len(set(by_lvl[0.10][0].W_BP.values())) == 1
    # Verify fine_granularity=True opt-in still works for Failure Anatomy stress tests
    fine_inst = scale_sparse(n=15, k=8, fine_granularity=True, seed=33)
    assert max(fine_inst.w.values()) >= 2000

    # 5. Baselines work cleanly inside 2-phase spawn runner
    small = scale_sparse(n=10, k=6, seed=11)
    assert solve_milp_highs(small, variant="A", mode="OPT", timeout_s=10.0).status == "SAT"
    assert solve_cpsat(small, variant="A", mode="OPT", timeout_s=10.0).status == "SAT"
    if CLINGO_AVAILABLE:
        assert solve_asp_clingo(small, variant="A", mode="OPT", timeout_s=10.0).status == "SAT"
