"""線・ベタ・明るい線を画素から拾う。"""
from __future__ import annotations

import math

import cv2
import numpy as np


def ink_mask(gray: np.ndarray, sens: float) -> np.ndarray:
    H, W = gray.shape
    r = max(4, round(min(W, H) / 45))
    mean = cv2.blur(gray, (2 * r + 1, 2 * r + 1), borderType=cv2.BORDER_REPLICATE)
    C = 30 - sens * 0.24          # 周りよりどれだけ暗ければ線とみなすか
    dark = 28 + sens * 0.75       # これより暗ければ必ず線(ベタ)
    cap = 150 + sens * 0.6        # 明るすぎる色は線にしない(ほおの色など)
    return (gray < dark) | ((gray < mean - C) & (gray < cap))


def canny_mask(gray: np.ndarray, sens: float) -> np.ndarray:
    g = cv2.GaussianBlur(gray.astype(np.uint8), (7, 7), 1.2)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1)
    mag = cv2.magnitude(gx, gy)
    nz = mag[mag > 0]
    if nz.size == 0:
        return np.zeros_like(gray, bool)
    frac = min(0.98, max(0.02, 0.5 - sens * 0.0042 + 0.25))
    hi = float(np.quantile(nz, frac))
    return cv2.Canny(g, hi * 0.45, hi, L2gradient=True) > 0


def remove_small(mask: np.ndarray, min_pix: int) -> np.ndarray:
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    keep = stats[:, cv2.CC_STAT_AREA] >= min_pix
    keep[0] = False
    return keep[lab]


def light_line_mask(gray: np.ndarray, ink: np.ndarray) -> np.ndarray:
    """暗い所の中の明るく細い線(黒猫の白いひげなど)。

    白トップハット(元の明るさ − 5px で開いた明るさ)が大きい所は、周りより明るい細い筋。
    普通の線の明るい側の縁でも反応するので、周り 15px の平均がかなり暗い所だけに絞る。
    """
    th = gray - cv2.morphologyEx(gray, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    local = cv2.blur(gray, (15, 15))
    near = cv2.dilate(ink.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    m = (th > 22) & (local < 95) & near
    m[0, :] = m[-1, :] = False
    m[:, 0] = m[:, -1] = False
    return remove_small(m, 6)


def solid_mask(ink: np.ndarray, max_w: float) -> np.ndarray:
    """線の最大幅より太い黒(目・黒猫などのベタ)。太さが max_w を超える所を開く演算で取り出す。"""
    r = max_w / 2
    d = cv2.distanceTransform(ink.astype(np.uint8), cv2.DIST_L2, 5)
    core = d > r
    if not core.any():
        return np.zeros_like(ink)
    d2 = cv2.distanceTransform((~core).astype(np.uint8), cv2.DIST_L2, 5)
    return ink & (d2 <= r + 0.5)


def enclosed_by(mask: np.ndarray) -> np.ndarray:
    """mask に囲まれた穴(外とつながっていない所)。"""
    H, W = mask.shape
    pad = np.pad((~mask).astype(np.uint8), 1, constant_values=1)
    ff = np.zeros((H + 4, W + 4), np.uint8)
    cv2.floodFill(pad, ff, (0, 0), 2, flags=4)
    return (pad[1:-1, 1:-1] == 1)


def auto_max_width(dist: np.ndarray, sk: np.ndarray) -> float:
    """線の太さを測って、線の最大幅を決める。

    骨組みの上の距離は線の太さの半分。ほとんどの線(9 割)が収まる太さに少し余裕を足す。
    ベタの塊の中の骨組みは、太さが線よりずっと大きい。黒猫のように大きなベタが多い絵では、その点が 1 割を超えて
    9 割の値を押し上げる(線の最大幅が上限に張り付く)。そこで、真ん中の値の 2.5 倍を超える所はベタとみなし、
    残りの点で測る。
    """
    vals = dist[sk > 0]
    if vals.size == 0:
        return 7.0
    vals = vals[vals <= 2.5 * float(np.median(vals)) + 1]
    half = float(np.percentile(vals, 90))
    return float(np.clip(math.ceil(2 * half + 1.5), 3, 30))
