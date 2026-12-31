\# Formal Specification \& WCNF Encoding for PN-TSM



> \*\*Problem:\*\* Peer-Norm Constrained Two-Tier $\\tau$-Margin Stable Matching (\*\*PN-TSM\*\*)  

> \*\*Scope:\*\* Exact integer formulation ($Q = 10^4$), $\\mathcal{O}(|E|)$ Prefix-Order encoding, $\\kappa$-Truncated Bidirectional Totalizer, conditional Dulmage–Mendelsohn Hall cuts, and `MUSX` semantic reactivation.



\---



\## 1. Problem Definition \& Exact Integer Domain



\### Definition 1 (PN-TSM Instance)



An instance of \*\*PN-TSM\*\* is defined as the tuple:



$$\\mathcal{I} = \\left(M, W, E, U\_M, U\_W, \\theta\_M, \\theta\_W, \\alpha^{\\text{soft}}, \\alpha^{\\text{hard}}, \\mathcal{G}, \\{(E\_g^{\\text{pio}}, E\_g^{\\text{sens}}, \\kappa\_g)\\}\_{g \\in \\mathcal{G}}, \\mathcal{C}\_{PB}, w, W^{BP}\\right)$$



where $M = \\{1, \\dots, n\_m\\}$ and $W = \\{1, \\dots, n\_w\\}$ are two disjoint sets of agents, and $E \\subseteq M \\times W$ is the set of mutually acceptable pairs with neighborhoods $E\_m = \\{w : (m, w) \\in E\\}$ ($d\_m = |E\_m|$) and $E\_w = \\{m : (m, w) \\in E\\}$ ($d\_w = |E\_w|$).



\### Core Assumptions



\- \*\*Exact Integer Arithmetic (A1):\*\* All utilities $U\_M, U\_W$, reservation thresholds $\\theta\_M, \\theta\_W$, stability margins $\\tau$, and objective weights $w\_e > 0, W\_e^{BP} > 0$ are exact integers ($\\mathbb{Z}$), quantized by scaling with $Q = 10^4$ and rounding. Floating-point comparisons are strictly prohibited inside both the encoder and the independent Zero-SAT verifier.

\- \*\*Individual Rationality (A2):\*\* For all $(m, w) \\in E$, $U\_M(m, w) \\ge \\theta\_M(m)$ and $U\_W(w, m) \\ge \\theta\_W(w)$.

\- \*\*Local Stability Margins:\*\* For each $m \\in M$, let $\\sigma\_m = \\mathrm{SD}(\\{U\_M(m, w) : w \\in E\_m\\})$ (defined as $0$ if $d\_m \\le 1$). The two integer stability margins are:



$$\\tau\_M^{\\text{soft}}(m) = \\lfloor \\alpha^{\\text{soft}} \\sigma\_m \\rfloor \\;\\le\\; \\tau\_M^{\\text{hard}}(m) = \\lfloor \\alpha^{\\text{hard}} \\sigma\_m \\rfloor$$



and symmetrically $\\tau\_W^{\\text{soft}}(w) \\le \\tau\_W^{\\text{hard}}(w)$ for $w \\in W$.



\### Endogenous Admissibility \& $\\tau$-Margin Blocking Pairs



The sensitive edge sets $\\{E\_g^{\\text{sens}}\\}\_{g \\in \\mathcal{G}}$ are pairwise disjoint. Let $E^{\\text{core}} = E \\setminus \\bigcup\_{g \\in \\mathcal{G}} E\_g^{\\text{sens}}$ and define the group map $\\gamma(e) = g$ if $e \\in E\_g^{\\text{sens}}$, else $\\gamma(e) = \\perp$. The trigger counting set is defined as:



\- \*\*Variant A:\*\* $E\_g^{\\text{count}} = E\_g^{\\text{pio}}$

\- \*\*Variant B:\*\* $E\_g^{\\text{count}} = E\_g^{\\text{pio}} \\cup E\_g^{\\text{sens}}$



For a matching $\\mu \\subseteq E$, the endogenous group indicator and admissible edge set are:



$$g\_g(\\mu) = \\mathbb{I}\\!\\left(\\sum\_{e \\in E\_g^{\\text{count}}} \\mathbb{I}(e \\in \\mu) \\ge \\kappa\_g\\right), \\qquad E\_{\\text{adm}}(\\mu) = E^{\\text{core}} \\cup \\bigcup\_{g : g\_g(\\mu) = 1} E\_g^{\\text{sens}}.$$



