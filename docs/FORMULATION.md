# Formal Specification & WCNF Encoding for PN-TSM

[← Back to README](../README.md) · [1. Problem Definition](#1-problem-definition) · [2. WCNF Clause Families](#2-wcnf-clause-families) · [3. Soundness & Complexity](#3-soundness--complexity-guarantees) · [4. Ablation Mapping](#4-mapping-to-ablation-profiles)

---

This document specifies the exact integer formulation and Weighted Partial MaxSAT / `MUSX` encoding for **Peer-Norm Constrained Two-Tier $\tau$-Margin Stable Matching (PN-TSM)**.

> [!NOTE]
> **Design Invariants:**
> 1. **Exact Integer Arithmetic ($Q = 10^4$):** All utilities, thresholds, margins, and weights are exact integers ($\mathbb{Z}$); floating-point comparisons are prohibited inside both the encoder and the independent Zero-SAT verifier.
> 2. **Linear Stability Size:** Prefix-Order encoding enforces two-tier $\tau$-margin stability and At-Most-One (AMO) matching in $\mathcal{O}(\lvert E \rvert)$ total literals.
> 3. **Bidirectional Norm Quantification:** A $\kappa$-Truncated Bidirectional Totalizer prevents the solver from falsely deactivating $\eta_g$ to suppress blocking-pair clauses.

---

## 1. Problem Definition

An instance of **PN-TSM** is defined by the tuple:

```math
\begin{aligned}
\mathcal{I} = \Big(&M,\; W,\; E,\; U_M,\; U_W,\; \theta_M,\; \theta_W,\; \alpha^{\mathrm{soft}},\; \alpha^{\mathrm{hard}}, \\
&\mathcal{G},\; \big\lbrace(E_g^{\mathrm{pio}},\, E_g^{\mathrm{sens}},\, \kappa_g)\big\rbrace_{g \in \mathcal{G}},\; \mathcal{C}_{PB},\; w,\; W^{BP}\Big)
\end{aligned}
```

### Notation Summary

| Symbol | Domain / Definition | Description |
| :--- | :--- | :--- |
| $M,\; W$ | $\lbrace 1, \dots, n_m \rbrace,\; \lbrace 1, \dots, n_w \rbrace$ | Disjoint agent sets |
| $E$ | $E \subseteq M \times W$ | Mutually acceptable pairs; $E_m = \lbrace w : (m,w) \in E \rbrace$ ($d_m = \lvert E_m \rvert$), symmetrically $E_w$ |
| $U_M,\; U_W$ | $E \to \mathbb{Z}$ | Quantized integer utilities ($Q = 10^4$) |
| $\theta_M,\; \theta_W$ | $M \to \mathbb{Z},\; W \to \mathbb{Z}$ | Outside-option reservation thresholds satisfying $U_M(m,w) \ge \theta_M(m)$ and $U_W(w,m) \ge \theta_W(w)$ |
| $\tau_M^{\mathrm{soft}}, \tau_M^{\mathrm{hard}}$ | $\lfloor \alpha^{\mathrm{soft}} \sigma_m \rfloor \le \lfloor \alpha^{\mathrm{hard}} \sigma_m \rfloor$ | Two-tier integer stability margins, where $\sigma_m = \mathrm{SD}(\lbrace U_M(m,w) : w \in E_m \rbrace)$ ($0$ if $d_m \le 1$); symmetric for $w$ |
| $E_g^{\mathrm{sens}},\; E^{\mathrm{core}}$ | Pairwise disjoint $E_g^{\mathrm{sens}} \subseteq E$ | Group-gated sensitive edges; $E^{\mathrm{core}} = E \setminus \bigcup_{g \in \mathcal{G}} E_g^{\mathrm{sens}}$ |
| $\gamma(e)$ | $g$ if $e \in E_g^{\mathrm{sens}}$, else $\perp$ | Group membership map for sensitive edges |
| $E_g^{\mathrm{count}},\; \kappa_g$ | **Variant A:** $E_g^{\mathrm{pio}}$ · **Variant B:** $E_g^{\mathrm{pio}} \cup E_g^{\mathrm{sens}}$ | Activation counting set and integer threshold $\kappa_g \ge 0$ |
| $\mathcal{C}_{PB}$ | $\sum_{e \in \mu} a_{c,e} \le b_c$ | Global Pseudo-Boolean policy constraints |
| $w_e,\; W_e^{BP}$ | $\mathbb{Z}_{>0}$ | Positive integer matching weights and soft blocking-pair penalties |

### Endogenous Admissibility & Blocking Pairs

For any matching $\mu \subseteq E$, define the group activation indicator $g_g(\mu)$ and admissible edge set $E_{\mathrm{adm}}(\mu)$:

```math
\begin{aligned}
g_g(\mu) &= \mathbb{I}\!\left(\sum_{e \in E_g^{\mathrm{count}}} \mathbb{I}(e \in \mu) \ge \kappa_g\right) \\[4pt]
E_{\mathrm{adm}}(\mu) &= E^{\mathrm{core}} \cup \bigcup_{g :\, g_g(\mu) = 1} E_g^{\mathrm{sens}}
\end{aligned}
```

Let $u_M(m;\mu) = U_M(m, \mu(m))$ if $m$ is matched under $\mu$, and $u_M(m;\mu) = \theta_M(m)$ otherwise (symmetrically $u_W(w;\mu)$). An admissible unmatched edge $e = (m, w) \in E_{\mathrm{adm}}(\mu) \setminus \mu$ is a **$\tau$-margin blocking pair** of $\mu$ iff:

```math
U_M(m, w) - u_M(m; \mu) > \tau_M(m) \quad \land \quad U_W(w, m) - u_W(w; \mu) > \tau_W(w)
```

### Feasibility & Objective

A matching $\mu \subseteq E$ is feasible ($\mu \in \mathcal{F}(\mathcal{I})$) iff it satisfies:

1. **(C1) One-to-One Matching:** Every agent is incident to at most one edge in $\mu$.
2. **(C2) Endogenous Admissibility:** $\mu \subseteq E_{\mathrm{adm}}(\mu)$.
3. **(C3) Hard Stability:** $BP_{\tau^{\mathrm{hard}}}(\mu) = \emptyset$.
4. **(C4) Global PB Constraints:** $\sum_{e \in \mu} a_{c,e} \le b_c$ for all $c \in \mathcal{C}_{PB}$.

In optimization mode (**OPT**), the objective maximizes:

```math
F(\mu) = \sum_{e \in \mu} w_e - \sum_{e \in BP_{\tau^{\mathrm{soft}}}(\mu)} W_e^{BP}
```

---

## 2. WCNF Clause Families

For each $m \in M$, sort $E_m = (w_1^{(m)}, \dots, w_{d_m}^{(m)})$ in non-increasing order of $U_M(m, \cdot)$ (breaking ties by ascending index $w$). Symmetrically sort $E_w = (m_1^{(w)}, \dots, m_{d_w}^{(w)})$ by $U_W(w, \cdot)$.

### Boolean Decision Variables

| Variable | Domain | Semantics |
| :--- | :--- | :--- |
| $x_e$ | $e = (m, w) \in E$ | $x_e = 1 \iff e \in \mu$ |
| $p_{m,j},\; q_{w,l}$ | $j \in \lbrace 2,\dots,d_m \rbrace,\; l \in \lbrace 2,\dots,d_w \rbrace$ | Prefix disjunction $p_{m,j} \equiv \bigvee_{t=1}^{j} x_{m, w_t^{(m)}}$ with $p_{m,1} \equiv x_{m, w_1^{(m)}}$ (symmetric for $q_{w,l}$) |
| $z_e$ | $e \in E^{\tau^{\mathrm{soft}}\text{-blk}}$ | Soft $\tau$-margin blocking-pair indicator (`OPT` mode only) |
| $\eta_g$ | $g \in \mathcal{G}$ | Endogenous group trigger: $\eta_g \leftrightarrow \left(\sum_{e \in E_g^{\mathrm{count}}} x_e \ge \kappa_g\right)$ |
| $\tilde{\eta}_g$ | $g \in \mathcal{G}$ | Semantic reactivation variable (`MUS` mode): $\tilde{\eta}_g \leftrightarrow (\eta_g \lor \neg s_{\mathrm{PeerLock}(g)})$ |
| $s_h$ | $h \in \mathcal{H}$ | Assumption selector literal for `MUSX` explanation groups |

---

### 2.1 Family 1 — Prefix-Order & Free At-Most-One (Hard)

For each $m \in M$ with $d_m \ge 1$, identify $p_{m,1} \equiv x_{m, w_1^{(m)}}$. For each $j \in \lbrace 2, \dots, d_m \rbrace$ (and symmetrically for $q_{w,l}$ of every $w \in W$):

```math
\begin{aligned}
\text{(1a)}&\quad (\neg x_{m, w_j^{(m)}} \lor p_{m,j}), & \text{(1b)}&\quad (\neg p_{m, j-1} \lor p_{m,j}) \\[4pt]
\text{(1c)}&\quad (\neg p_{m,j} \lor p_{m, j-1} \lor x_{m, w_j^{(m)}}), & \text{(1d)}&\quad (\neg x_{m, w_j^{(m)}} \lor \neg p_{m, j-1})
\end{aligned}
```

---

### 2.2 Family 2 — Two-Tier Stability with Outside-Option Guard (Hard)

Blocking-pair candidates are filtered by the **Outside-Option Guard**:

```math
E^{\tau\text{-blk}} = \left\lbrace (m, w) \in E : U_M(m, w) - \theta_M(m) > \tau_M(m) \;\land\; U_W(w, m) - \theta_W(w) > \tau_W(w) \right\rbrace
```

For each $(m, w) \in E^{\tau\text{-blk}}$, the prefix cutoff index (computed via binary search with $\ge$) is:

```math
k_\tau^\ast(m, w) = \max\left\lbrace j \in \lbrace 1, \dots, d_m \rbrace : U_M(m, w_j^{(m)}) \ge U_M(m, w) - \tau_M(m) \right\rbrace
```

and symmetrically $l_\tau^\ast(w, m)$. Let the conditional guard be $\Lambda(e) = \neg \eta_{\gamma(e)}^{\mathrm{eff}}$ if $\gamma(e) \in \mathcal{G}$ (else empty), where $\eta_g^{\mathrm{eff}} = \eta_g$ in `DEC`/`OPT` modes and $\eta_g^{\mathrm{eff}} = \tilde{\eta}_g$ in `MUS` mode:

```math
\begin{aligned}
\text{(2a) Hard}\;\; \forall e=(m,w) \in E^{\tau^{\mathrm{hard}}\text{-blk}}:&\quad
  \Lambda(e) \lor p_{m,\,k_{\tau^{\mathrm{hard}}}^\ast(m,w)} \lor q_{w,\,l_{\tau^{\mathrm{hard}}}^\ast(w,m)} \\[6pt]
\text{(2b) Soft}\;\; \forall e=(m,w) \in E^{\tau^{\mathrm{soft}}\text{-blk}}:&\quad
  \Lambda(e) \lor p_{m,\,k_{\tau^{\mathrm{soft}}}^\ast(m,w)} \lor q_{w,\,l_{\tau^{\mathrm{soft}}}^\ast(w,m)} \lor z_e
\end{aligned}
```

In `MUS` mode, **(2b)** is omitted and the selector literal $\neg s_{\mathrm{HardStab}(m)}$ is appended to **(2a)**.

---

### 2.3 Family 3 — Bidirectional Endogenous Norm Quantification (Hard)

Sensitive edge gating enforces admissibility:

```math
\text{(3a)}\quad \forall e \in E_g^{\mathrm{sens}}:\quad (\neg x_e \lor \eta_g^{\mathrm{eff}})
```

For each group $g \in \mathcal{G}$ with $n_g = \lvert E_g^{\mathrm{count}} \rvert$:

- **Boundary cases:**
  - $\kappa_g = 0 \implies (\eta_g)$
  - $\kappa_g > n_g \implies (\neg \eta_g)$
  - $n_g = \kappa_g = 1 \implies (\neg \eta_g \lor x_{e_1}),\; (\eta_g \lor \neg x_{e_1})$
- **General case ($1 \le \kappa_g \le n_g,\; n_g \ge 2$):** Construct a balanced binary tree ($\kappa$-Truncated Bidirectional Totalizer) splitting at $\lfloor n_u / 2 \rfloor$. At each internal node merging vectors $A[1..p]$ and $B[1..q]$ into $S[1..m_u]$ with $m_u = \min(p + q, \kappa_g)$:

```math
\begin{aligned}
\text{(3b-Up)}&\quad (\neg A[a] \lor \neg B[b] \lor S[a+b]), & 1 \le a+b \le m_u \\[4pt]
\text{(3b-Down)}&\quad (A[a+1] \lor B[b+1] \lor \neg S[a+b+1]), & 1 \le a+b+1 \le m_u
\end{aligned}
```

for all $a \in \lbrace 0,\dots,p \rbrace,\; b \in \lbrace 0,\dots,q \rbrace$ (omitting sentinel boundary literals $\neg A[0], \neg B[0], A[p+1], B[q+1]$). At the root $r_g$, bind bidirectional equivalence:

```math
\text{(3c)}\quad (\neg \eta_g \lor o_{r_g, \kappa_g}^{(g)}), \qquad (\eta_g \lor \neg o_{r_g, \kappa_g}^{(g)})
```

> [!IMPORTANT]
> **Why Bidirectional?** A one-sided upper totalizer would allow the solver to set $\eta_g = 0$ even when $\sum_{e \in E_g^{\mathrm{count}}} x_e \ge \kappa_g$, vacuously satisfying blocking-pair clauses on $E_g^{\mathrm{sens}}$ via $\Lambda(e) = \neg \eta_g$. The downward clauses **(3b-Down)** close this loophole.

---

### 2.4 Family 4 — Conditional Dulmage–Mendelsohn Hall Cuts & Global PB Constraints (Hard)

For each $g \in \mathcal{G}$ with $E_g^{\mathrm{sens}} \ne \emptyset$, consider the locked graph $H_g = (M, W, E \setminus E_g^{\mathrm{sens}})$:

1. Compute a maximum matching $\mu_g^{\max}$ on $H_g$ via Hopcroft–Karp.
2. Run alternating-path BFS from unmatched vertices $W_{\mathrm{free}}$ (and symmetrically $M_{\mathrm{free}}$) to extract a canonical Hall deficiency witness $(S_g, c_g)$ with $\lvert S_g \rvert - c_g = \lvert W_{\mathrm{free}} \rvert > 0$.
3. Form the matched-indicator literal set $L_g^{\mathrm{Hall}} = \lbrace q_{w, d_w} : w \in S_g \land d_w \ge 1 \rbrace$. Whenever $\lvert L_g^{\mathrm{Hall}} \rvert > c_g$, build an upward totalizer truncated at $c_g + 1$ with output $o_{g, c_g+1}^{\mathrm{Hall}}$ and emit:

```math
\text{(4a)}\quad \left(\eta_g^{\mathrm{eff}} \lor \neg o_{g, c_g+1}^{\mathrm{Hall}}\right)
```

Global constraints $\mathcal{C}_{PB}$ normalize negative coefficients via $x_e = 1 - \neg x_e$ and are adaptively encoded via `totalizer`/`binmerge` when $m_{PB} \cdot B \le 2500$, falling back to `adder` otherwise.

---

### 2.5 Families 5 & 6 — MaxSAT Objective & MUSX Diagnosis

- **Optimization Mode (`OPT`):**

```math
\text{(5a)}\quad \forall e \in E:\; \mathrm{Soft}\big((x_e),\, w_e\big), \qquad
\text{(5b)}\quad \forall e \in E^{\tau^{\mathrm{soft}}\text{-blk}}:\; \mathrm{Soft}\big((\neg z_e),\, W_e^{BP}\big)
```

- **Conflict Diagnosis Mode (`MUS`):** Retain Family 1, the Bidirectional Totalizer, and the three Tseitin semantic reactivation clauses defining $\tilde{\eta}_g \leftrightarrow (\eta_g \lor \neg s_{\mathrm{PeerLock}(g)})$ in the hard background $\mathcal{B}$:

```math
\text{(6a)}\quad (\neg \eta_g \lor \tilde{\eta}_g), \qquad
\text{(6b)}\quad (s_{\mathrm{PeerLock}(g)} \lor \tilde{\eta}_g), \qquad
\text{(6c)}\quad (\neg \tilde{\eta}_g \lor \eta_g \lor \neg s_{\mathrm{PeerLock}(g)})
```

For each explanation group $h \in \mathcal{H} = \lbrace \mathrm{HardStab}(m),\; \mathrm{PeerLock}(g),\; \mathrm{PBPolicy}(c) \rbrace$, add $\mathrm{Soft}((s_h), 1)$ and extract a Minimal Unsatisfiable Subset via `MUSX` backed by `CaDiCaL 195`.

---

## 3. Soundness & Complexity Guarantees

### Lemma 1 — Prefix-Order & Bidirectional Totalizer Exactness

Family 1 enforces $p_{m,j} \equiv \bigvee_{t=1}^{j} x_{m, w_t^{(m)}}$ and exact one-to-one matching (AMO) using precisely $2\lvert E \rvert - \lvert M_+ \rvert - \lvert W_+ \rvert$ auxiliary variables. Family 3 enforces exact bidirectional equivalence $\eta_g \leftrightarrow \left(\sum_{e \in E_g^{\mathrm{count}}} x_e \ge \kappa_g\right)$ with:

```math
V_{BT} \le n_g\big(\lceil \log_2 \kappa_g \rceil + 3\big), \qquad
C_{BT} \le 5 n_g \kappa_g + 2 n_g \lceil \log_2 \kappa_g \rceil + 6 n_g
```

---

### Theorem 1 — Linear-Size Equisatisfiability & Optimality Preservation

The WCNF formula composed of Families 1–5 is strictly equisatisfiable with **PN-TSM**, preserves the exact optimal objective $F(\mu^\ast)$, is invariant to tie-breaking at the $\tau$-margin boundary, and uses $\mathcal{O}(\lvert E \rvert)$ total literals for the stability subsystem.

<details>
<summary><strong>Proof of Theorem 1</strong></summary>

By Lemma 1, every assignment satisfying Family 1 corresponds bijectively to a valid matching $\mu$, with $p_{m,j} = 1 \iff m$ is matched to a partner in $\lbrace w_1^{(m)}, \dots, w_j^{(m)} \rbrace$. Consider any edge $e = (m, w) \in E$ and margin $\tau$:

1. **Outside-Option Filtering ($e \notin E^{\tau\text{-blk}}$):** Assume without loss of generality that $U_M(m, w) - \theta_M(m) \le \tau_M(m)$. By Individual Rationality, $u_M(m; \mu) \ge \theta_M(m)$ for every valid matching $\mu$, hence $U_M(m, w) - u_M(m; \mu) \le \tau_M(m)$. Therefore $e$ can never form a $\tau$-margin blocking pair, and omitting it is exact.
2. **Prefix Cutoff & Tie-Breaking ($e \in E^{\tau\text{-blk}}$):** Because $E_m$ is sorted in non-increasing order of $U_M(m, \cdot)$, the set $S_M^\tau(m, w) = \lbrace w' \in E_m : U_M(m, w') \ge U_M(m, w) - \tau_M(m) \rbrace$ is always the contiguous prefix $\lbrace w_1^{(m)}, \dots, w_{k_\tau^\ast(m, w)}^{(m)} \rbrace$. Taking the maximum index includes all equal-utility ties at the threshold, guaranteeing tie-breaking invariance. Consequently, $p_{m, k_\tau^\ast(m, w)} = 0$ iff $m$ is unmatched (where $U_M(m, w) - \theta_M(m) > \tau_M(m)$ since $e \in E^{\tau\text{-blk}}$) or matched to a partner strictly below $U_M(m, w) - \tau_M(m)$.

