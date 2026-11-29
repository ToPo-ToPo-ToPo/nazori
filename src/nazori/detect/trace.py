"""骨組みを、端点と分かれ目で区切った線の列にたどる。"""
from __future__ import annotations

import math

import cv2
import numpy as np

from nazori.detect.skeleton import BRANCH, ring_masks


def trace_paths(sk: np.ndarray, dist: np.ndarray) -> list[dict]:
    """骨組みを、端点・分かれ目で区切った線の列にして、分かれ目で向きのそろう線をつなぐ。"""
    H, W = sk.shape
    N = W * H
    br_arr = (BRANCH[ring_masks(sk)] * (sk > 0)).astype(np.uint8)
    junc = (br_arr >= 3).astype(np.uint8)
    _, jl = cv2.connectedComponents(junc, connectivity=8)
    cl = (jl.astype(np.int64) - 1).ravel()
    cl[junc.ravel() == 0] = -1
    cl = cl.tolist()
    skl = (sk > 0).ravel().tolist()
    br = br_arr.ravel().tolist()
    distf = dist.ravel()
    D8 = [-W, -W + 1, 1, W + 1, W, W - 1, -1, -W - 1]
    ORD = [D8[k] for k in (0, 2, 4, 6, 1, 3, 5, 7)]  # 上下左右を先に
    used = bytearray(N)
    pairs: set[tuple[int, int]] = set()
    raw: list[list[int]] = []

    def is_node(i: int) -> bool:
        return br[i] != 2

    nodes = [i for i in np.flatnonzero(sk.ravel()).tolist() if br[i] != 2 and br[i] != 0]
    for i in nodes:
        for o in ORD:
            m = i + o
            if not skl[m]:
                continue
            if is_node(m):
                if cl[i] >= 0 and cl[i] == cl[m]:
                    continue
                key = (min(i, m), max(i, m))
                if key not in pairs:
                    pairs.add(key)
                    raw.append([i, m])
                continue
            if used[m]:
                continue
            path = [i, m]
            used[m] = 1
            prev, cur = i, m
            while True:
                nxt = -1
                for o2 in ORD:  # 分かれ目・端点が隣にあればそこで止まる
                    c = cur + o2
                    if c == prev or not skl[c] or not is_node(c):
                        continue
                    if len(path) < 4 and (c == i or (cl[i] >= 0 and cl[c] == cl[i])):
                        continue
                    nxt = c
                    break
                if nxt < 0:
                    for o2 in ORD:
                        c = cur + o2
                        if skl[c] and not is_node(c) and not used[c]:
                            nxt = c
                            break
                if nxt < 0:
                    break
                path.append(nxt)
                if is_node(nxt):
                    break
                used[nxt] = 1
                prev, cur = cur, nxt
            raw.append(path)
    # 端も分かれ目もない輪
    for i in np.flatnonzero(sk.ravel()).tolist():
        if is_node(i) or used[i]:
            continue
        used[i] = 1
        path = [i]
        cur = i
        while True:
            nxt = -1
            for o in ORD:
                c = cur + o
                if skl[c] and not is_node(c) and not used[c]:
                    nxt = c
                    break
            if nxt < 0:
                break
            used[nxt] = 1
            path.append(nxt)
            cur = nxt
        if len(path) > 2 and abs(cur % W - i % W) <= 1 and abs(cur // W - i // W) <= 1:
            path.append(i)
        raw.append(path)

    # ひげ(短い枝)を落とす
    kept = []
    for p in raw:
        if len(p) < 2:
            continue
        a, b = cl[p[0]], cl[p[-1]]
        if (a < 0) != (b < 0):
            j = p[0] if a >= 0 else p[-1]
            if len(p) < max(3, 1.8 * distf[j] + 1):
                continue
        if a >= 0 and a == b and len(p) < max(4, 2.2 * distf[p[0]]):
            continue
        kept.append(p)

    # 分かれ目で、向きのそろう線どうしをつなぐ
    P = [{"px": p, "a": cl[p[0]], "b": cl[p[-1]]} for p in kept]
    by_cl: dict[int, list[int]] = {}
    for idx, p in enumerate(P):
        if p["a"] >= 0:
            by_cl.setdefault(p["a"], []).append(idx * 2)
        if p["b"] >= 0:
            by_cl.setdefault(p["b"], []).append(idx * 2 + 1)

    def out_dir(key: int) -> tuple[float, float]:
        px = P[key >> 1]["px"]
        n = len(px)
        k = min(7, n - 1)
        e, q = (px[-1], px[-1 - k]) if key & 1 else (px[0], px[k])
        dx, dy = e % W - q % W, e // W - q // W
        L = math.hypot(dx, dy) or 1.0
        return dx / L, dy / L

    link: dict[int, int] = {}
    for ends in by_cl.values():
        if len(ends) < 2:
            continue
        thr = -0.35 if len(ends) == 2 else 0.5
        dirs = [out_dir(k) for k in ends]
        cand = []
        for u in range(len(ends)):
            for v in range(u + 1, len(ends)):
                if ends[u] >> 1 == ends[v] >> 1:
                    continue
                sc = -(dirs[u][0] * dirs[v][0] + dirs[u][1] * dirs[v][1])
                if sc > thr:
                    cand.append((sc, ends[u], ends[v]))
        cand.sort(reverse=True)
        for _, ka, kb in cand:
            if ka not in link and kb not in link:
                link[ka] = kb
                link[kb] = ka

    vis = bytearray(len(P))
    out = []

    def extend(start_key: int, fwd: bool) -> list[tuple[int, bool]]:
        seq = []
        k = start_key
        while k in link:
            nk = link[k]
            q = nk >> 1
            if vis[q]:
                break
            vis[q] = 1
            seq.append((q, (nk & 1) == 1 if fwd else (nk & 1) == 0))
            k = nk ^ 1
        return seq

    for p in range(len(P)):
        if vis[p]:
            continue
        vis[p] = 1
        f = extend(p * 2 + 1, True)
        b = extend(p * 2, False)
        parts = list(reversed(b)) + [(p, False)] + f
        px: list[int] = []
        for q, rev in parts:
            seg = P[q]["px"][::-1] if rev else P[q]["px"]
            for t, v in enumerate(seg):
                if t == 0 and px and px[-1] == v:
                    continue
                px.append(v)
        q0, r0 = parts[0]
        q1, r1 = parts[-1]
        start_kind = P[q0]["b"] if r0 else P[q0]["a"]
        end_kind = P[q1]["a"] if r1 else P[q1]["b"]
        ring = len(px) > 2 and px[0] == px[-1]  # 閉じた輪には端がない(端を細くすると、つなぎ目が細る)
        out.append({"px": px, "freeA": start_kind < 0 and not ring, "freeB": end_kind < 0 and not ring})
    return out


def smooth1(arr: np.ndarray, rad: int, fix_ends: bool) -> np.ndarray:
    n = len(arr)
    # 前後 rad 点の平均(端では入る点だけで割る)。短い線でも長さが変わらないように累積和で計算する
    cs = np.concatenate([[0.0], np.cumsum(np.asarray(arr, np.float64))])
    i = np.arange(n)
    lo, hi = np.maximum(0, i - rad), np.minimum(n, i + rad + 1)
    o = (cs[hi] - cs[lo]) / (hi - lo)
    if fix_ends and n:
        o[0], o[-1] = arr[0], arr[-1]
    return o
