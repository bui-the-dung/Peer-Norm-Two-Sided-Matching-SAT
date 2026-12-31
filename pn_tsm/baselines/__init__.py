"""Multi-paradigm single-threaded baseline solvers for PN-TSM."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ..model import Edge

BaselineStatus = Literal["SAT", "UNSAT", "TIMEOUT", "UNAVAILABLE", "ERROR"]
TaskMode = Literal["DEC", "OPT"]


@dataclass(frozen=True)
class BaselineResult:
    """Uniform result schema across all exact and heuristic baseline solvers."""

    solver_name: str
    task: TaskMode
    status: BaselineStatus
    matching: frozenset[Edge] | None
    reported_eta: dict[str, bool] | None
    reported_z: dict[Edge, bool] | None
    objective: int | None
    encode_time_s: float
    solve_time_s: float
    total_time_s: float
    verified_ok: bool
    error_msg: str | None = None


@dataclass(frozen=True)
class MUSVerificationResult:
    """Independent CP-SAT verification report for a CaDiCaL195 MUSX core."""

    is_unsat: bool
    is_minimal: bool
    all_witnesses_verified: bool
    checked_groups: int
    errors: tuple[str, ...]
