"""Tests for Conditional Dulmage-Mendelsohn Hall cuts and cap gating."""

from __future__ import annotations

from pn_tsm import (
    EncoderConfig,
    PeerGroup,
    PNTSMInstance,
    brute_force_solve,
    encode_opt,
    solve_opt,
    verify_solution,
)
from pn_tsm.hall import extract_dm_hall_cuts


def _build_w_deficient_instance() -> PNTSMInstance:
    # When E_sens = {(1, 0), (1, 1)} is locked, women {0, 1, 2} can only connect to man {0}!
    # So W-side DM cut has S_W = {0, 1, 2}, T_M = {0}, cap = 1, deficiency = 2.
    edges = ((0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (2, 2))
    # Give core edges lower utility and sensitive edges higher utility
    u_m = {(0, 0): 10, (0, 1): 10, (0, 2): 10, (1, 0): 20, (1, 1): 20, (2, 2): 5}
    u_w = {(0, 0): 10, (1, 0): 10, (2, 0): 10, (0, 1): 20, (1, 1): 20, (2, 2): 5}
    grp = PeerGroup(
        group_id="G",
        e_pio=frozenset({(2, 2)}),
        e_sens=frozenset({(1, 0), (1, 1)}),
        kappa=1,
    )
    return PNTSMInstance.create(
        M=(0, 1, 2),
        W=(0, 1, 2),
        E=edges,
        U_M=u_m,
        U_W=u_w,
        theta_M={0: 0, 1: 0, 2: 0},
        theta_W={0: 0, 1: 0, 2: 0},
        groups=(grp,),
        w={e: 1 for e in edges},
        W_BP={e: 1 for e in edges},
    )


def _build_m_deficient_instance() -> PNTSMInstance:
    # Symmetric M-side deficiency when E_sens = {(0, 1), (1, 1)} is locked:
    # Men {0, 1} can only connect to woman {0} -> S_M = {0, 1}, T_W = {0}, cap = 1, deficiency = 1.
    edges = ((0, 0), (1, 0), (0, 1), (1, 1), (2, 2))
    u_m = {(0, 0): 10, (1, 0): 10, (0, 1): 20, (1, 1): 20, (2, 2): 5}
    u_w = {(0, 0): 10, (0, 1): 10, (1, 0): 20, (1, 1): 20, (2, 2): 5}
    grp = PeerGroup(
        group_id="G",
        e_pio=frozenset({(2, 2)}),
        e_sens=frozenset({(0, 1), (1, 1)}),
        kappa=1,
    )
    return PNTSMInstance.create(
        M=(0, 1, 2),
        W=(0, 1, 2),
        E=edges,
        U_M=u_m,
        U_W=u_w,
        theta_M={0: 0, 1: 0, 2: 0},
        theta_W={0: 0, 1: 0, 2: 0},
        groups=(grp,),
        w={e: 1 for e in edges},
        W_BP={e: 1 for e in edges},
    )


def test_dm_hall_cut_extraction_both_sides() -> None:
    # W-side deficiency: W={0,1,2} all adjacent only to M={0}
    w_cut, m_cut = extract_dm_hall_cuts((0, 1), (0, 1, 2), ((0, 0), (0, 1), (0, 2)))
    assert w_cut is not None
    assert w_cut.side == "W"
    assert w_cut.deficient_set == frozenset({0, 1, 2})
    assert w_cut.neighbors == frozenset({0})
    assert w_cut.cap == 1
    assert w_cut.deficiency == 2
    # Isolated vertex m=1 is legitimately a cap=0 deficient set on the M-side
    assert m_cut is not None
    assert m_cut.side == "M"
    assert m_cut.deficient_set == frozenset({1})
    assert m_cut.cap == 0

    # M-side deficiency: M={0,1,2} all adjacent only to W={0}
    w_cut2, m_cut2 = extract_dm_hall_cuts((0, 1, 2), (0, 1), ((0, 0), (1, 0), (2, 0)))
    assert w_cut2 is not None
    assert w_cut2.side == "W"
    assert w_cut2.deficient_set == frozenset({1})
    assert w_cut2.cap == 0
    assert m_cut2 is not None
    assert m_cut2.side == "M"
    assert m_cut2.deficient_set == frozenset({0, 1, 2})
    assert m_cut2.neighbors == frozenset({0})
    assert m_cut2.cap == 1
    assert m_cut2.deficiency == 2


def test_hall_cuts_soundness_and_cap_limit() -> None:
    for inst in (_build_w_deficient_instance(), _build_m_deficient_instance()):
        enc_on = encode_opt(inst, EncoderConfig(variant="A", enable_hall_cuts=True))
        assert len(enc_on.hall_cuts_added) >= 1

        # hall_cap_limit = 0 gates out cuts with cap >= 1
        enc_gated = encode_opt(inst, EncoderConfig(variant="A", enable_hall_cuts=True, hall_cap_limit=0))
        assert all(cut.cap == 0 for _, cut in enc_gated.hall_cuts_added)

        enc_off = encode_opt(inst, EncoderConfig(variant="A", enable_hall_cuts=False))
        assert len(enc_off.hall_cuts_added) == 0

        res_on = solve_opt(inst, EncoderConfig(variant="A", enable_hall_cuts=True))
        res_off = solve_opt(inst, EncoderConfig(variant="A", enable_hall_cuts=False))
        bf = brute_force_solve(inst, variant="A")

        assert res_on.status == res_off.status == ("SAT" if bf.is_sat else "UNSAT")
        assert res_on.objective == res_off.objective == bf.optimal_objective
        if res_on.status == "SAT" and res_on.matching is not None:
            rep = verify_solution(
                inst,
                res_on.matching,
                variant="A",
                reported_eta=res_on.reported_eta,
                reported_z=res_on.reported_z,
                reported_objective=res_on.objective,
            )
            assert rep.ok, rep.errors
