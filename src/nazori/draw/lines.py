"""ペンで引く線(太さ・順番・描画・線で覆えた所)。"""
from __future__ import annotations

import cv2
import numpy as np

from nazori.detect.trace import smooth1
from nazori.model import Params, Stroke


def build_strokes(paths: list[dict], dist: np.ndarray, src: np.ndarray, p: Params) -> list[Stroke]:
    H, W = dist.shape
    distf = dist.ravel()
    flat = src.reshape(-1, 3)
    out = []
    for path in paths:
        px = np.array(path["px"], np.int64)
        n = len(px)
        if n < 2:
            continue
        xs = (px % W + 0.5).astype(np.float64)
        ys = (px // W + 0.5).astype(np.float64)
        if p.mode == "edge":
            ws = np.full(n, 1.6)
            solid = np.zeros(n, bool)
        else:
            raw = 2 * distf[px] - 0.5
            ws = np.clip(raw, 1.3, p.max_width).astype(np.float64)
            solid = raw > p.max_width
        for _ in range(2):
            xs, ys, ws = smooth1(xs, 2, True), smooth1(ys, 2, True), smooth1(ws, 2, False)
        # 自由端は筆圧が抜けるように細く
        T = min(6, n // 3)
        for i in range(T):
            f = 0.55 + 0.45 * (i / T)
            if path["freeA"]:
                ws[i] *= f
            if path["freeB"]:
                ws[n - 1 - i] *= f
        length = float(np.hypot(np.diff(xs), np.diff(ys)).sum())
        if length < 1.5 and n < 3:
            continue
        col = flat[px].mean(axis=0).round().astype(int)
        out.append(Stroke(xs, ys, ws, tuple(int(v) for v in col), 0, length, solid))
    return out


def apply_line_scale(strokes: list[Stroke], scale: float) -> None:
    """線を細く引く。塗り足しの計画は元の太さで済ませたあとに呼ぶ。

    はみ出した線の縁は、下のバケツ塗りの色で埋まる。目などのベタの中の点は細くすると
    穴があくので、元の太さのまま引く。
    """
    if scale >= 0.999:
        return
    for s in strokes:
        solid = s.solid if s.solid is not None else np.zeros(s.n, bool)
        f = smooth1(np.where(solid, 1.0, scale), 3, False)  # 境目で太さが急に変わらないように
        s.ws = np.maximum(np.minimum(s.ws, 1.2), s.ws * f)


def order_strokes(lst: list[Stroke], long_len: float) -> list[Stroke]:
    """ペンが近くへ移るように順番を決める。long_len 以上の長い線を先に。"""
    groups = [[s for s in lst if s.length >= long_len], [s for s in lst if s.length < long_len]] if long_len > 0 else [lst]
    out: list[Stroke] = []
    px = py = 0.0
    for grp in groups:
        if not grp:
            continue
        sx = np.array([s.xs[0] for s in grp]); sy = np.array([s.ys[0] for s in grp])
        ex = np.array([s.xs[-1] for s in grp]); ey = np.array([s.ys[-1] for s in grp])
        alive = np.ones(len(grp), bool)
        for _ in range(len(grp)):
            d0 = np.where(alive, (sx - px) ** 2 + (sy - py) ** 2, np.inf)
            d1 = np.where(alive, (ex - px) ** 2 + (ey - py) ** 2, np.inf)
            i0, i1 = int(d0.argmin()), int(d1.argmin())
            if d1[i1] < d0[i0]:
                i = i1
                grp[i].reverse()
            else:
                i = i0
            alive[i] = False
            s = grp[i]
            out.append(s)
            px, py = s.xs[-1], s.ys[-1]
    return out


def draw_segments(rgb: np.ndarray, alpha: np.ndarray | None, s: Stroke, a: int, b: int,
                  color: tuple[int, int, int], scale: float) -> None:
    """点 a から点 b までの区間を引く。rgb は乗算済みの色、alpha は覆い具合。"""
    f = 16 * scale  # shift=4 の固定小数

    def pt(i):
        return (int(round(s.xs[i] * f)), int(round(s.ys[i] * f)))

    if a == b == 0:  # 書き始めの点
        t = max(1, int(round(s.ws[0] * scale)))
        cv2.line(rgb, pt(0), pt(0), color, t, cv2.LINE_AA, 4)
        if alpha is not None:
            cv2.line(alpha, pt(0), pt(0), 255, t, cv2.LINE_AA, 4)
        return
    for i in range(a, b):
        t = max(1, int(round((s.ws[i] + s.ws[i + 1]) / 2 * scale)))
        cv2.line(rgb, pt(i), pt(i + 1), color, t, cv2.LINE_AA, 4)
        if alpha is not None:
            cv2.line(alpha, pt(i), pt(i + 1), 255, t, cv2.LINE_AA, 4)


def coverage(strokes: list[Stroke], W: int, H: int, sc: int = 2) -> np.ndarray:
    """線を全部引いたときに覆われる所(0..255)。"""
    cov = np.zeros((H * sc, W * sc), np.uint8)
    for s in strokes:
        draw_segments(cov, None, s, 0, 0, 255, sc)
        draw_segments(cov, None, s, 0, s.n - 1, 255, sc)
    return cv2.resize(cov, (W, H), interpolation=cv2.INTER_AREA)


def moving_max(a: np.ndarray, rad: int) -> np.ndarray:
    n = len(a)
    out = a.copy()
    for k in range(1, rad + 1):
        if k < n:
            out[:-k] = np.maximum(out[:-k], a[k:])
            out[k:] = np.maximum(out[k:], a[:-k])
    return out


def widen_to_cover(strokes: list[Stroke], res: np.ndarray, cap: float, dist: np.ndarray) -> int:
    """線の縁に沿って取り残された黒を、いちばん近い線の点を太くして覆う。太くした点の数を返す。

    cap より太くしないと届かない所(目のベタなど)は、そのまま塗り足しに回す。
    線は両側に同じだけ太るので、その点の黒の太さ(2 × 距離 + 1)までしか太くしない。
    そうしないと、反対側の黒でない所(小さな鼻の中など)まで塗りつぶしてしまう。
    """
    H, W = res.shape
    if not strokes or not res.any():
        return 0
    X = np.concatenate([s.xs for s in strokes])
    Y = np.concatenate([s.ys for s in strokes])
    Wd = np.concatenate([s.ws for s in strokes])
    starts = np.cumsum([0] + [s.n for s in strokes])
    # 各画素から、いちばん近い線の点を探す(線の点の画素を種にした距離変換)
    pt = np.zeros((H, W), np.int64)
    rx = np.clip(np.floor(X).astype(int), 0, W - 1)
    ry = np.clip(np.floor(Y).astype(int), 0, H - 1)
    pt[ry, rx] = np.arange(1, len(X) + 1)
    _, lbl = cv2.distanceTransformWithLabels((pt == 0).astype(np.uint8), cv2.DIST_L2, 5,
                                             labelType=cv2.DIST_LABEL_PIXEL)
    table = np.zeros(int(lbl.max()) + 1, np.int64)
    has = pt > 0
    table[lbl[has]] = pt[has] - 1
    yy, xx = np.nonzero(res)
    pid = table[lbl[yy, xx]]
    need = 2 * np.hypot(xx + 0.5 - X[pid], yy + 0.5 - Y[pid]) + 1.0
    limit = np.minimum(cap, 2 * dist[ry[pid], rx[pid]] + 1.0)
    need = np.minimum(need, limit)
    ok = need > Wd[pid] + 0.05
    if not ok.any():
        return 0
    newW = Wd.copy()
    np.maximum.at(newW, pid[ok], need[ok])
    changed = 0
    for k, s in enumerate(strokes):
        w = newW[starts[k]:starts[k + 1]]
        if np.array_equal(w, s.ws):
            continue
        # 太さが急に変わらないよう、近くの最大を取ってからならす(元の太さより細くはしない)
        w = smooth1(moving_max(w, 2), 2, False)
        changed += int((w > s.ws + 1e-6).sum())
        s.ws = np.maximum(s.ws, w)
    return changed
