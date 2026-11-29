"""試験に使う絵を描く。どれもこのスクリプトが図形を並べて描いた絵で、リポジトリと同じ MIT ライセンス。

    uv run python tests/data/make_data.py

描いた PNG はリポジトリに入れてある(OpenCV の版で縁のなめらかさが少し変わると、基準画像との比較がずれるため)。
絵を変えたときは、tests/make_golden.py で基準画像も作り直す。

- blackcat.png: 黒猫(大きなベタ、ベタの中の目=島、黒の上の白いひげ=明るい線、首輪の鈴などの細部)
- town.png: 雨の町(線と小さな領域がたくさん。屋根・窓・木の葉・傘、斜めの細い雨の線)
- shaded.png: 陰影のある絵(なめらかな空のグラデーション、線のない影の境目、茶色の線)
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).parent
SZ = 512
SH = 4  # 座標を 16 倍の固定小数で渡す(shift=4)


def P(x, y):
    return (int(round(x * 16)), int(round(y * 16)))


def pts(seq):
    return np.array([P(x, y) for x, y in seq], np.int32)


def bez(p0, p1, p2, n=24):
    t = np.linspace(0, 1, n)[:, None]
    p0, p1, p2 = map(np.array, (p0, p1, p2))
    return [tuple(v) for v in (1 - t) ** 2 * p0 + 2 * (1 - t) * t * p1 + t ** 2 * p2]


class Canvas:
    def __init__(self, bg):
        self.img = np.zeros((SZ, SZ, 3), np.uint8)
        self.img[:] = bg

    def poly(self, seq, fill=None, line=None, lw=4, closed=True):
        a = pts(seq)
        if fill is not None:
            cv2.fillPoly(self.img, [a], fill, cv2.LINE_AA, SH)
        if line is not None:
            cv2.polylines(self.img, [a], closed, line, lw, cv2.LINE_AA, SH)

    def ell(self, c, ax, fill=None, line=None, lw=4, ang=0):
        if fill is not None:
            cv2.ellipse(self.img, P(*c), P(*ax), ang, 0, 360, fill, -1, cv2.LINE_AA, SH)
        if line is not None:
            cv2.ellipse(self.img, P(*c), P(*ax), ang, 0, 360, line, lw, cv2.LINE_AA, SH)

    def line(self, a, b, col, lw):
        cv2.line(self.img, P(*a), P(*b), col, lw, cv2.LINE_AA, SH)

    def shade(self, base_mask, shadow_mask, col):
        """base の形の中で、shadow の所だけを col で塗る(影の境目には線を引かない)。"""
        m = (base_mask > 127) & (shadow_mask > 127)
        self.img[m] = col


def mask_of(draw):
    m = np.zeros((SZ, SZ), np.uint8)
    draw(m)
    return m


def blackcat() -> np.ndarray:
    K = (22, 20, 26)
    c = Canvas((236, 214, 200))
    # 窓と空
    c.poly([(300, 40), (480, 40), (480, 220), (300, 220)], (170, 210, 240), K, 5)
    c.line((390, 40), (390, 220), K, 5)
    c.line((300, 130), (480, 130), K, 5)
    c.ell((440, 80), (18, 18), (255, 214, 110), K, 3)
    # 床
    c.poly([(-5, 400), (517, 400), (517, 517), (-5, 517)], (180, 130, 96), K, 4)
    for x in range(40, 512, 90):
        c.line((x, 400), (x - 30, 512), K, 3)
    # クッション
    c.ell((200, 405), (150, 34), (110, 150, 210), K, 5)
    # 黒猫: しっぽ・体・頭・耳(ベタ)
    tail = bez((290, 390), (380, 380), (360, 300)) + bez((360, 300), (345, 260), (380, 240))
    cv2.polylines(c.img, [pts(tail)], False, K, 22, cv2.LINE_AA, SH)
    c.ell((200, 330), (92, 78), K)
    c.ell((200, 205), (78, 66), K)
    c.poly([(135, 175), (140, 108), (182, 150)], K)
    c.poly([(265, 175), (260, 108), (218, 150)], K)
    c.poly([(146, 160), (149, 125), (170, 148)], (230, 150, 160))
    c.poly([(254, 160), (251, 125), (230, 148)], (230, 150, 160))
    # 目(黒の中の島)と、目の光
    for x in (170, 230):
        c.ell((x, 200), (17, 21), (200, 220, 70))
        c.ell((x, 202), (6, 15), K)
        c.ell((x - 5, 193), (3, 3), (255, 255, 255))
    c.poly([(193, 228), (207, 228), (200, 237)], (240, 140, 160))
    # 白いひげ(黒の上の明るい細い線)
    for y0, y1 in ((232, 226), (240, 242), (248, 258)):
        c.line((178, y0), (128, y1), (245, 245, 245), 2)
        c.line((222, y0), (272, y1), (245, 245, 245), 2)
    # 首輪と鈴
    c.poly(bez((140, 262), (200, 290), (260, 262)) + bez((262, 276), (200, 306), (138, 276)), (220, 50, 60), K, 3)
    c.ell((200, 300), (11, 11), (250, 205, 60), K, 3)
    c.line((193, 303), (207, 303), K, 2)
    # 植木鉢と葉
    c.poly([(400, 330), (470, 330), (458, 400), (412, 400)], (205, 110, 70), K, 4)
    for ang, col in ((-35, (80, 160, 90)), (0, (60, 140, 80)), (35, (95, 175, 100))):
        c.ell((435, 290), (14, 42), col, K, 3, ang)
    return c.img


def town() -> np.ndarray:
    K = (30, 32, 40)
    rng = np.random.default_rng(3)
    c = Canvas((176, 190, 205))
    # 雲
    for x, y, r in ((60, 60, 34), (100, 50, 40), (145, 62, 30), (330, 45, 36), (380, 40, 44), (430, 55, 30)):
        c.ell((x, y), (r, r * 0.7), (226, 230, 236), K, 3)
    # 道
    c.poly([(-5, 400), (517, 400), (517, 517), (-5, 517)], (120, 124, 130), K, 4)
    for x in range(20, 512, 80):
        c.poly([(x, 456), (x + 40, 456), (x + 40, 462), (x, 462)], (240, 240, 235))
    # 家(屋根・壁・窓・戸)
    houses = [(20, 230, 140, (235, 210, 170), (180, 70, 60)), (175, 190, 150, (210, 225, 235), (70, 90, 150)),
              (340, 250, 150, (240, 230, 200), (90, 130, 80))]
    for x, top, w, wall, roof in houses:
        c.poly([(x, top), (x + w, top), (x + w, 400), (x, 400)], wall, K, 4)
        c.poly([(x - 12, top), (x + w / 2, top - 70), (x + w + 12, top)], roof, K, 4)
        for k in range(1, 5):  # 屋根の瓦の線
            c.line((x + w / 2 - k * w / 10, top - 70 + k * 14), (x + w / 2 + k * w / 10, top - 70 + k * 14), K, 2)
        for row in range(2):
            for col in range(3):
                wx, wy = x + 14 + col * (w - 28) / 3, top + 18 + row * 58
                ww = (w - 28) / 3 - 10
                c.poly([(wx, wy), (wx + ww, wy), (wx + ww, wy + 36), (wx, wy + 36)], (250, 225, 130), K, 3)
                c.line((wx + ww / 2, wy), (wx + ww / 2, wy + 36), K, 2)
        c.poly([(x + w / 2 - 16, 350), (x + w / 2 + 16, 350), (x + w / 2 + 16, 400), (x + w / 2 - 16, 400)],
               (150, 100, 70), K, 3)
    # 木
    c.poly([(490, 400), (500, 400), (500, 300), (490, 300)], (130, 90, 60), K, 3)
    for k in range(9):
        a = k / 9 * 2 * np.pi
        c.ell((495 + 26 * np.cos(a), 270 + 22 * np.sin(a)), (16, 16), (70 + 10 * (k % 3), 150, 80), K, 2)
    # 傘をさす人
    c.poly(bez((60, 380), (110, 320), (160, 380)) + [(60, 380)], (230, 80, 120), K, 4)
    for x in (85, 110, 135):
        c.line((110, 335), (x, 380), K, 2)
    c.line((110, 380), (110, 420), K, 3)
    c.ell((110, 395), (10, 10), (250, 220, 190), K, 3)
    c.poly([(98, 405), (122, 405), (128, 455), (92, 455)], (240, 200, 60), K, 3)
    # 水たまり
    for x, y in ((250, 480), (400, 490), (40, 488)):
        c.ell((x, y), (36, 8), (150, 175, 210), K, 2)
    # 雨(斜めの細い線)
    for _ in range(90):
        x, y = rng.uniform(0, SZ), rng.uniform(0, 400)
        c.line((x, y), (x - 6, y + 18), (70, 80, 120), 1)
    return c.img


def shaded() -> np.ndarray:
    L = (70, 40, 35)  # 茶色の線
    c = Canvas((0, 0, 0))
    # 空: 上から下へなめらかに(線なし)
    t = np.linspace(0, 1, SZ)[:, None]
    top, bot = np.array([120, 110, 190]), np.array([250, 180, 130])
    c.img[:] = (top * (1 - t) + bot * t)[:, None, :].astype(np.uint8)
    c.ell((390, 300), (46, 46), (255, 235, 170))
    # 丘(明るい面と、線のない影)
    hill = [(-5, 330)] + bez((-5, 330), (200, 260), (517, 340)) + [(517, 517), (-5, 517)]
    base = mask_of(lambda m: cv2.fillPoly(m, [pts(hill)], 255, cv2.LINE_8, SH))
    c.poly(hill, (120, 170, 90), L, 4)
    c.shade(base, mask_of(lambda m: cv2.ellipse(m, P(420, 470), P(220, 120), 0, 0, 360, 255, -1, cv2.LINE_8, SH)),
            (80, 125, 70))
    # 人物(肩・首・顔・髪)
    shirt = [(120, 517), (140, 420), (250, 395), (360, 420), (380, 517)]
    base = mask_of(lambda m: cv2.fillPoly(m, [pts(shirt)], 255, cv2.LINE_8, SH))
    c.poly(shirt, (235, 235, 245), L, 4)
    c.shade(base, mask_of(lambda m: cv2.fillPoly(m, [pts([(250, 395), (380, 517), (250, 517)])], 255, cv2.LINE_8, SH)),
            (175, 175, 205))
    for a, b in (((200, 440), (215, 500)), ((300, 440), (290, 500))):  # しわ
        c.line(a, b, L, 2)
    c.poly([(225, 340), (275, 340), (275, 405), (225, 405)], (250, 215, 190), L, 3)
    c.shade(mask_of(lambda m: cv2.fillPoly(m, [pts([(225, 340), (275, 340), (275, 405), (225, 405)])], 255)),
            mask_of(lambda m: cv2.fillPoly(m, [pts([(225, 340), (275, 340), (275, 372), (225, 362)])], 255)),
            (215, 165, 150))
    face = mask_of(lambda m: cv2.ellipse(m, P(250, 270), P(78, 92), 0, 0, 360, 255, -1, cv2.LINE_8, SH))
    c.ell((250, 270), (78, 92), (250, 218, 195), L, 4)
    c.shade(face, mask_of(lambda m: cv2.ellipse(m, P(250, 190), P(110, 70), 0, 0, 360, 255, -1, cv2.LINE_8, SH)),
            (220, 170, 155))
    # 髪(明るい面・影・つや)
    hair = bez((165, 270), (150, 160), (250, 150)) + bez((250, 150), (350, 160), (335, 270)) + \
        bez((335, 270), (320, 210), (280, 205)) + bez((280, 205), (250, 230), (215, 205)) + \
        bez((215, 205), (180, 215), (165, 270))
    hb = mask_of(lambda m: cv2.fillPoly(m, [pts(hair)], 255, cv2.LINE_8, SH))
    c.poly(hair, (150, 95, 70), L, 4)
    c.shade(hb, mask_of(lambda m: cv2.ellipse(m, P(300, 240), P(60, 80), 0, 0, 360, 255, -1, cv2.LINE_8, SH)),
            (105, 62, 50))
    c.ell((225, 178), (26, 7), (205, 150, 120), ang=-20)
    # 目・眉・口・ほお
    for x in (220, 280):
        c.ell((x, 280), (12, 16), (255, 255, 255), L, 3)
        c.ell((x, 283), (7, 10), (90, 60, 120))
        c.ell((x - 3, 278), (2.5, 2.5), (255, 255, 255))
        c.line((x - 14, 255), (x + 12, 252), L, 3)
    c.line((240, 330), (260, 330), L, 3)
    for x in (200, 300):
        c.ell((x, 310), (16, 8), (245, 170, 170))
    # 手前の花(花びら・影・中心)
    for fx, fy, col, sh in ((60, 470, (250, 250, 245), (210, 210, 220)), (450, 460, (245, 170, 190), (215, 130, 155))):
        for k in range(6):
            a = k / 6 * 2 * np.pi
            cx, cy = fx + 24 * np.cos(a), fy + 24 * np.sin(a)
            pm = mask_of(lambda m: cv2.ellipse(m, P(cx, cy), P(16, 16), 0, 0, 360, 255, -1, cv2.LINE_8, SH))
            c.ell((cx, cy), (16, 16), col, L, 3)
            c.shade(pm, mask_of(lambda m: cv2.ellipse(m, P(cx + 7, cy + 7), P(12, 12), 0, 0, 360, 255, -1)), sh)
        c.ell((fx, fy), (13, 13), (250, 200, 60), L, 3)
    return c.img


def main() -> None:
    for name, fn in (("blackcat", blackcat), ("town", town), ("shaded", shaded)):
        img = fn()
        cv2.imwrite(str(HERE / f"{name}.png"), cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
        print(name, img.shape)


if __name__ == "__main__":
    main()