Let $u\_M(m; \\mu) = U\_M(m, \\mu(m))$ if $m$ is matched under $\\mu$, and $u\_M(m; \\mu) = \\theta\_M(m)$ otherwise (symmetrically $u\_W(w; \\mu)$). An edge $e = (m, w) \\in E\_{\\text{adm}}(\\mu) \\setminus \\mu$ is a \*\*$\\tau$-margin blocking pair\*\* of $\\mu$ if and only if:



$$U\_M(m, w) - u\_M(m; \\mu) > \\tau\_M(m) \\;\\land\\; U\_W(w, m) - u\_W(w; \\mu) > \\tau\_W(w).$$



\### Feasibility \& Objective



A matching $\\mu \\subseteq E$ is feasible ($\\mu \\in \\mathcal{F}(\\mathcal{I})$) if it satisfies:



1\. \*\*(C1) One-to-One Matching:\*\* Every agent is matched to at most one partner.

2\. \*\*(C2) Endogenous Admissibility:\*\* $\\mu \\subseteq E\_{\\text{adm}}(\\mu)$.

3\. \*\*(C3) Hard Stability:\*\* $BP\_{\\tau^{\\text{hard}}}(\\mu) = \\emptyset$.

4\. \*\*(C4) Global Pseudo-Boolean Constraints:\*\* $\\sum\_{e \\in \\mu} a\_{c, e} \\le b\_c$ for all $c \\in \\mathcal{C}\_{PB}$.



In optimization mode (\*\*OPT\*\*), the objective is to maximize:



$$F(\\mu) = \\sum\_{e \\in \\mu} w\_e - \\sum\_{e \\in BP\_{\\tau^{\\text{soft}}}(\\mu)} W\_e^{BP}.$$



\---



\## 2. Six WCNF Clause Families



For each $m \\in M$, sort $E\_m = (w\_1^{(m)}, \\dots, w\_{d\_m}^{(m)})$ in non-increasing order of $U\_M(m, \\cdot)$ (breaking ties by ascending index $w$). Symmetrically sort $E\_w = (m\_1^{(w)}, \\dots, m\_{d\_w}^{(w)})$ by $U\_W(w, \\cdot)$.



\### Boolean Decision Variables



| Variable / Literal | Domain | Semantics in WCNF |

| :--- | :--- | :--- |

| $x\_e$ | $e = (m, w) \\in E$ | $x\_e = 1 \\iff e \\in \\mu$ |

| $p\_{m,j},\\; q\_{w,l}$ | $j \\in \\{2 \\dots d\_m\\},\\; l \\in \\{2 \\dots d\_w\\}$ | Prefix order $p\_{m,j} \\equiv \\bigvee\_{t=1}^{j} x\_{m, w\_t^{(m)}}$ with $p\_{m,1} \\equiv x\_{m, w\_1^{(m)}}$ (symmetrically $q\_{w,l}$) |

| $z\_e$ | $e \\in E^{\\tau^{\\text{soft}}\\text{-blk}}$ | Soft $\\tau$-margin blocking-pair indicator (`OPT` mode only) |

| $\\eta\_g$ | $g \\in \\mathcal{G}$ | Endogenous peer-norm activation: $\\eta\_g \\leftrightarrow \\left(\\sum\_{e \\in E\_g^{\\text{count}}} x\_e \\ge \\kappa\_g\\right)$ |

| $\\tilde{\\eta}\_g$ | $g \\in \\mathcal{G}$ | Semantic reactivation variable (`MUS` mode): $\\tilde{\\eta}\_g \\leftrightarrow (\\eta\_g \\lor \\neg s\_{\\text{PeerLock}(g)})$ |

| $s\_h$ | $h \\in \\mathcal{H}$ | Assumption selector literal for `MUSX` explanation groups |



\---



\### 2.1 Family 1: Prefix-Order \& Free At-Most-One (Hard)



For each $m \\in M$ with $d\_m \\ge 1$, identify $p\_{m,1} \\equiv x\_{m, w\_1^{(m)}}$. For each $j \\in \\{2, \\dots, d\_m\\}$ (and symmetrically for $q\_{w,l}$ of $w \\in W$):



$$(\\neg x\_{m, w\_j^{(m)}} \\lor p\_{m,j}), \\qquad (\\neg p\_{m, j-1} \\lor p\_{m,j}),$$



$$(\\neg p\_{m,j} \\lor p\_{m, j-1} \\lor x\_{m, w\_j^{(m)}}), \\qquad (\\neg x\_{m, w\_j^{(m)}} \\lor \\neg p\_{m, j-1}).$$



\---



\### 2.2 Family 2: Two-Tier $\\tau$-Margin Stability with Outside-Option Guard (Hard)



