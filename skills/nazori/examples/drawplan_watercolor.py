"""独自の描き方の例: 水彩。色を半透明で 2〜3 回重ね、縁を少し濃く・はみ出させる。線は細い色鉛筆。

    uv run --project <nazori> python drawplan_watercolor.py nazori/cat.png nazori/cat_watercolor.plan.json

覚えること:
- alpha が 1 より小さい塗りは、同じレイヤーのそれまでの色(無ければ紙の白)に重なる。重ねるほど濃くなる
- 形は OpenCV で変えてから渡せる(広げる cv2.dilate・縮める cv2.erode)。縁だけの形は「広げた形 − 縮めた形」
- 線の色を元の色より明るくすると、色鉛筆のような柔らかい線になる
- 暗いベタ(solid)は水彩にしにくいので、そこは不透明で塗る
"""
import sys

import cv2
import numpy as np

import nazori
from nazori.drawplan import DrawPlan, mask_of

K = np.ones((5, 5), np.uint8)


def main(src_path: str, out_path: str) -> None:
    img = nazori.load_image(src_path, 600)
    p = nazori.plan(img, nazori.Params())
    H, W = p.H, p.W
    layer = {lp.name: lp for lp in p.layers}

    d = DrawPlan(W, H)
    d.layer("水彩", draw="bucket")
    d.layer("ベタ", draw="bucket")
    d.layer("色鉛筆", draw="lines")

    for pt in sorted(layer["下塗り"].items, key=lambda pt: -len(pt.pix)):
        m = mask_of(pt.pix, W, H).astype(np.uint8)            # OpenCV で形を変えるので 0/1 の配列に
        if m.sum() < 30:
            continue
        color = tuple(int(v) for v in p.palette[pt.ci])
        grown = cv2.dilate(m, K) > 0                     # 1 回目: 少しはみ出して薄く
        d.fill("水彩", mask=grown, color=color, alpha=0.45, seed=pt.seed)
        core = cv2.erode(m, K, iterations=2) > 0           # 2 回目: 内側をもう一度(重なって濃くなる)
        if core.any():
            d.fill("水彩", mask=core, color=color, alpha=0.35, seed=pt.seed)
        edge = (m > 0) & ~(cv2.erode(m, K) > 0)            # 3 回目: 縁だけ(水彩の縁が濃くなる感じ)
        if edge.any():
            d.fill("水彩", mask=edge, color=color, alpha=0.3)

    for it in layer["ベタ"].items:                        # 黒いベタは不透明で(BetaFill は pix と color を持つ)
        if hasattr(it, "pix"):
            d.fill("ベタ", mask=mask_of(it.pix, W, H), color=it.color, seed=it.seed)

    for s in layer["線画"].items:                         # 線: 元の色を明るくして細く
        soft = tuple(int(v + (255 - v) * 0.35) for v in s.color)
        d.stroke("色鉛筆", s.xs, s.ys, np.maximum(1.0, s.ws * 0.6), soft)
    d.save(out_path)
    print(out_path, d.steps, "手順")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
