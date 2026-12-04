"""独自の描き方の例: 下書き → 清書。なぞり描きの解析を土台に、描く順と見せ方を変える。

    uv run --project <nazori> python drawplan_sketch.py nazori/cat.png nazori/cat_sketch.plan.json

1. 薄い青の鉛筆で、少し揺らした下書きの線を、大きな形から引く
2. 下塗りを、広い所から順に塗る
3. 清書の線(元の線画)を、上から下へ引く

覚えること:
- nazori.plan(img) の結果から材料を取る: レイヤー(lp.name・lp.items・lp.mask)、線(Stroke: xs・ys・ws・color)、
  塗り(Patch: pix=画素の番号・seed・ci)、色見本(plan.palette)
- 同じ線を、色や太さを変えて何度使ってもよい。描く順は自由に並べ替えられる
- 塗りの画素の番号は mask_of(pt.pix, W, H) で 2 値の配列(mask)に戻せる
"""
import sys

import numpy as np

import nazori
from nazori.drawplan import DrawPlan, mask_of


def main(src_path: str, out_path: str) -> None:
    img = nazori.load_image(src_path, 600)
    p = nazori.plan(img, nazori.Params())
    H, W = p.H, p.W
    layer = {lp.name: lp for lp in p.layers}
    lines = layer["線画"].items
    rng = np.random.default_rng(3)

    d = DrawPlan(W, H, palette=p.palette)
    d.layer("下塗り", draw="bucket")
    d.layer("下書き", draw="lines", blend="multiply", opacity=0.5)
    d.layer("線画", draw="lines", mask=layer["線画"].mask)

    # 1) 下書き: 長い線(大きな形)から。点を少し揺らし、細く薄く
    for s in sorted(lines, key=lambda s: -s.length):
        jitter = rng.normal(0, 1.2, size=(2,))              # 線ごとに少しずらす(手で描いた感じ)
        d.stroke("下書き", s.xs + jitter[0], s.ys + jitter[1], 1.2, (90, 130, 200))

    # 2) 下塗り: 広い所から
    for pt in sorted(layer["下塗り"].items, key=lambda pt: -len(pt.pix)):
        d.fill("下塗り", mask=mask_of(pt.pix, W, H), ci=pt.ci, seed=pt.seed)

    # 3) 清書: 上から下へ(線のいちばん上の点の高さで並べる)
    for s in sorted(lines, key=lambda s: float(s.ys.min())):
        d.stroke("線画", s.xs, s.ys, s.ws, s.color)
    d.save(out_path)
    print(out_path, d.steps, "手順")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
