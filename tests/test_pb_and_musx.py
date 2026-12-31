"""Tests for PB normalization, adaptive pindakaas encoder selection, and MUSX verification."""

from __future__ import annotations

import pytest
from pysat.solvers import Solver

from pn_tsm import (
    CADICAL_SOLVER,
    EncoderConfig,
    PBConstraint,
    PeerGroup,
    PNTSMInstance,
    brute_force_solve,
    build_ce2b_unsat_2k_ring,
    encode_mus,
    encode_opt,
    solve_mus,
    solve_opt,
    verify_relaxed_witness,
    verify_solution,
)


def test_pb_negative_coeffs_and_edge_cases() -> None:
    edges = ((0, 0), (1, 1), (2, 2))
    pb_neg = PBConstraint("neg_pb", {(0, 0): 2, (1, 1): -3, (2, 2): 1}, -1)
    pb_triv = PBConstraint("triv_pb", {(0, 0): 1, (1, 1): 1}, 5)
    pb_zero = PBConstraint("zero_pb", {(0, 0): 0}, 0)

    inst = PNTSMInstance.create(
        M=(0, 1, 2),
        W=(0, 1, 2),
        E=edges,
        U_M={e: 10 for e in edges},
        U_W={(w, m): 10 for m, w in edges},
        theta_M={0: 0, 1: 0, 2: 0},
        theta_W={0: 0, 1: 0, 2: 0},
        alpha_soft=0,
        alpha_hard=0,
        pb_constraints=(pb_neg, pb_triv, pb_zero),
        w={(0, 0): 10, (1, 1): 10, (2, 2): 10},
        W_BP={e: 1 for e in edges},
    )
    res = solve_opt(inst, EncoderConfig())
    assert res.status == "UNSAT"
    bf = brute_force_solve(inst)
    assert not bf.is_sat

    inst_sat = PNTSMInstance.create(
        M=(0, 1, 2),
        W=(0, 1, 2),
        E=edges,
        U_M={e: 10 for e in edges},
        U_W={(w, m): 10 for m, w in edges},
        theta_M={0: 0, 1: 0, 2: 0},
        theta_W={0: 0, 1: 0, 2: 0},
        pb_constraints=(
            PBConstraint("neg_pb", {(0, 0): 2, (1, 1): -3, (2, 2): 1}, 0),
            pb_triv,
            pb_zero,
        ),
        w={(0, 0): 10, (1, 1): 10, (2, 2): 10},
        W_BP={e: 1 for e in edges},
    )
    res_sat = solve_opt(inst_sat, EncoderConfig())
    assert res_sat.status == "SAT"
    assert res_sat.encoded.pb_encoders_used["triv_pb"] == "trivial"
    assert res_sat.encoded.pb_encoders_used["zero_pb"] == "trivial"
    assert res_sat.matching == frozenset(edges)
    rep = verify_solution(
        inst_sat,
        res_sat.matching,
        reported_eta=res_sat.reported_eta,
        reported_z=res_sat.reported_z,
        reported_objective=res_sat.objective,
    )
    assert rep.ok, rep.errors

    inst_inf = PNTSMInstance.create(
        M=(0,),
        W=(0,),
        E=((0, 0),),
        U_M={(0, 0): 10},
        U_W={(0, 0): 10},
        theta_M={0: 0},
        theta_W={0: 0},
        pb_constraints=(PBConstraint("imp", {(0, 0): 1}, -1),),
    )
    enc_inf = encode_opt(inst_inf)
    assert enc_inf.pb_encoders_used["imp"] == "infeasible"
    assert solve_opt(inst_inf).status == "UNSAT"

    mus_inf = solve_mus(inst_inf)
    assert mus_inf.status == "UNSAT"
    assert mus_inf.mus_groups == (("PBPolicy", "imp"),)


