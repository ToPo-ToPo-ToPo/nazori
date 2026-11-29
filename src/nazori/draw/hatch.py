"""往復の線で塗り足し、塊を形どおりに塗りつぶす。"""
from __future__ import annotations

import math

import cv2
import numpy as np

from nazori.draw.lines import coverage, order_strokes, widen_to_cover
from nazori.model import FILL_RATE, BetaFill, Stroke


def plan_hatches(ink: np.ndarray, strokes: list[Stroke], dist: np.ndarray, src: np.ndarray,
                 max_width: float = 7) -> list[Stroke]:
    H, W = ink.shape
    N = W * H
    cov = coverage(strokes, W, H)
    res = ink & (cov < 110)
    # 1) 線の縁の取り残しは、線を少し太くして覆う
    if widen_to_cover(strokes, res, max_width * 1.3, dist):
        cov = coverage(strokes, W, H)
        res = ink & (cov < 110)
    res = res.astype(np.uint8)
    # 2) それでも残った細い筋(幅 3px ほどまで)は、縁のにじみなので塗り足さない
    rdist = cv2.distanceTransform(res, cv2.DIST_L2, 3)

    n, lab, stats, _ = cv2.connectedComponentsWithStats(res, connectivity=8)
    min_area = max(8, round(N / 30000))
    hw = max(2, min(5, round(max(W, H) / 190)))
    sp = hw * 0.72
    out: list[Stroke] = []
    for cid in range(1, n):
        x0, y0, bw, bh, area = stats[cid]
        if area < min_area:
            continue
        sub = lab[y0:y0 + bh, x0:x0 + bw] == cid
        if rdist[y0:y0 + bh, x0:x0 + bw][sub].max() < 1.6:
            continue
        yy, xx = np.nonzero(sub)
        xx = xx + x0
        yy = yy + y0
        mx, my = xx.mean(), yy.mean()
        dx, dy = xx - mx, yy - my
        ang = 0.5 * math.atan2(2 * (dx * dy).sum(), (dx * dx).sum() - (dy * dy).sum())  # 形の長い向き
        ca, sa = math.cos(ang), math.sin(ang)
        # 色は暗い方の半分から取る(縁の画素は背景と混ざって薄い)
        cols = src[yy, xx].astype(np.float64)
        lum = cols @ np.array([0.299, 0.587, 0.114])
        col = cols[lum <= np.median(lum)].mean(0)
        color = tuple(int(round(v)) for v in col)
        X, Y = xx + 0.5, yy + 0.5
        U, V = X * ca + Y * sa, -X * sa + Y * ca
        umin, umax, vmin, vmax = U.min(), U.max(), V.min(), V.max()
        nb = max(1, math.ceil((vmax - vmin) / sp))
        us = np.arange(umin - 1, umax + 1.0001, 0.5)
        bands = []
        for k in range(nb):
            v = vmin + (vmax - vmin) * (k + 0.5) / nb
            x = np.floor(us * ca - v * sa).astype(int)
            y = np.floor(us * sa + v * ca).astype(int)
            ok = (x >= 0) & (y >= 0) & (x < W) & (y < H)
            inside = np.zeros(len(us), bool)
            inside[ok] = lab[y[ok], x[ok]] == cid
            idx = np.flatnonzero(inside)
            runs = []
            if idx.size:
                cuts = np.flatnonzero(np.diff(idx) > 4) + 1  # 1.5px までのすき間はつなぐ
                for seg in np.split(idx, cuts):
                    a, z = us[seg[0]], us[seg[-1]]
                    L = z - a
                    sh = hw * 0.35 if L > hw else L / 2 - 0.01
                    runs.append({"u0": a + sh, "u1": z - sh, "v": v, "used": False})
            bands.append(runs)
        chains = []
        for k, runs in enumerate(bands):  # 往復の線(ぼうすとろふぇどん)にまとめる
            for run in runs:
                if run["used"]:
                    continue
                run["used"] = True
                pts = []
                fwd, cur, kk = True, run, k
                while True:
                    a, z = (cur["u0"], cur["u1"]) if fwd else (cur["u1"], cur["u0"])
                    pts += [(a, cur["v"]), (z, cur["v"])]
                    if kk + 1 >= len(bands):
                        break
                    nx = next((c for c in bands[kk + 1] if not c["used"] and
                               max(c["u0"], cur["u0"]) < min(c["u1"], cur["u1"]) + hw), None)
                    if nx is None:
                        break
                    nx["used"] = True
                    cur, kk, fwd = nx, kk + 1, not fwd
                chains.append(pts)
        if not chains:
            u, v = mx * ca + my * sa, -mx * sa + my * ca
            chains.append([(u, v), (u + 0.01, v)])
        for pts in chains:
            xs: list[float] = []
            ys: list[float] = []
            for t, (u, v) in enumerate(pts):
                x, y = u * ca - v * sa, u * sa + v * ca
                if t > 0:  # ペン先がなめらかに進むように細かく分ける
                    px0, py0 = xs[-1], ys[-1]
                    m = max(1, int(math.hypot(x - px0, y - py0) // 2))
                    for j in range(1, m):
                        xs.append(px0 + (x - px0) * j / m)
                        ys.append(py0 + (y - py0) * j / m)
                xs.append(x)
                ys.append(y)
            xa, ya = np.array(xs), np.array(ys)
            length = float(np.hypot(np.diff(xa), np.diff(ya)).sum())
            out.append(Stroke(xa, ya, np.full(len(xa), float(hw)), color, 1, length))
    return out


def plan_beta(hatches: list[Stroke], solid: np.ndarray, src: np.ndarray) -> list:
    """ベタの手順: 塊ごとに、往復の線で塗り足してから、形どおりに塗りつぶす。"""
    H, W = solid.shape
    for h in hatches:
        h.layer = "beta"
    n, lab, stats, cent = cv2.connectedComponentsWithStats(solid.astype(np.uint8), connectivity=8)
    if n <= 1:
        return order_strokes(hatches, 0)
    flat = src.reshape(-1, 3).astype(np.float64)
    labf = lab.ravel()
    groups: dict[int, list[Stroke]] = {k: [] for k in range(1, n)}
    rest: list[Stroke] = []
    for h in hatches:  # 往復の線を、その真ん中がある塊に振り分ける
        m = h.n // 2
        x, y = int(min(W - 1, max(0, h.xs[m]))), int(min(H - 1, max(0, h.ys[m])))
        k = lab[y, x]
        (groups[k] if k > 0 else rest).append(h)
    out: list = []
    min_area = max(12, round(W * H / 20000))
    order_k = sorted(range(1, n), key=lambda k: (cent[k][1] // 64, cent[k][0]))  # 上から順に
    for k in order_k:
        out += order_strokes(groups[k], 0)
        if stats[k, cv2.CC_STAT_AREA] < min_area:
            continue
        pix = np.flatnonzero(labf == k)
        cols = flat[pix]
        lum = cols @ np.array([0.299, 0.587, 0.114])
        col = tuple(int(round(v)) for v in cols[lum <= np.median(lum)].mean(0))  # 暗い方の半分の色
        out.append(BetaFill(pix, col, (float(cent[k][0]), float(cent[k][1])), len(pix) / FILL_RATE / 3))
    return out + order_strokes(rest, 0)
