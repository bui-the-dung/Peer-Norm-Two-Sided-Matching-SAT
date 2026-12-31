# PN-TSM Pilot Benchmark Summary

- Source CSV: `results/pilot_benchmark.csv` (502 rows)
- Independent Zero-SAT Verification Failures: **0**

## Pilot-E1: Separated Ablation (Encoding vs Stratification vs DM-Hall)

| Mode | Size | Profile | Solved/Total | Mean ± SD (s) | Median [IQR] (s) | PAR-2 (s) | Mean Vars | Mean Lits | Mean Hall Cuts |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| `asymmetric_wea` | 15 | `A0_Naive` | 2/5 | 6.8081 ± 2.1015 | 8.0042 [6.8748, 8.0044] | 11.6054 | 641 | 6262 | 0.0 |
| `asymmetric_wea` | 15 | `A0_Naive_Strat` | 5/5 | 0.0243 ± 0.0158 | 0.0184 [0.0143, 0.0249] | 0.0243 | 641 | 6262 | 0.0 |
| `asymmetric_wea` | 15 | `A1_Prefix_Strat` | 5/5 | 0.0365 ± 0.0433 | 0.0178 [0.0130, 0.0261] | 0.0365 | 641 | 5563 | 0.0 |
| `asymmetric_wea` | 15 | `A2_Prefix_BiTot` | 2/5 | 7.1505 ± 1.7717 | 8.0036 [7.7545, 8.0037] | 11.9483 | 648 | 4411 | 0.0 |
| `asymmetric_wea` | 15 | `A3_Prefix_BiTot_RC2Opt` | 5/5 | 0.0419 ± 0.0605 | 0.0155 [0.0139, 0.0182] | 0.0419 | 648 | 4411 | 0.0 |
| `asymmetric_wea` | 15 | `A4_Full_DMHall` | 5/5 | 0.0278 ± 0.0207 | 0.0193 [0.0155, 0.0254] | 0.0278 | 862 | 5784 | 8.0 |
| `asymmetric_wea` | 15 | `A5_Full_DMHall_Capped` | 5/5 | 0.0273 ± 0.0208 | 0.0190 [0.0150, 0.0241] | 0.0273 | 862 | 5784 | 8.0 |
| `asymmetric_wea` | 25 | `A0_Naive` | 0/5 | 8.0061 ± 0.0003 | 8.0060 [8.0059, 8.0063] | 16.0000 | 1100 | 11578 | 0.0 |
| `asymmetric_wea` | 25 | `A0_Naive_Strat` | 4/5 | 2.3200 ± 3.3325 | 0.5395 [0.2961, 2.6144] | 3.9187 | 1100 | 11578 | 0.0 |
| `asymmetric_wea` | 25 | `A1_Prefix_Strat` | 4/5 | 2.2013 ± 3.3158 | 0.7722 [0.2423, 1.8543] | 3.8001 | 1100 | 10338 | 0.0 |
| `asymmetric_wea` | 25 | `A2_Prefix_BiTot` | 0/5 | 8.0047 ± 0.0003 | 8.0045 [8.0045, 8.0050] | 16.0000 | 1115 | 8320 | 0.0 |
| `asymmetric_wea` | 25 | `A3_Prefix_BiTot_RC2Opt` | 4/5 | 1.9997 ± 3.3698 | 0.5536 [0.3803, 0.9356] | 3.5988 | 1115 | 8320 | 0.0 |
| `asymmetric_wea` | 25 | `A4_Full_DMHall` | 4/5 | 2.0623 ± 3.3475 | 0.6457 [0.3028, 1.2096] | 3.6611 | 1555 | 12015 | 8.0 |
| `asymmetric_wea` | 25 | `A5_Full_DMHall_Capped` | 4/5 | 2.1150 ± 3.3379 | 0.8156 [0.1766, 1.4642] | 3.7140 | 1173 | 8609 | 4.0 |
| `asymmetric_wea` | 40 | `A0_Naive_Strat` | 0/3 | 8.0084 ± 0.0005 | 8.0082 [8.0081, 8.0086] | 16.0000 | 1822 | 20007 | 0.0 |
| `asymmetric_wea` | 40 | `A1_Prefix_Strat` | 0/3 | 8.0075 ± 0.0004 | 8.0075 [8.0073, 8.0077] | 16.0000 | 1822 | 17558 | 0.0 |
| `asymmetric_wea` | 40 | `A3_Prefix_BiTot_RC2Opt` | 0/3 | 8.0058 ± 0.0001 | 8.0059 [8.0057, 8.0059] | 16.0000 | 1883 | 15555 | 0.0 |
| `asymmetric_wea` | 40 | `A4_Full_DMHall` | 0/3 | 8.0091 ± 0.0006 | 8.0094 [8.0089, 8.0095] | 16.0000 | 2719 | 24902 | 8.0 |
| `asymmetric_wea` | 40 | `A5_Full_DMHall_Capped` | 0/3 | 8.0070 ± 0.0003 | 8.0071 [8.0069, 8.0072] | 16.0000 | 1999 | 16218 | 4.0 |
| `balanced` | 15 | `A0_Naive_Strat` | 3/3 | 0.1052 ± 0.1453 | 0.0288 [0.0214, 0.1508] | 0.1052 | 641 | 6145 | 0.0 |
| `balanced` | 15 | `A1_Prefix_Strat` | 3/3 | 0.0673 ± 0.0869 | 0.0203 [0.0172, 0.0939] | 0.0673 | 641 | 5634 | 0.0 |
| `balanced` | 15 | `A3_Prefix_BiTot_RC2Opt` | 3/3 | 0.0890 ± 0.1240 | 0.0224 [0.0175, 0.1272] | 0.0890 | 637 | 4274 | 0.0 |
| `balanced` | 15 | `A5_Full_DMHall_Capped` | 3/3 | 0.0888 ± 0.1230 | 0.0229 [0.0179, 0.1268] | 0.0888 | 637 | 4274 | 0.0 |

