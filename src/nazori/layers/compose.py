"""レイヤーに描き進め、合成方法とクリッピングで重ねる。"""
from __future__ import annotations

import math

import cv2
import numpy as np

from nazori.draw.lines import draw_segments
from nazori.model import FILL_RATE, LIFT, BetaFill, Patch, Plan, Stroke


class Layer:
    """2 倍で描いて縮めるレイヤー。色は乗算済みで持つ。"""

    def __init__(self, W: int, H: int, scale: int):
        self.W, self.H, self.scale = W, H, scale
        self.rgb = np.zeros((H * scale, W * scale, 3), np.uint8)
        self.a = np.zeros((H * scale, W * scale), np.uint8)

    def shrink(self) -> tuple[np.ndarray, np.ndarray]:
        rgb = cv2.resize(self.rgb, (self.W, self.H), interpolation=cv2.INTER_AREA).astype(np.float32)
        a = cv2.resize(self.a, (self.W, self.H), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        return rgb, a


def blend_rgb(Cb: np.ndarray, Cs: np.ndarray, mode: str) -> np.ndarray:
    """合成方法(0..1 の色)。"""
    if mode == "multiply":
        return Cb * Cs
    if mode == "screen":
        return 1 - (1 - Cb) * (1 - Cs)
    if mode == "add":
        return np.minimum(1, Cb + Cs)
    return Cs


class Painter:
    """レシピのレイヤーに、描く順(order)で一コマずつ描き進め、重なり順で重ねて見せる。"""

    def __init__(self, plan: Plan, line_color: tuple[int, int, int] | None, scale: int = 2):
        self.plan = plan
        self.scale = scale
        self.line_color = line_color
        W, H = plan.W, plan.H
        self.vec = [Layer(W, H, scale) for _ in plan.layers]          # 線と塗り足し
        self.px = [np.zeros((H * W, 4), np.uint8) for _ in plan.layers]  # バケツ(色と不透明度)
        self.index = {lp.name: i for i, lp in enumerate(plan.layers)}
        if plan.sequence is not None:  # 描く計画の JSON: 書いてある順に(レイヤーをまたいでよい)
            self.actions = [(li, plan.layers[li].items[k]) for li, k in plan.sequence]
        else:
            order = sorted(range(len(plan.layers)), key=lambda i: plan.layers[i].spec["order"])
            self.actions = [(i, it) for i in order for it in plan.layers[i].items]
        self.ai = 0
        self.done = 0
        self.cursor: tuple[str, float, float] | None = None
        self._local: dict[int, Stroke] = {}

    def total_units(self) -> float:
        t = 0.0
        for _, it in self.actions:
            t += LIFT + (it.length / FILL_RATE if isinstance(it, Patch) else it.length)
        return t

    @property
    def finished(self) -> bool:
        return self.ai >= len(self.actions)

    def _color(self, li: int, it) -> tuple[int, int, int]:
        if isinstance(it, Patch):
            return tuple(self.plan.palette[it.ci]) if it.ci is not None else it.color
        spec = self.plan.layers[li].spec
        if self.line_color and spec["draw"] in ("lines", "hatch") and spec["color"] == "source":
            return self.line_color
        return it.color

    def step(self, budget: float) -> None:
        W, sc = self.plan.W, self.scale
        while budget > 0 and not self.finished:
            li, it = self.actions[self.ai]
            if isinstance(it, Patch):
                if self.done == 0:
                    budget -= LIFT
                n = min(int(it.length) - self.done, max(1, math.ceil(budget * FILL_RATE)))
                pix = it.pix[self.done:self.done + n]
                col = np.array(self._color(li, it), np.float32)
                if it.alpha < 1:  # 半透明の塗りは、それまでに塗った色(なければ紙の白)に重ねる
                    base = self.px[li][pix]
                    under = np.where(base[:, 3:4] > 0, base[:, :3], 255).astype(np.float32)
                    self.px[li][pix, :3] = np.round(under * (1 - it.alpha) + col * it.alpha).astype(np.uint8)
                else:
                    self.px[li][pix, :3] = col.astype(np.uint8)
                self.px[li][pix, 3] = 255
                self.done += n
                budget -= n / FILL_RATE
                self.cursor = ("bucket", *it.seed)
                if self.done >= it.length:
                    self.ai += 1
                    self.done = 0
            elif isinstance(it, BetaFill):  # 塊を形どおりに塗りつぶす
                budget -= LIFT + it.length
                L = self.vec[li]
                ys, xs = it.pix // W, it.pix % W
                for dy in range(sc):
                    for dx in range(sc):
                        L.rgb[ys * sc + dy, xs * sc + dx] = self._color(li, it)
                        L.a[ys * sc + dy, xs * sc + dx] = 255
                self.cursor = ("bucket", *it.seed)
                self.ai += 1
            else:
                L = self.vec[li]
                col = self._color(li, it)
                if self.done == 0:
                    budget -= LIFT
                    self._draw(L, it, 0, 0, col)
                i = self.done
                start = i
                while i < it.n - 1 and budget > 0:
                    budget -= math.hypot(it.xs[i + 1] - it.xs[i], it.ys[i + 1] - it.ys[i])
                    i += 1
                self._draw(L, it, start, i, col)
                self.done = i
                self.cursor = ("pen", it.xs[i], it.ys[i])
                if i >= it.n - 1:
                    self.ai += 1
                    self.done = 0
        if self.finished:
            self.cursor = None

    def _draw(self, L: Layer, it: Stroke, a: int, b: int, col) -> None:
        """線を a から b まで引く。マスクのある線は、見せてよい所だけを重ねる。"""
        if it.mask is None:
            draw_segments(L.rgb, L.a, it, a, b, col, self.scale)
            return
        sc = self.scale
        x0, y0, m = it.mask
        h, w = m.shape
        local = self._local.get(id(it))
        if local is None:  # マスクの枠の左上を原点にした写し
            local = Stroke(it.xs - x0, it.ys - y0, it.ws, it.color, it.phase, it.length)
            self._local[id(it)] = local
        trgb = np.zeros((h * sc, w * sc, 3), np.uint8)
        ta = np.zeros((h * sc, w * sc), np.uint8)
        draw_segments(trgb, ta, local, a, b, col, sc)
        mm = cv2.resize(m, (w * sc, h * sc), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255
        src_a = ta.astype(np.float32) / 255 * mm
        ys, xs = slice(y0 * sc, (y0 + h) * sc), slice(x0 * sc, (x0 + w) * sc)
        L.rgb[ys, xs] = np.clip(L.rgb[ys, xs] * (1 - src_a[..., None]) + trgb * mm[..., None], 0, 255).astype(np.uint8)
        L.a[ys, xs] = np.clip(L.a[ys, xs] * (1 - src_a) + 255 * src_a, 0, 255).astype(np.uint8)

    def _layer(self, li: int) -> tuple[np.ndarray, np.ndarray]:
        """レイヤー一枚の色(0..1、乗算済みでない)と不透明度(マスクまで反映)。"""
        W, H = self.plan.W, self.plan.H
        px = self.px[li].reshape(H, W, 4).astype(np.float32) / 255
        vrgb, va = self.vec[li].shrink()
        a = va + px[..., 3] * (1 - va)                   # バケツの上に線を重ねる
        rgb = (vrgb / 255 + px[..., :3] * px[..., 3:4] * (1 - va[..., None]))
        col = np.where(a[..., None] > 1e-4, rgb / np.maximum(a[..., None], 1e-4), 0)
        m = self.plan.layers[li].mask
        if m is not None:
            a = a * m
        return np.clip(col, 0, 1), np.clip(a, 0, 1)

    def layer_alpha(self, li: int) -> np.ndarray:
        return self._layer(li)[1]

    def layer_rgba(self, li: int) -> np.ndarray:
        """PSD に書く一枚。マスクは不透明度に焼き込む(クリッピングは PSD の印で表す)。"""
        col, a = self._layer(li)
        return np.dstack([col * 255, a * 255]).clip(0, 255).astype(np.uint8)

    def _compose(self, names: set[str] | None = None) -> np.ndarray:
        W, H = self.plan.W, self.plan.H
        out = np.ones((H, W, 3), np.float32)              # 紙の白
        base_a, base_vis = None, True
        for li, lp in enumerate(self.plan.layers):
            spec = lp.spec
            col, a = self._layer(li)
            if not spec["clip"]:
                base_a, base_vis = a, bool(spec["visible"])
            elif base_a is not None:                       # クリッピング: 下のレイヤーの描いてある所だけ
                a = a * base_a
                if not base_vis:                           # 土台を隠すと、クリッピングしたものも隠れる
                    continue
            if not spec["visible"] or (names is not None and lp.name not in names):
                continue
            a = a * float(spec["opacity"])
            out = out * (1 - a[..., None]) + blend_rgb(out, col, spec["blend"]) * a[..., None]
        return (out * 255).clip(0, 255).astype(np.uint8)

    def compose(self, show_cursor: bool = True) -> np.ndarray:
        img = self._compose()
        if show_cursor and self.cursor:
            draw_cursor(img, *self.cursor)
        return img

    def lines_only(self) -> np.ndarray:
        """線とベタ(lines / hatch のレイヤー)だけを白い紙に重ねたもの。"""
        return self._compose({lp.name for lp in self.plan.layers if lp.spec["draw"] in ("lines", "hatch")
                              and lp.spec["color"] != "bright"})


def draw_cursor(img: np.ndarray, kind: str, x: float, y: float) -> None:
    K = (28, 33, 48)

    def P(pts):
        return np.array([(int(round((x + px) * 16)), int(round((y + py) * 16))) for px, py in pts], np.int32)

    if kind == "pen":  # 青鉛筆。ペン先が (x, y)
        d = np.array([1, -1]) / math.sqrt(2)
        nrm = np.array([1, 1]) / math.sqrt(2)

        def q(t, s):
            return tuple(d * t + nrm * s)

        tip = [q(0, 0), q(7, -4), q(7, 4)]
        body = [q(7, -4), q(40, -4), q(40, 4), q(7, 4)]
        cv2.fillPoly(img, [P(body)], (43, 87, 201), cv2.LINE_AA, 4)
        cv2.polylines(img, [P(body)], True, K, 1, cv2.LINE_AA, 4)
        cv2.fillPoly(img, [P(tip)], (241, 210, 164), cv2.LINE_AA, 4)
        cv2.polylines(img, [P(tip)], True, K, 1, cv2.LINE_AA, 4)
        cv2.fillPoly(img, [P([q(0, 0), q(2.6, -1.5), q(2.6, 1.5)])], K, cv2.LINE_AA, 4)
    else:  # バケツ。注ぎ口が (x, y)
        body = [(6, -30), (26, -30), (22, -6), (10, -6)]
        cv2.fillPoly(img, [P(body)], (200, 66, 58), cv2.LINE_AA, 4)
        cv2.polylines(img, [P(body)], True, K, 1, cv2.LINE_AA, 4)
        cv2.ellipse(img, P([(16, -30)])[0], (8 * 16, 7 * 16), 0, 180, 360, K, 1, cv2.LINE_AA, 4)
        cv2.circle(img, P([(0, -3)])[0], 3 * 16, (200, 66, 58), -1, cv2.LINE_AA, 4)
