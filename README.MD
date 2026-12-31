# PN-TSM: Exact Weighted Partial MaxSAT Encoding, Conditional DM-Hall Cuts, and Group MUSX Diagnostics
 
<p align="center">
  <img src="https://img.shields.io/badge/Python-3.13%2B-111827?style=flat-square" alt="Python 3.13+"/>
  <img src="https://img.shields.io/badge/Solver-CaDiCaL%201.9.5%20(PySAT)-111827?style=flat-square" alt="CaDiCaL 1.9.5"/>
  <img src="https://img.shields.io/badge/Verification-Zero--SAT%20(0%20Fails)-111827?style=flat-square" alt="Zero-SAT Verified"/>
  <img src="https://img.shields.io/badge/License-MIT-111827?style=flat-square" alt="MIT License"/>
</p>
 
Exact **Weighted Partial MaxSAT**, **SAT feasibility (`DEC`)**, and **Minimal Unsatisfiable Subset (`MUSX`)** framework for **Peer-Norm Constrained Two-Tier $\tau$-Margin Stable Matching (PN-TSM)**, backed by `CaDiCaL 1.9.5` (`python-sat`) and an independent **Zero-SAT** verification layer.
 
<p align="center">
  <img src="./assets/vector.svg" alt="PN-TSM Weighted Partial MaxSAT Architecture" width="100%"/>
</p>
 
## Overview
 
Classical bipartite stable matching algorithms (e.g., Gale–Shapley) assume static admissibility and strict preference orders. In behavioral and socio-economic matching markets—such as markets shaped by gender-identity income norms, ambition ceilings, and Women's Educational Advantage (WEA)—admissibility is **endogenous** (sensitive edges unlock only when peer-group critical mass $\kappa_g$ is reached) and preferences follow **continuous two-tier $\tau$-margin semi-orders** coupled with macro Pseudo-Boolean (PB) fairness constraints.
 
**PN-TSM** models this problem over exact fixed-point integer arithmetic ($Q = 10^4$, eliminating floating-point drift) with four core encoding components:
 
1. **Linear Prefix-Order + Free AMO (Family 1):** Compresses two-tier $\tau$-margin blocking constraints to $\mathcal{O}(\lvert E \rvert)$ literals (2 literals/edge hard, 3 literals/edge soft) while enforcing monogamy with **zero extra `CardEnc` variables**.
2. **Outside-Option Guard (Family 2):** Filters candidate blocking pairs strictly via
 
$$E^{\tau\text{-blk}} = \{(m,w) \in E : U_M(m,w) - \theta_M(m) > \tau_M(m) \land U_W(w,m) - \theta_W(w) > \tau_W(w)\}$$
 
   so valid single-agent equilibria are never spuriously pruned.
3. **$\kappa$-Truncated Bidirectional Totalizer (Family 3):** Enforces two-way reification $\eta_g \leftrightarrow (\sum_{e \in E^{\text{count}}_g} x_e \ge \kappa_g)$ for both Variant A ($E^{\text{count}}_g = E^{\text{pio}}_g$) and Variant B ($E^{\text{count}}_g = E^{\text{pio}}_g \cup E^{\text{sens}}_g$), preventing MaxSAT solvers from cheating by setting $\eta_g = 0$ to disable blocking clauses.
4. **Conditional Dulmage–Mendelsohn Hall Cuts & Semantic MUSX Reactivation (Families 4–6):** Extracts canonical Hall-deficient bottlenecks $(S_g, c_g)$ via Hopcroft–Karp + alternating-path BFS on locked graphs $H_g = (M, W, E \setminus E^{\text{sens}}_g)$, and introduces Tseitin reactivation variables $\tilde{\eta}_g \leftrightarrow (\eta_g \lor \neg s_{\text{PeerLock}(g)})$ so relaxing `PeerLock(g)` in `MUSX` automatically re-enables hard stability checks on unlocked sensitive edges.
 
---
 
## Key Empirical Findings (Pilot Benchmark & Real-World Case Study)
 
All pilot experiments were executed single-threaded on Windows 11 (AMD64, 31.15 GB RAM, Python 3.13.15, `python-sat 1.9.dev27` / `CaDiCaL195`, `SciPy 1.18.1` / `HiGHS`, `OR-Tools 9.15.6755` / `CP-SAT`, `Clingo 5.8.3`). Across all **502 benchmark runs** in [`results/pilot_benchmark.csv`](./results/pilot_benchmark.csv), the independent Zero-SAT verifier recorded **0 verification failures** and **100% objective agreement** across all four exact paradigms.
 
