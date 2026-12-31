# PN-TSM: SAT/MaxSAT Encodings & Cross-Paradigm Benchmark

![License](https://img.shields.io/badge/license-MIT-111111?style=flat-square&labelColor=555555)
![Python](https://img.shields.io/badge/python-3.10%2B-111111?style=flat-square&labelColor=555555)
![Verification](https://img.shields.io/badge/Zero--SAT_Verifier-100%25_Pass-111111?style=flat-square&labelColor=555555)
![Artifact](https://img.shields.io/badge/type-Open--Source_Research_Artifact-111111?style=flat-square&labelColor=555555)

An open-source research artifact providing exact SAT/MaxSAT encodings, Minimal Unsatisfiable Subset (`MUSX`) diagnostics, an independent Zero-SAT verifier, and a single-threaded cross-paradigm benchmark (`CaDiCaL 195 / RC2`, `MILP-HiGHS`, `CP-SAT`, `ASP-Clingo`) for **Peer-Norm Two-Sided Matching (PN-TSM)**.

> **Scope Note:** Peer-norm activation thresholds, outside options, and two-tier tolerance margins serve strictly as *modeling motivation* for a combinatorial matching problem with endogenous group constraints. This repository makes no empirical sociological or psychological claims.

---

## Scaling Benchmark Results

All scaling runs were executed single-threaded with independent Zero-SAT verification (`640/640` rows in `scale_dec_mus.csv` and `207/207` rows in `scale_opt.csv` passed with `verified_ok = True` and `0` cross-solver disagreements).

### 1. Decision Feasibility (`DEC`) — Overall Across $N \in \{50, 100, 250, 500, 1000\}, k \in \{15, 25\}$

Timeout: `120 s` per instance (`PAR-2 = 240 s` on timeout), `80` instances per solver.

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

*Key observation:* Replacing naive stratification (`A0`) with prefix-sum + bidirectional totalizer encoding (`A3`) reduces CDCL conflicts by **>20x** (`250,470` $\to$ `12,367`) and eliminates all timeouts at $N = 1000, k = 25$.

### 3. Conflict Diagnosis Scaling (`MUSX` with `CaDiCaL 195`, `80 / 80` Certified `UNSAT`)

| Degree | $N = 50$ Med (s) | $N = 100$ Med (s) | $N = 250$ Med (s) | $N = 500$ Med (s) | $N = 1000$ Med (s) | $N = 1000$ Max (s) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| $k = 15$ | 0.0103 | 0.0219 | 0.0650 | 0.2088 | **0.5657** | 0.6347 |
| $k = 25$ | 0.0151 | 0.0391 | 0.1625 | 0.3996 | **1.0305** | **1.4960** |

### 4. Optimization Boundary (`OPT`, $k = 15$, Timeout `300 s`)

| Solver | $N = 50$ | $N = 100$ | $N = 250$ | $N = 500$ | $N = 1000$ |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `MILP-HiGHS` | **10 / 10** (`0.43 s`) | **10 / 10** (`1.81 s`) | **10 / 10** (`6.54 s`) | **4 / 5** (`30.79 s`) | 0 / 5 (TO) |
| `CP-SAT`\* | 2 / 7 (`300.03 s`) | — | — | — | — |
| `RC2(A0 / A1 / A3 / A5)` | 0 / 10 (TO) | Skipped\*\* | Skipped\*\* | Skipped\*\* | Skipped\*\* |

*\*Partial snapshot for `CP-SAT` at $N=50$ (2 solved matching `MILP-HiGHS` objectives identically: `1221` and `1279`; 5 timed out).*  
*\*\*Automatically skipped via `--skip-after-all-timeout` after 100% timeout at $N=50$.*

---

## Observed Boundaries & Non-Claims

* **Where SAT/MUSX excels:** Fast feasibility checking at small-to-medium scale ($N \le 250$), robust worst-case behavior over `CP-SAT` and `ASP-Clingo` at $N=1000, k=25$, and sub-second-to-1.5s certified `UNSAT` core extraction via `MUSX` up to $N = 1000$.
* **Where MILP dominates:** Exact weighted optimization (`OPT`) on dense/large instances ($N \ge 50, k=15$), where `RC2` hits core-guided weight stratification bottlenecks while `MILP-HiGHS` leverages tight bipartite LP relaxations up to $N = 500$.
* **Non-claim on `MUSX`:** Scaling `MUSX` timings reflect synthetic conflict scenarios; direct IIS comparisons against MILP/CP infeasibility explainers remain future work.

---

## Reproducibility

```bash
# 1. Install locked dependencies
pip install -r requirements.txt

# 2. Run independent Zero-SAT verification & unit tests
pytest -q

# 3. Reproduce DEC & MUSX scaling benchmark (640 runs)
python scripts/run_scale_benchmark.py \
  --sizes 50 100 250 500 1000 \
  --degrees 15 25 \
  --tasks DEC MUS \
  --timeout 120 \
  --output results/scale_dec_mus.csv \
  --resume
