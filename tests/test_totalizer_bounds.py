"""Truth-table verification and Lemma 1 size bounds for Totalizers & Prefix-Order."""

from __future__ import annotations

import itertools
import math

import pytest
from pysat.solvers import Solver

from pn_tsm import CADICAL_SOLVER, EncoderConfig, encode_opt, generate_random_instance
from pn_tsm.totalizer import build_bidirectional_totalizer, build_upward_totalizer


@pytest.mark.parametrize("n", range(2, 9))
def test_bidirectional_totalizer_exhaustive_truth_table(n: int) -> None:
    for kappa in range(1, n + 1):
        next_var = n
        clauses: list[list[int]] = []

        def new_var() -> int:
            nonlocal next_var
            next_var += 1
            return next_var

        inputs = list(range(1, n + 1))
        root, stats = build_bidirectional_totalizer(inputs, kappa, new_var, clauses)
        assert len(root) == kappa
        assert stats.aux_vars == next_var - n
        assert stats.clauses == len(clauses)

        logk = math.ceil(math.log2(kappa))
        assert stats.aux_vars <= n * (logk + 3)
        assert stats.clauses <= 5 * n * kappa + 2 * n * logk + 6 * n

        with Solver(name=CADICAL_SOLVER, bootstrap_with=clauses) as solver:
            for bits in itertools.product((False, True), repeat=n):
                assump = [inputs[i] if bits[i] else -inputs[i] for i in range(n)]
                assert solver.solve(assumptions=assump)
                model = set(solver.get_model() or [])
                s = sum(bits)
                for t in range(1, kappa + 1):
                    expected = s >= t
                    assert (root[t - 1] in model) == expected
                    bad_lit = -root[t - 1] if expected else root[t - 1]
                    assert not solver.solve(assumptions=assump + [bad_lit])


@pytest.mark.parametrize("n", range(2, 9))
def test_upward_totalizer_soundness(n: int) -> None:
    for kappa in range(1, n + 1):
        next_var = n
        clauses: list[list[int]] = []

        def new_var() -> int:
            nonlocal next_var
            next_var += 1
            return next_var

        inputs = list(range(1, n + 1))
        root, _ = build_upward_totalizer(inputs, kappa, new_var, clauses)
        assert len(root) == kappa

        with Solver(name=CADICAL_SOLVER, bootstrap_with=clauses) as solver:
            for bits in itertools.product((False, True), repeat=n):
                assump = [inputs[i] if bits[i] else -inputs[i] for i in range(n)]
                s = sum(bits)
                for t in range(1, kappa + 1):
                    if s >= t:
                        assert not solver.solve(assumptions=assump + [-root[t - 1]])


@pytest.mark.parametrize("n", [10, 16, 32, 64])
def test_lemma1_size_bounds_large_n(n: int) -> None:
    for kappa in [1, 2, 3, max(1, n // 4), max(1, n // 2), n]:
        next_var = n
        clauses: list[list[int]] = []

        def new_var() -> int:
            nonlocal next_var
            next_var += 1
            return next_var

        inputs = list(range(1, n + 1))
        _, stats = build_bidirectional_totalizer(inputs, kappa, new_var, clauses)
        logk = math.ceil(math.log2(kappa))
        assert stats.aux_vars <= n * (logk + 3)
        assert stats.clauses <= 5 * n * kappa + 2 * n * logk + 6 * n


@pytest.mark.parametrize("n,kappa", [(100, 10), (500, 25)])
def test_lemma1_size_bounds_benchmark_scale(n: int, kappa: int) -> None:
    """Lemma 1 bounds at benchmark scale: (n=100, kappa=10) and (n=500, kappa=25)."""
    next_var = n
    clauses: list[list[int]] = []

    def new_var() -> int:
        nonlocal next_var
        next_var += 1
        return next_var

    inputs = list(range(1, n + 1))
    root, stats = build_bidirectional_totalizer(inputs, kappa, new_var, clauses)
    assert len(root) == kappa
    logk = math.ceil(math.log2(kappa))
    assert stats.aux_vars <= n * (logk + 3), (
        f"V_BT exceeded for n={n}, kappa={kappa}: {stats.aux_vars} > {n * (logk + 3)}"
    )
    assert stats.clauses <= 5 * n * kappa + 2 * n * logk + 6 * n, (
        f"C_BT exceeded for n={n}, kappa={kappa}: {stats.clauses}"
    )


def test_prefix_order_aux_var_count() -> None:
    """Lemma 1: exact auxiliary variable count 2|E| - |M_+| - |W_+|."""
    for seed in range(10):
        inst = generate_random_instance(seed=100 + seed, with_groups=False, with_pb=False)
        enc = encode_opt(inst, EncoderConfig())
        m_plus = sum(1 for m in inst.M if len(inst.neighbors_M(m)) >= 1)
        w_plus = sum(1 for w in inst.W if len(inst.neighbors_W(w)) >= 1)
        expected = 2 * len(inst.E) - m_plus - w_plus
        assert enc.prefix_aux_count == expected