def test_adaptive_pb_encoder_threshold() -> None:
    edges = ((0, 0), (1, 1), (2, 2))
    pb_large = PBConstraint("large", {(0, 0): 600, (1, 1): 600, (2, 2): 600}, 1000)
    pb_small = PBConstraint("small", {(0, 0): 6, (1, 1): 6, (2, 2): 6}, 10)

    inst = PNTSMInstance.create(
        M=(0, 1, 2),
        W=(0, 1, 2),
        E=edges,
        U_M={e: 10 for e in edges},
        U_W={(w, m): 10 for m, w in edges},
        theta_M={0: 0, 1: 0, 2: 0},
        theta_W={0: 0, 1: 0, 2: 0},
        pb_constraints=(pb_large, pb_small),
        w={e: 1 for e in edges},
        W_BP={e: 1 for e in edges},
    )
    enc = encode_opt(inst, EncoderConfig(pb_threshold=2500))
    assert enc.pb_encoders_used["large"] == "adder"
    assert enc.pb_encoders_used["small"] == "totalizer"

    enc_mus = encode_mus(inst, EncoderConfig(pb_threshold=2500))
    assert enc_mus.pb_encoders_used["large"] == "adder"
    assert enc_mus.pb_encoders_used["small"] == "totalizer"

    mus = solve_mus(inst, EncoderConfig(pb_threshold=2500))
    assert mus.status == "UNSAT"
    assert len(mus.mus_groups) >= 1


def test_musx_semantic_reactivation_theorem2() -> None:
    """When s_PeerLock(g) = 0, eta_tilde_g is forced True: E_sens unlocked AND hard stability active."""
    edges = ((0, 0), (1, 1))
    grp = PeerGroup(
        group_id="G",
        e_pio=frozenset({(0, 0)}),
        e_sens=frozenset({(1, 1)}),
        kappa=2,
    )
    inst = PNTSMInstance.create(
        M=(0, 1),
        W=(0, 1),
        E=edges,
        U_M={(0, 0): 10, (1, 1): 20},
        U_W={(0, 0): 10, (1, 1): 20},
        theta_M={0: 0, 1: 0},
        theta_W={0: 0, 1: 0},
        groups=(grp,),
        w={(0, 0): 1, (1, 1): 1},
        W_BP={(0, 0): 1, (1, 1): 1},
    )
    enc = encode_mus(inst, EncoderConfig(variant="A"))
    s_peer = enc.group_selector_vars[("PeerLock", "G")]
    s_hs0 = enc.group_selector_vars[("HardStab", 0)]
    s_hs1 = enc.group_selector_vars[("HardStab", 1)]
    eta_t = enc.eta_tilde_vars["G"]
    eta_g = enc.eta_vars["G"]

    with Solver(name=CADICAL_SOLVER, bootstrap_with=enc.wcnf.hard) as s:
        assert s.solve(assumptions=[s_peer, s_hs0, s_hs1])
        m1 = set(s.get_model() or [])
        assert eta_g not in m1
        assert eta_t not in m1
        assert enc.x_vars[(1, 1)] not in m1

        assert not s.solve(assumptions=[-s_peer, s_hs0, s_hs1, -enc.x_vars[(1, 1)]])
        assert s.solve(assumptions=[-s_peer, s_hs0, s_hs1])
        m2 = set(s.get_model() or [])
        assert eta_g not in m2
        assert eta_t in m2
        assert enc.x_vars[(1, 1)] in m2

    # Zero-SAT verify_relaxed_witness must REJECT leaving reactivated (1, 1) unmatched
    # when PeerLock(G) is relaxed and HardStab(1) is NOT relaxed.
    bad_rep = verify_relaxed_witness(
        inst,
        frozenset({(0, 0)}),
        relaxed_groups={("PeerLock", "G")},
        variant="A",
    )
    assert not bad_rep.ok
    assert (1, 1) in bad_rep.true_hard_bp

    # Accepting (1, 1) satisfies the reactivated hard-stability requirement.
    good_rep = verify_relaxed_witness(
        inst,
        frozenset({(0, 0), (1, 1)}),
        relaxed_groups={("PeerLock", "G")},
        variant="A",
    )
    assert good_rep.ok, good_rep.errors


