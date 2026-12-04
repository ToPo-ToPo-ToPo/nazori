"""描く計画の基本: 元の絵なしで、図形を一から描く(丘と太陽と家)。

    uv run --project <nazori> python drawplan_basics.py nazori/basics.plan.json

覚えること:
- DrawPlan(幅, 高さ, palette=…) を作り、layer() で重なりの順(下から)にレイヤーを並べる
- fill() でバケツ(形は polygon か mask。色は color か、palette の番号 ci)、stroke() でペン。呼んだ順に描く
- seed(起点)を決めると、そこから流し込むように塗る。決めなければ形の真ん中から
- blend・opacity・clip でレイヤーの重ね方を決める(ここでは影を乗算で重ね、下塗りにクリッピング)
"""
import sys

import numpy as np

from nazori.drawplan import DrawPlan

W, H = 480, 320
SKY, GRASS, SUN, WALL, ROOF = range(5)          # palette の番号(あとから色見本で色を変えられる)


def circle(cx: float, cy: float, r: float, n: int = 48) -> list[list[float]]:
    """円を n 角形の輪(点の並び)にする。polygon と stroke の両方に使う。"""
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return [[cx + r * np.cos(a), cy + r * np.sin(a)] for a in t]


def main(out_path: str) -> None:
    d = DrawPlan(W, H, palette=[[190, 225, 242], [140, 200, 110], [255, 210, 90], [245, 235, 215], [200, 80, 70]])
    d.layer("下塗り", draw="bucket")
    d.layer("影", draw="bucket", blend="multiply", opacity=0.45, clip=True)   # 下塗りの上だけに出る
    d.layer("線画", draw="lines")

    # 1) 線画を先に引く(人の描き方と同じ順)。太さは数 1 つなら全部同じ、並びなら点ごと
    hill = [[0, 230], [120, 205], [240, 220], [360, 200], [480, 215]]
    d.stroke("線画", [p[0] for p in hill], [p[1] for p in hill], 3, (40, 40, 50))
    sun = circle(390, 70, 36) + [circle(390, 70, 36)[0]]                # 輪を閉じる
    d.stroke("線画", [p[0] for p in sun], [p[1] for p in sun], 3, (40, 40, 50))
    house = [[150, 220], [150, 160], [200, 120], [250, 160], [250, 220]]
    d.stroke("線画", [p[0] for p in house], [p[1] for p in house], 3, (40, 40, 50))

    # 2) 下塗り: 大きい所から。起点(seed)から流し込む
    d.fill("下塗り", polygon=[[[0, 0], [W, 0], [W, 230], [0, 230]]], ci=SKY, seed=(240, 40))
    d.fill("下塗り", polygon=[[[0, H], [0, 230]] + hill + [[W, H]]], ci=GRASS, seed=(240, 290))
    d.fill("下塗り", polygon=[circle(390, 70, 36)], ci=SUN)
    d.fill("下塗り", polygon=[[[150, 220], [150, 160], [250, 160], [250, 220]]], ci=WALL)
    d.fill("下塗り", polygon=[[[150, 160], [200, 120], [250, 160]]], ci=ROOF, seed=(200, 150))
    # 窓は穴あきの形: 輪を 2 つ重ねると、偶奇で内側が抜ける
    d.fill("下塗り", polygon=[[[170, 175], [195, 175], [195, 200], [170, 200]],
                              [[178, 183], [187, 183], [187, 192], [178, 192]]], color=(90, 110, 150))

    # 3) 影: 家の右側と丘のくぼみ。乗算で重ねるので、下の色が暗くなる
    d.fill("影", polygon=[[[225, 160], [250, 160], [250, 220], [225, 220]]], color=(150, 140, 170))
    d.fill("影", polygon=[[[0, 260], [480, 250], [480, 320], [0, 320]]], color=(170, 180, 160))

    d.save(out_path)
    print(out_path, d.steps, "手順")


if __name__ == "__main__":
    main(sys.argv[1])