### 1. Separated Ablation (`Pilot-E1`, `asymmetric_wea`, $N = 25, k = 10$, `timeout = 8s`)
 
| Profile | Solved | Median [IQR] (s) | PAR-2 (s) | Mean Vars | Mean Lits | Mean Hall Cuts |
|---|---:|---:|---:|---:|---:|---:|
| `A0_Naive` (Unstratified) | 0/5 | 8.006 [8.006, 8.006] | 16.000 | 1,100 | 11,578 | 0.0 |
| `A2_Prefix_BiTot` (Unstratified) | 0/5 | 8.005 [8.005, 8.005] | 16.000 | 1,115 | 8,320 | 0.0 |
| `A0_Naive_Strat` | 4/5 | 0.540 [0.296, 2.614] | 3.919 | 1,100 | 11,578 | 0.0 |
| `A1_Prefix_Strat` | 4/5 | 0.772 [0.242, 1.854] | 3.800 | 1,100 | 10,338 | 0.0 |
| `A3_Prefix_BiTot_RC2Opt` | 4/5 | 0.554 [0.380, 0.936] | **3.599** | 1,115 | **8,320** | 0.0 |
| `A4_Full_DMHall` | 4/5 | 0.646 [0.303, 1.210] | 3.661 | 1,555 | 12,015 | 8.0 |
| `A5_Full_DMHall_Capped` ($c \le 15$) | 4/5 | 0.816 [0.177, 1.464] | 3.714 | 1,173 | 8,609 | 4.0 |
 
### 2. Cross-Paradigm Phase Transition (`Pilot-E2`, 30 Instances: 16 SAT / 14 UNSAT)
 
| Paradigm / Solver | True-SAT (16) Solved / Med (s) | True-UNSAT (14) Solved / Med (s) | Overall Paired Wilcoxon vs. `RC2(A5)` ($p_{\text{Holm}}$) |
|---|---:|---:|---:|
| **`RC2(A5)` (`CaDiCaL195`)** | **16/16** / `0.0185` | **14/14** / **`0.0057`** | *(reference)* |
| `MILP-HiGHS` (CSC Sparse, 1T) | 16/16 / `0.0241` | 14/14 / `0.0091` | `0.0699` |
| `OR-Tools CP-SAT` (1T) | 16/16 / `0.0292` | 14/14 / `0.0159` | **`0.0140`** *(RC2 faster)* |
| `ASP-Clingo` (Prefix-Order, 1T) | 16/16 / `0.0155` | 14/14 / `0.0095` | **`0.0291`** *(RC2 faster)* |
 
- **Heuristics on True-SAT instances:** `RTB-GS` (`0/16`, 0.0%) and `TBLS` (`0/16`, 0.0%) fail to satisfy endogenous peer-norm + hard-stability constraints; `PeerRepair-LS` reaches `14/16` (87.5%) with `0.9041` mean optimality ratio (`0.445s`).
 
### 3. Feasibility (`DEC`), DM-Hall Pruning, and `MUSX` Conflict Cores (`Pilot-E3`, 15 UNSAT Instances)
 
| Archetype | `SAT-DEC(A3)` (s / conflicts) | `SAT-DEC(A5)` (s / conflicts) | `CP-SAT-DEC` (s) | `MILP-HiGHS-DEC` (s) | `MUSX` (s / core size) |
|---|---:|---:|---:|---:|---:|
| Arch 1: Hall-WEA $\times$ PeerLock | `0.0017` / 39.0 | **`0.0016` / 30.0 (-23.1%)** | `0.0061` | `0.0154` | `0.0018` / `3–3` |
| Arch 2: Pioneer Contention Cycle | `0.0018` / 18.6 | **`0.0018` / 18.6** | `0.0069` | `0.0086` | `0.0022` / `9–15` (med `9.0`) |
| Arch 3: HardStab $\times$ Stratified PB | `0.0015` / 8.6 | **`0.0015` / 8.6** | `0.0046` | `0.0059` | `0.0018` / `3–3` |
 
### 4. Real-World Case Study: Columbia Speed Dating (`OpenML 40536`, 20 Reconstructed Waves, `timeout = 15s`)
 
