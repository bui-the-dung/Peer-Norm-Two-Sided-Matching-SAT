"""Columbia Speed Dating (OpenML 40536) loader with ARFF support, grid reconstruction, and LOWO ridge."""

from __future__ import annotations

import json
import urllib.request
from fractions import Fraction
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.io import arff

from ..model import Q, Edge, PeerGroup, PNTSMInstance
from .synthetic_generator import _surplus_weights

# Raw Columbia CSV column names
CSV_PREF_COLS = ("attr1_1", "sinc1_1", "intel1_1", "fun1_1", "amb1_1", "shar1_1")
CSV_RATING_COLS = ("attr", "sinc", "intel", "fun", "amb", "shar")

# OpenML 40536 ARFF column names (preserving original dataset typos!)
ARFF_PREF_COLS = (
    "attractive_important",
    "sincere_important",
    "intellicence_important",
    "funny_important",
    "ambtition_important",
    "shared_interests_important",
)
ARFF_RATING_COLS = (
    "attractive_partner",
    "sincere_partner",
    "intelligence_partner",
    "funny_partner",
    "ambition_partner",
    "shared_interests_partner",
)

# Canonical internal column names
CANON_PREF_COLS = ("pref_attr", "pref_sinc", "pref_intel", "pref_fun", "pref_amb", "pref_shar")
CANON_RATING_COLS = ("rate_attr", "rate_sinc", "rate_intel", "rate_fun", "rate_amb", "rate_shar")

OPENML_DATA_ID = 40536
DOWNLOAD_HINT = (
    "Columbia Speed Dating dataset not found. Place OpenML 40536 ARFF at "
    "data/dataset_40536.arff or CSV at data/speed_dating.csv (https://www.openml.org/d/40536)."
)


