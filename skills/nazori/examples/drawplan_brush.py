"""独自の描き方の例: 筆。線の太さを点ごとに変え(入り・抜き)、墨一色で描く。下塗りは淡い墨の濃淡にする。

    uv run --project <nazori> python drawplan_brush.py nazori/cat.png nazori/cat_brush.plan.json

覚えること:
- stroke() の太さは点ごとの並びにできる。線の長さに沿った 0〜1 の位置 t から、太さの形(筆圧)を作る
- 下塗りの色を、元の色から作り直してよい(ここでは明るさだけを残した墨の濃淡)
- palette と ci を使うと、色見本として、あとから look や --set-color で色を変えられる
"""
import sys

import numpy as np

import nazori
from nazori.drawplan import DrawPlan, mask_of

INK = (25, 22, 28)


def pressure(n: int) -> np.ndarray:
    """筆圧: 入りは細く、すぐ太くなり、抜けで細くなる(0〜1 の位置ごとの倍率)。"""
    t = np.linspace(0, 1, n)
    return np.clip(np.sin(np.pi * t ** 0.7) ** 0.6, 0.15, 1.0)


def main(src_path: str, out_path: str) -> None:
    img = nazori.load_image(src_path, 600)
    p = nazori.plan(img, nazori.Params(colors=6))
    H, W = p.H, p.W
    layer = {lp.name: lp for lp in p.layers}

    # 色見本を墨の濃淡に作り直す(明るさだけを残す)
    sumi = []
    for c in p.palette:
        v = int(0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2])
        v = int(255 - (255 - v) * 0.6)                     # 淡く
        sumi.append([v, v, min(255, v + 4)])
    d = DrawPlan(W, H, palette=sumi)
    d.layer("淡墨", draw="bucket")
    d.layer("筆", draw="lines")

    for pt in sorted(layer["下塗り"].items, key=lambda pt: -len(pt.pix)):
        d.fill("淡墨", mask=mask_of(pt.pix, W, H), ci=pt.ci, seed=pt.seed)
    for s in sorted(layer["線画"].items, key=lambda s: -s.length):
        w = np.maximum(1.0, s.ws * 1.3 * pressure(s.n))     # 元の太さ × 筆圧
        d.stroke("筆", s.xs, s.ys, w, INK)
    for it in layer["ベタ"].items:
        if hasattr(it, "pix"):
            d.fill("淡墨", mask=mask_of(it.pix, W, H), color=INK, seed=it.seed)
    d.save(out_path)
    print(out_path, d.steps, "手順")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