Blocking-pair candidates are strictly filtered by the \*\*Outside-Option Guard\*\*:



$$E^{\\tau\\text{-blk}} = \\left\\{(m, w) \\in E : U\_M(m, w) - \\theta\_M(m) > \\tau\_M(m) \\;\\land\\; U\_W(w, m) - \\theta\_W(w) > \\tau\_W(w)\\right\\}.$$



For each candidate $(m, w) \\in E^{\\tau\\text{-blk}}$, the prefix cutoff index (computed via binary search with $\\ge$) is:



$$k\_\\tau^\*(m, w) = \\max\\left\\{j \\in \\{1 \\dots d\_m\\} : U\_M(m, w\_j^{(m)}) \\ge U\_M(m, w) - \\tau\_M(m)\\right\\},$$



and symmetrically $l\_\\tau^\*(w, m)$. Define the conditional guard $\\Lambda(e) = (\\neg \\eta\_{\\gamma(e)}^{\\text{eff}})$ if $\\gamma(e) \\in \\mathcal{G}$, else $\\Lambda(e) = \\emptyset$, where $\\eta\_g^{\\text{eff}} = \\eta\_g$ in `DEC`/`OPT` modes and $\\eta\_g^{\\text{eff}} = \\tilde{\\eta}\_g$ in `MUS` mode:



$$\\forall e = (m, w) \\in E^{\\tau^{\\text{hard}}\\text{-blk}}:\\quad \\left(\\Lambda(e) \\lor p\_{m, k\_{\\tau^{\\text{hard}}}^\*(m, w)} \\lor q\_{w, l\_{\\tau^{\\text{hard}}}^\*(w, m)}\\right),$$



$$\\forall e = (m, w) \\in E^{\\tau^{\\text{soft}}\\text{-blk}}:\\quad \\left(\\Lambda(e) \\lor p\_{m, k\_{\\tau^{\\text{soft}}}^\*(m, w)} \\lor q\_{w, l\_{\\tau^{\\text{soft}}}^\*(w, m)} \\lor z\_e\\right).$$



In `MUS` mode, the soft stability clause is omitted and the selector literal $\\neg s\_{\\text{HardStab}(m)}$ is appended to the hard stability clause.



\---



\### 2.3 Family 3: Bidirectional Quantification of Endogenous Norms ($\\kappa$-Truncated Bidirectional Totalizer)



Sensitive edge gating:



$$\\forall e \\in E\_g^{\\text{sens}}:\\quad (\\neg x\_e \\lor \\eta\_g^{\\text{eff}}).$$



For each group $g \\in \\mathcal{G}$ with $n\_g = |E\_g^{\\text{count}}|$:



\- \*\*Boundary cases:\*\*

&#x20; - $\\kappa\_g = 0 \\implies (\\eta\_g)$

&#x20; - $\\kappa\_g > n\_g \\implies (\\neg \\eta\_g)$

&#x20; - $n\_g = \\kappa\_g = 1 \\implies (\\neg \\eta\_g \\lor x\_{e\_1}),\\; (\\eta\_g \\lor \\neg x\_{e\_1})$

\- \*\*General case ($1 \\le \\kappa\_g \\le n\_g$, $n\_g \\ge 2$):\*\* Construct a balanced binary tree ($\\kappa$-Truncated Bidirectional Totalizer) splitting at $\\lfloor n\_u / 2 \\rfloor$. At each internal node merging output vectors $A\[1..p]$ and $B\[1..q]$ into $S\[1..m\_u]$ with $m\_u = \\min(p + q, \\kappa\_g)$:



$$\\text{(Up)}:\\quad (\\neg A\[a] \\lor \\neg B\[b] \\lor S\[a+b]) \\qquad \\forall a \\in \\{0..p\\},\\; b \\in \\{0..q\\},\\; 1 \\le a+b \\le m\_u,$$



$$\\text{(Down)}:\\quad (A\[a+1] \\lor B\[b+1] \\lor \\neg S\[a+b+1]) \\qquad \\forall a \\in \\{0..p\\},\\; b \\in \\{0..q\\},\\; 1 \\le a+b+1 \\le m\_u,$$



omitting sentinel boundary literals $\\neg A\[0], \\neg B\[0], A\[p+1], B\[q+1]$. At the root $r\_g$, bind bidirectional equivalence:



$$(\\neg \\eta\_g \\lor o\_{r\_g, \\kappa\_g}^{(g)}), \\qquad (\\eta\_g \\lor \\neg o\_{r\_g, \\kappa\_g}^{(g)}).$$



