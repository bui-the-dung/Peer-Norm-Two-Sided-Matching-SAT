"""Summarize real benchmark CSV into Markdown tables (separated SAT/UNSAT, ablation, Holm) & monochrome plots."""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import binomtest, wilcoxon

ROOT = Path(__file__).resolve().parent.parent


def _holm_bonferroni(p_vals: list[float]) -> list[float]:
    m = len(p_vals)
    if m == 0:
        return []
    indexed = sorted(enumerate(p_vals), key=lambda t: t[1])
    adjusted = [0.0] * m
    running_max = 0.0
    for rank, (orig_idx, p) in enumerate(indexed):
        adj = min(1.0, (m - rank) * p)
        running_max = max(running_max, adj)
        adjusted[orig_idx] = running_max
    return adjusted


def _fmt_stats(vals: np.ndarray) -> tuple[str, str]:
    if len(vals) == 0:
        return ("-", "-")
    mean = float(np.mean(vals))
    sd = float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0
    med = float(np.median(vals))
    q1, q3 = np.percentile(vals, [25, 75])
    return (f"{mean:.4f} ± {sd:.4f}", f"{med:.4f} [{q1:.4f}, {q3:.4f}]")


def _paired_tests(
    df: pd.DataFrame,
    group_a: str,
    group_b: str,
    *,
    col: str = "solver",
    pair_cols: list[str] | None = None,
    metric_col: str = "par2_s",
) -> dict[str, float | int]:
    if pair_cols is None:
        pair_cols = ["size", "seed"]
    sub_a = df[df[col] == group_a][pair_cols + ["status", metric_col]].rename(
        columns={"status": "st_a", metric_col: "val_a"}
    )
    sub_b = df[df[col] == group_b][pair_cols + ["status", metric_col]].rename(
        columns={"status": "st_b", metric_col: "val_b"}
    )
    merged = pd.merge(sub_a, sub_b, on=pair_cols, how="inner")
    if len(merged) == 0:
        return {"n": 0, "wilcoxon_p": 1.0, "mcnemar_p": 1.0}
    diffs = merged["val_a"].to_numpy(dtype=float) - merged["val_b"].to_numpy(dtype=float)
    w_p = 1.0 if np.all(np.abs(diffs) < 1e-12) else float(wilcoxon(diffs, zero_method="wilcox").pvalue)
    ok_a = merged["st_a"].isin(["SAT", "UNSAT"])
    ok_b = merged["st_b"].isin(["SAT", "UNSAT"])
    b_cnt = int((ok_a & ~ok_b).sum())
    c_cnt = int((~ok_a & ok_b).sum())
    m_p = 1.0 if (b_cnt + c_cnt == 0) else float(binomtest(b_cnt, b_cnt + c_cnt, 0.5).pvalue)
    return {"n": int(len(merged)), "wilcoxon_p": w_p, "mcnemar_p": m_p}


def _configure_monochrome_style() -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 9,
            "axes.edgecolor": "black",
            "axes.linewidth": 0.9,
            "xtick.color": "black",
            "ytick.color": "black",
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "savefig.facecolor": "white",
        }
    )


def _plot_e1_ablation(df_e1: pd.DataFrame, out_path: Path) -> None:
    sub = df_e1[df_e1["wea_mode"] == "asymmetric_wea"] if "wea_mode" in df_e1.columns else df_e1
    if sub.empty:
        return
    styles = [
        ("A0_Naive", "0.60", ":", "o"),
        ("A0_Naive_Strat", "black", "-", "o"),
        ("A1_Prefix_Strat", "0.30", "--", "s"),
        ("A2_Prefix_BiTot", "0.50", "-.", "^"),
        ("A3_Prefix_BiTot_RC2Opt", "0.15", "-", "D"),
        ("A4_Full_DMHall", "0.35", ":", "v"),
        ("A5_Full_DMHall_Capped", "0.0", "--", "x"),
    ]
    fig, ax = plt.subplots(figsize=(6.8, 4.0))
    for prof, color, ls, mk in styles:
        p_df = sub[sub["profile"] == prof]
        if p_df.empty:
            continue
        grp = p_df.groupby("size")["par2_s"].median().sort_index()
        ax.plot(grp.index.to_numpy(), grp.values, color=color, linestyle=ls, marker=mk, markersize=5.2, linewidth=1.3, label=prof)
    ax.set_xlabel("Market Size N (|M| = |W| = N)")
    ax.set_ylabel("Median PAR-2 Time (s)")
    ax.set_title("Pilot-E1: Separated Ablation Scaling (WEA-Bottleneck, Monochrome)")
    ax.set_yscale("log")
    ax.grid(True, linestyle=":", color="0.75", linewidth=0.6)
    ax.legend(fontsize=7, frameon=True, edgecolor="black")
    fig.tight_layout()
    fig.savefig(out_path, dpi=300)
    plt.close(fig)


