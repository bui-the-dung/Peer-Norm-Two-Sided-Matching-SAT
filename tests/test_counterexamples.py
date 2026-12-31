"""Mandatory counterexample verification suite (CE-1, CE-2A, CE-2B, 3-SAT, CE-3A)."""

from __future__ import annotations

import pytest
from pysat.solvers import Solver

from pn_tsm import (
    CADICAL_SOLVER,
    DEFAULT_UNSAT_3SAT_4CLAUSE,
    EncoderConfig,
    PeerGroup,
    PNTSMInstance,
    brute_force_solve,
    build_ce1_outside_option_guard,
    build_ce2a_one_way_cheat,
    build_ce2b_3sat_reduction,
    build_ce2b_unsat_2k_ring,
    build_ce3a_wbp_regimes,
    encode_opt,
    solve_mus,
    solve_opt,
    verify_solution,
)


def test_ce1_outside_option_guard() -> None:
    inst = build_ce1_outside_option_guard(force_empty_via_pb=False)
    rep_empty = verify_solution(inst, frozenset(), variant="A")
    assert rep_empty.ok, rep_empty.errors
    assert not rep_empty.true_hard_bp
    assert not rep_empty.true_soft_bp

    res = solve_opt(inst, EncoderConfig(variant="A"))
    assert res.status == "SAT"
    assert not res.encoded.e_hard_blk
    assert not res.encoded.e_soft_blk
    assert res.matching is not None
    rep = verify_solution(
        inst,
        res.matching,
        variant="A",
        reported_eta=res.reported_eta,
        reported_z=res.reported_z,
        reported_objective=res.objective,
    )
    assert rep.ok, rep.errors

    inst_empty = build_ce1_outside_option_guard(force_empty_via_pb=True)
    res_empty = solve_opt(inst_empty, EncoderConfig(variant="A"))
    assert res_empty.status == "SAT"
    assert res_empty.matching == frozenset()
    assert res_empty.objective == 0
    rep_e = verify_solution(
        inst_empty,
        res_empty.matching,
        variant="A",
        reported_eta=res_empty.reported_eta,
        reported_z=res_empty.reported_z,
        reported_objective=res_empty.objective,
    )
    assert rep_e.ok, rep_e.errors

    bf = brute_force_solve(inst_empty, variant="A")
    assert bf.is_sat and bf.optimal_objective == 0 and bf.optimal_matchings == (frozenset(),)


@pytest.mark.parametrize("variant", ["A", "B"])
def test_ce2a_one_way_cheat(variant: str) -> None:
    inst = build_ce2a_one_way_cheat()
    res = solve_opt(inst, EncoderConfig(variant=variant))  # type: ignore[arg-type]
    assert res.status == "SAT"
    assert res.matching is not None
    assert len(res.matching) == 2, f"Expected size 2 (not 3), got {res.matching}"
    assert res.matching == frozenset({(0, 0), (1, 2)})
    assert res.reported_eta == {"G": True}
    assert res.objective == 2

    rep = verify_solution(
        inst,
        res.matching,
        variant=variant,  # type: ignore[arg-type]
        reported_eta=res.reported_eta,
        reported_z=res.reported_z,
        reported_objective=res.objective,
    )
    assert rep.ok, rep.errors

    bf = brute_force_solve(inst, variant=variant)  # type: ignore[arg-type]
    assert bf.is_sat
    assert bf.optimal_objective == res.objective
    assert res.matching in bf.optimal_matchings


def test_ce2a_multi_pioneer_kappa2_requires_3b_up() -> None:
    """Multi-pioneer kappa=2 regression: solver cannot set eta_G=0 when 2 pioneers match."""
    edges = ((0, 0), (3, 3), (1, 1), (2, 2), (1, 2))
    u_m = {(0, 0): 10, (3, 3): 10, (1, 1): 10, (2, 2): 10, (1, 2): 20}
    u_w = {(0, 0): 10, (3, 3): 10, (1, 1): 10, (2, 2): 10, (2, 1): 20}
    grp = PeerGroup(
        group_id="G",
        e_pio=frozenset({(0, 0), (3, 3)}),
        e_sens=frozenset({(1, 2)}),
        kappa=2,
    )
    inst = PNTSMInstance.create(
        M=(0, 1, 2, 3),
        W=(0, 1, 2, 3),
        E=edges,
        U_M=u_m,
        U_W=u_w,
        theta_M={i: 0 for i in range(4)},
        theta_W={i: 0 for i in range(4)},
        groups=(grp,),
        w={e: 1 for e in edges},
        W_BP={e: 1 for e in edges},
    )
    res = solve_opt(inst, EncoderConfig(variant="A"))
    assert res.status == "SAT"
    assert res.matching == frozenset({(0, 0), (3, 3), (1, 2)})
    assert res.reported_eta == {"G": True}
    assert res.objective == 3
    rep = verify_solution(
        inst,
        res.matching,
        variant="A",
        reported_eta=res.reported_eta,
        reported_z=res.reported_z,
        reported_objective=res.objective,
    )
    assert rep.ok, rep.errors

    enc = encode_opt(inst, EncoderConfig(variant="A"))
    assump = [
        enc.x_vars[(0, 0)],
        enc.x_vars[(3, 3)],
        enc.x_vars[(1, 1)],
        enc.x_vars[(2, 2)],
        -enc.x_vars[(1, 2)],
        -enc.eta_vars["G"],
    ]
    with Solver(name=CADICAL_SOLVER, bootstrap_with=enc.wcnf.hard) as s:
        assert not s.solve(assumptions=assump)


