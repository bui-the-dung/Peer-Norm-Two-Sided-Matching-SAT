# PN-TSM: Exact Weighted Partial MaxSAT Encoding, Conditional DM-Hall Cuts, and Group MUSX Diagnostics

<p align="center">
  <img src="[https://img.shields.io/badge/Python-3.13%2B-111827?style=flat-square](https://img.shields.io/badge/Python-3.13%2B-111827?style=flat-square)" alt="Python 3.13+"/>
  <img src="[https://img.shields.io/badge/Solver-CaDiCaL%201.9.5%20(PySAT)-111827?style=flat-square](https://img.shields.io/badge/Solver-CaDiCaL%201.9.5%20(PySAT)-111827?style=flat-square)" alt="CaDiCaL 1.9.5"/>
  <img src="[https://img.shields.io/badge/Verification-Zero--SAT%20(0%20Fails)-111827?style=flat-square](https://img.shields.io/badge/Verification-Zero--SAT%20(0%20Fails)-111827?style=flat-square)" alt="Zero-SAT Verified"/>
  <img src="[https://img.shields.io/badge/License-MIT-111827?style=flat-square](https://img.shields.io/badge/License-MIT-111827?style=flat-square)" alt="MIT License"/>
</p>

Exact **Weighted Partial MaxSAT**, **SAT feasibility (`DEC`)**, and **Minimal Unsatisfiable Subset (`MUSX`)** framework for **Peer-Norm Constrained Two-Tier $\tau$-Margin Stable Matching (PN-TSM)**, backed by `CaDiCaL 1.9.5` (`python-sat`) and an independent **Zero-SAT** verification layer.

<!-- Nếu bạn đã lưu file assets/architecture.svg (mục 2 bên dưới), có thể bỏ comment thẻ img này và xóa khối mermaid nếu muốn dùng ảnh tĩnh:
<p align="center">
  <img src="./assets/architecture.svg" alt="PN-TSM Weighted Partial MaxSAT Architecture" width="100%"/>
</p>
-->

```mermaid
flowchart LR
    A["<b>1. Market Input & Schema</b><br/>Bipartite Graph (M, W, E)<br/>Exact Integer Math (Q = 10⁴)<br/>Two-Tier τ-Margins & Peer κ_g"]
    B["<b>2. PN-TSM WCNF Encoder</b><br/>• F1: Prefix-Order + Free AMO<br/>• F2: Outside-Option Guard<br/>• F3: κ-Truncated Bi-Totalizer<br/>• F4–F6: DM-Hall Cuts & MUSX"]
    C["<b>3. Exact Solver Engine</b><br/>CaDiCaL 1.9.5 (PySAT)<br/>• RC2 / RC2Stratified (OPT)<br/>• SAT Feasibility (DEC)<br/>• Group MUSX (Core Diagnosis)"]
    D["<b>4. Zero-SAT Verifier</b><br/>AST-Isolated Oracle<br/>100% Objective Parity<br/>(HiGHS · CP-SAT · Clingo)"]

    A --> B --> C --> D

    classDef mono fill:#f9fafb,stroke:#111827,stroke-width:1.5px,color:#111827;
    class A,B,C,D mono;
```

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

All experiments were executed single-threaded on Windows 11 (AMD64, 31.15 GB RAM, Python 3.13.15, `python-sat 1.9.dev27` / `CaDiCaL195`, `SciPy 1.18.1` / `HiGHS`, `OR-Tools 9.15.6755` / `CP-SAT`, `Clingo 5.8.3`). Across all **502 benchmark runs** in [`results/pilot_benchmark.csv`](./results/pilot_benchmark.csv), the independent Zero-SAT verifier recorded **0 verification failures** and **100% objective agreement** across all four exact paradigms.

### 1. Separated Ablation (`Pilot-E1`, `asymmetric_wea`, $N = 25, k = 10$, `timeout = 8s`)

Separating encoding improvements (`A0_Naive_Strat` $\to$ `A1_Prefix_Strat` $\to$ `A3_Prefix_BiTot_RC2Opt`) from solver stratification (`A2` vs. `A3`) and Hall-cut capping (`A4` vs. `A5`):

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

Calibrated across $\kappa_g / \lvert E^{\text{pio}}_g \rvert \in \{0.4, 0.5, 0.7\}$ (SAT rates `90% → 60% → 10%`):

| Paradigm / Solver | True-SAT (16) Solved / Med (s) | True-UNSAT (14) Solved / Med (s) | Overall Paired Wilcoxon vs. `RC2(A5)` ($p_{\text{Holm}}$) |
|---|---:|---:|---:|
| **`RC2(A5)` (`CaDiCaL195`)** | **16/16** / `0.0185` | **14/14** / **`0.0057`** | *(reference)* |
| `MILP-HiGHS` (CSC Sparse, 1T) | 16/16 / `0.0241` | 14/14 / `0.0091` | `0.0699` |
| `OR-Tools CP-SAT` (1T) | 16/16 / `0.0292` | 14/14 / `0.0159` | **`0.0140`** *(RC2 faster)* |
| `ASP-Clingo` (Prefix-Order, 1T) | 16/16 / `0.0155` | 14/14 / `0.0095` | **`0.0291`** *(RC2 faster)* |

* **Heuristics on True-SAT instances:** `RTB-GS` (`0/16`, 0.0%) and `TBLS` (`0/16`, 0.0%) fail to satisfy endogenous peer-norm + hard-stability constraints; `PeerRepair-LS` reaches `14/16` (87.5%) with `0.9041` mean optimality ratio (`0.445s`).