def _decode_bytes_df(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in out.columns:
        if out[col].dtype == object:
            out[col] = out[col].apply(
                lambda x: x.decode("utf-8", errors="replace") if isinstance(x, (bytes, bytearray)) else x
            )
    return out


def _standardize_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize OpenML 40536 ARFF (including typos) and raw Columbia CSV to canonical columns."""
    out = _decode_bytes_df(df)
    out.columns = [c.strip().lower() for c in out.columns]

    # decision -> dec, decision_o -> dec_o
    if "dec" not in out.columns and "decision" in out.columns:
        out["dec"] = out["decision"]
    if "dec_o" not in out.columns and "decision_o" in out.columns:
        out["dec_o"] = out["decision_o"]

    # gender: 'male' -> 1, 'female' -> 0 (preserve numeric 0/1)
    if "gender" in out.columns:
        if pd.api.types.is_numeric_dtype(out["gender"]):
            out["gender"] = pd.to_numeric(out["gender"], errors="coerce")
        else:
            g_str = out["gender"].astype(str).str.strip().str.lower()
            out["gender"] = g_str.map({"male": 1, "m": 1, "1": 1, "1.0": 1, "female": 0, "f": 0, "0": 0, "0.0": 0})

    # Map preference importance columns
    for src_arff, src_csv, dst in zip(ARFF_PREF_COLS, CSV_PREF_COLS, CANON_PREF_COLS):
        if dst in out.columns:
            continue
        if src_arff in out.columns:
            out[dst] = out[src_arff]
        elif src_csv in out.columns:
            out[dst] = out[src_csv]

    # Map partner rating columns
    for src_arff, src_csv, dst in zip(ARFF_RATING_COLS, CSV_RATING_COLS, CANON_RATING_COLS):
        if dst in out.columns:
            continue
        if src_arff in out.columns:
            out[dst] = out[src_arff]
        elif src_csv in out.columns:
            out[dst] = out[src_csv]

    return out


def ensure_speed_dating_csv(
    csv_path: str | Path = "data/speed_dating.csv",
    *,
    arff_path: str | Path = "data/dataset_40536.arff",
    download: bool = True,
    timeout_s: float = 20.0,
) -> Path | None:
    """Return local ARFF (preferred) or CSV path, optionally attempting OpenML download."""
    p_arff = Path(arff_path)
    if p_arff.exists() and p_arff.stat().st_size > 0:
        return p_arff

    p_csv = Path(csv_path)
    if p_csv.exists() and p_csv.stat().st_size > 0:
        return p_csv

    if not download:
        print(DOWNLOAD_HINT)
        return None

    try:
        meta_url = f"https://www.openml.org/api/v1/json/data/{OPENML_DATA_ID}"
        req = urllib.request.Request(meta_url, headers={"User-Agent": "pn-tsm-sat/0.1"})
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            meta = json.loads(resp.read().decode("utf-8"))
        file_url = meta["data_set_description"].get("url")
        if not file_url:
            file_id = meta["data_set_description"]["file_id"]
            file_url = f"https://www.openml.org/data/v1/download/{file_id}/dataset_40536.arff"
        target = p_arff if str(file_url).lower().endswith(".arff") else p_csv
        target.parent.mkdir(parents=True, exist_ok=True)
        req_data = urllib.request.Request(file_url, headers={"User-Agent": "pn-tsm-sat/0.1"})
        with urllib.request.urlopen(req_data, timeout=timeout_s) as resp:
            content = resp.read().decode("utf-8", errors="replace")
        target.write_text(content, encoding="utf-8")
        return target
    except Exception as exc:
        print(f"{DOWNLOAD_HINT} (Auto-download skipped: {type(exc).__name__}: {exc})")
        return None


def _read_raw_speed_dating(path: Path) -> pd.DataFrame:
    if path.suffix.lower() == ".arff":
        raw_data, _meta = arff.loadarff(str(path))
        return _standardize_columns(pd.DataFrame(raw_data))
    raw_df = pd.read_csv(path, encoding="utf-8", low_memory=False)
    return _standardize_columns(raw_df)


def _detect_pref_cols(df: pd.DataFrame) -> list[str]:
    for cols in (CANON_PREF_COLS, ARFF_PREF_COLS, CSV_PREF_COLS):
        present = [c for c in cols if c in df.columns]
        if present:
            return present
    return []


def normalize_preference_scales(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize preference weights carefully across Waves 6-9 vs Waves 1-5, 10-21.

    Waves 6-9 originally used an independent 1-10 rating scale, whereas OpenML 40536
    pre-rescaled Waves 6-9 onto a 100-point scale. Therefore, for Waves 6-9 rows:
      - Only treat as raw 1-10 when row_max <= 10.0 AND row_sum <= 60.0 (label 'w6_9_1to10').
      - Otherwise treat as already rescaled 100-pt (label 'w6_9_rescaled_100pt') and
        normalize directly by row_sum WITHOUT clipping at 10.0!
    """
    out = df.copy()
    if "wave" not in out.columns:
        raise ValueError("DataFrame must contain 'wave' column")

    available_pref = _detect_pref_cols(out)
    if not available_pref:
        return out

    n_pref = len(available_pref)
    wave_num = pd.to_numeric(out["wave"], errors="coerce")
    is_w6_9 = wave_num.between(6, 9)

    mat = out[available_pref].apply(pd.to_numeric, errors="coerce").fillna(0.0).clip(lower=0.0)
    row_max = mat.max(axis=1)
    row_sum = mat.sum(axis=1)

    is_raw_1to10 = is_w6_9 & (row_max <= 10.0) & (row_sum <= 60.0)
    is_rescaled_w6_9 = is_w6_9 & (~is_raw_1to10)

    denom = row_sum.replace(0.0, np.nan)
    norm_mat = mat.div(denom, axis=0).fillna(1.0 / n_pref)
    norm_mat.columns = [f"{c}_norm" for c in available_pref]

    regime = np.where(
        is_raw_1to10,
        "w6_9_1to10",
        np.where(is_rescaled_w6_9, "w6_9_rescaled_100pt", "w1_5_10_21_100pt"),
    )
    out["scale_regime"] = regime
    for col in norm_mat.columns:
        out[col] = norm_mat[col].to_numpy(dtype=np.float64)
    return out


def reconstruct_wave_ids(df: pd.DataFrame) -> pd.DataFrame:
    """Reconstruct exact (iid, pid) per balanced wave from OpenML 40536 ARFF rows.

    For each wave where len(female) == len(male) == L, finds divisor pair (n_f, n_m)
    with n_f * n_m == L such that decision / decision_o and age / age_o match 100%
    across the transposed grids. Drops asymmetric waves (e.g. Wave 5: 90 vs 100).
    """
    if "iid" in df.columns and "pid" in df.columns:
        return df

    work = df.copy()
    wave_num = pd.to_numeric(work["wave"], errors="coerce")
    gender_num = pd.to_numeric(work["gender"], errors="coerce")
    dec_num = pd.to_numeric(work["dec"], errors="coerce")
    deco_num = pd.to_numeric(work["dec_o"], errors="coerce")
    age_num = pd.to_numeric(work["age"], errors="coerce") if "age" in work.columns else pd.Series(np.nan, index=work.index)
    ageo_num = pd.to_numeric(work["age_o"], errors="coerce") if "age_o" in work.columns else pd.Series(np.nan, index=work.index)

    parts: list[pd.DataFrame] = []
    for w_val in sorted(wave_num.dropna().unique().tolist()):
        w_int = int(w_val)
        mask_w = wave_num == w_val
        f_idx = work.index[mask_w & (gender_num == 0)]
        m_idx = work.index[mask_w & (gender_num == 1)]
        if len(f_idx) == 0 or len(f_idx) != len(m_idx):
            continue

        L = len(f_idx)
        f_dec_arr = dec_num.loc[f_idx].to_numpy(dtype=np.float64)
        f_deco_arr = deco_num.loc[f_idx].to_numpy(dtype=np.float64)
        m_dec_arr = dec_num.loc[m_idx].to_numpy(dtype=np.float64)
        m_deco_arr = deco_num.loc[m_idx].to_numpy(dtype=np.float64)
        f_age_arr = age_num.loc[f_idx].to_numpy(dtype=np.float64)
        f_ageo_arr = ageo_num.loc[f_idx].to_numpy(dtype=np.float64)
        m_age_arr = age_num.loc[m_idx].to_numpy(dtype=np.float64)
        m_ageo_arr = ageo_num.loc[m_idx].to_numpy(dtype=np.float64)

        found: tuple[int, int] | None = None
        for nf in range(1, L + 1):
            if L % nf != 0:
                continue
            nm = L // nf
            f_d = f_dec_arr.reshape(nf, nm)
            f_do = f_deco_arr.reshape(nf, nm)
            m_d = m_dec_arr.reshape(nm, nf)
            m_do = m_deco_arr.reshape(nm, nf)
            if not (np.array_equal(f_d, m_do.T, equal_nan=True) and np.array_equal(f_do, m_d.T, equal_nan=True)):
                continue
            f_a = f_age_arr.reshape(nf, nm)
            m_ao = m_ageo_arr.reshape(nm, nf)
            m_a = m_age_arr.reshape(nm, nf)
            f_ao = f_ageo_arr.reshape(nf, nm)
            ok_age1 = np.all(np.isnan(f_a) | np.isnan(m_ao.T) | (f_a == m_ao.T))
            ok_age2 = np.all(np.isnan(m_a) | np.isnan(f_ao.T) | (m_a == f_ao.T))
            if ok_age1 and ok_age2:
                found = (nf, nm)
                break

        if found is None:
            continue

        nf, nm = found
        w_base = w_int * 10_000
        # Women IDs: w_base + 1000 + i (i in 0..nf-1); Men IDs: w_base + j (j in 0..nm-1)
        f_part = work.loc[f_idx].copy()
        f_i = np.repeat(np.arange(nf), nm)
        f_j = np.tile(np.arange(nm), nf)
        f_part["iid"] = w_base + 1000 + f_i
        f_part["pid"] = w_base + f_j

        m_part = work.loc[m_idx].copy()
        m_j = np.repeat(np.arange(nm), nf)
        m_i = np.tile(np.arange(nf), nm)
        m_part["iid"] = w_base + m_j
        m_part["pid"] = w_base + 1000 + m_i

        parts.append(f_part)
        parts.append(m_part)

    if not parts:
        return pd.DataFrame(columns=list(work.columns) + ["iid", "pid"])
    return pd.concat(parts, ignore_index=True)


def _fit_ridge(X: np.ndarray, y: np.ndarray, lam: float = 1.0) -> np.ndarray:
    d = X.shape[1]
    reg = lam * np.eye(d, dtype=np.float64)
    reg[0, 0] = 0.0  # unpenalized intercept
    return np.linalg.solve(X.T @ X + reg, X.T @ y)


def _design_matrix(df: pd.DataFrame, cols: list[str]) -> np.ndarray:
    if not cols:
        return np.ones((len(df), 1), dtype=np.float64)
    vals = df[cols].apply(pd.to_numeric, errors="coerce")
    vals = vals.fillna(vals.median()).fillna(0.0)
    arr = vals.to_numpy(dtype=np.float64)
    bias = np.ones((len(df), 1), dtype=np.float64)
    return np.hstack([bias, arr])


def _wave_to_instance(
    wave_df: pd.DataFrame,
    pred_scores: np.ndarray,
    *,
    alpha_soft: Fraction,
    alpha_hard: Fraction,
) -> PNTSMInstance | None:
    if "gender" not in wave_df.columns or "iid" not in wave_df.columns or "pid" not in wave_df.columns:
        return None

    clean = wave_df.copy()
    clean["_score"] = pred_scores
    clean["iid"] = pd.to_numeric(clean["iid"], errors="coerce")
    clean["pid"] = pd.to_numeric(clean["pid"], errors="coerce")
    clean["gender"] = pd.to_numeric(clean["gender"], errors="coerce")
    clean["_samerace"] = (
        pd.to_numeric(clean["samerace"], errors="coerce").fillna(1.0)
        if "samerace" in clean.columns
        else 1.0
    )
    clean["_amb"] = (
        pd.to_numeric(clean["ambition"], errors="coerce")
        if "ambition" in clean.columns
        else np.nan
    )
    clean = clean.dropna(subset=["iid", "pid", "gender"])
    clean["iid"] = clean["iid"].astype(int)
    clean["pid"] = clean["pid"].astype(int)
    clean["gender"] = clean["gender"].astype(int)

    men_raw = sorted(clean.loc[clean["gender"] == 1, "iid"].unique().tolist())
    women_raw = sorted(clean.loc[clean["gender"] == 0, "iid"].unique().tolist())
    if not men_raw or not women_raw:
        return None

    m_map = {iid: idx for idx, iid in enumerate(men_raw)}
    w_map = {iid: idx for idx, iid in enumerate(women_raw)}

    m_scores: dict[Edge, float] = {}
    w_scores: dict[tuple[int, int], float] = {}
    edge_samerace: dict[Edge, int] = {}
    m_amb: dict[int, float] = {}
    w_amb: dict[int, float] = {}

    for g_val, iid_val, pid_val, sc_val, sr_val, amb_val in zip(
        clean["gender"].to_numpy(),
        clean["iid"].to_numpy(),
        clean["pid"].to_numpy(),
        clean["_score"].to_numpy(),
        clean["_samerace"].to_numpy(),
        clean["_amb"].to_numpy(),
    ):
        if g_val == 1 and iid_val in m_map and pid_val in w_map:
            mi, wi = m_map[iid_val], w_map[pid_val]
            e = (mi, wi)
            m_scores[e] = float(sc_val)
            edge_samerace[e] = int(round(float(sr_val)))
            if not np.isnan(amb_val):
                m_amb[mi] = float(amb_val)
        elif g_val == 0 and iid_val in w_map and pid_val in m_map:
            wi, mi = w_map[iid_val], m_map[pid_val]
            w_scores[(wi, mi)] = float(sc_val)
            if not np.isnan(amb_val):
                w_amb[wi] = float(amb_val)

    common_edges = sorted(e for e in m_scores if (e[1], e[0]) in w_scores)
    if not common_edges:
        return None

    m_min = min(m_scores[e] for e in common_edges)
    w_min = min(w_scores[(e[1], e[0])] for e in common_edges)
    u_m = {e: int(round(max(0.0, m_scores[e] - m_min) * Q)) for e in common_edges}
    u_w = {(e[1], e[0]): int(round(max(0.0, w_scores[(e[1], e[0])] - w_min) * Q)) for e in common_edges}
    theta_m = {m: 0 for m in range(len(men_raw))}
    theta_w = {w: 0 for w in range(len(women_raw))}

    # Natural peer groups (Fisman et al. 2006):
    #   - g_interracial: samerace == 0
    #   - g_ambition_rev: samerace == 1 and female ambition > male ambition
    # Strictly satisfy Assumption A3 (pairwise disjoint E_sens, E_pio subset of E_core).
    sens_interracial = frozenset(e for e in common_edges if edge_samerace.get(e, 1) == 0)
    sens_amb_rev = frozenset(
        e
        for e in common_edges
        if e not in sens_interracial
        and e[1] in w_amb
        and e[0] in m_amb
        and w_amb[e[1]] > m_amb[e[0]]
    )
    e_core = sorted(set(common_edges) - sens_interracial - sens_amb_rev)

    groups: list[PeerGroup] = []
    if sens_interracial and e_core:
        pio_inter = frozenset(e_core[::2] or e_core)
        k_inter = max(1, min(len(pio_inter), max(1, min(len(men_raw), len(women_raw)) // 5)))
        groups.append(PeerGroup("g_interracial", pio_inter, sens_interracial, kappa=k_inter))
    if sens_amb_rev and e_core:
        pio_amb = frozenset(e_core[1::2] or e_core)
        k_amb = max(1, min(len(pio_amb), max(1, min(len(men_raw), len(women_raw)) // 5)))
        groups.append(PeerGroup("g_ambition_rev", pio_amb, sens_amb_rev, kappa=k_amb))

    weights, wbp = _surplus_weights(
        common_edges, u_m, u_w, theta_m, theta_w, fine_granularity=False
    )

    return PNTSMInstance.create(
        M=range(len(men_raw)),
        W=range(len(women_raw)),
        E=common_edges,
        U_M=u_m,
        U_W=u_w,
        theta_M=theta_m,
        theta_W=theta_w,
        alpha_soft=alpha_soft,
        alpha_hard=alpha_hard,
        groups=groups,
        w=weights,
        W_BP=wbp,
    )


def load_columbia_waves(
    csv_path: str | Path = "data/speed_dating.csv",
    *,
    arff_path: str | Path = "data/dataset_40536.arff",
    download: bool = True,
    alpha_soft: Fraction | float | int = Fraction(1, 4),
    alpha_hard: Fraction | float | int = Fraction(1, 2),
    max_waves: int | None = None,
    ridge_lambda: float = 1.0,
) -> dict[int, PNTSMInstance]:
    """Load Columbia Speed Dating waves (ARFF preferred) as PNTSMInstance via LOWO ridge."""
    path = ensure_speed_dating_csv(csv_path, arff_path=arff_path, download=download)
    if path is None:
        return {}

    raw_df = _read_raw_speed_dating(path)
    if "wave" not in raw_df.columns or "dec" not in raw_df.columns:
        return {}

    df = normalize_preference_scales(raw_df)
    df = reconstruct_wave_ids(df)
    df["wave"] = pd.to_numeric(df["wave"], errors="coerce")
    df["dec"] = pd.to_numeric(df["dec"], errors="coerce")
    df = df.dropna(subset=["wave", "dec"])
    df["wave"] = df["wave"].astype(int)

    pref_cols = _detect_pref_cols(df)
    rating_cols = [c for c in CANON_RATING_COLS if c in df.columns]
    extra_cols = [c for c in ("samerace", "d_age") if c in df.columns]
    feature_cols = rating_cols + [f"{c}_norm" for c in pref_cols if f"{c}_norm" in df.columns] + extra_cols

    X_all = _design_matrix(df, feature_cols)
    y_all = df["dec"].to_numpy(dtype=np.float64)
    gender_all = pd.to_numeric(df["gender"], errors="coerce").to_numpy(dtype=np.float64)

    waves_sorted = sorted(df["wave"].unique().tolist())
    if max_waves is not None:
        waves_sorted = waves_sorted[:max_waves]

    a_s = alpha_soft if isinstance(alpha_soft, Fraction) else Fraction(str(alpha_soft))
    a_h = alpha_hard if isinstance(alpha_hard, Fraction) else Fraction(str(alpha_hard))

    result: dict[int, PNTSMInstance] = {}
    for w_id in waves_sorted:
        mask_val = (df["wave"] == w_id).to_numpy()
        mask_trn = ~mask_val
        if mask_trn.sum() < 10 or mask_val.sum() == 0:
            continue

        # Fit separate Leave-One-Wave-Out Ridge models for men and women
        pred_val = np.zeros(int(mask_val.sum()), dtype=np.float64)
        val_genders = gender_all[mask_val]
        for g_code in (0.0, 1.0):
            trn_g = mask_trn & (gender_all == g_code)
            val_g_local = val_genders == g_code
            if trn_g.sum() >= 5 and val_g_local.any():
                beta = _fit_ridge(X_all[trn_g], y_all[trn_g], lam=ridge_lambda)
                pred_val[val_g_local] = X_all[mask_val][val_g_local] @ beta

        inst = _wave_to_instance(df.loc[mask_val], pred_val, alpha_soft=a_s, alpha_hard=a_h)
        if inst is not None:
            result[w_id] = inst

    return result
