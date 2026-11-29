"""解析の材料と、選択範囲の計算。"""
from __future__ import annotations

import cv2
import numpy as np
from skimage.morphology import skeletonize

from nazori.detect.ink import auto_max_width, canny_mask, ink_mask, light_line_mask, remove_small, solid_mask
from nazori.detect.skeleton import clean_stairs
from nazori.errors import RecipeError
from nazori.layers.compose import Painter
from nazori.model import LayerPlan, Params, Plan


def soft_edge(m: np.ndarray) -> np.ndarray:
    """2 値の選択範囲の縁を 3px でぼかす(ぎざぎざを抑える)。"""
    b = cv2.blur(m.astype(np.float32), (3, 3))
    return np.clip((b - 0.15) / 0.7, 0, 1).astype(np.float32)


class Context:
    """解析のための材料と、選択範囲の計算。"""

    def __init__(self, src: np.ndarray, p: Params):
        self.src, self.p = src, p
        H, W = src.shape[:2]
        self.W, self.H, self.N = W, H, W * H
        self.gray = src.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
        ink = canny_mask(self.gray, p.sens) if p.mode == "edge" else ink_mask(self.gray, p.sens)
        ink[0, :] = ink[-1, :] = False
        ink[:, 0] = ink[:, -1] = False
        self.ink = remove_small(ink, max(4, round(self.N / 40000)))
        self.dist = cv2.distanceTransform(self.ink.astype(np.uint8), cv2.DIST_L2, 3)
        self.sk = clean_stairs(skeletonize(self.ink).astype(np.uint8))
        self.max_w = p.max_width if p.max_width > 0 else auto_max_width(self.dist, self.sk)
        self.solid = solid_mask(self.ink, self.max_w) if p.mode != "edge" else np.zeros_like(self.ink)
        self.islands = np.zeros_like(self.ink)
        self._light = None
        self.palette: list = []
        self.done: dict[str, LayerPlan] = {}   # 計画を終えたレイヤー
        self.stack: list[dict] = []            # レシピの並び(重なり順)

    def light(self) -> np.ndarray:
        if self._light is None:
            ok = self.p.keep_details and self.p.mode != "edge"
            self._light = light_line_mask(self.gray, self.ink) if ok else np.zeros_like(self.ink)
        return self._light

    def backdrop(self, below_of: str) -> np.ndarray:
        """重なり順でそのレイヤーより下にあり、計画を終えたレイヤーを全部描いた絵。"""
        names = [s["name"] for s in self.stack]
        idx = names.index(below_of)
        layers = [self.done[n] for n in names[:idx] if n in self.done]
        plan = Plan(self.W, self.H, self.src, layers, self.palette, [], self.max_w)
        pt = Painter(plan, None)
        pt.step(pt.total_units() + 1)
        return pt.compose(show_cursor=False)

    def sel(self, e, me: str) -> np.ndarray:
        """選択範囲を 0..1 の配列で返す。me は今計画しているレイヤーの名前(下のレイヤーを見るため)。"""
        H, W = self.H, self.W
        if isinstance(e, str):
            prim = {"all": lambda: np.ones((H, W), np.float32), "none": lambda: np.zeros((H, W), np.float32),
                    "ink": lambda: self.ink.astype(np.float32), "solid": lambda: self.solid.astype(np.float32),
                    "light_lines": lambda: self.light().astype(np.float32),
                    "islands": lambda: self.islands.astype(np.float32)}
            if e not in prim:
                raise RecipeError(f"選択範囲「{e}」はありません", hint=f"使えるもの: {', '.join(prim)}")
            return prim[e]()
        if not isinstance(e, dict) or len(e) == 0:
            raise RecipeError(f"選択範囲の書き方が違います: {e}")
        if "and" in e:
            return np.minimum.reduce([self.sel(x, me) for x in e["and"]])
        if "or" in e:
            return np.maximum.reduce([self.sel(x, me) for x in e["or"]])
        if "not" in e:
            return 1 - self.sel(e["not"], me)
        if "grow" in e:
            x, r = e["grow"]
            if r < 0:
                return np.ones((H, W), np.float32)
            m = self.sel(x, me) > 0.5
            d = cv2.distanceTransform((~m).astype(np.uint8), cv2.DIST_L2, 5)
            return np.clip(r + 1 - d, 0, 1).astype(np.float32)
        if "shrink" in e:
            x, r = e["shrink"]
            m = self.sel(x, me) > 0.5
            return (cv2.distanceTransform(m.astype(np.uint8), cv2.DIST_L2, 5) > r).astype(np.float32)
        if "min_area" in e:
            x, n = e["min_area"]
            return remove_small(self.sel(x, me) > 0.5, int(n)).astype(np.float32)
        if "smooth" in e:
            return soft_edge(self.sel(e["smooth"], me) > 0.5)
        if "color" in e:
            c = np.array(e["color"], np.float32)
            wt = np.array([2, 4, 3], np.float32)
            d = np.sqrt((((self.src.astype(np.float32) - c) ** 2) * wt).sum(-1) / 9)
            return (d <= e.get("tol", 40)).astype(np.float32)
        if any(k in e for k in ("darker", "lighter", "differs")):
            back = self.backdrop(me).astype(np.float32)
            if "differs" in e:
                wt = np.array([2, 4, 3], np.float32)
                d = np.sqrt((((self.src.astype(np.float32) - back) ** 2) * wt).sum(-1) / 9)
                return (d >= e["differs"]).astype(np.float32)
            lb = back @ np.array([0.299, 0.587, 0.114], np.float32)
            diff = lb - self.gray if "darker" in e else self.gray - lb
            return (diff >= e.get("darker", e.get("lighter"))).astype(np.float32)
        if "layer" in e:
            name = e["layer"]
            if name not in self.done:
                raise RecipeError(f"選択範囲の参照レイヤー「{name}」は、まだ描いていません", hint="order を確かめてください")
            plan = Plan(self.W, self.H, self.src, [self.done[name]], self.palette, [], self.max_w)
            pt = Painter(plan, None)
            pt.step(pt.total_units() + 1)
            return pt.layer_alpha(0)
        raise RecipeError(f"選択範囲の書き方が違います: {e}")
