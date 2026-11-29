"""細線化した骨組みの、近傍の数え方と階段の掃除。"""
from __future__ import annotations

import numpy as np

# 8 近傍(上から時計回り)のうち、互いにつながった塊の数 = 枝の数
RING = [(0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1)]


def _branch_table() -> np.ndarray:
    adj = [[a != b and max(abs(a[0] - b[0]), abs(a[1] - b[1])) == 1 for b in RING] for a in RING]
    t = np.zeros(256, np.uint8)
    for mk in range(256):
        seen = [False] * 8
        c = 0
        for s in range(8):
            if not (mk >> s) & 1 or seen[s]:
                continue
            c += 1
            st = [s]
            seen[s] = True
            while st:
                u = st.pop()
                for v in range(8):
                    if (mk >> v) & 1 and not seen[v] and adj[u][v]:
                        seen[v] = True
                        st.append(v)
        t[mk] = c
    return t


BRANCH = _branch_table()


def ring_masks(sk: np.ndarray) -> np.ndarray:
    p = np.pad(sk.astype(np.uint8), 1)
    H, W = sk.shape
    m = np.zeros((H, W), np.uint8)
    for bit, (dx, dy) in enumerate(RING):
        m |= p[1 + dy:1 + dy + H, 1 + dx:1 + dx + W] << bit
    return m


def clean_stairs(sk: np.ndarray) -> np.ndarray:
    """細線化のあとに残る、階段の角の余分な画素を落とす。"""
    H, W = sk.shape
    a = sk.astype(np.uint8).ravel().tolist()
    offs = [dy * W + dx for dx, dy in RING]
    for i in np.flatnonzero(sk).tolist():
        if not a[i]:
            continue
        mk = 0
        for bit, o in enumerate(offs):
            if a[i + o]:
                mk |= 1 << bit
        if BRANCH[mk] == 1 and bin(mk).count("1") >= 2:
            n, e, s, w = mk & 1, mk & 4, mk & 16, mk & 64
            if (n and e) or (e and s) or (s and w) or (w and n):
                a[i] = 0
    return np.array(a, np.uint8).reshape(H, W)