def test_musx_minimality_on_ce2b() -> None:
    inst = build_ce2b_unsat_2k_ring(k=3, alpha_hard=0.0)
    enc = encode_mus(inst, EncoderConfig(variant="A"))
    mus = solve_mus(inst, EncoderConfig(variant="A"))
    assert mus.status == "UNSAT"
    assert len(mus.mus_groups) >= 1

    mus_sels = [enc.group_selector_vars[g] for g in mus.mus_groups]
    with Solver(name=CADICAL_SOLVER, bootstrap_with=enc.wcnf.hard) as s:
        assert not s.solve(assumptions=mus_sels)
        for i in range(len(mus_sels)):
            reduced = mus_sels[:i] + mus_sels[i + 1 :]
            assert s.solve(assumptions=reduced), (
                f"MUS is not minimal: removing {mus.mus_groups[i]} still yields UNSAT"
            )


def _build_mixed_unsat_cases() -> list[tuple[str, PNTSMInstance, str]]:
    """Return 5 distinct mixed UNSAT instances containing PeerLock + HardStab + PBPolicy."""
    cases: list[tuple[str, PNTSMInstance, str]] = []

    # Case 1: Variant A — Locked sensitive edge vs PB forcing x_(1,1) = 1
    c1 = PNTSMInstance.create(
        M=(0, 1, 2),
        W=(0, 1, 2),
        E=((0, 0), (1, 1), (2, 2)),
        U_M={(0, 0): 10, (1, 1): 20, (2, 2): 15},
        U_W={(0, 0): 10, (1, 1): 20, (2, 2): 15},
        theta_M={0: 0, 1: 0, 2: 0},
        theta_W={0: 0, 1: 0, 2: 0},
        groups=(PeerGroup("G1", frozenset({(0, 0)}), frozenset({(1, 1)}), kappa=2),),
        pb_constraints=(PBConstraint("need_11", {(1, 1): -1}, -1),),
    )
    cases.append(("case1_locked_sens_vs_pb_A", c1, "A"))

    # Case 2: Variant B — Locked sensitive edge (kappa=2, |E_count|=2) vs PB forbidding (0,0)
    c2 = PNTSMInstance.create(
        M=(0, 1, 2),
        W=(0, 1, 2),
        E=((0, 0), (1, 1), (2, 2)),
        U_M={(0, 0): 10, (1, 1): 20, (2, 2): 15},
        U_W={(0, 0): 10, (1, 1): 20, (2, 2): 15},
        theta_M={0: 0, 1: 0, 2: 0},
        theta_W={0: 0, 1: 0, 2: 0},
        groups=(PeerGroup("G2", frozenset({(0, 0)}), frozenset({(1, 1)}), kappa=2),),
        pb_constraints=(PBConstraint("forbid_00", {(0, 0): 1}, 0),),
    )
    cases.append(("case2_hardstab_vs_pb_B", c2, "B"))

    # Case 3: Variant A — Reactivation trap: PB forbids (1,1) AND requires (0,0) & (2,2),
    # while matching (0,0) unlocks (1,1) with U=20 > 10.
    c3 = PNTSMInstance.create(
        M=(0, 1, 2),
        W=(0, 1, 2),
        E=((0, 0), (1, 1), (1, 2), (2, 2)),
        U_M={(0, 0): 10, (1, 1): 20, (1, 2): 10, (2, 2): 10},
        U_W={(0, 0): 10, (1, 1): 20, (2, 1): 10, (2, 2): 10},
        theta_M={0: 0, 1: 0, 2: 0},
        theta_W={0: 0, 1: 0, 2: 0},
        groups=(PeerGroup("G3", frozenset({(0, 0)}), frozenset({(1, 1)}), kappa=1),),
        pb_constraints=(
            PBConstraint("force_00", {(0, 0): -1}, -1),
            PBConstraint("ban_11", {(1, 1): 1}, 0),
        ),
    )
    cases.append(("case3_reactivation_trap_A", c3, "A"))

    # Case 4: Variant A — Negative-coeff PB conflict with 2-group peer-norm chain
    c4 = PNTSMInstance.create(
        M=(0, 1, 2, 3),
        W=(0, 1, 2, 3),
        E=((0, 0), (1, 1), (2, 2), (3, 3)),
        U_M={(0, 0): 10, (1, 1): 15, (2, 2): 20, (3, 3): 12},
        U_W={(0, 0): 10, (1, 1): 15, (2, 2): 20, (3, 3): 12},
        theta_M={i: 0 for i in range(4)},
        theta_W={i: 0 for i in range(4)},
        groups=(
            PeerGroup("G4a", frozenset({(0, 0)}), frozenset({(1, 1)}), kappa=1),
            PeerGroup("G4b", frozenset({(1, 1)}), frozenset({(2, 2)}), kappa=1),
        ),
        pb_constraints=(PBConstraint("mix_neg", {(0, 0): -2, (2, 2): 3, (3, 3): 1}, -1),),
    )
    cases.append(("case4_chain_neg_pb_A", c4, "A"))

    # Case 5: Variant B — Two competing sensitive edges with PB cap=1 while HardStab forces both
    c5 = PNTSMInstance.create(
        M=(0, 1, 2),
        W=(0, 1, 2),
        E=((0, 0), (1, 1), (2, 2)),
        U_M={(0, 0): 10, (1, 1): 20, (2, 2): 20},
        U_W={(0, 0): 10, (1, 1): 20, (2, 2): 20},
        theta_M={0: 0, 1: 0, 2: 0},
        theta_W={0: 0, 1: 0, 2: 0},
        groups=(
            PeerGroup("G5a", frozenset({(0, 0)}), frozenset({(1, 1)}), kappa=1),
            PeerGroup("G5b", frozenset({(0, 0)}), frozenset({(2, 2)}), kappa=1),
        ),
        pb_constraints=(PBConstraint("at_most_one_sens", {(1, 1): 1, (2, 2): 1}, 1),),
    )
    cases.append(("case5_dual_sens_pb_B", c5, "B"))

    return cases


