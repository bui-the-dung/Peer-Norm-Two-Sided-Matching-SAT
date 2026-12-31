"""Anti-inverse-crime synthetic generator and Columbia Speed Dating loader."""

from __future__ import annotations

from .columbia_loader import (
    ensure_speed_dating_csv,
    load_columbia_waves,
    normalize_preference_scales,
)
from .synthetic_generator import (
    noisy_pair,
    noisy_pair_suite,
    phase_transition,
    scale_sparse,
    unsat_bottleneck,
)

__all__ = [
    "scale_sparse",
    "phase_transition",
    "unsat_bottleneck",
    "noisy_pair",
    "noisy_pair_suite",
    "ensure_speed_dating_csv",
    "normalize_preference_scales",
    "load_columbia_waves",
]
