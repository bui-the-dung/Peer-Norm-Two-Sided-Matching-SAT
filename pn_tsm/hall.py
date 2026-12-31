"""Conditional Dulmage-Mendelsohn Hall cut extractor (Hopcroft-Karp + alternating BFS)."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Iterable, Literal, Sequence

from .model import Edge


@dataclass(frozen=True)
class HallCut:
    """Canonical Hall-deficient set (S_g, c_g) with |S_g| - c_g = deficiency > 0."""

    side: Literal["M", "W"]
    deficient_set: frozenset[int]
    neighbors: frozenset[int]
    cap: int
    deficiency: int


def hopcroft_karp(
    M: Sequence[int],
    W: Sequence[int],
    edges: Iterable[Edge],
) -> tuple[dict[int, int], dict[int, int]]:
    """Compute a maximum-cardinality bipartite matching using Hopcroft-Karp.

    Returns (match_M, match_W) dictionaries containing only matched vertices.
    """
    m_set = set(M)
    w_set = set(W)
    adj_m: dict[int, list[int]] = {m: [] for m in M}
    for m, w in edges:
        if m in m_set and w in w_set:
            adj_m[m].append(w)

    match_m: dict[int, int] = {}
    match_w: dict[int, int] = {}
    dist: dict[int, int] = {}
    inf = 10**9

    def bfs() -> bool:
        queue: deque[int] = deque()
        for m in M:
            if m not in match_m:
                dist[m] = 0
                queue.append(m)
            else:
                dist[m] = inf
        found_aug = False
        while queue:
            m = queue.popleft()
            dm = dist[m]
            for w in adj_m[m]:
                if w not in match_w:
                    found_aug = True
                else:
                    m2 = match_w[w]
                    if dist[m2] == inf:
                        dist[m2] = dm + 1
                        queue.append(m2)
        return found_aug

    def dfs(m: int) -> bool:
        dm = dist[m]
        for w in adj_m[m]:
            if w not in match_w:
                match_m[m] = w
                match_w[w] = m
                return True
            m2 = match_w[w]
            if dist[m2] == dm + 1 and dfs(m2):
                match_m[m] = w
                match_w[w] = m
                return True
        dist[m] = inf
        return False

    while bfs():
        for m in M:
            if m not in match_m:
                dfs(m)

    return match_m, match_w


def extract_dm_hall_cuts(
    M: Sequence[int],
    W: Sequence[int],
    locked_edges: Iterable[Edge],
) -> tuple[HallCut | None, HallCut | None]:
    """Extract canonical Dulmage-Mendelsohn Hall-deficient cuts on H_g = (M, W, locked_edges).

    Returns (w_cut, m_cut) where:
    - w_cut starts alternating BFS from unmatched W_free, yielding S_g subseteq W with
      |S_g| - |N_{H_g}(S_g)| = |W_free| > 0.
    - m_cut starts alternating BFS from unmatched M_free, yielding S_g subseteq M with
      |S_g| - |N_{H_g}(S_g)| = |M_free| > 0.
    """
    m_set = set(M)
    w_set = set(W)
    edge_list = [(m, w) for m, w in locked_edges if m in m_set and w in w_set]
    adj_m: dict[int, list[int]] = {m: [] for m in M}
    adj_w: dict[int, list[int]] = {w: [] for w in W}
    for m, w in edge_list:
        adj_m[m].append(w)
        adj_w[w].append(m)

    match_m, match_w = hopcroft_karp(M, W, edge_list)

    # W-side canonical deficient set via alternating BFS from W_free
    w_cut: HallCut | None = None
    w_free = [w for w in W if w not in match_w]
    if w_free:
        s_w: set[int] = set(w_free)
        t_m: set[int] = set()
        q: deque[int] = deque(w_free)
        while q:
            w = q.popleft()
            for m in adj_w[w]:
                if m not in t_m:
                    t_m.add(m)
                    w2 = match_m.get(m)
                    if w2 is not None and w2 not in s_w:
                        s_w.add(w2)
                        q.append(w2)
        cap = len(t_m)
        deficiency = len(s_w) - cap
        assert deficiency == len(w_free), (
            f"DM W-side invariant violated: |S_W|={len(s_w)}, |T_M|={cap}, |W_free|={len(w_free)}"
        )
        w_cut = HallCut(
            side="W",
            deficient_set=frozenset(s_w),
            neighbors=frozenset(t_m),
            cap=cap,
            deficiency=deficiency,
        )

    # M-side canonical deficient set via alternating BFS from M_free
    m_cut: HallCut | None = None
    m_free = [m for m in M if m not in match_m]
    if m_free:
        s_m: set[int] = set(m_free)
        t_w: set[int] = set()
        q = deque(m_free)
        while q:
            m = q.popleft()
            for w in adj_m[m]:
                if w not in t_w:
                    t_w.add(w)
                    m2 = match_w.get(w)
                    if m2 is not None and m2 not in s_m:
                        s_m.add(m2)
                        q.append(m2)
        cap = len(t_w)
        deficiency = len(s_m) - cap
        assert deficiency == len(m_free), (
            f"DM M-side invariant violated: |S_M|={len(s_m)}, |T_W|={cap}, |M_free|={len(m_free)}"
        )
        m_cut = HallCut(
            side="M",
            deficient_set=frozenset(s_m),
            neighbors=frozenset(t_w),
            cap=cap,
            deficiency=deficiency,
        )

    return w_cut, m_cut