## Pilot-E2: Exact vs Heuristics (Calibrated Phase Transition)

### True-SAT Rate by `kappa_ratio`

| `kappa_ratio` | True-SAT | True-UNSAT | SAT % |
|---:|---:|---:|---:|
| 0.4 | 9 | 1 | 90% |
| 0.5 | 6 | 4 | 60% |
| 0.7 | 1 | 9 | 10% |

### Exact Solvers (Split by True-SAT vs True-UNSAT)

| True Status | Solver | Solved/Total | Mean ± SD (s) | Median [IQR] (s) | PAR-2 (s) |
|---|---|---:|---:|---:|---:|
| `SAT` | `RC2(A5)` | 16/16 | 0.1348 ± 0.2771 | 0.0185 [0.0090, 0.0502] | 0.1348 |
| `SAT` | `CP-SAT` | 16/16 | 0.0726 ± 0.0998 | 0.0292 [0.0195, 0.0471] | 0.0726 |
| `SAT` | `MILP-HiGHS` | 16/16 | 0.0241 ± 0.0086 | 0.0241 [0.0157, 0.0292] | 0.0241 |
| `SAT` | `ASP-Clingo` | 16/16 | 0.3438 ± 0.8522 | 0.0155 [0.0100, 0.0714] | 0.3438 |
| `UNSAT` | `RC2(A5)` | 14/14 | 0.0055 ± 0.0007 | 0.0057 [0.0048, 0.0061] | 0.0055 |
| `UNSAT` | `CP-SAT` | 14/14 | 0.0160 ± 0.0033 | 0.0159 [0.0129, 0.0188] | 0.0160 |
| `UNSAT` | `MILP-HiGHS` | 14/14 | 0.0091 ± 0.0016 | 0.0091 [0.0077, 0.0105] | 0.0091 |
| `UNSAT` | `ASP-Clingo` | 14/14 | 0.0095 ± 0.0019 | 0.0095 [0.0076, 0.0113] | 0.0095 |

### Paired Tests (`RC2(A5)` vs Exact Baselines, Holm–Bonferroni)

