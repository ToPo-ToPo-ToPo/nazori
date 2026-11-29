"""色ごとの領域に分けてバケツで塗る。"""
from __future__ import annotations

import cv2
import numpy as np

from nazori.layers.select import Context
from nazori.model import Params, Patch, Region


def plan_fills(ink: np.ndarray, src: np.ndarray, p: Params, solid: np.ndarray | None = None,
               ignore_brightness: bool = False, brightness_weight: float = 0.25):
    """バケツ塗りの計画。返す details は、線で囲まれていて残した小さな島。

    ignore_brightness なら、色を比べるときに明るさをほとんど無視する(同じパーツの明るい所と影を
    一つの色にまとめ、その色はパーツの明るい側から取る)。影は別のレイヤーで重ねる使い方のため。
    """
    H, W = ink.shape
    N = W * H
    if solid is None:
        solid = np.zeros_like(ink)
    # ベタはそれ自体を塗りの領域にする(線の下の隙間から下の色が見えないように、境目も元の絵どおりに)
    nonink = (~ink | solid).ravel()
    # 黒にはさまれた細い白(黒猫の白いひげなど)は、多数決のならしで消さない
    if p.keep_details:
        ink_around = cv2.boxFilter(ink.astype(np.float32), -1, (3, 3), normalize=False, borderType=cv2.BORDER_CONSTANT)
        holes = ~ink & (ink_around >= 5)
    else:
        holes = np.zeros_like(ink)
    flat = src.reshape(-1, 3).astype(np.float32)
    if not nonink.any():
        return [], np.zeros(0, np.int64), [], [], np.zeros_like(ink)
    # 色の重み 2:4:3 のもとでの k 平均
    wt = np.sqrt(np.array([2, 4, 3], np.float32))
    if ignore_brightness:  # Lab の明るさ L の重みを小さくして、色合い(a, b)で比べる
        lab_all = cv2.cvtColor((flat / 255).reshape(-1, 1, 3), cv2.COLOR_RGB2Lab).reshape(-1, 3)
        feat_all = lab_all * np.array([brightness_weight, 1.0, 1.0], np.float32)
    else:
        feat_all = flat * wt
    pix = feat_all[nonink]
    step = max(1, len(pix) // 24000)
    samp = np.ascontiguousarray(pix[::step])
    K = int(min(p.colors, len(samp)))
    cv2.setRNGSeed(7)
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.2)
    _, _, centers = cv2.kmeans(samp, K, None, crit, 2, cv2.KMEANS_PP_CENTERS)
    # 全画素を一番近い色へ(分けて計算してメモリを抑える)
    q = np.full(N, -1, np.int32)
    idx = np.flatnonzero(nonink)
    for s0 in range(0, len(idx), 200000):
        chunk = feat_all[idx[s0:s0 + 200000]]
        d = ((chunk[:, None, :] - centers[None, :, :]) ** 2).sum(-1)
        q[idx[s0:s0 + 200000]] = d.argmin(1)
    # 3x3 の多数決でざらつきを取る
    q2 = q.reshape(H, W)
    for _ in range(2):
        counts = np.stack([cv2.boxFilter((q2 == c).astype(np.float32), -1, (3, 3), normalize=False,
                                         borderType=cv2.BORDER_CONSTANT) for c in range(K)])
        best = counts.argmax(0).astype(np.int32)
        q2 = np.where((q2 >= 0) & ~holes, best, q2)  # ベタの中の細い白(ひげ)は多数決で消さない
    q = q2.ravel()
    # 同じ色のつながりを領域に(4 近傍)。小さい所はいったん外す
    min_region = max(4, round(N * p.merge / 60000))
    lab = np.full(N, -1, np.int64)
    reg_ci: list[int] = []
    details = np.zeros(N, bool)
    # ベタと線でない所は別々に領域にする(同じ暗い色でも、線の境目をまたいでつながらないように)
    for c, part in [(c, part) for c in range(K) for part in (solid, ~solid)]:
        m = ((q2 == c) & part).astype(np.uint8)
        if not m.any():
            continue
        n, l, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=4)
        big = np.flatnonzero(stats[1:, cv2.CC_STAT_AREA] >= min_region) + 1
        if big.size == 0:
            continue
        remap = np.full(n, -1, np.int64)
        remap[big] = np.arange(len(reg_ci), len(reg_ci) + len(big))
        lf = remap[l.ravel()]
        sel = lf >= 0
        lab[sel] = lf[sel]
        reg_ci += [c] * len(big)
    # 線で囲まれた小さな島(黒猫の目・黒の中の白いひげ・目の光)は、色ごとに見ると小さすぎて
    # 全部消えてしまう。そうなった島は、島の中で一番多い色の一つの領域として残す。
    # 残さないと、線の向こうの領域(黒猫なら黒)に飲み込まれる。
    if p.keep_details:
        isl_n, isl = cv2.connectedComponents((~ink).astype(np.uint8), connectivity=4)
        isl = isl.ravel()
        isl_area = np.bincount(isl, minlength=isl_n)
        has_label = np.bincount(isl[lab >= 0], minlength=isl_n) > 0
        want = (isl_area >= 3) & ~has_label
        want[0] = False  # 0 は線(ink)
        if want.any():
            sel = want[isl] & (q >= 0)
            votes = np.bincount(isl[sel] * K + q[sel], minlength=isl_n * K).reshape(isl_n, K)
            new_ids = np.full(isl_n, -1, np.int64)
            ids = np.flatnonzero(want & (votes.sum(1) > 0))
            new_ids[ids] = np.arange(len(reg_ci), len(reg_ci) + len(ids))
            reg_ci += [int(c) for c in votes[ids].argmax(1)]
            px = want[isl] & (new_ids[isl] >= 0)
            lab[px] = new_ids[isl[px]]
            details |= px
    if not reg_ci:  # すべて小さいときは、いちばん多い色を一つの領域に
        c = int(np.bincount(q[q >= 0]).argmax())
        lab[q == c] = 0
        reg_ci = [c]
    # 小さな所と線の下は、いちばん近い領域で埋める
    unl = (lab.reshape(H, W) < 0).astype(np.uint8)
    if unl.any():
        _, near = cv2.distanceTransformWithLabels(unl, cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL)
        near = near.ravel()
        table = np.zeros(int(near.max()) + 1, np.int64)
        has = lab >= 0
        table[near[has]] = lab[has]
        lab = table[near]
    R = len(reg_ci)
    lab2 = lab.reshape(H, W)
    # 境目からの距離が最大の所を流し込みの起点に
    bnd = np.zeros((H, W), bool)
    bnd[:, 1:] |= lab2[:, 1:] != lab2[:, :-1]
    bnd[:, :-1] |= lab2[:, 1:] != lab2[:, :-1]
    bnd[1:, :] |= lab2[1:, :] != lab2[:-1, :]
    bnd[:-1, :] |= lab2[1:, :] != lab2[:-1, :]
    bd = cv2.distanceTransform((~bnd).astype(np.uint8), cv2.DIST_L2, 3).ravel()
    o = np.lexsort((-bd, lab))
    firsts = np.r_[0, np.flatnonzero(np.diff(lab[o])) + 1]
    seeds = np.zeros(R, np.int64)
    seeds[lab[o[firsts]]] = o[firsts]
    # 起点から近い順に塗り広げる
    ar = np.arange(N)
    sx, sy = seeds % W, seeds // W
    d2 = (ar % W - sx[lab]) ** 2 + (ar // W - sy[lab]) ** 2
    order = np.lexsort((d2, lab))
    sizes = np.bincount(lab, minlength=R)
    starts = np.r_[0, np.cumsum(sizes)[:-1]]
    # 色見本: 面積の大きい順。使われない色は外す
    area = np.zeros(K, np.int64)
    np.add.at(area, np.array(reg_ci), sizes)
    used = [c for c in np.argsort(-area) if area[c] > 0]
    cmap = {int(c): j for j, c in enumerate(used)}
    if ignore_brightness:  # 色はそのまとまりの明るい側(明るさの上位 1/4)の平均
        lum = flat @ np.array([0.299, 0.587, 0.114], np.float32)
        palette = []
        for c in used:
            sel = np.flatnonzero(q == c)
            top = sel[lum[sel] >= np.percentile(lum[sel], 75)]
            palette.append([int(v) for v in np.clip(np.round(flat[top].mean(0)), 0, 255)])
    else:
        palette = [[int(v) for v in np.clip(np.round(centers[c] / wt), 0, 255)] for c in used]
    pal_area = [int(area[c]) for c in used]
    regions = [Region(cmap[reg_ci[r]], int(seeds[r]), int(starts[r]), int(sizes[r])) for r in range(R)]
    # 塗る順: 色ごとにまとめ、同じ色の中では近い所へ(大きい所を少し優先)
    ordered: list[Region] = []
    for c in range(len(palette)):
        left = sorted([r for r in regions if r.ci == c and r.length > 0], key=lambda r: -r.length)
        px = py = None
        while left:
            bi = 0
            if px is not None:
                dv = [((r.seed % W - px) ** 2 + (r.seed // W - py) ** 2) - r.length * 4 for r in left]
                bi = int(np.argmin(dv))
            r = left.pop(bi)
            px, py = r.seed % W, r.seed // W
            ordered.append(r)
    # 線画レイヤーで隠さない所: 残した島と、黒にはさまれた細い白(ひげ)
    return ordered, order, palette, pal_area, details.reshape(H, W) | holes


def fit_color(S: np.ndarray, B: np.ndarray, blend: str) -> tuple[int, int, int]:
    """下の絵 B に blend で重ねたとき、元の絵 S に一番近くなる一色(0..1 の配列から)。"""
    if blend == "multiply":
        c = np.median(S / np.maximum(B, 0.02), 0)
    elif blend == "screen":
        c = 1 - np.median((1 - S) / np.maximum(1 - B, 0.02), 0)
    elif blend == "add":
        c = np.median(S - B, 0)
    else:
        c = np.median(S, 0)
    return tuple(int(round(v)) for v in np.clip(c, 0, 1) * 255)


def bucket_select(ctx: Context, sel: np.ndarray, spec: dict, back: np.ndarray | None) -> list[Patch]:
    """選択範囲の中を、色ごとの領域に分けてバケツで塗る(下塗り以外のバケツ)。"""
    H, W, N = ctx.H, ctx.W, ctx.N
    m = sel > 0.5
    if m.sum() < 10:
        return []
    src = ctx.src
    wt = np.sqrt(np.array([2, 4, 3], np.float32))
    pix = np.flatnonzero(m.ravel())
    feat = src.reshape(-1, 3)[pix].astype(np.float32) * wt
    K = int(min(spec.get("colors", 4), len(pix)))
    samp = np.ascontiguousarray(feat[::max(1, len(feat) // 20000)])
    cv2.setRNGSeed(7)
    _, _, centers = cv2.kmeans(samp, K, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 0.5), 1,
                               cv2.KMEANS_PP_CENTERS)
    q = np.full(N, -1, np.int64)
    q[pix] = ((feat[:, None, :] - centers[None]) ** 2).sum(-1).argmin(1)
    min_area = int(spec.get("min_area", 20))
    lab = np.full(N, -1, np.int64)
    nreg = 0
    q2 = q.reshape(H, W)
    for c in range(K):
        n, l, stats, _ = cv2.connectedComponentsWithStats((q2 == c).astype(np.uint8), connectivity=4)
        big = np.flatnonzero(stats[1:, cv2.CC_STAT_AREA] >= min_area) + 1
        if big.size:
            remap = np.full(n, -1, np.int64)
            remap[big] = np.arange(nreg, nreg + len(big))
            lf = remap[l.ravel()]
            lab[lf >= 0] = lf[lf >= 0]
            nreg += len(big)
    if nreg == 0:
        return []
    # 小さな所は、選択範囲の中で一番近い領域へ
    unl = (lab.reshape(H, W) < 0).astype(np.uint8)
    _, near = cv2.distanceTransformWithLabels(unl, cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL)
    near = near.ravel()
    table = np.zeros(int(near.max()) + 1, np.int64)
    has = lab >= 0
    table[near[has]] = lab[has]
    full = np.where(m.ravel(), table[near], -1)
    S = src.reshape(-1, 3).astype(np.float32) / 255
    B = (back.reshape(-1, 3).astype(np.float32) / 255) if back is not None else np.ones_like(S)
    fixed = spec.get("color")
    out = []
    for r in range(nreg):
        rp = np.flatnonzero(full == r)
        if rp.size == 0:
            continue
        ys, xs = rp // W, rp % W
        cx, cy = xs.mean(), ys.mean()
        k = int(np.argmin((xs - cx) ** 2 + (ys - cy) ** 2))
        sx, sy = xs[k], ys[k]
        orderd = rp[np.argsort((xs - sx) ** 2 + (ys - sy) ** 2)]
        if isinstance(fixed, list):
            col = tuple(int(v) for v in fixed)
        elif fixed == "fit":
            col = fit_color(S[rp], B[rp], spec["blend"])
        else:
            col = fit_color(S[rp], B[rp], "normal")
        out.append(Patch(orderd, (sx + 0.5, sy + 0.5), col))
    out.sort(key=lambda pt: -pt.length)
    return out