@pytest.mark.parametrize("variant", ["A", "B"])
@pytest.mark.parametrize("alpha_hard", [0.0, 1.0])
def test_ce2b_unsat_2k_ring(variant: str, alpha_hard: float) -> None:
    inst = build_ce2b_unsat_2k_ring(k=3, alpha_hard=alpha_hard)
    assert len(inst.E) == 9

    res = solve_opt(inst, EncoderConfig(variant=variant))  # type: ignore[arg-type]
    assert res.status == "UNSAT"

    bf = brute_force_solve(inst, variant=variant)  # type: ignore[arg-type]
    assert not bf.is_sat
    assert bf.feasible_count == 0

    mus_res = solve_mus(inst, EncoderConfig(variant=variant))  # type: ignore[arg-type]
    assert mus_res.status == "UNSAT"
    assert len(mus_res.mus_groups) >= 1


@pytest.mark.parametrize("variant", ["A", "B"])
@pytest.mark.parametrize("alpha_hard", [0.0, 1.0])
def test_ce2b_3sat_reduction_unsat(variant: str, alpha_hard: float) -> None:
    inst = build_ce2b_3sat_reduction(variant=variant, alpha_hard=alpha_hard)  # type: ignore[arg-type]
    # Assumption A3: E_pio and E_sens are disjoint for every clause gadget
    for g in inst.groups:
        assert g.e_pio.isdisjoint(g.e_sens)

    res = solve_opt(inst, EncoderConfig(variant=variant))  # type: ignore[arg-type]
    assert res.status == "UNSAT"

    mus_res = solve_mus(inst, EncoderConfig(variant=variant))  # type: ignore[arg-type]
    assert mus_res.status == "UNSAT"
    assert len(mus_res.mus_groups) >= 1


@pytest.mark.parametrize("variant", ["A", "B"])
def test_ce2b_3sat_reduction_sat_when_clause_dropped(variant: str) -> None:
    # Dropping any single clause from the 4-clause UNSAT formula leaves a unique satisfying assignment
    for drop_idx in range(len(DEFAULT_UNSAT_3SAT_4CLAUSE)):
        sub_clauses = (
            DEFAULT_UNSAT_3SAT_4CLAUSE[:drop_idx]
            + DEFAULT_UNSAT_3SAT_4CLAUSE[drop_idx + 1 :]
        )
        inst = build_ce2b_3sat_reduction(variant=variant, alpha_hard=1.0, clauses=sub_clauses)  # type: ignore[arg-type]
        res = solve_opt(inst, EncoderConfig(variant=variant))  # type: ignore[arg-type]
        assert res.status == "SAT", f"Expected SAT when dropping clause {drop_idx}"
        assert res.matching is not None
        rep = verify_solution(
            inst,
            res.matching,
            variant=variant,  # type: ignore[arg-type]
            reported_eta=res.reported_eta,
            reported_z=res.reported_z,
            reported_objective=res.objective,
        )
        assert rep.ok, rep.errors


def test_ce3a_wbp_regimes() -> None:
    inst_low = build_ce3a_wbp_regimes(w_bp=2)
    res_low = solve_opt(inst_low, EncoderConfig(variant="A"))
    assert res_low.status == "SAT"
    assert res_low.matching == frozenset({(0, 1), (1, 0)})
    assert res_low.objective == 22
    rep_low = verify_solution(
        inst_low,
        res_low.matching,
        variant="A",
        reported_eta=res_low.reported_eta,
        reported_z=res_low.reported_z,
        reported_objective=res_low.objective,
    )
    assert rep_low.ok, rep_low.errors
    assert len(rep_low.true_soft_bp) == 1
    assert rep_low.true_soft_bp == frozenset({(0, 0)})
    bf_low = brute_force_solve(inst_low, variant="A")
    assert bf_low.optimal_objective == 22

    inst_high = build_ce3a_wbp_regimes(w_bp=5)
    res_high = solve_opt(inst_high, EncoderConfig(variant="A"))
    assert res_high.status == "SAT"
    assert res_high.matching == frozenset({(0, 0), (1, 1)})
    assert res_high.objective == 20
    rep_high = verify_solution(
        inst_high,
        res_high.matching,
        variant="A",
        reported_eta=res_high.reported_eta,
        reported_z=res_high.reported_z,
        reported_objective=res_high.objective,
    )
    assert rep_high.ok, rep_high.errors
    assert len(rep_high.true_soft_bp) == 0
    bf_high = brute_force_solve(inst_high, variant="A")
    assert bf_high.optimal_objective == 20