def _plot_e2_phase(df_e2: pd.DataFrame, out_path: Path) -> None:
    if df_e2.empty:
        return
    exact_solvers = [s for s in ("RC2(A5)", "CP-SAT", "MILP-HiGHS", "ASP-Clingo") if s in set(df_e2["solver"])]
    styles = [("black", "-", "o"), ("0.30", "--", "s"), ("0.50", "-.", "^"), ("0.65", ":", "D")]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.0, 3.8))
    # Left panel: SAT rate across kappa_ratio
    ref = df_e2[df_e2["solver"] == "RC2(A5)"]
    if not ref.empty:
        sat_rate = ref.groupby("kappa_ratio")["true_status"].apply(lambda s: float((s == "SAT").mean()) * 100.0).sort_index()
        ax1.plot(sat_rate.index.to_numpy(), sat_rate.values, color="black", linestyle="-", marker="o", linewidth=1.5)
    ax1.set_xlabel("Peer-Norm Ratio kappa_g / |E_pio_g|")
    ax1.set_ylabel("True-SAT Rate (%)")
    ax1.set_ylim(-5, 105)
    ax1.set_title("Calibrated Phase Transition")
    ax1.grid(True, linestyle=":", color="0.75", linewidth=0.6)

    # Right panel: Median PAR-2 across exact solvers
    for i, slv in enumerate(exact_solvers):
        color, ls, mk = styles[i % len(styles)]
        sub = df_e2[df_e2["solver"] == slv]
        grp = sub.groupby("kappa_ratio")["par2_s"].median().sort_index()
        ax2.plot(grp.index.to_numpy(), grp.values, color=color, linestyle=ls, marker=mk, markersize=5.2, linewidth=1.3, label=slv)
    ax2.set_xlabel("Peer-Norm Ratio kappa_g / |E_pio_g|")
    ax2.set_ylabel("Median PAR-2 Time (s)")
    ax2.set_title("Exact Solvers Across Transition")
    ax2.set_yscale("log")
    ax2.grid(True, linestyle=":", color="0.75", linewidth=0.6)
    ax2.legend(fontsize=7.5, frameon=True, edgecolor="black")
    fig.tight_layout()
    fig.savefig(out_path, dpi=300)
    plt.close(fig)


def _plot_e4_noise(df_e4: pd.DataFrame, out_path: Path) -> None:
    sub = df_e4.dropna(subset=["self_instability", "true_welfare_ratio"])
    if sub.empty:
        return
    noises = sorted(sub["noise_pct"].unique().tolist())
    x = np.arange(len(noises))
    width = 0.34
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(8.8, 3.6))
    for i, (slv, hatch, fc) in enumerate([("Raw-alpha0", "///", "0.85"), ("PN-TSM-EB", "", "0.35")]):
        instab = [float(sub[(sub["noise_pct"] == p) & (sub["solver"] == slv)]["self_instability"].mean()) for p in noises]
        welf = [float(sub[(sub["noise_pct"] == p) & (sub["solver"] == slv)]["true_welfare_ratio"].mean()) for p in noises]
        ax1.bar(x + (i - 0.5) * width, instab, width=width, facecolor=fc, edgecolor="black", hatch=hatch, label=slv)
        ax2.bar(x + (i - 0.5) * width, welf, width=width, facecolor=fc, edgecolor="black", hatch=hatch, label=slv)
    labels = [f"±{int(round(p * 100))}%" for p in noises]
    for ax, ylabel, title in (
        (ax1, "Self-Instability (Jaccard Dist ↓)", "Self-Instability vs Own Clean"),
        (ax2, "True-Welfare Ratio (↑)", "True-Welfare Ratio"),
    ):
        ax.set_xticks(x)
        ax.set_xticklabels(labels)
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        ax.grid(True, axis="y", linestyle=":", color="0.75", linewidth=0.6)
        ax.legend(fontsize=7.5, frameon=True, edgecolor="black")
    ax1.set_ylim(0, 1.05)
    ax2.set_ylim(0, 1.10)
    fig.tight_layout()
    fig.savefig(out_path, dpi=300)
    plt.close(fig)