Combining the symmetric argument for $q_{w, l_\tau^\ast(w, m)}$ with $\eta_g = g_g(\mu)$ (Lemma 1) and guard $\Lambda(e)$ proves exact encoding of both hard and soft stability clauses. $\blacksquare$

</details>

---

### Theorem 2 — Soundness of Conditional DM-Hall Cuts & MUSX Reactivation

Every conditional Hall cut **(4a)** is a logical consequence of Family 1 and sensitive edge gating **(3a)**. In `MUS` mode, relaxing $s_{\mathrm{PeerLock}(g)} = 0$ forces $\tilde{\eta}_g = 1$ via **(6a–6c)**, simultaneously unlocking edge gating, disabling the conditional Hall cut, and reactivating hard stability checks for all $e \in E_g^{\mathrm{sens}}$.

<details>
<summary><strong>Proof of Theorem 2</strong></summary>

When $\eta_g^{\mathrm{eff}} = 0$, edge gating **(3a)** forces $x_e = 0$ for every $e \in E_g^{\mathrm{sens}}$, restricting $\mu$ to a matching in the locked graph $H_g$. Since $(S_g, c_g)$ is a Hall deficiency witness in $H_g$, at most $c_g$ vertices in $S_g$ can be matched simultaneously, so $\sum_{w \in S_g} q_{w, d_w} \le c_g$ and thus $o_{g, c_g+1}^{\mathrm{Hall}} = 0$, satisfying **(4a)**. The reactivation behavior follows directly from the truth table of **(6a–6c)**. $\blacksquare$

</details>

---

## 4. Mapping to Ablation Profiles

| Profile | Stability (Family 2) | Group Trigger (Family 3) | DM-Hall Cuts (Family 4) |
| :--- | :--- | :--- | :--- |
| `A0_Naive_Strat` | Direct / pairwise | Naive cardinality | Disabled |
| `A1_Prefix_Strat` | Prefix-Order ($\mathcal{O}(\lvert E \rvert)$) | Standard cardinality | Disabled |
| `A3_Prefix_BiTot_RC2Opt` | Prefix-Order ($\mathcal{O}(\lvert E \rvert)$) | $\kappa$-Truncated Bidirectional Totalizer | Disabled |
| `A5_Full_DMHall_Capped` | Prefix-Order ($\mathcal{O}(\lvert E \rvert)$) | $\kappa$-Truncated Bidirectional Totalizer | Enabled (capped) |
