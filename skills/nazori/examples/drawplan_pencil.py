"""独自の描き方の例: なぞり描きの線画と下塗りに、鉛筆の斜線(暗い所ほど細かく重ねる)を足した描く計画を書き出す。

    uv run --project <nazori> python drawplan_pencil.py nazori/cat.png nazori/cat_pencil.plan.json

書き出した計画は、ソルバニーのパネルなら道具 play で、コマンドなら `nazori play` で描く。
自分で描き方を作るときは、この形をまねる: DrawPlan にレイヤーを並べ、描く順に stroke(ペン)と fill(バケツ)を足す。
"""
import sys

import numpy as np

import nazori
from nazori.drawplan import DrawPlan


def hatch_strokes(mask: np.ndarray, angle_deg: float, spacing: float, step: float = 2.0):
    """mask の中だけに、angle の向きの平行な線を spacing おきに引く。線の点の列(xs, ys)を返す。"""
    H, W = mask.shape
    a = np.deg2rad(angle_deg)
    d, n = np.array([np.cos(a), np.sin(a)]), np.array([-np.sin(a), np.cos(a)])
    c = np.array([W / 2, H / 2])
    R = np.hypot(W, H) / 2
    for off in np.arange(-R, R, spacing):
        t = np.arange(-R, R, step)
        pts = c + off * n + t[:, None] * d
        x, y = pts[:, 0], pts[:, 1]
        inside = (x >= 0) & (y >= 0) & (x < W) & (y < H)
        ok = np.zeros(len(t), bool)
        ok[inside] = mask[y[inside].astype(int), x[inside].astype(int)]
        # 続いている所ごとに 1 本の線にする
        edges = np.flatnonzero(np.diff(np.r_[0, ok.astype(int), 0]))
        for s, e in zip(edges[::2], edges[1::2]):
            if e - s >= 4:
                yield x[s:e], y[s:e]


def main(src_path: str, out_path: str) -> None:
    img = nazori.load_image(src_path, 600)
    p = nazori.plan(img, nazori.Params())                  # なぞり描きの解析(線画・下塗り)を土台にする
    H, W = p.H, p.W
    base = next(lp for lp in p.layers if lp.name == "下塗り")
    lines = next(lp for lp in p.layers if lp.name == "線画")
    d = DrawPlan(W, H, palette=p.palette)
    d.layer("下塗り", draw="bucket")
    d.layer("鉛筆", draw="lines", blend="multiply", opacity=0.8, clip=True)   # 斜線は下塗りの上だけに
    d.layer("線画", draw="lines", mask=lines.mask)
    for s in lines.items:                                   # 1) 線画
        d.stroke("線画", s.xs, s.ys, s.ws, s.color)
    for pt in base.items:                                   # 2) 下塗り
        m = np.zeros(W * H, bool)
        m[pt.pix] = True
        d.fill("下塗り", mask=m.reshape(H, W), ci=pt.ci, seed=pt.seed)
    gray = img.astype(float) @ [0.299, 0.587, 0.114]       # 3) 暗い所ほど斜線を重ねる
    for limit, angle, spacing in ((170, 45, 7), (120, -45, 6), (80, 0, 5)):
        for xs, ys in hatch_strokes(gray < limit, angle, spacing):
            d.stroke("鉛筆", xs, ys, 1.2, (90, 90, 100))
    d.save(out_path)
    print(out_path, len(d.doc["steps"]), "手順")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
