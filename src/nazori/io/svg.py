"""SVG を読み、書いてある線と塗りをそのまま描く計画にする。

線を探したり推し量ったりはしない。線はファイルの順に引き、あとの図形に隠れる部分は描かない(線ごとのマスク)。
塗りは図形ごとに書いてある色で、奥の図形から順に流し込む。半透明の塗り(fill-opacity・opacity)も重ねる。

扱えるもの: path・rect・circle・ellipse・line・polyline・polygon と、その transform・style。
グラデーションは使っていない(svgelements が単色にできないものは塗らない)。文字(text)と埋め込みの画像は描かない。
"""
from __future__ import annotations

import io
import re
from pathlib import Path

import cv2
import numpy as np

from nazori.draw.lines import draw_segments
from nazori.errors import InputError, MissingExtraError
from nazori.layers.recipe import resolve_recipe
from nazori.model import LayerPlan, Params, Patch, Plan, Stroke

SS = 4  # 塗りの形は 4 倍の大きさで塗ってから縮める(縁をなめらかにする)

SVG_RECIPE = [
    {"name": "下塗り", "draw": "bucket", "select": "all", "order": 1},
    {"name": "線画", "draw": "lines", "select": "ink", "order": 0},
]


def extract_svg(text: str) -> str:
    """説明文や ``` が混ざっていても、<svg>…</svg> だけを取り出す(言葉のモデルの返事をそのまま渡せるように)。"""
    i = re.search(r"<svg[\s>]", text, re.I)
    j = text.lower().rfind("</svg>")
    if not i or j < i.start():
        raise InputError("SVG が見つかりません", hint="<svg で始まり </svg> で終わる内容を渡してください")
    s = text[i.start():j + 6]
    head = re.match(r"<svg[^>]*>", s, re.I).group(0)
    fixed = head
    if not re.search(r"\sxmlns\s*=", head):
        fixed = fixed.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)
    if "xlink:" in s and not re.search(r"xmlns:xlink\s*=", head):
        fixed = fixed.replace("<svg", '<svg xmlns:xlink="http://www.w3.org/1999/xlink"', 1)
    return fixed + s[len(head):]


def read_svg(src) -> str:
    """パスか文字列から SVG を読む。"""
    if isinstance(src, (str, Path)) and len(str(src)) < 4096 and Path(src).is_file():
        try:
            return extract_svg(Path(src).read_text(encoding="utf-8"))
        except UnicodeDecodeError as e:
            raise InputError(f"SVG を文字として読めませんでした: {src}", hint="UTF-8 の SVG を渡してください") from e
    if isinstance(src, Path):
        raise InputError(f"SVG が見つかりません: {src}", hint="パスを確かめてください")
    return extract_svg(str(src))


def _svgelements():
    try:
        import svgelements
    except ImportError as e:  # 本体の依存に入れているので、ふつうは起きない
        raise MissingExtraError("SVG を読む部品(svgelements)が入っていません", hint="uv sync で入れ直してください") from e
    return svgelements


def _sample(path, step: float) -> list[np.ndarray]:
    """パスをサブパス(M で飛ぶ所)ごとに、step px おきの点の列にする。"""
    out = []
    for sub in path.as_subpaths():
        pts = []
        for seg in sub:
            name = type(seg).__name__
            if name == "Move":
                if seg.end is not None:
                    pts.append((seg.end.x, seg.end.y))
                continue
            try:
                L = seg.length()
            except Exception:  # 長さの測れない区間(長さ 0 など)
                L = 0
            n = max(1, int(np.ceil(L / step))) if L == L else 1
            for t in np.linspace(0, 1, n + 1)[1:]:
                p = seg.point(float(t))
                if p is not None:
                    pts.append((p.x, p.y))
        if len(pts) >= 1:
            out.append(np.array(pts, np.float64))
    return out


def _color(c):
    """svgelements の色 → ((R, G, B), 不透明度)。塗らない色は None。"""
    if c is None or getattr(c, "value", None) is None:
        return None
    return (int(c.red), int(c.green), int(c.blue)), c.alpha / 255


