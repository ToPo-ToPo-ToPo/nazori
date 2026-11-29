"""見本の絵(ウサギ)。"""
from __future__ import annotations

import math

import cv2
import numpy as np


def sample_image() -> np.ndarray:
    """見本のウサギ(600x600, RGB)。"""
    S = 4  # 座標を 16 倍の固定小数で渡す(shift=4)
    img = np.full((600, 600, 3), (191, 225, 238), np.uint8)
    K = (27, 24, 32)

    def P(x, y):
        return (int(round(x * 16)), int(round(y * 16)))

    def ell(c, ax, ang, fill, lw=6, outline=True):
        cv2.ellipse(img, P(*c), P(*ax), ang, 0, 360, fill, -1, cv2.LINE_AA, S)
        if outline:
            cv2.ellipse(img, P(*c), P(*ax), ang, 0, 360, K, lw, cv2.LINE_AA, S)

    def poly(pts, fill, lw=5, closed=True):
        arr = np.array([P(x, y) for x, y in pts], np.int32)
        if fill is not None:
            cv2.fillPoly(img, [arr], fill, cv2.LINE_AA, S)
        cv2.polylines(img, [arr], closed, K, lw, cv2.LINE_AA, S)

    def bez(p0, p1, p2, n=24):
        t = np.linspace(0, 1, n)[:, None]
        p0, p1, p2 = map(np.array, (p0, p1, p2))
        return list(map(tuple, (1 - t) ** 2 * p0 + 2 * (1 - t) * t * p1 + t ** 2 * p2))

    # 太陽・雲・地面
    ell((505, 92), (52, 52), 0, (255, 211, 106), 5)
    cloud = bez((40, 150), (20, 100), (100, 115)) + bez((100, 115), (140, 70), (170, 125)) + \
        bez((170, 125), (215, 140), (175, 162)) + [(55, 162)]
    poly(cloud, (255, 255, 255), 4)
    ground = bez((-10, 520), (160, 480), (330, 515)) + bez((330, 515), (480, 545), (610, 505)) + [(610, 610), (-10, 610)]
    poly(ground, (158, 211, 138), 5)
    # 耳
    for cx, ang in ((232, -15), (368, 15)):
        ell((cx, 160), (40, 108), ang, (251, 251, 251), 6)
        r = math.radians(ang)
        ell((cx - 12 * math.sin(r), 160 + 12 * math.cos(r)), (20, 76), ang, (246, 169, 187), 4)
    # 体と腕
    ell((300, 492), (125, 98), 0, (251, 251, 251), 6)
    ell((205, 470), (28, 40), 29, (251, 251, 251), 5)
    ell((395, 470), (28, 40), -29, (251, 251, 251), 5)
    # にんじん
    c, s_ = math.cos(0.55), math.sin(0.55)

    def rot(x, y):
        return (430 + x * c - y * s_, 455 + x * s_ + y * c)

    for a in (-26, 0, 26):
        ar = math.radians(a)
        ell(rot(-42 * math.sin(ar) * -1, -42 * math.cos(ar)), (9, 22), math.degrees(0.55) + a, (74, 166, 90), 4)
    poly([rot(-20, -18), rot(0, -26), rot(20, -18), rot(2, 78), rot(-2, 78)], (243, 138, 43), 5)
    for y0 in (8, 30, 52):
        poly([rot(-8, y0), rot(4, y0)], None, 3, closed=False)
    # 頭
    ell((300, 305), (152, 124), 0, (251, 251, 251), 6)
    # マフラー
    poly(bez((170, 400), (300, 460), (430, 400)) + bez((438, 428), (300, 495), (162, 428)), (228, 72, 79), 5)
    poly([(350, 440), (372, 520), (334, 526), (322, 448)], (228, 72, 79), 5)
    for y in (470, 495):
        poly([(328 + (y - 448) * .17, y), (362 + (y - 448) * .25, y - 3), (364 + (y - 440) * .25, y + 9),
              (330 + (y - 440) * .17, y + 12)], (255, 231, 160), 3)
    # 目(ベタ)とハイライト
    for x in (242, 358):
        ell((x, 300), (21, 27), 0, K, outline=False)
        ell((x - 8, 290), (7, 7), 0, (255, 255, 255), outline=False)
    # ほお(線なし)
    for x in (198, 402):
        ell((x, 350), (26, 15), 0, (248, 179, 194), outline=False)
    # 鼻・口・ひげ・前髪
    poly([(287, 334), (313, 334), (300, 348)], (240, 122, 152), 4)
    poly([(300, 348), (300, 360)], None, 4, closed=False)
    poly(bez((276, 360), (288, 374), (300, 360)) + bez((300, 360), (312, 374), (324, 360)), None, 4, closed=False)
    for a, b in (((150, 320), (198, 328)), ((148, 342), (196, 340)), ((450, 320), (402, 328)), ((452, 342), (404, 340))):
        poly([a, b], None, 3, closed=False)
    poly(bez((282, 188), (290, 160), (312, 166)), None, 4, closed=False)
    poly(bez((300, 186), (318, 168), (330, 186)), None, 4, closed=False)
    # 花
    for (x, y), col in (((70, 560), (255, 255, 255)), ((140, 575), (201, 162, 255)), ((540, 565), (255, 255, 255))):
        for i in range(5):
            a = i * 2 * math.pi / 5
            ell((x + math.cos(a) * 11, y + math.sin(a) * 11), (9, 9), 0, col, 3)
        ell((x, y), (7, 7), 0, (255, 211, 106), 3)
    return img