| Solver | Solved | Median [IQR] (s) | PAR-2 (s) | Mean Opt. Ratio | Verify Fails |
|---|---:|---:|---:|---:|---:|
| **`RC2(A5)` (`CaDiCaL195`)** | 15/20 | **`0.0593`** [0.0089, 4.5341] | 7.6614 | 1.0000 | 0 |
| `MILP-HiGHS` (1T) | **20/20** | `0.2222` [0.0165, 1.0003] | **0.5283** | 1.0000 | 0 |
| `OR-Tools CP-SAT` (1T) | 16/20 | `0.0698` [0.0183, 2.6926] | 6.5277 | 1.0000 | 0 |
| `RTB-GS` (Heuristic) | 6/19 SAT | `0.0122` [0.0057, 0.0172] | 0.0130 | 0.9463 | 0 |
 
<p align="center">
  <img src="./results/figures/pilot_e1_ablation.png" alt="Pilot-E1 Ablation" width="48%"/>
  <img src="./results/figures/pilot_e2_phase.png" alt="Pilot-E2 Phase Transition" width="48%"/>
</p>
<p align="center">
  <img src="./results/figures/pilot_e4_noise.png" alt="Pilot-E4 Noise Robustness" width="48%"/>
  <img src="./results/figures/pilot_e4_columbia.png" alt="Pilot-E4 Columbia Speed Dating" width="48%"/>
</p>
 
---
 
## Scaling Results: Feasibility and MUSX ($N = 50 \dots 1000$)
 
Source: [`results/scale_dec_mus.csv`](./results/scale_dec_mus.csv), 640 runs, Variant A, $k \in \{15, 25\}$, `timeout = 120s`. There are 10 seeds per $(N,k)$ for $N \le 250$ and 5 seeds for $N \in \{500, 1000\}$. This run covers `DEC` and `MUSX` only, **not** MaxSAT optimization.
 
**Timing convention:** *total* is encoding plus solving. `SAT-DEC` runs also record a process spawn overhead (about 1 s) that is excluded from *total*; the other solvers record zero spawn overhead. Both PAR-2 figures are shown because the ranking depends on this choice.
 
### `DEC` (80 instances, all satisfiable where solved)
 
| Solver | Solved | Median total (s) | PAR-2 (s) | PAR-2 incl. spawn (s) |
|---|---:|---:|---:|---:|
| `SAT-DEC(A0_Naive_Strat)` | 77/80 | 0.503 | 12.779 | 13.809 |
| `SAT-DEC(A1_Prefix_Strat)` | 80/80 | 0.325 | 4.503 | 5.605 |
| `SAT-DEC(A3_Prefix_BiTot_RC2Opt)` | 80/80 | 0.253 | 1.929 | 3.062 |
| `SAT-DEC(A5_Full_DMHall_Capped)` | 80/80 | 0.232 | 2.201 | 3.243 |
| `ASP-Clingo` | 79/80 | **0.129** | 5.882 | 5.882 |
| `OR-Tools CP-SAT` | 77/80 | 0.497 | 14.063 | 14.063 |
| `MILP-HiGHS` | 80/80 | 0.361 | **0.787** | **0.787** |
 
Largest cell ($N = 1000$, $k = 25$, 5 instances):
 
| Solver | Solved | Median total (s) |
|---|---:|---:|
| `MILP-HiGHS` | 5/5 | **4.20** |
| `SAT-DEC(A3)` | 5/5 | 17.72 |
| `SAT-DEC(A5)` | 5/5 | 23.48 |
| `ASP-Clingo` | 4/5 | 24.37 |
| `SAT-DEC(A1)` | 5/5 | 47.48 |
| `OR-Tools CP-SAT` | 4/5 | 83.88 |
| `SAT-DEC(A0)` | 2/5 | 120.78 |
 
- **Ablation:** `A3` and `A5` have far lower PAR-2 than `A0` and `A1`. No benefit of Hall cuts over `A3` is detected (paired Wilcoxon on PAR-2, Holm-corrected, $p = 1.0$).
- **`A5` vs. `MILP-HiGHS`:** excluding spawn overhead, no significant difference is detected ($p_{\text{Holm}} = 1.0$), although HiGHS has a much lower mean PAR-2. Including it, HiGHS is faster on all 80 instances.
- **Formula size:** at $N = 1000$, $k = 25$, `A3` uses about 1.9 times as many literals as `A0` (2.45M vs. 1.27M), yet solves faster. The literal reduction seen in `Pilot-E1` does not carry over to this `DEC` run.
 
