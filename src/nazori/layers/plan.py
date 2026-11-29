"""レシピのレイヤーを順に計画する。"""
from __future__ import annotations

import cv2
import numpy as np
from skimage.morphology import skeletonize

from nazori.detect.skeleton import clean_stairs
from nazori.detect.trace import trace_paths
from nazori.draw.bucket import bucket_select, plan_fills
from nazori.draw.hatch import plan_beta, plan_hatches
from nazori.draw.lines import apply_line_scale, build_strokes, coverage, order_strokes, widen_to_cover
from nazori.layers.recipe import DEFAULT_RECIPE, resolve_recipe
from nazori.layers.select import Context
from nazori.model import LayerPlan, Params, Patch, Plan, Stroke


def draw_lines(ctx: Context, spec: dict, m: np.ndarray) -> list[Stroke]:
    """選択範囲を細線化して、ペンで引く線にする。"""
    p = ctx.p
    is_ink = spec["select"] == "ink"
    if is_ink:
        dist, sk, max_w = ctx.dist, ctx.sk, ctx.max_w
    else:
        mb = m > 0.5
        mb[0, :] = mb[-1, :] = False
        mb[:, 0] = mb[:, -1] = False
        if not mb.any():
            return []
        dist = cv2.distanceTransform(mb.astype(np.uint8), cv2.DIST_L2, 3)
        sk = clean_stairs(skeletonize(mb).astype(np.uint8))
        max_w = float(spec.get("max_width", ctx.max_w))
    src = cv2.dilate(ctx.src, np.ones((3, 3), np.uint8)) if spec["color"] == "bright" else ctx.src
    pw = Params(p.mode, p.size, p.sens, max_w, p.colors, p.merge, 1.0)
    strokes = order_strokes(build_strokes(trace_paths(sk, dist), dist, src, pw), max(18, max(ctx.W, ctx.H) / 14))
    if spec.get("widen", True) and strokes:
        # 線の縁の取り残しは、線を少し太くして覆う
        res = (m > 0.5) & (coverage(strokes, ctx.W, ctx.H) < 110)
        widen_to_cover(strokes, res, max_w * 1.3, dist)
    apply_line_scale(strokes, float(spec.get("width", 1.0)))
    strokes = [s for s in strokes if s.length >= spec.get("min_length", 0)]
    if isinstance(spec["color"], list):
        for s in strokes:
            s.color = tuple(int(v) for v in spec["color"])
    return strokes


def draw_hatch(ctx: Context, spec: dict, m: np.ndarray) -> list:
    """選択範囲の塊ごとに、往復の線で塗り足してから、形どおりに塗りつぶす。"""
    mb = m > 0.5
    if not mb.any():
        return []
    hatches = plan_hatches(mb, [], ctx.dist, ctx.src, ctx.max_w)
    items = plan_beta(hatches, mb, ctx.src)
    if isinstance(spec["color"], list):
        col = tuple(int(v) for v in spec["color"])
        for it in items:
            it.color = col
    return items


def analyze(src: np.ndarray, p: Params | None = None, log=None, recipe: list[dict] | dict | None = None) -> Plan:
    """レシピのレイヤーを、描く順(order)に一枚ずつ計画する。"""
    p = p or Params()
    log = log or (lambda *_: None)
    recipe = resolve_recipe(recipe or DEFAULT_RECIPE, p)
    log("線を探しています…")
    ctx = Context(src, p)
    ctx.stack = recipe
    palette, pal_area = [], []
    for spec in sorted(recipe, key=lambda s: s["order"]):
        log(f"「{spec['name']}」を計画しています…")
        m = ctx.sel(spec["select"], spec["name"])
        if spec["draw"] == "lines":
            items = draw_lines(ctx, spec, m)
        elif spec["draw"] == "hatch":
            items = draw_hatch(ctx, spec, m)
        elif spec["select"] == "all" and not palette:
            # 下塗り: 全体を色ごとに塗り、線の下まで埋める。線で囲まれた小さな島は "islands" として残す
            pf = Params(p.mode, p.size, p.sens, ctx.max_w, int(spec.get("colors", p.colors)),
                        float(spec.get("merge", p.merge)), p.line_scale, p.overflow, p.keep_details)
            regions, order, palette, pal_area, details = plan_fills(
                ctx.ink, src, pf, ctx.solid, ignore_brightness=bool(spec.get("ignore_brightness")),
                brightness_weight=float(spec.get("brightness_weight", 0.5)))
            ctx.islands = details
            ctx.palette = palette
            W = ctx.W
            items = [Patch(order[r.start:r.start + r.length], (r.seed % W + 0.5, r.seed // W + 0.5), None, r.ci)
                     for r in regions]
        else:
            back = ctx.backdrop(spec["name"]) if spec["color"] == "fit" else None
            items = bucket_select(ctx, m, spec, back)
        for it in items:
            if isinstance(it, Stroke):
                it.layer = spec["name"]
        ctx.done[spec["name"]] = LayerPlan(spec, items)
    # 表示のマスクは、全部のレイヤーを計画したあとで決める(下塗りが残した島などを使えるように)
    layers = []
    for spec in recipe:
        lp = ctx.done[spec["name"]]
        if "mask" in spec:
            lp.mask = ctx.sel(spec["mask"], spec["name"]).astype(np.float32)
        layers.append(lp)
    return Plan(ctx.W, ctx.H, src, layers, palette, pal_area, ctx.max_w)