This bidirectional binding prevents the solver from falsely setting $\\eta\_g = 0$ when $\\sum\_{e \\in E\_g^{\\text{count}}} x\_e \\ge \\kappa\_g$ to suppress blocking-pair clauses on $E\_g^{\\text{sens}}$.



\---



\### 2.4 Family 4: Conditional Dulmage–Mendelsohn Hall Cuts \& PB Constraints



For each $g \\in \\mathcal{G}$ with $E\_g^{\\text{sens}} \\ne \\emptyset$, consider the locked graph $H\_g = (M, W, E \\setminus E\_g^{\\text{sens}})$. Run Hopcroft–Karp to obtain a maximum matching $\\mu\_g^{\\max}$, then run alternating-path BFS from the unmatched vertex set $W\_{\\text{free}}$ (and symmetrically $M\_{\\text{free}}$) to extract a canonical Hall deficiency witness $(S\_g, c\_g)$ satisfying $|S\_g| - c\_g = |W\_{\\text{free}}| > 0$.



Define the matched-indicator literal set $L\_g^{\\text{Hall}} = \\{q\_{w, d\_w} : w \\in S\_g \\land d\_w \\ge 1\\}$. Whenever $|L\_g^{\\text{Hall}}| > c\_g$, build an upward totalizer truncated at $c\_g + 1$ with output $o\_{g, c\_g + 1}^{\\text{Hall}}$ and emit the hard conditional cut:



$$(\\eta\_g^{\\text{eff}} \\lor \\neg o\_{g, c\_g + 1}^{\\text{Hall}}).$$



Global constraints $\\mathcal{C}\_{PB}$ normalize negative coefficients via $x\_e = 1 - \\neg x\_e$ and are adaptively encoded via `totalizer`/`binmerge` when $m\_{PB} \\cdot B \\le 2500$, falling back to `adder` otherwise.



\---



\### 2.5 Families 5 \& 6: MaxSAT Objective \& `MUSX` Diagnosis



\- \*\*Optimization Mode (`OPT`):\*\*



$$\\forall e \\in E:\\; \\mathrm{Soft}((x\_e),\\, w\_e), \\qquad \\forall e \\in E^{\\tau^{\\text{soft}}\\text{-blk}}:\\; \\mathrm{Soft}((\\neg z\_e),\\, W\_e^{BP}).$$



\- \*\*Diagnosis Mode (`MUS`):\*\* Retain Family 1, the Bidirectional Totalizer, and the three Tseitin semantic reactivation clauses for $\\tilde{\\eta}\_g \\leftrightarrow (\\eta\_g \\lor \\neg s\_{\\text{PeerLock}(g)})$ in the hard background $\\mathcal{B}$:



$$(\\neg \\eta\_g \\lor \\tilde{\\eta}\_g), \\qquad (s\_{\\text{PeerLock}(g)} \\lor \\tilde{\\eta}\_g), \\qquad (\\neg \\tilde{\\eta}\_g \\lor \\eta\_g \\lor \\neg s\_{\\text{PeerLock}(g)}).$$



For each explanation group $h \\in \\mathcal{H} = \\{\\text{HardStab}(m),\\; \\text{PeerLock}(g),\\; \\text{PBPolicy}(c)\\}$, add $\\mathrm{Soft}((s\_h), 1)$ and extract a Minimal Unsatisfiable Subset via `MUSX` backed by `CaDiCaL 195`.



\---



\## 3. Formal Soundness \& Complexity Guarantees



\### Lemma 1 (Prefix-Order \& Bidirectional Totalizer Exactness)



Family 1 enforces $p\_{m,j} \\equiv \\bigvee\_{t=1}^{j} x\_{m, w\_t^{(m)}}$ and exact one-to-one matching (AMO) using precisely $2|E| - |M\_+| - |W\_+|$ auxiliary variables. Family 3 enforces exact bidirectional equivalence $\\eta\_g \\leftrightarrow \\left(\\sum\_{e \\in E\_g^{\\text{count}}} x\_e \\ge \\kappa\_g\\right)$ with:



$$V\_{BT} \\le n\_g(\\lceil \\log\_2 \\kappa\_g \\rceil + 3), \\qquad C\_{BT} \\le 5 n\_g \\kappa\_g + 2 n\_g \\lceil \\log\_2 \\kappa\_g \\rceil + 6 n\_g.$$



\---



\### Theorem 1 ($\\mathcal{O}(|E|)$ Equisatisfiability \& Optimality Preservation)



The WCNF formula composed of Families 1–5 is strictly equisatisfiable with \*\*PN-TSM\*\*, preserves the exact optimal value $F(\\mu^\*)$, is invariant to tie-breaking at the $\\tau$-margin boundary, and requires $\\mathcal{O}(|E|)$ total literals for the stability subsystem.



