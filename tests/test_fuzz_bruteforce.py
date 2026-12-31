"""Randomized brute-force equivalence fuzz tests and A0-A5 ablation equivalence."""

from __future__ import annotations

import pytest

from pn_tsm import (
    ALL_ABLATION_PROFILES,
    EncoderConfig,
    PeerGroup,
    PNTSMInstance,
    brute_force_solve,
    generate_random_instance,
    solve_opt,
    verify_solution,
)


@pytest.mark.parametrize("seed", range(35))
@pytest.mark.parametrize("variant", ["A", "B"])
def test_fuzz_matches_bruteforce(seed: int, variant: str) -> None:
    """70 randomized runs covering Variant A & B, ties at tau-boundary, groups, and PB constraints."""
    enable_hall = (seed % 2 == 0)
    allow_ties = (seed % 3 != 0)
    inst = generate_random_instance(
        seed=seed,
        max_edges=14,
        allow_ties=allow_ties,
        with_groups=True,
        with_pb=True,
        disjoint_pio_sens=True,
    )
    for g in inst.groups:
        assert g.e_pio.isdisjoint(g.e_sens)

    cfg = EncoderConfig(variant=variant, enable_hall_cuts=enable_hall)  # type: ignore[arg-type]
    res = solve_opt(inst, cfg)
    bf = brute_force_solve(inst, variant=variant)  # type: ignore[arg-type]

    if not bf.is_sat:
        assert res.status == "UNSAT", f"seed={seed}, variant={variant}: solver returned SAT on UNSAT"
        return

    assert res.status == "SAT", f"seed={seed}, variant={variant}: solver returned UNSAT on SAT"
    assert res.matching is not None
    assert res.objective == bf.optimal_objective
    assert res.matching in bf.optimal_matchings

    rep = verify_solution(
        inst,
        res.matching,
        variant=variant,  # type: ignore[arg-type]
        reported_eta=res.reported_eta,
        reported_z=res.reported_z,
        reported_objective=res.objective,
    )
    assert rep.ok, f"seed={seed}, variant={variant}: verifier errors={rep.errors}"


@pytest.mark.parametrize("seed", range(30))
def test_all_ablation_profiles_match_bruteforce(seed: int) -> None:
    """All 6 ablation profiles A0-A5 must match brute_force_solve identically across 30 instances."""
    variant = "A" if seed % 2 == 0 else "B"
    inst = generate_random_instance(
        seed=200 + seed,
        max_edges=12,
        allow_ties=True,
        with_groups=True,
        with_pb=True,
        disjoint_pio_sens=True,
    )
    bf = brute_force_solve(inst, variant=variant)  # type: ignore[arg-type]

    for profile in ALL_ABLATION_PROFILES:
        cfg = EncoderConfig.from_profile(profile, variant=variant)  # type: ignore[arg-type]
        res = solve_opt(inst, cfg)

        if not bf.is_sat:
            assert res.status == "UNSAT", (
                f"seed={seed}, variant={variant}, profile={profile}: expected UNSAT"
            )
            continue

        assert res.status == "SAT", (
            f"seed={seed}, variant={variant}, profile={profile}: expected SAT"
        )
        assert res.matching is not None
        assert res.objective == bf.optimal_objective, (
            f"seed={seed}, variant={variant}, profile={profile}: "
            f"obj {res.objective} != bf {bf.optimal_objective}"
        )
        assert res.matching in bf.optimal_matchings
        rep = verify_solution(
            inst,
            res.matching,
            variant=variant,  # type: ignore[arg-type]
            reported_eta=res.reported_eta,
            reported_z=res.reported_z,
            reported_objective=res.objective,
        )
        assert rep.ok, f"seed={seed}, profile={profile}: {rep.errors}"


@pytest.mark.parametrize("profile", ["A0_Naive", "A1_Prefix"])
def test_pb_adder_peer_reification_edge_cases(profile: str) -> None:
    """Explicitly check kappa=0, kappa>n_g, and n_g=kappa=1 on A0/A1 PB Adder path."""
    edges = ((0, 0), (1, 1), (2, 2), (3, 3))
    groups = (
        PeerGroup("k0", frozenset({(0, 0)}), frozenset({(1, 1)}), kappa=0),
        PeerGroup("k_gt", frozenset({(0, 0)}), frozenset({(2, 2)}), kappa=3),
        PeerGroup("k_11", frozenset({(0, 0)}), frozenset({(3, 3)}), kappa=1),
    )
    inst = PNTSMInstance.create(
        M=(0, 1, 2, 3),
        W=(0, 1, 2, 3),
        E=edges,
        U_M={e: 10 for e in edges},
        U_W={(w, m): 10 for m, w in edges},
        theta_M={i: 0 for i in range(4)},
        theta_W={i: 0 for i in range(4)},
        groups=groups,
    )
    cfg = EncoderConfig.from_profile(profile, variant="A")  # type: ignore[arg-type]
    res = solve_opt(inst, cfg)
    bf = brute_force_solve(inst, variant="A")
    assert res.status == "SAT"
    assert res.matching == frozenset({(0, 0), (1, 1), (3, 3)})
    assert res.reported_eta == {"k0": True, "k_gt": False, "k_11": True}
    assert res.objective == bf.optimal_objective
    rep = verify_solution(
        inst,
        res.matching,
        variant="A",
        reported_eta=res.reported_eta,
        reported_z=res.reported_z,
        reported_objective=res.objective,
    )
    assert rep.ok, rep.errors