### `MUSX` (80 unsatisfiable instances)
 
All 80 runs returned `UNSAT` within the time limit, each with 2 Hall cuts.
 
| $N$ | 50 | 100 | 250 | 500 | 1000 |
|---|---:|---:|---:|---:|---:|
| Median total (s), $k = 15$ | 0.010 | 0.022 | 0.065 | 0.209 | 0.566 |
| Median total (s), $k = 25$ | 0.015 | 0.039 | 0.163 | 0.400 | 1.031 |
 
Core sizes are not recorded in this file, so these results show runtime only.
 
---
 
## Repository Structure
 
```text
pn-tsm-sat/
├── assets/
│   └── vector.svg                    # Monochrome system architecture diagram
├── pn_tsm/
│   ├── model.py                      # Exact integer schema (Q = 10^4, A1–A3), exact floor(alpha * SD)
│   ├── totalizer.py                  # kappa-Truncated Bidirectional Totalizer (3b-Up & 3b-Down)
│   ├── hall.py                       # Hopcroft–Karp + Dulmage–Mendelsohn conditional Hall cuts
│   ├── encoder.py                    # Six WCNF families, A0–A5 ablation presets, adaptive PB (pindakaas)
│   ├── solver.py                     # CaDiCaL195 RC2 / RC2Stratified / DEC / MUSX with spawn timeout
│   ├── verifier.py                   # Strict Zero-SAT independent verifier + brute-force oracle
│   ├── counterexamples.py            # CE-1, CE-2A, CE-2B (3-SAT reduction), CE-3A + fuzz generator
│   ├── baselines/                    # Single-threaded HiGHS (CSC), CP-SAT, Clingo (Prefix-Order), heuristics
│   └── data/                         # Anti-inverse-crime synthetic generator & OpenML 40536 loader
├── scripts/
│   ├── run_pilot_benchmark.py        # Full Pilot suite (E1–E4 + Columbia Speed Dating)
│   ├── run_scale_benchmark.py        # Overnight scaling runner (N=50..1000, --resume, --dry-run)
│   └── summarize_results.py          # Statistical summary (Wilcoxon/McNemar/Holm) & monochrome plots
├── results/                          # Recorded env metadata, pilot and scale CSVs, summary, and figures
└── tests/                            # Unit, brute-force, isolation (AST), timeout & cross-solver tests
```
 
---
 
## Quick Start & Reproducibility
 
### 1. Environment Setup
 
```bash
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
pip install "python-sat[pblib,aiger]" pindakaas scipy ortools clingo numpy pandas matplotlib pytest
```
 
### 2. Run Full Verification & Cross-Solver Test Suite
 
```bash
pytest -v
```
 
### 3. Reproduce Pilot Benchmark & Real-World Case Study
 
Place `dataset_40536.arff` from [OpenML 40536](https://www.openml.org/d/40536) at `data/dataset_40536.arff`, then run:
 
```bash
python scripts/run_pilot_benchmark.py
python scripts/summarize_results.py
```
 
### 4. Run Large-Scale Benchmark ($N = 50 \dots 1000$)
 
The reported scaling results used a 120 s timeout. The command below uses a longer 600 s limit, so solved counts and PAR-2 may differ.
 
```bash
python scripts/run_scale_benchmark.py --dry-run
python scripts/run_scale_benchmark.py --sizes 50 100 250 500 1000 --degrees 15 25 --timeout 600 --resume
```
 
---
 
## Ethical Scope
 
This repository implements an abstract combinatorial optimization and formal diagnosis benchmark for studying structural bottlenecks in matching markets. Behavioral parameters and public speed-dating data are used strictly for empirical modeling and mathematical evaluation—not for building commercial matchmaking or user-scoring systems.
 
## Citation
 
```bibtex
@misc{bui2026pntsm,
  author       = {The Dung Bui},
  title        = {PN-TSM: Weighted Partial MaxSAT Encoding, Conditional Dulmage--Mendelsohn Hall Cuts, and Group MUSX Diagnostics for Peer-Norm Constrained Stable Matching},
  year         = {2026},
  howpublished = {\url{https://github.com/bui-the-dung/pn-tsm-sat}}
}
```
 
## License
 
Released under the [MIT License](./LICENSE).
 