def plan_svg(text: str, size: int = 600, params: Params | None = None) -> Plan:
    se = _svgelements()
    p = params or Params()
    try:
        probe = se.SVG.parse(io.StringIO(text))
    except Exception as e:
        raise InputError("SVG として読めませんでした", hint=f"タグの閉じ忘れや引用符を確かめてください({e})") from e
    vb = probe.viewbox
    vw, vh = (vb.width, vb.height) if vb is not None and vb.width and vb.height else (
        float(probe.width or 300), float(probe.height or 150))
    sc = size / max(vw, vh)
    W, H = max(8, round(vw * sc)), max(8, round(vh * sc))
    svg = se.SVG.parse(io.StringIO(text), reify=True, width=W, height=H)

    items = []  # 文書の順(奥から手前)
    for e in svg.elements():
        if not isinstance(e, se.Shape):
            continue
        if str(e.values.get("visibility", "")) == "hidden" or str(e.values.get("display", "")) == "none":
            continue
        try:
            path = se.Path(e)
        except Exception:
            continue
        if len(path) == 0:
            continue
        try:
            op = float(e.values.get("opacity", 1))
        except (TypeError, ValueError):
            op = 1.0
        fill = None if isinstance(e, se.SimpleLine) else _color(e.fill)
        stroke = _color(e.stroke)
        sw = float(e.implicit_stroke_width or 0)
        items.append({"path": path, "fill": fill, "fill_a": (fill[1] * op) if fill else 0,
                      "stroke": stroke, "sw": sw if stroke and stroke[1] * op > 0.01 else 0, "rule": "evenodd"})
    if not items:
        raise InputError("描ける図形がありません", hint="path・rect・circle などの図形が入っているか確かめてください")

    # 塗りの形(1 倍の大きさの 0..1)と、線の点の列
    for it in items:
        it["fmask"] = None
        if it["fill"] and it["fill_a"] > 0.01:
            big = np.zeros((H * SS, W * SS), np.uint8)
            polys = [np.round(pts * SS * 16).astype(np.int32) for pts in _sample(it["path"], 1.0 / SS * 2)
                     if len(pts) >= 3]
            if polys:
                cv2.fillPoly(big, polys, 255, cv2.LINE_AA, 4)
                it["fmask"] = cv2.resize(big, (W, H), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        it["lines"] = []
        if it["sw"] > 0:
            for pts in _sample(it["path"], 1.4):
                if len(pts) == 1:
                    pts = np.vstack([pts, pts + [0.01, 0]])
                n = len(pts)
                length = float(np.hypot(*np.diff(pts, axis=0).T).sum())
                it["lines"].append(Stroke(pts[:, 0].copy(), pts[:, 1].copy(), np.full(n, it["sw"]), it["stroke"][0], 0,
                                          length, None, "線画"))

    # 手前の図形から順に「覆い」を積み、各線の見える所と、各塗りの起点を決める
    cover = np.zeros((H, W), np.float32)
    fills: list[tuple[int, Patch, int]] = []  # (文書の順, 塗り, 見える画素の数)
    for idx in range(len(items) - 1, -1, -1):
        it = items[idx]
        own_lines = np.zeros((H * 2, W * 2), np.uint8)
        for s in it["lines"]:
            draw_segments(own_lines, None, s, 0, 0, 255, 2)
            draw_segments(own_lines, None, s, 0, s.n - 1, 255, 2)
        own = cv2.resize(own_lines, (W, H), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        keep = []
        for s in it["lines"]:
            x0 = int(max(0, np.floor(s.xs.min() - it["sw"] / 2 - 2)))
            y0 = int(max(0, np.floor(s.ys.min() - it["sw"] / 2 - 2)))
            x1 = int(min(W, np.ceil(s.xs.max() + it["sw"] / 2 + 2)))
            y1 = int(min(H, np.ceil(s.ys.max() + it["sw"] / 2 + 2)))
            if x1 <= x0 or y1 <= y0:
                continue
            one = np.zeros((H * 2, W * 2), np.uint8)
            draw_segments(one, None, s, 0, 0, 255, 2)
            draw_segments(one, None, s, 0, s.n - 1, 255, 2)
            a = cv2.resize(one, (W, H), interpolation=cv2.INTER_AREA)[y0:y1, x0:x1].astype(np.float32) / 255
            vis = 1 - cover[y0:y1, x0:x1]
            before, after = a.sum(), (a * vis).sum()
            if before == 0 or after < before * 0.02:
                continue  # ほとんど隠れている線は引かない
            if after < before * 0.999:
                s.mask = (x0, y0, np.round(vis * 255).astype(np.uint8))
            keep.append(s)
        it["lines"] = keep
        if it["fmask"] is not None:
            m = it["fmask"]
            visible = (m > 0.5) & (cover < 0.5) & (own < 0.5)
            area = int(visible.sum())
            if area > 0:
                d = cv2.distanceTransform(visible.astype(np.uint8), cv2.DIST_L2, 3)
                k = int(np.argmax(d))
                sy, sx = divmod(k, W)
                pix = np.flatnonzero((m > 0.5).ravel())
                py, px = np.divmod(pix, W)
                pix = pix[np.argsort((px - sx) ** 2 + (py - sy) ** 2, kind="stable")]  # 起点から近い順
                fills.append((idx, Patch(pix, (sx + 0.5, sy + 0.5), None, None, min(1.0, it["fill_a"])), area))
                it["fill_rgb"] = it["fill"][0]
            if it["fill_a"] >= 0.99:  # 半透明の塗りは下を隠さない
                cover = np.maximum(cover, m)
        cover = np.maximum(cover, own)

    # 色見本: 塗りの色をまとめ、見える面積の大きい順に並べる
    fills.sort(key=lambda t: t[0])
    area: dict[tuple, int] = {}
    for idx, pt, a in fills:
        rgb = items[idx]["fill_rgb"]
        area[rgb] = area.get(rgb, 0) + a
    keys = sorted(area, key=lambda k: -area[k])
    for idx, pt, _ in fills:
        pt.ci = keys.index(items[idx]["fill_rgb"])
    strokes = [s for it in items for s in it["lines"]]

    specs = resolve_recipe(SVG_RECIPE, p)
    layers = [LayerPlan(specs[0], [pt for _, pt, _ in fills]), LayerPlan(specs[1], strokes)]
    plan = Plan(W, H, np.full((H, W, 3), 255, np.uint8), layers, [list(k) for k in keys], [area[k] for k in keys], 0,
                source_kind="svg")
    return plan