\*\*Proof.\*\* By Lemma 1, every assignment satisfying Family 1 corresponds bijectively to a valid matching $\\mu$, with $p\_{m,j} = 1 \\iff m$ is matched to a partner in $\\{w\_1^{(m)}, \\dots, w\_j^{(m)}\\}$. Consider any edge $e = (m, w) \\in E$ and margin $\\tau$:



1\. If $e \\notin E^{\\tau\\text{-blk}}$, assume without loss of generality that $U\_M(m, w) - \\theta\_M(m) \\le \\tau\_M(m)$. By Assumption (A2), $u\_M(m; \\mu) \\ge \\theta\_M(m)$ for every matching $\\mu$, hence $U\_M(m, w) - u\_M(m; \\mu) \\le \\tau\_M(m)$. Thus $e$ can never form a $\\tau$-margin blocking pair, and omitting it is exact.

2\. If $e \\in E^{\\tau\\text{-blk}}$, because $E\_m$ is sorted in non-increasing order of utility, the set $S\_M^\\tau(m, w) = \\{w' \\in E\_m : U\_M(m, w') \\ge U\_M(m, w) - \\tau\_M(m)\\}$ is always the contiguous prefix $\\{w\_1^{(m)}, \\dots, w\_{k\_\\tau^\*(m, w)}^{(m)}\\}$. Taking the maximum index includes all equal-utility ties at the boundary, ensuring tie-breaking invariance. Consequently, $p\_{m, k\_\\tau^\*(m, w)} = 0$ if and only if $m$ is unmatched (where $U\_M(m, w) - \\theta\_M(m) > \\tau\_M(m)$ since $e \\in E^{\\tau\\text{-blk}}$) or matched to a partner with utility strictly below $U\_M(m, w) - \\tau\_M(m)$. Combining the symmetric argument for $q\_{w, l\_\\tau^\*(w, m)}$ with $\\eta\_g = g\_g(\\mu)$ (Lemma 1) and the guard $\\Lambda(e)$ establishes exact encoding of both hard and soft stability clauses. $\\blacksquare$



\---



\### Theorem 2 (Soundness of Conditional DM-Hall Cuts \& `MUSX` Reactivation)



Every conditional Hall cut $(\\eta\_g^{\\text{eff}} \\lor \\neg o\_{g, c\_g+1}^{\\text{Hall}})$ is a logical consequence of Family 1 and edge gating $(\\neg x\_e \\lor \\eta\_g^{\\text{eff}})$. In `MUS` mode, setting $s\_{\\text{PeerLock}(g)} = 0$ forces $\\tilde{\\eta}\_g = 1$ via the Tseitin reactivation clauses, simultaneously unlocking edge gating, disabling the conditional Hall cut, and reactivating hard stability checks for all $e \\in E\_g^{\\text{sens}}$.



\*\*Proof.\*\* When $\\eta\_g^{\\text{eff}} = 0$, gating forces $x\_e = 0$ for every $e \\in E\_g^{\\text{sens}}$, restricting $\\mu$ to a matching in the locked graph $H\_g$. Since $(S\_g, c\_g)$ is a Hall deficiency witness in $H\_g$, at most $c\_g$ vertices in $S\_g$ can be matched simultaneously, so $\\sum\_{w \\in S\_g} q\_{w, d\_w} \\le c\_g$ and hence $o\_{g, c\_g+1}^{\\text{Hall}} = 0$, satisfying the cut. The reactivation behavior follows directly from the truth table of the three Tseitin clauses. $\\blacksquare$



\---



\## 4. Mapping to Benchmark Ablation Profiles



| Profile | Stability Encoding (Family 2) | Group Trigger Encoding (Family 3) | Conditional DM-Hall Cuts (Family 4) |

| :--- | :--- | :--- | :--- |

| `A0\_Naive\_Strat` | Direct / pairwise | Naive cardinality | Disabled |

| `A1\_Prefix\_Strat` | Prefix-Order ($\\mathcal{O}(\\lvert E \\rvert)$) | Standard cardinality | Disabled |

| `A3\_Prefix\_BiTot\_RC2Opt` | Prefix-Order ($\\mathcal{O}(\\lvert E \\rvert)$) | $\\kappa$-Truncated Bidirectional Totalizer | Disabled |

| `A5\_Full\_DMHall\_Capped` | Prefix-Order ($\\mathcal{O}(\\lvert E \\rvert)$) | $\\kappa$-Truncated Bidirectional Totalizer | Enabled (capped) |