| Comparator | Pairs | Wilcoxon p (raw) | Wilcoxon p (Holm) | McNemar p (raw) | McNemar p (Holm) |
|---|---:|---:|---:|---:|---:|
| `CP-SAT` | 30 | 0.004665 | 0.01399 | 1 | 1 |
| `MILP-HiGHS` | 30 | 0.06989 | 0.06989 | 1 | 1 |
| `ASP-Clingo` | 30 | 0.01454 | 0.02908 | 1 | 1 |

### Heuristics (Evaluated Strictly on True-SAT Instances)

| Heuristic | Feasible on True-SAT | Feasible % | Mean Opt. Ratio | Mean Time (s) |
|---|---:|---:|---:|---:|
| `RTB-GS` | 0/16 | 0.0% | - | 0.0100 |
| `TBLS` | 0/16 | 0.0% | - | 0.3231 |
| `PeerRepair-LS` | 14/16 | 87.5% | 0.9041 | 0.4445 |

## Pilot-E3: 3-Archetype UNSAT Bottlenecks (`DEC`, `DM-Hall`, `MUSX`)

| Archetype | Solver | Solved/Total | Mean Time (s) | Mean Conflicts | Mean Hall Cuts | MUS Size (min–max, med) |
|---:|---|---:|---:|---:|---:|---|
| 1 | `CP-SAT-DEC` | 5/5 | 0.0061 | - | - | - |
| 1 | `MILP-HiGHS-DEC` | 5/5 | 0.0154 | - | - | - |
| 1 | `MUSX(CaDiCaL195)` | 5/5 | 0.0018 | - | 2.0 | 3–3 (med 3.0) |
| 1 | `SAT-DEC(A3_Prefix_BiTot_RC2Opt)` | 5/5 | 0.0017 | 39.0 | 0.0 | - |
| 1 | `SAT-DEC(A5_Full_DMHall_Capped)` | 5/5 | 0.0016 | 30.0 | 2.0 | - |
| 2 | `CP-SAT-DEC` | 5/5 | 0.0069 | - | - | - |
| 2 | `MILP-HiGHS-DEC` | 5/5 | 0.0086 | - | - | - |
| 2 | `MUSX(CaDiCaL195)` | 5/5 | 0.0022 | - | 0.0 | 9–15 (med 9.0) |
| 2 | `SAT-DEC(A3_Prefix_BiTot_RC2Opt)` | 5/5 | 0.0018 | 18.6 | 0.0 | - |
| 2 | `SAT-DEC(A5_Full_DMHall_Capped)` | 5/5 | 0.0018 | 18.6 | 0.0 | - |
| 3 | `CP-SAT-DEC` | 5/5 | 0.0046 | - | - | - |
| 3 | `MILP-HiGHS-DEC` | 5/5 | 0.0059 | - | - | - |
| 3 | `MUSX(CaDiCaL195)` | 5/5 | 0.0018 | - | 2.0 | 3–3 (med 3.0) |
| 3 | `SAT-DEC(A3_Prefix_BiTot_RC2Opt)` | 5/5 | 0.0015 | 8.6 | 0.0 | - |
| 3 | `SAT-DEC(A5_Full_DMHall_Capped)` | 5/5 | 0.0015 | 8.6 | 2.0 | - |

## Pilot-E4: Paired-Seed Noise Robustness (Single Clean Market per Seed)

- **Self-Instability (`Jaccard Distance = 1 - |A∩B|/|A∪B|`, ↓ lower is better):** perturbed solution vs clean solution of the *same* method.
- **True-Welfare Ratio (↑ higher is better):** `true_obj_eval / opt_true_obj`.

| Noise | Method | Mean ± SD Self-Instability (↓) | Median [IQR] Self-Instability | Mean ± SD True-Welfare Ratio (↑) |
|---:|---|---:|---:|---:|
| ±10% | `PN-TSM-EB` | 0.5718 ± 0.1883 | 0.5165 [0.4100, 0.7500] | 0.9334 ± 0.0475 |
| ±10% | `Raw-alpha0` | 0.5586 ± 0.2506 | 0.6490 [0.4416, 0.7196] | 0.9282 ± 0.0427 |
| ±20% | `PN-TSM-EB` | 0.6399 ± 0.1227 | 0.6603 [0.5685, 0.7399] | 0.9147 ± 0.0212 |
| ±20% | `Raw-alpha0` | 0.6951 ± 0.1286 | 0.7069 [0.6360, 0.7310] | 0.8600 ± 0.0643 |

