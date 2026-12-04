"""独自の描き方の例: 点描。元の絵の暗い所ほど点を多く打つ。点の色は元の絵から取る。なぞり描きの解析は使わない。

    uv run --project <nazori> python drawplan_stipple.py nazori/cat.png nazori/cat_stipple.plan.json [点の数]

覚えること:
- 元の絵は nazori.load_image で読む(RGB の配列。長い辺を 600 px 以下に)
- 点は dot()(長さのほとんど無い線)。色・大きさを点ごとに決められる
- 手順が多いと重い。点の数は数千までにし、描く順を決める(ここでは上から下へ、印刷機のように)
- 乱数は seed を決めて、何度でも同じ絵になるようにする
"""
import sys

import numpy as np

import nazori
from nazori.drawplan import DrawPlan


def main(src_path: str, out_path: str, count: int = 4000) -> None:
    img = nazori.load_image(src_path, 600)
    H, W = img.shape[:2]
    gray = img.astype(float) @ [0.299, 0.587, 0.114]
    weight = (1 - gray / 255) ** 1.5 + 0.02                # 暗い所ほど選ばれやすい(白い所にも少しだけ)
    rng = np.random.default_rng(7)
    idx = rng.choice(W * H, size=count, replace=False, p=(weight / weight.sum()).ravel())
    ys, xs = np.divmod(idx, W)
    order = np.lexsort((xs, ys // 8))                       # 8 px の帯ごとに、左から右へ

    d = DrawPlan(W, H)
    d.layer("点", draw="lines")
    for k in order:
        x, y = int(xs[k]), int(ys[k])
        size = 1.5 + 3.5 * (1 - gray[y, x] / 255)           # 暗い所ほど大きな点
        d.dot("点", x + 0.5, y + 0.5, size, img[y, x])
    d.save(out_path)
    print(out_path, d.steps, "手順")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 4000)
