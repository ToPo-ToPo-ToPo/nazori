"""計画(解析の結果)の保存と読み込み。redraw が使う。

npz(numpy の配列の束)に、配列と JSON だけを入れる。pickle は使わないので、読み込んでもコードは動かない。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from nazori._version import __version__
from nazori.errors import InputError
from nazori.model import BetaFill, LayerPlan, Patch, Plan, Stroke

FORMAT = 2  # 2: 線のマスク・塗りの不透明度・元の種類を足した(1 も読める)
KIND = {Stroke: 0, BetaFill: 1, Patch: 2}


def _cat(parts: list[np.ndarray], dtype) -> tuple[np.ndarray, np.ndarray]:
    """可変長の配列を、つないだ配列と区切り(offsets)にする。"""
    offs = np.zeros(len(parts) + 1, np.int64)
    if parts:
        offs[1:] = np.cumsum([len(p) for p in parts])
        return (np.concatenate([np.asarray(p, dtype) for p in parts]) if offs[-1] else np.zeros(0, dtype)), offs
    return np.zeros(0, dtype), offs


def save_plan(plan: Plan, path: Path) -> None:
    arrays: dict[str, np.ndarray] = {"src": plan.src}
    layers_meta = []
    for li, lp in enumerate(plan.layers):
        items = lp.items
        kinds = np.array([KIND[type(it)] for it in items], np.int8)
        st = [it for it in items if isinstance(it, Stroke)]
        bf = [it for it in items if isinstance(it, BetaFill)]
        pt = [it for it in items if isinstance(it, Patch)]
        pre = f"l{li}_"
        arrays[pre + "kinds"] = kinds
        for key, dtype in (("xs", np.float32), ("ys", np.float32), ("ws", np.float32)):
            arrays[pre + "s_" + key], arrays[pre + "s_offs"] = _cat([getattr(s, key) for s in st], dtype)
        arrays[pre + "s_color"] = np.array([s.color for s in st], np.int16).reshape(-1, 3)
        arrays[pre + "s_meta"] = np.array([[s.phase, s.length] for s in st], np.float64).reshape(-1, 2)
        masks = [s.mask for s in st]
        arrays[pre + "s_mbox"] = np.array([[m[0], m[1], m[2].shape[1], m[2].shape[0]] if m is not None else [-1, -1, 0, 0]
                                           for m in masks], np.int64).reshape(-1, 4)
        arrays[pre + "s_mpix"], _ = _cat([m[2].ravel() for m in masks if m is not None], np.uint8)
        arrays[pre + "b_pix"], arrays[pre + "b_offs"] = _cat([b.pix for b in bf], np.int64)
        arrays[pre + "b_color"] = np.array([b.color for b in bf], np.int16).reshape(-1, 3)
        arrays[pre + "b_meta"] = np.array([[b.seed[0], b.seed[1], b.length] for b in bf], np.float64).reshape(-1, 3)
        arrays[pre + "p_pix"], arrays[pre + "p_offs"] = _cat([p.pix for p in pt], np.int64)
        arrays[pre + "p_color"] = np.array([p.color if p.color is not None else (-1, -1, -1) for p in pt],
                                           np.int16).reshape(-1, 3)
        arrays[pre + "p_meta"] = np.array([[p.seed[0], p.seed[1], -1 if p.ci is None else p.ci, p.alpha] for p in pt],
                                          np.float64).reshape(-1, 4)
        if lp.mask is not None:
            arrays[pre + "mask"] = lp.mask.astype(np.float32)
        layers_meta.append({"spec": lp.spec, "stroke_layer": [s.layer for s in st]})
    meta = {"format": FORMAT, "version": __version__, "W": plan.W, "H": plan.H, "max_width": plan.max_width,
            "source_kind": plan.source_kind,
            "sequence": [list(map(int, t)) for t in plan.sequence] if plan.sequence is not None else None,
            "palette": [list(map(int, c)) for c in plan.palette], "pal_area": [int(a) for a in plan.pal_area],
            "layers": layers_meta}
    arrays["meta"] = np.frombuffer(json.dumps(meta, ensure_ascii=False).encode("utf-8"), np.uint8)
    np.savez_compressed(path, **arrays)


def load_plan(path: Path) -> Plan:
    path = Path(path)
    if not path.is_file():
        raise InputError(f"計画のファイルがありません: {path}", hint="nazori draw の出力フォルダ(plan.npz があるもの)を渡してください")
    try:
        with np.load(path, allow_pickle=False) as f:
            z = {k: f[k] for k in f.files}  # 一つずつ取り出すたびに展開し直すので、最初に全部読む
        meta = json.loads(bytes(z["meta"]).decode("utf-8"))
    except (OSError, ValueError, KeyError) as e:
        raise InputError(f"計画のファイルを読めませんでした: {path}", hint=str(e)) from e
    if meta.get("format") not in (1, FORMAT):
        raise InputError(f"計画のファイルの形が違います(format {meta.get('format')})", hint="nazori draw で描き直してください")
    layers = []
    for li, lm in enumerate(meta["layers"]):
        pre = f"l{li}_"
        so, bo, po = z[pre + "s_offs"], z[pre + "b_offs"], z[pre + "p_offs"]
        strokes = []
        mbox = z.get(pre + "s_mbox")
        mpix = z.get(pre + "s_mpix")
        moff = 0
        for k in range(len(so) - 1):
            a, b = so[k], so[k + 1]
            ph, ln = z[pre + "s_meta"][k]
            strokes.append(Stroke(z[pre + "s_xs"][a:b].astype(np.float64), z[pre + "s_ys"][a:b].astype(np.float64),
                                  z[pre + "s_ws"][a:b].astype(np.float64), tuple(int(v) for v in z[pre + "s_color"][k]),
                                  int(ph), float(ln), None, lm["stroke_layer"][k]))
            if mbox is not None and mbox[k][0] >= 0:
                x0, y0, w, h = (int(v) for v in mbox[k])
                strokes[-1].mask = (x0, y0, mpix[moff:moff + w * h].reshape(h, w))
                moff += w * h
        betas = [BetaFill(z[pre + "b_pix"][bo[k]:bo[k + 1]], tuple(int(v) for v in z[pre + "b_color"][k]),
                          (float(z[pre + "b_meta"][k][0]), float(z[pre + "b_meta"][k][1])), float(z[pre + "b_meta"][k][2]))
                 for k in range(len(bo) - 1)]
        patches = []
        for k in range(len(po) - 1):
            c = tuple(int(v) for v in z[pre + "p_color"][k])
            row = z[pre + "p_meta"][k]
            sx, sy, ci = row[:3]
            alpha = float(row[3]) if len(row) > 3 else 1.0
            patches.append(Patch(z[pre + "p_pix"][po[k]:po[k + 1]], (float(sx), float(sy)),
                                 None if c[0] < 0 else c, None if ci < 0 else int(ci), alpha))
        pools = {0: iter(strokes), 1: iter(betas), 2: iter(patches)}
        items = [next(pools[int(kd)]) for kd in z[pre + "kinds"]]
        mask = z.get(pre + "mask")
        layers.append(LayerPlan(lm["spec"], items, mask))
    seq = meta.get("sequence")
    return Plan(meta["W"], meta["H"], z["src"], layers, meta["palette"], meta["pal_area"], meta["max_width"],
                meta.get("source_kind", "image"), [tuple(t) for t in seq] if seq is not None else None)