@pytest.mark.parametrize(
    "case_name,inst,variant",
    _build_mixed_unsat_cases(),
    ids=[c[0] for c in _build_mixed_unsat_cases()],
)
def test_mixed_unsat_musx_relaxed_witnesses(
    case_name: str, inst: PNTSMInstance, variant: str
) -> None:
    cfg = EncoderConfig(variant=variant)  # type: ignore[arg-type]
    enc = encode_mus(inst, cfg)
    # Confirm all 3 explainable group kinds are present in the formula
    present_kinds = {kind for kind, _ in enc.group_selector_vars.keys()}
    assert present_kinds == {"PeerLock", "HardStab", "PBPolicy"}, (
        f"{case_name}: expected all 3 group kinds, got {present_kinds}"
    )

    mus_res = solve_mus(inst, cfg)
    assert mus_res.status == "UNSAT"
    assert len(mus_res.mus_groups) >= 1

    all_groups = set(enc.group_selector_vars.keys())
    mus_set = set(mus_res.mus_groups)
    mus_sels = [enc.group_selector_vars[g] for g in mus_res.mus_groups]

    with Solver(name=CADICAL_SOLVER, bootstrap_with=enc.wcnf.hard) as s:
        assert not s.solve(assumptions=mus_sels)

        # Remove each group g_drop in MUS one by one; verify zero-SAT witness matching!
        # Note: PeerLock(g) is non-monotone (setting s_PeerLock(g)=0 semantically reactivates
        # HardStab on E_sens_g), so only assert s_g=True for g in kept (plus s_{g_drop}=False
        # when testing direct relaxation of g_drop) and read the model's exact relaxed set.
        for g_drop in mus_res.mus_groups:
            kept = mus_set - {g_drop}
            assump = [enc.group_selector_vars[g] for g in kept]
            assert s.solve(assumptions=assump), (
                f"{case_name}: removing {g_drop} from MUS did not yield SAT witness"
            )
            pos_lits = {lit for lit in (s.get_model() or []) if lit > 0}
            mu = frozenset(e for e, var in enc.x_vars.items() if var in pos_lits)
            relaxed = {g for g in all_groups if enc.group_selector_vars[g] not in pos_lits}
            assert kept.isdisjoint(relaxed)
            rep = verify_relaxed_witness(inst, mu, relaxed, variant=variant)  # type: ignore[arg-type]
            assert rep.ok, (
                f"{case_name}: relaxed witness failed after dropping {g_drop}: {rep.errors}"
            )