## Pilot-E4: Columbia Speed Dating (OpenML 40536, 20 Real Waves)

### Aggregate Comparison Across 20 Waves (`waves 1–4, 6–21`)

| Solver | Solved/Total | Mean ± SD (s) | Median [IQR] (s) | PAR-2 (s) | Mean Opt. Ratio | Verify Fails |
|---|---:|---:|---:|---:|---:|---:|
| `RC2(A5)` | 15/20 | 3.9132 ± 6.5789 | 0.0593 [0.0089, 4.5341] | 7.6614 | 1.0000 | 0 |
| `MILP-HiGHS` | 20/20 | 0.5283 ± 0.7233 | 0.2222 [0.0165, 1.0003] | 0.5283 | 1.0000 | 0 |
| `CP-SAT` | 16/20 | 3.5334 ± 6.2263 | 0.0698 [0.0183, 2.6926] | 6.5277 | 1.0000 | 0 |
| `RTB-GS` | 6/19 | 0.0130 ± 0.0088 | 0.0122 [0.0057, 0.0172] | 0.0130 | 0.9463 | 0 |

### Per-Wave Detail

| Wave | Grid (`|M|×|W|`) | Status | Opt Obj | RC2(A5) (s) | HiGHS (s) | CP-SAT (s) | RTB-GS Opt Ratio | Verified |
|---:|---|---|---:|---:|---:|---:|---:|---|
| 1 | `10x10` | `SAT` | 320 | 0.0293 | 0.2905 | 0.0338 | 0.7000 | True |
| 2 | `16x19` | `SAT` | 497 | 1.0436 | 1.1231 | 0.5653 | 0.9980 | True |
| 3 | `10x10` | `SAT` | 296 | 0.0106 | 0.0166 | 0.0190 | UNSAT | True |
| 4 | `18x18` | `SAT` | 559 | 0.9218 | 1.4641 | 0.2069 | UNSAT | True |
| 6 | `5x5` | `SAT` | 139 | 0.0026 | 0.0095 | 0.0072 | UNSAT | True |
| 7 | `16x16` | `SAT` | 414 | 0.5137 | 2.6972 | 0.2540 | UNSAT | True |
| 8 | `10x10` | `UNSAT` | - | 0.0054 | 0.0096 | 0.0161 | UNSAT | True |
| 9 | `20x20` | `SAT` | 613 | TIMEOUT | 0.2151 | TIMEOUT | UNSAT | True |
| 10 | `9x9` | `SAT` | 249 | 0.0131 | 0.0363 | 0.0247 | UNSAT | True |
| 11 | `21x21` | `SAT` | 636 | TIMEOUT | 0.5156 | TIMEOUT | UNSAT | True |
| 12 | `14x14` | `SAT` | 375 | 0.0738 | 1.4440 | 0.1003 | UNSAT | True |
| 13 | `9x10` | `SAT` | 287 | 0.0101 | 0.0191 | 0.0285 | UNSAT | True |
| 14 | `18x20` | `SAT` | 551 | TIMEOUT | 0.2293 | 9.0744 | UNSAT | True |
| 15 | `19x18` | `SAT` | 528 | TIMEOUT | 0.3188 | TIMEOUT | 0.9943 | True |
| 16 | `8x6` | `SAT` | 182 | 0.0041 | 0.0063 | 0.0107 | 0.9945 | True |
| 17 | `14x10` | `SAT` | 306 | 0.0449 | 0.0576 | 0.0392 | UNSAT | True |
| 18 | `6x6` | `SAT` | 139 | 0.0028 | 0.0061 | 0.0097 | 1.0000 | True |
| 19 | `15x15` | `SAT` | 449 | 0.5482 | 1.1311 | 0.1519 | UNSAT | True |
| 20 | `7x6` | `SAT` | 176 | 0.0036 | 0.0163 | 0.0117 | UNSAT | True |
| 21 | `22x22` | `SAT` | 651 | TIMEOUT | 0.9593 | TIMEOUT | 0.9908 | True |
