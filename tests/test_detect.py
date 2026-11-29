"""線を拾う部品(nazori/detect)。図形を一つずつ描いた小さな絵で、拾い方とたどり方を確かめる。"""
import cv2
import numpy as np
import pytest
from skimage.morphology import skeletonize

from nazori.detect.ink import auto_max_width, ink_mask, remove_small, solid_mask
from nazori.detect.skeleton import clean_stairs
from nazori.detect.trace import smooth1, trace_paths


def canvas(draw, size=(100, 160)) -> np.ndarray:
    g = np.full(size, 240, np.uint8)
    draw(g)
    return g.astype(np.float32)


def paths_of(gray):
    ink = ink_mask(gray, 50)
    dist = cv2.distanceTransform(ink.astype(np.uint8), cv2.DIST_L2, 3)
    sk = clean_stairs(skeletonize(ink).astype(np.uint8))
    return ink, dist, sk, trace_paths(sk, dist)


def test_ink_mask_finds_dark_lines_but_not_light_colors():
    gray = canvas(lambda g: (cv2.line(g, (20, 50), (140, 50), 20, 3), cv2.circle(g, (80, 80), 12, 200, -1)))
    ink = ink_mask(gray, 50)
    assert ink[50, 80] and not ink[80, 80] and not ink[10, 10]
    faint = canvas(lambda g: cv2.line(g, (20, 50), (140, 50), 170, 2))
    assert ink_mask(faint, 90)[50, 80] and not ink_mask(faint, 10)[50, 80]   # 感度で薄い線を拾うか決まる


def test_straight_line_is_one_path_with_two_free_ends():
    _, _, _, paths = paths_of(canvas(lambda g: cv2.line(g, (20, 50), (140, 50), 20, 4)))
    assert len(paths) == 1
    p = paths[0]
    assert p["freeA"] and p["freeB"] and len(p["px"]) > 100


def test_closed_ring_has_no_free_ends():
    _, _, _, paths = paths_of(canvas(lambda g: cv2.circle(g, (80, 50), 30, 20, 3)))
    assert len(paths) == 1 and not paths[0]["freeA"] and not paths[0]["freeB"]


def test_branches_are_joined_where_the_direction_continues():
    """T 字: 横棒の左右は向きがそろうので一本につなぎ、縦棒は別の線になる。"""
    _, _, _, paths = paths_of(canvas(lambda g: (cv2.line(g, (20, 30), (140, 30), 20, 3),
                                                cv2.line(g, (80, 30), (80, 90), 20, 3))))
    assert len(paths) == 2
    longest = max(paths, key=lambda p: len(p["px"]))
    xs = [v % 160 for v in longest["px"]]
    assert min(xs) < 30 and max(xs) > 130


@pytest.mark.parametrize("width, lo, hi", [(3, 6, 9), (9, 11, 15)])   # 縁のぼけも線に入るので、描いた幅より少し太い
def test_auto_max_width_follows_line_width(width, lo, hi):
    def draw(g):
        for y in (20, 50, 80):
            cv2.line(g, (10, y), (150, y), 20, width)
    _, dist, sk, _ = paths_of(canvas(draw))
    assert lo <= auto_max_width(dist, sk) <= hi
    assert auto_max_width(dist, np.zeros_like(sk)) == 7.0      # 線がなければ既定


def test_big_solids_do_not_inflate_max_width():
    """大きなベタ(黒猫の体)が多くても、線の最大幅は線の太さで決まる(上限の 30 に張り付かない)。"""
    def lines(g):
        for y in (15, 40, 65, 90):
            cv2.line(g, (10, y), (150, y), 20, 3)
    _, dist, sk, _ = paths_of(canvas(lines, (100, 300)))
    thin = auto_max_width(dist, sk)

    def with_blobs(g):
        lines(g)
        cv2.circle(g, (220, 50), 45, 20, -1)
        cv2.ellipse(g, (270, 50), (25, 45), 0, 0, 360, 20, -1)
    _, dist, sk, _ = paths_of(canvas(with_blobs, (100, 300)))
    assert auto_max_width(dist, sk) <= thin + 2


def test_solid_mask_keeps_thick_blobs_only():
    gray = canvas(lambda g: (cv2.line(g, (10, 20), (150, 20), 20, 4), cv2.circle(g, (80, 65), 25, 20, -1)))
    ink = ink_mask(gray, 50)
    solid = solid_mask(ink, 8)
    assert solid[65, 80] and solid[65, 57] and not solid[20, 40]   # 円は縁まで、細い線は入らない
    assert not solid_mask(ink, 80).any()


def test_remove_small_and_smooth():
    m = np.zeros((20, 20), bool)
    m[2, 2] = True
    m[10:15, 10:15] = True
    out = remove_small(m, 4)
    assert not out[2, 2] and out[12, 12]
    a = np.array([0, 0, 10, 0, 0], float)
    s = smooth1(a, 1, True)
    assert len(s) == 5 and s[0] == 0 and s[-1] == 0 and s[2] == pytest.approx(10 / 3)
    assert len(smooth1(np.array([1.0, 2.0]), 3, False)) == 2   # 短い線でも長さが変わらない
