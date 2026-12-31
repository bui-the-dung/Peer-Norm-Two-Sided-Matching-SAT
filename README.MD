# PN-TSM: SAT/MaxSAT Encodings & Cross-Paradigm Benchmark

[![License: MIT](https://img.shields.io/badge/License-MIT-2563EB?style=flat-square)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](./requirements.txt)
[![Zero-SAT Verifier](https://img.shields.io/badge/Zero--SAT_Verifier-100%25_Pass-16A34A?style=flat-square)](#reproducibility)
[![Artifact](https://img.shields.io/badge/Artifact-Open--Source_Research-7C3AED?style=flat-square)](#citation)
[![Results](https://img.shields.io/badge/Benchmarks-DEC_%7C_MUSX_%7C_OPT-D97706?style=flat-square)](#scaling-benchmark-results)

[Formulation](./docs/FORMULATION.md) · [Architecture](#system-architecture) · [Encoding Profiles](#encoding-profiles) · [Scaling Results](#scaling-benchmark-results) · [Pilot Analysis](#pilot-experiments--phase-transition-analysis) · [Observed Boundaries](#observed-boundaries--non-claims) · [Reproducibility](#reproducibility) · [Citation](#citation)

---

An open-source research artifact providing exact SAT/MaxSAT encodings, Minimal Unsatisfiable Subset (`MUSX`) diagnostics, an independent Zero-SAT verifier, and a single-threaded cross-paradigm benchmark (**CaDiCaL 195 / RC2**, **MILP-HiGHS**, **CP-SAT**, **ASP-Clingo**) for **Peer-Norm Two-Sided Matching (PN-TSM)**.

> [!NOTE]
> **Scope & Modeling Motivation:** Peer-norm activation thresholds ($\kappa_g$), outside options, and two-tier tolerance margins ($\tau$) serve strictly as *modeling motivation* for a combinatorial matching problem with endogenous group constraints. This repository makes no empirical sociological or psychological claims.

---

## System Architecture

<p align="center">
  <img src="assets/architecture.svg" width="95%" alt="PN-TSM Encoding and Verification Architecture">
</p>

---

## Encoding Profiles

To isolate the impact of each SAT/MaxSAT encoding component (see [`docs/FORMULATION.md`](./docs/FORMULATION.md) for full WCNF clauses and proofs), four ablation profiles are benchmarked alongside external paradigm baselines:

| Profile | Stratification / Cardinality | Bidirectional Totalizer (`BiTot`) | Capped `DM-Hall` Cuts | Primary Role |
| :--- | :--- | :---: | :---: | :--- |
| `A0_Naive_Strat` | Naive pairwise / direct | — | — | Unoptimized SAT baseline |
| `A1_Prefix_Strat` | Prefix-sum stratification | — | — | Compact clause-size baseline |
| `A3_Prefix_BiTot_RC2Opt` | Prefix-sum stratification | Yes | — | Best overall CDCL propagation |
| `A5_Full_DMHall_Capped` | Prefix-sum stratification | Yes | Yes (capped) | Tightening `UNSAT` / dense phase transitions |

---

## Scaling Benchmark Results

All scaling runs were executed single-threaded with independent Zero-SAT verification (`640/640` rows in [`results/scale_dec_mus.csv`](./results/scale_dec_mus.csv) and `214/214` rows in [`results/scale_opt.csv`](./results/scale_opt.csv) passed with `verified_ok = True` and `0` cross-solver disagreements).

### 1. Decision Feasibility (`DEC`) — Overall Across $N \in \lbrace 50, 100, 250, 500, 1000 \rbrace$, $k \in \lbrace 15, 25 \rbrace$

Timeout: `120s` per instance (`PAR-2 = 240s` on timeout), `80` instances per solver.

| Solver / Encoding Profile | Solved | Timeout | Median (s) | Mean PAR-2 (s) | Max (s) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `MILP-HiGHS` | **80 / 80** | 0 | 0.3608 | **0.7870** | **4.5422** |
| `SAT-DEC(A3_Prefix_BiTot_RC2Opt)` | **80 / 80** | 0 | 0.2527 | 1.9291 | 32.4895 |
| `SAT-DEC(A5_Full_DMHall_Capped)` | **80 / 80** | 0 | **0.2323** | 2.2013 | 26.6434 |
| `SAT-DEC(A1_Prefix_Strat)` | **80 / 80** | 0 | 0.3252 | 4.5029 | 55.4664 |
| `ASP-Clingo` | 79 / 80 | 1 | 0.1294 | 5.8824 | 120.0799 |
| `SAT-DEC(A0_Naive_Strat)` | 77 / 80 | 3 | 0.5030 | 12.7785 | 121.0875 |
| `CP-SAT` | 77 / 80 | 3 | 0.4967 | 14.0630 | 120.6920 |

### 2. Encoding Ablation at Hardest Decision Regime ($N = 1000, k = 25$, 5 Seeds)

| Solver / Encoding Profile | Solved | Median (s) | Mean PAR-2 (s) | Mean Vars | Mean Literals | Mean Conflicts |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `MILP-HiGHS` | 5 / 5 | **4.1983** | **4.1757** | — | — | — |
| `SAT-DEC(A3_Prefix_BiTot_RC2Opt)` | 5 / 5 | 17.7228 | 20.0124 | 114,881 | 2,447,339 | **12,367** |
| `SAT-DEC(A5_Full_DMHall_Capped)` | 5 / 5 | 23.4779 | 22.4908 | 116,437 | 2,457,016 | 18,415 |
| `SAT-DEC(A1_Prefix_Strat)` | 5 / 5 | 47.4776 | 47.5966 | 97,943 | 1,083,158 | 163,093 |
| `ASP-Clingo` | 4 / 5 | 24.3737 | 63.7974 | — | — | — |
| `CP-SAT` | 4 / 5 | 83.8812 | 94.2097 | — | — | — |
| `SAT-DEC(A0_Naive_Strat)` | 2 / 5 | 120.7846 | 169.3476 | 97,943 | 1,272,388 | 250,470 |

> Replacing naive stratification (`A0`) with prefix-sum + bidirectional totalizer encoding (`A3`) reduces CDCL conflicts by **>20x** (`250,470` $\to$ `12,367`) and eliminates all timeouts at $N = 1000, k = 25$.

### 3. Conflict Diagnosis Scaling (`MUSX` with `CaDiCaL 195`, `80 / 80` Certified `UNSAT`)

| Degree | $N = 50$ Med (s) | $N = 100$ Med (s) | $N = 250$ Med (s) | $N = 500$ Med (s) | $N = 1000$ Med (s) | $N = 1000$ Max (s) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| $k = 15$ | 0.0103 | 0.0219 | 0.0650 | 0.2088 | **0.5657** | 0.6347 |
| $k = 25$ | 0.0151 | 0.0391 | 0.1625 | 0.3996 | **1.0305** | **1.4960** |

### 4. Optimization Boundary (`OPT`, $k = 15$, Timeout `300s`)

| Solver | $N = 50$ | $N = 100$ | $N = 250$ | $N = 500$ | $N = 1000$ |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `MILP-HiGHS` | **10/10** (0.43s) | **10/10** (1.81s) | **10/10** (6.54s) | **4/5** (30.79s) | 0/5 (TO) |
| `CP-SAT` | 2/10 (300.03s) | 0/4 (TO) [1] | — | — | — |
| `RC2 (A0/A1/A3/A5)` | 0/10 (TO) | Skipped [2] | Skipped [2] | Skipped [2] | Skipped [2] |

- **[1]** Stopped after 4 consecutive 300s timeouts at $N = 100$ (`s=0..3`); both solved instances at $N = 50$ matched `MILP-HiGHS` objectives identically (`1221` and `1279`).
- **[2]** Automatically skipped via `--skip-after-all-timeout` after 100% timeout at $N = 50$.

---

## Pilot Experiments & Phase-Transition Analysis

To pinpoint the exact optimization boundary below $`N = 50`$ and evaluate encoding behavior across phase transitions, utility perturbations, and real bipartite preference graphs (OpenML 40536, 20 waves), we include four pilot diagnostics:

### 1. Small-Scale `OPT` Ablation Boundary ($`N \in \{15, 25, 40\}`$)

<p align="center">
  <img src="assets/pilot_e1_ablation.png" width="82%" alt="Pilot-E1 Separated Ablation Scaling" />
</p>

*Weight stratification (`Strat`) is critical for `RC2` even at $`N = 15`$, while all `RC2` profiles hit the optimization timeout wall at $`N = 40`$—consistent with the $`N \ge 50`$ boundary observed in `scale_opt.csv`.*

### 2. Phase Transition Across Peer-Norm Ratio ($`\kappa_g / \lvert E_g^{\mathrm{pio}} \rvert`$)

<p align="center">
  <img src="assets/pilot_e2_phase.png" width="90%" alt="Pilot-E2 Calibrated Phase Transition" />
</p>

*As the peer-norm activation ratio tightens from `0.40` (90% SAT) to `0.70` (10% SAT), `RC2(A5)` outperforms `MILP-HiGHS`, `CP-SAT`, and `ASP-Clingo` in median PAR-2 time.*

### 3. Real Bipartite Preference Graphs & Noise Robustness

<p align="center">
  <img src="assets/pilot_e4_columbia.png" width="88%" alt="Pilot-E4 Real Bipartite Waves Benchmark" />
</p>

<p align="center">
  <img src="assets/pilot_e4_noise.png" width="88%" alt="Pilot-E4 Noise Robustness" />
</p>

*Across 20 real bipartite preference graphs (OpenML 40536, used strictly as empirical graph topology), `RC2(A5)` is fastest on most waves while `MILP-HiGHS` avoids timeouts on the 5 densest waves (Waves 9, 11, 14, 15, 21). Under $`\pm 20\%`$ utility perturbation, two-tier $`\tau`$-margin (`PN-TSM-EB`) reduces matching instability and preserves a higher true-welfare ratio than the zero-margin baseline (`Raw-alpha0`).*

---
## Observed Boundaries & Non-Claims

- **Where SAT / `MUSX` excels:** Fast feasibility checking at small-to-medium scale ($N \le 250$), phase-transition regimes, robust worst-case behavior over `CP-SAT` and `ASP-Clingo` at $N = 1000, k = 25$, and sub-second-to-1.5s certified `UNSAT` core extraction via `MUSX` up to $N = 1000$.
- **Where MILP dominates:** Exact weighted optimization (`OPT`) on dense/large instances ($N \ge 50, k = 15$), where `RC2` hits core-guided weight stratification bottlenecks while `MILP-HiGHS` leverages tight bipartite LP relaxations up to $N = 500$.
- **Non-claim on `MUSX`:** Scaling `MUSX` timings reflect synthetic conflict scenarios; direct IIS comparisons against MILP/CP infeasibility explainers remain future work.

---

## Repository Layout

```text
pn-tsm-sat/
├── assets/               # Architecture diagram & pilot experiment figures
├── docs/                 # Formal specification & WCNF proofs (FORMULATION.md)
├── src/                  # Core encoders (A0–A5), solver wrappers, Zero-SAT verifier
├── scripts/              # Pilot & scaling benchmark runners
├── results/              # Raw verified CSV logs (pilot_benchmark, scale_dec_mus, scale_opt)
├── tests/                # Independent verification & cross-solver parity tests
├── CITATION.cff          # GitHub citation metadata
├── requirements.txt      # Pinned solver & scientific Python dependencies
└── LICENSE               # MIT License
```

---

## Reproducibility

```bash
# 1. Install pinned dependencies
pip install -r requirements.txt

# 2. Run independent Zero-SAT verification & parity tests
pytest -q

# 3. Reproduce DEC & MUSX scaling benchmark (640 runs)
python scripts/run_scale_benchmark.py \
  --sizes 50 100 250 500 1000 \
  --degrees 15 25 \
  --tasks DEC MUS \
  --timeout 120 \
  --output results/scale_dec_mus.csv \
  --resume

# 4. Reproduce OPT boundary benchmark (k=15, auto-skip on 100% timeout)
python scripts/run_scale_benchmark.py \
  --sizes 50 100 250 500 1000 \
  --degrees 15 \
  --tasks OPT \
  --timeout 300 \
  --skip-after-all-timeout \
  --output results/scale_opt.csv \
  --resume
```

---

## Citation

If you reuse the encodings, benchmark generator, or Zero-SAT verifier, please use GitHub's **"Cite this repository"** button ([`CITATION.cff`](./CITATION.cff)) or the BibTeX entry below:

```bibtex
@software{bui2027pntsmsat,
  author       = {Bui, The Dung},
  title        = {{PN-TSM-SAT: Exact SAT/MaxSAT Encodings, MUSX Diagnostics, and Cross-Paradigm Benchmark for Peer-Norm Two-Sided Matching}},
  year         = {2027},
  publisher    = {GitHub},
  version      = {1.0.0},
  url          = {[https://github.com/bui-the-dung/pn-tsm-sat](https://github.com/bui-the-dung/pn-tsm-sat)}
}
```