def _plot_e4_columbia(df_col: pd.DataFrame, out_path: Path) -> None:
    if df_col.empty:
        return
    exact_solvers = [s for s in ("RC2(A5)", "MILP-HiGHS", "CP-SAT") if s in set(df_col["solver"])]
    styles = [("black", "-", "o"), ("0.35", "--", "s"), ("0.60", "-.", "^")]
    fig, ax = plt.subplots(figsize=(7.0, 3.8))
    for i, slv in enumerate(exact_solvers):
        color, ls, mk = styles[i % len(styles)]
        sub = df_col[df_col["solver"] == slv].sort_values("seed")
        ax.plot(
            sub["seed"].to_numpy(),
            sub["par2_s"].to_numpy(dtype=float),
            color=color,
            linestyle=ls,
            marker=mk,
            markersize=4.8,
            linewidth=1.3,
            label=slv,
        )
    ax.set_xlabel("Columbia Speed Dating Wave ID (1–4, 6–21)")
    ax.set_ylabel("PAR-2 Time (s)")
    ax.set_title("Pilot-E4: Columbia Speed Dating (OpenML 40536, 20 Real Waves)")
    ax.set_yscale("log")
    ax.set_xticks(sorted(df_col["seed"].astype(int).unique().tolist()))
    ax.grid(True, linestyle=":", color="0.75", linewidth=0.6)
    ax.legend(fontsize=8, frameon=True, edgecolor="black")
    fig.tight_layout()
    fig.savefig(out_path, dpi=300)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize PN-TSM benchmark CSV")
    parser.add_argument("--input", type=str, default="results/pilot_benchmark.csv")
    parser.add_argument("--output", type=str, default="results/pilot_summary.md")
    parser.add_argument("--fig-dir", type=str, default="results/figures")
    args = parser.parse_args()

    in_path = ROOT / args.input
    out_path = ROOT / args.output
    fig_dir = ROOT / args.fig_dir
    fig_dir.mkdir(parents=True, exist_ok=True)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    df = pd.read_csv(in_path, encoding="utf-8")
    _configure_monochrome_style()

    lines: list[str] = []
    lines.append("# PN-TSM Pilot Benchmark Summary")
    lines.append("")
    lines.append(f"- Source CSV: `{args.input}` ({len(df)} rows)")
    v_fail = int((~df["verified_ok"].astype(bool)).sum()) if "verified_ok" in df.columns else 0
    lines.append(f"- Independent Zero-SAT Verification Failures: **{v_fail}**")
    lines.append("")

    # Pilot-E1
    df_e1 = df[df["exp"] == "Pilot-E1"]
    if not df_e1.empty:
        lines.append("## Pilot-E1: Separated Ablation (Encoding vs Stratification vs DM-Hall)")
        lines.append("")
        lines.append("| Mode | Size | Profile | Solved/Total | Mean ± SD (s) | Median [IQR] (s) | PAR-2 (s) | Mean Vars | Mean Lits | Mean Hall Cuts |")
        lines.append("|---|---:|---|---:|---:|---:|---:|---:|---:|---:|")
        for (mode, size, prof), g in df_e1.groupby(["wea_mode", "size", "profile"], sort=True):
            solved = int(g["status"].isin(["SAT", "UNSAT"]).sum())
            m_sd, med_iqr = _fmt_stats(g["total_time_s"].to_numpy(dtype=float))
            par2 = float(g["par2_s"].mean())
            mv = float(g["n_vars"].mean()) if g["n_vars"].notna().any() else 0.0
            ml = float(g["n_literals"].mean()) if g["n_literals"].notna().any() else 0.0
            mh = float(g["n_hall_cuts"].mean()) if "n_hall_cuts" in g.columns and g["n_hall_cuts"].notna().any() else 0.0
            lines.append(
                f"| `{mode}` | {int(size)} | `{prof}` | {solved}/{len(g)} | {m_sd} | {med_iqr} | {par2:.4f} | {mv:.0f} | {ml:.0f} | {mh:.1f} |"
            )
        lines.append("")
        _plot_e1_ablation(df_e1, fig_dir / "pilot_e1_ablation.png")

    # Pilot-E2
    df_e2 = df[df["exp"] == "Pilot-E2"]
    if not df_e2.empty:
        lines.append("## Pilot-E2: Exact vs Heuristics (Calibrated Phase Transition)")
        lines.append("")
        ref_e2 = df_e2[df_e2["solver"] == "RC2(A5)"]
        if not ref_e2.empty:
            lines.append("### True-SAT Rate by `kappa_ratio`")
            lines.append("")
            lines.append("| `kappa_ratio` | True-SAT | True-UNSAT | SAT % |")
            lines.append("|---:|---:|---:|---:|")
            for rho, g in ref_e2.groupby("kappa_ratio", sort=True):
                n_sat = int((g["true_status"] == "SAT").sum())
                n_unsat = int((g["true_status"] == "UNSAT").sum())
                pct = 100.0 * n_sat / max(1, len(g))
                lines.append(f"| {rho:.1f} | {n_sat} | {n_unsat} | {pct:.0f}% |")
            lines.append("")

        exact_names = [s for s in ("RC2(A5)", "CP-SAT", "MILP-HiGHS", "ASP-Clingo") if s in set(df_e2["solver"])]
        lines.append("### Exact Solvers (Split by True-SAT vs True-UNSAT)")
        lines.append("")
        lines.append("| True Status | Solver | Solved/Total | Mean ± SD (s) | Median [IQR] (s) | PAR-2 (s) |")
        lines.append("|---|---|---:|---:|---:|---:|")
        for tst in ("SAT", "UNSAT"):
            for slv in exact_names:
                g = df_e2[(df_e2["solver"] == slv) & (df_e2["true_status"] == tst)]
                if g.empty:
                    continue
                solved = int(g["status"].isin(["SAT", "UNSAT"]).sum())
                m_sd, med_iqr = _fmt_stats(g["total_time_s"].to_numpy(dtype=float))
                lines.append(f"| `{tst}` | `{slv}` | {solved}/{len(g)} | {m_sd} | {med_iqr} | {float(g['par2_s'].mean()):.4f} |")
        lines.append("")

        # Paired tests vs RC2(A5)
        comps = [s for s in exact_names if s != "RC2(A5)"]
        if comps and "RC2(A5)" in exact_names:
            raw_tests = [(c, _paired_tests(df_e2, "RC2(A5)", c, pair_cols=["size", "kappa_ratio", "seed"])) for c in comps]
            w_adj = _holm_bonferroni([float(t[1]["wilcoxon_p"]) for t in raw_tests])
            m_adj = _holm_bonferroni([float(t[1]["mcnemar_p"]) for t in raw_tests])
            lines.append("### Paired Tests (`RC2(A5)` vs Exact Baselines, Holm–Bonferroni)")
            lines.append("")
            lines.append("| Comparator | Pairs | Wilcoxon p (raw) | Wilcoxon p (Holm) | McNemar p (raw) | McNemar p (Holm) |")
            lines.append("|---|---:|---:|---:|---:|---:|")
            for (c, st), wp, mp in zip(raw_tests, w_adj, m_adj):
                lines.append(f"| `{c}` | {st['n']} | {st['wilcoxon_p']:.4g} | {wp:.4g} | {st['mcnemar_p']:.4g} | {mp:.4g} |")
            lines.append("")

        # Heuristics strictly on True-SAT (NEVER count UNSAT as Solved!)
        heur_names = [s for s in ("RTB-GS", "TBLS", "PeerRepair-LS") if s in set(df_e2["solver"])]
        if heur_names:
            lines.append("### Heuristics (Evaluated Strictly on True-SAT Instances)")
            lines.append("")
            lines.append("| Heuristic | Feasible on True-SAT | Feasible % | Mean Opt. Ratio | Mean Time (s) |")
            lines.append("|---|---:|---:|---:|---:|")
            for slv in heur_names:
                g = df_e2[(df_e2["solver"] == slv) & (df_e2["true_status"] == "SAT")]
                if g.empty:
                    continue
                feas = int((g["status"] == "SAT").sum())
                pct = 100.0 * feas / len(g)
                or_vals = g["opt_ratio"].dropna().to_numpy(dtype=float)
                or_str = f"{float(np.mean(or_vals)):.4f}" if len(or_vals) > 0 else "-"
                lines.append(f"| `{slv}` | {feas}/{len(g)} | {pct:.1f}% | {or_str} | {float(g['solve_time_s'].mean()):.4f} |")
            lines.append("")

        _plot_e2_phase(df_e2, fig_dir / "pilot_e2_phase.png")

    # Pilot-E3
    df_e3 = df[df["exp"] == "Pilot-E3"]
    if not df_e3.empty:
        lines.append("## Pilot-E3: 3-Archetype UNSAT Bottlenecks (`DEC`, `DM-Hall`, `MUSX`)")
        lines.append("")
        lines.append("| Archetype | Solver | Solved/Total | Mean Time (s) | Mean Conflicts | Mean Hall Cuts | MUS Size (min–max, med) |")
        lines.append("|---:|---|---:|---:|---:|---:|---|")
        for (arch, slv), g in df_e3.groupby(["archetype", "solver"], sort=True):
            solved = int(g["status"].isin(["SAT", "UNSAT"]).sum())
            mt = float(g["solve_time_s"].mean())
            mc = f"{float(g['conflicts'].mean()):.1f}" if g["conflicts"].notna().any() else "-"
            mh = f"{float(g['n_hall_cuts'].mean()):.1f}" if g["n_hall_cuts"].notna().any() else "-"
            if g["mus_size"].notna().any():
                ms_arr = g["mus_size"].dropna().to_numpy(dtype=float)
                ms_str = f"{int(ms_arr.min())}–{int(ms_arr.max())} (med {float(np.median(ms_arr)):.1f})"
            else:
                ms_str = "-"
            lines.append(f"| {int(arch)} | `{slv}` | {solved}/{len(g)} | {mt:.4f} | {mc} | {mh} | {ms_str} |")
        lines.append("")

    # Pilot-E4
    df_e4 = df[df["exp"] == "Pilot-E4-Noise"]
    if not df_e4.empty:
        lines.append("## Pilot-E4: Paired-Seed Noise Robustness (Single Clean Market per Seed)")
        lines.append("")
        lines.append("- **Self-Instability (`Jaccard Distance = 1 - |A∩B|/|A∪B|`, ↓ lower is better):** perturbed solution vs clean solution of the *same* method.")
        lines.append("- **True-Welfare Ratio (↑ higher is better):** `true_obj_eval / opt_true_obj`.")
        lines.append("")
        lines.append("| Noise | Method | Mean ± SD Self-Instability (↓) | Median [IQR] Self-Instability | Mean ± SD True-Welfare Ratio (↑) |")
        lines.append("|---:|---|---:|---:|---:|")
        for (noise, slv), g in df_e4.groupby(["noise_pct", "solver"], sort=True):
            valid = g.dropna(subset=["self_instability", "true_welfare_ratio"])
            i_msd, i_med = _fmt_stats(valid["self_instability"].to_numpy(dtype=float))
            w_msd, _ = _fmt_stats(valid["true_welfare_ratio"].to_numpy(dtype=float))
            lines.append(f"| ±{int(round(float(noise) * 100))}% | `{slv}` | {i_msd} | {i_med} | {w_msd} |")
        lines.append("")
        _plot_e4_noise(df_e4, fig_dir / "pilot_e4_noise.png")

    df_col = df[df["exp"] == "Pilot-E4-Columbia"]
    if not df_col.empty:
        lines.append("## Pilot-E4: Columbia Speed Dating (OpenML 40536, 20 Real Waves)")
        lines.append("")
        lines.append("### Aggregate Comparison Across 20 Waves (`waves 1–4, 6–21`)")
        lines.append("")
        lines.append("| Solver | Solved/Total | Mean ± SD (s) | Median [IQR] (s) | PAR-2 (s) | Mean Opt. Ratio | Verify Fails |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|")
        for slv in ("RC2(A5)", "MILP-HiGHS", "CP-SAT", "RTB-GS"):
            g = df_col[df_col["solver"] == slv]
            if g.empty:
                continue
            if slv == "RTB-GS":
                ref_sat = g[g["true_status"] == "SAT"] if "true_status" in g.columns else g
                solved = int((ref_sat["status"] == "SAT").sum())
                tot = len(ref_sat)
                or_vals = ref_sat["opt_ratio"].dropna().to_numpy(dtype=float) if "opt_ratio" in ref_sat.columns else np.array([])
                or_str = f"{float(np.mean(or_vals)):.4f}" if len(or_vals) > 0 else "-"
            else:
                solved = int(g["status"].isin(["SAT", "UNSAT"]).sum())
                tot = len(g)
                or_str = "1.0000" if solved > 0 else "-"
            m_sd, med_iqr = _fmt_stats(g["total_time_s"].to_numpy(dtype=float))
            vf = int((~g["verified_ok"].astype(bool)).sum())
            lines.append(f"| `{slv}` | {solved}/{tot} | {m_sd} | {med_iqr} | {float(g['par2_s'].mean()):.4f} | {or_str} | {vf} |")
        lines.append("")
        lines.append("### Per-Wave Detail")
        lines.append("")
        lines.append("| Wave | Grid (`|M|×|W|`) | Status | Opt Obj | RC2(A5) (s) | HiGHS (s) | CP-SAT (s) | RTB-GS Opt Ratio | Verified |")
        lines.append("|---:|---|---|---:|---:|---:|---:|---:|---|")
        for w_id in sorted(df_col["seed"].astype(int).unique().tolist()):
            wg = df_col[df_col["seed"].astype(int) == w_id]
            grid = str(wg["degree"].iloc[0])
            st = str(wg["true_status"].iloc[0]) if "true_status" in wg.columns else "-"
            opt_val = wg["ref_opt_obj"].iloc[0] if "ref_opt_obj" in wg.columns else ""
            opt_str = f"{int(float(opt_val))}" if pd.notna(opt_val) and str(opt_val) != "" else "-"
            def _t(name: str) -> str:
                sub = wg[wg["solver"] == name]
                if sub.empty:
                    return "-"
                return f"{float(sub['total_time_s'].iloc[0]):.4f}" if sub["status"].iloc[0] in ("SAT", "UNSAT") else str(sub["status"].iloc[0])
            rtb = wg[wg["solver"] == "RTB-GS"]
            rtb_str = "-"
            if not rtb.empty and pd.notna(rtb["opt_ratio"].iloc[0]) and str(rtb["opt_ratio"].iloc[0]) != "":
                rtb_str = f"{float(rtb['opt_ratio'].iloc[0]):.4f}"
            elif not rtb.empty:
                rtb_str = str(rtb["status"].iloc[0])
            v_all = bool(wg["verified_ok"].astype(bool).all())
            lines.append(
                f"| {w_id} | `{grid}` | `{st}` | {opt_str} | {_t('RC2(A5)')} | {_t('MILP-HiGHS')} | {_t('CP-SAT')} | {rtb_str} | {v_all} |"
            )
        lines.append("")
        _plot_e4_columbia(df_col, fig_dir / "pilot_e4_columbia.png")
    else:
        lines.append("## Pilot-E4: Columbia Speed Dating")
        lines.append("")
        lines.append("_Skipped: `data/dataset_40536.arff` / `data/speed_dating.csv` not present locally._")
        lines.append("")

    out_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"[DONE] Summary written to {out_path}")
    print(f"[DONE] Figures saved under {fig_dir}")


if __name__ == "__main__":
    main()