### 3. Feasibility (`DEC`), DM-Hall Pruning, and `MUSX` Conflict Cores (`Pilot-E3`, 15 UNSAT Instances)

| Archetype | `SAT-DEC(A3)` (s / conflicts) | `SAT-DEC(A5)` (s / conflicts) | `CP-SAT-DEC` (s) | `MILP-HiGHS-DEC` (s) | `MUSX` (s / core size) |
|---|---:|---:|---:|---:|---:|
| Arch 1: Hall-WEA $\times$ PeerLock | `0.0017` / 39.0 | **`0.0016` / 30.0 (-23.1%)** | `0.0061` | `0.0154` | `0.0018` / `3–3` |
| Arch 2: Pioneer Contention Cycle | `0.0018` / 18.6 | **`0.0018` / 18.6** | `0.0069` | `0.0086` | `0.0022` / `9–15` (med `9.0`) |
| Arch 3: HardStab $\times$ Stratified PB | `0.0015` / 8.6 | **`0.0015` / 8.6** | `0.0046` | `0.0059` | `0.0018` / `3–3` |

### 4. Real-World Case Study: Columbia Speed Dating (`OpenML 40536`, 20 Reconstructed Waves, `timeout = 15s`)

Leave-One-Wave-Out ridge utility estimation across all 20 balanced waves (`waves 1–4, 6–21`, grid sizes $5\times 5$ to $22\times 22$; Wave 5 excluded due to incomplete participant rows):

| Solver | Solved | Median [IQR] (s) | PAR-2 (s) | Mean Opt. Ratio | Verify Fails |
|---|---:|---:|---:|---:|---:|
| **`RC2(A5)` (`CaDiCaL195`)** | 15/20 | **`0.0593`** [0.0089, 4.5341] | 7.6614 | 1.0000 | 0 |
| `MILP-HiGHS` (1T) | **20/20** | `0.2222` [0.0165, 1.0003] | **0.5283** | 1.0000 | 0 |
| `OR-Tools CP-SAT` (1T) | 16/20 | `0.0698` [0.0183, 2.6926] | 6.5277 | 1.0000 | 0 |
| `RTB-GS` (Heuristic) | 6/19 SAT | `0.0122` [0.0057, 0.0172] | 0.0130 | 0.9463 | 0 |

> **Empirical Frontier Note:** `RC2(A5)` achieves the lowest median runtime (`0.0593s`), beats `MILP-HiGHS` on **15/20 waves**, and is fastest to certify the genuine `UNSAT` instance (Wave 8, `0.0054s`). On the 5 largest **dense complete-graph** waves ($18\times 20$ to $22\times 22$, up to 484 edges with soft blocking pairs), LP-relaxation in `HiGHS` closes the optimality gap in `0.22–0.96s` whereas both `RC2(A5)` (5/20) and `CP-SAT` (4/20) hit the 15s cutoff.

<p align="center">
  <img src="./results/figures/pilot_e1_ablation.png" alt="Pilot-E1 Ablation" width="48%"/>
  <img src="./results/figures/pilot_e2_phase.png" alt="Pilot-E2 Phase Transition" width="48%"/>
</p>

---

## Repository Structure

```text
pn-tsm-sat/
├── assets/
│   └── architecture.svg              # Monochrome system architecture diagram
├── data/
│   └── README.md                     # Instructions for OpenML 40536 (Columbia Speed Dating)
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
├── results/                          # Recorded env metadata, pilot CSV, summary, and figures
└── tests/                            # Unit, brute-force, isolation (AST), timeout & cross-solver tests
```

---

## Quick Start & Reproducibility

### 1. Environment Setup

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -e .
pip install "python-sat[pblib,aiger]" pindakaas scipy ortools clingo numpy pandas matplotlib pytest
```

### 2. Run Full Verification & Cross-Solver Test Suite

```bash
pytest -v
```

This verifies:

* Strict **Zero-SAT isolation** of `pn_tsm/verifier.py` via AST + subprocess audit.
* Exhaustive truth tables and size bounds for the $\kappa$-Truncated Bidirectional Totalizer up to $(n=500, \kappa=25)$.
* All four mandatory counterexamples (`CE-1`, `CE-2A`, `CE-2B`, `CE-3A`) and brute-force equivalence across all `A0`–`A5` profiles.
* 100% OPT/DEC equivalence across `RC2(CaDiCaL195)`, `MILP-HiGHS`, `CP-SAT`, and `ASP-Clingo`, plus independent `CP-SAT` certification of `MUSX` cores.

### 3. Reproduce Pilot Benchmark & Real-World Case Study

Place `dataset_40536.arff` from [OpenML 40536](https://www.openml.org/d/40536) at `data/dataset_40536.arff` (see [`data/README.md`](./data/README.md)), then run:

```bash
python scripts/run_pilot_benchmark.py
python scripts/summarize_results.py
```

### 4. Run Large-Scale Benchmark ($N = 50 \dots 1000$, `timeout = 600s`)

```bash
# Stress-test encoding, memory, and IPC isolation at N=500, k=15 first:
python scripts/run_scale_benchmark.py --dry-run

# Launch resumable overnight benchmark:
python scripts/run_scale_benchmark.py --sizes 50 100 250 500 1000 --degrees 15 25 --timeout 600 --resume
```

---

## Ethical Scope

This repository implements an abstract combinatorial optimization and formal diagnosis benchmark for studying structural bottlenecks in matching markets. Behavioral parameters and public speed-dating data are used strictly for empirical modeling and mathematical evaluation—not for building commercial matchmaking or user-scoring systems.

## Citation

If you use this encoding or benchmark suite, please cite:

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
