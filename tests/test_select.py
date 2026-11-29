"""選択範囲の計算(nazori/layers/select.py)。小さな絵で、演算ごとの決まりを確かめる。

絵(120x120、白い紙): 細い黒の四角の枠(幅 3、面積およそ 700)、黒い円(半径 18 のベタ)、線のない赤い四角。
"""
import cv2
import numpy as np
import pytest

from nazori.errors import RecipeError
from nazori.layers.recipe import resolve_recipe
from nazori.layers.select import Context
from nazori.model import LayerPlan, Params, Patch

RED = (230, 60, 60)


@pytest.fixture(scope="module")
def ctx():
    img = np.full((120, 120, 3), 255, np.uint8)
    cv2.rectangle(img, (10, 10), (45, 45), (0, 0, 0), 3)
    cv2.circle(img, (90, 30), 18, (0, 0, 0), -1)
    img[80:110, 20:50] = RED
    c = Context(img, Params(max_width=8))
    c.stack = resolve_recipe([{"name": "base", "draw": "bucket"}, {"name": "me", "draw": "bucket"}], c.p)
    c.done["base"] = LayerPlan(c.stack[0], [Patch(np.arange(120 * 120), (60, 60), (255, 255, 255))])
    return c


def area(m) -> int:
    return int((m > 0.5).sum())


def test_primitives(ctx):
    ink, solid = ctx.sel("ink", "me"), ctx.sel("solid", "me")
    assert ink[30, 10] == 1 and ink[30, 90] == 1 and ink[95, 35] == 0   # 枠と円は線、赤は線でない
    assert solid[30, 90] == 1 and solid[30, 10] == 0                      # 太い円だけがベタ
    assert area(ctx.sel("all", "me")) == 120 * 120 and area(ctx.sel("none", "me")) == 0
    assert ctx.sel("ink", "me").dtype == np.float32
    with pytest.raises(RecipeError):
        ctx.sel("nose", "me")
    with pytest.raises(RecipeError):
        ctx.sel({"blur": "ink"}, "me")


def test_and_or_not(ctx):
    ink = ctx.sel("ink", "me")
    red = ctx.sel({"color": list(RED), "tol": 20}, "me")
    assert np.array_equal(ctx.sel({"not": "ink"}, "me"), 1 - ink)
    assert np.array_equal(ctx.sel({"or": ["ink", {"color": list(RED), "tol": 20}]}, "me"), np.maximum(ink, red))
    assert np.array_equal(ctx.sel({"and": ["ink", {"color": list(RED), "tol": 20}]}, "me"), np.minimum(ink, red))
    assert area(ctx.sel({"and": ["all", "ink"]}, "me")) == area(ink)


def test_color_tolerance(ctx):
    assert area(ctx.sel({"color": list(RED), "tol": 20}, "me")) == 30 * 30
    assert area(ctx.sel({"color": [240, 70, 70], "tol": 2}, "me")) == 0
    assert area(ctx.sel({"color": [240, 70, 70], "tol": 20}, "me")) == 30 * 30


def test_grow_shrink_min_area_smooth(ctx):
    ink = ctx.sel("ink", "me")
    grown = ctx.sel({"grow": ["ink", 2]}, "me")
    assert (grown >= ink).all() and area(grown) > area(ink)
    assert grown[30, 7] == 1 and grown[30, 4] == 0                       # 枠(x=9..11)から 2px ほどまで
    assert area(ctx.sel({"grow": ["ink", -1]}, "me")) == 120 * 120       # 負なら制限しない
    shrunk = ctx.sel({"shrink": ["ink", 3]}, "me")
    assert shrunk[30, 10] == 0 and shrunk[30, 90] == 1                   # 細い枠は消え、円の芯は残る
    big = ctx.sel({"min_area": ["ink", 900]}, "me")       # 円はおよそ 1000
    assert big[30, 10] == 0 and big[30, 90] == 1                         # 小さい塊(枠)を外す
    soft = ctx.sel({"smooth": "ink"}, "me")
    assert soft.min() >= 0 and soft.max() <= 1 and ((soft > 0.05) & (soft < 0.95)).any()


def test_compare_with_layers_below(ctx):
    """darker・lighter・differs は、下のレイヤーを描いた絵(ここでは白い紙)と比べる。"""
    darker = ctx.sel({"darker": 14}, "me")
    assert darker[30, 90] == 1 and darker[95, 35] == 1 and darker[100, 100] == 0
    assert area(ctx.sel({"lighter": 1}, "me")) == 0
    assert area(ctx.sel({"differs": 30}, "me")) == area(darker)


def test_layer_reference(ctx):
    assert area(ctx.sel({"layer": "base"}, "me")) == 120 * 120
    with pytest.raises(RecipeError):
        ctx.sel({"layer": "me"}, "me")   # まだ描いていない


def test_islands_and_light_lines_come_from_planning():
    """islands は下塗りが残した島、light_lines は黒の上の明るい細い線(黒猫の白いひげ)。"""
    img = np.full((120, 120, 3), 230, np.uint8)
    cv2.circle(img, (60, 60), 45, (20, 20, 20), -1)
    cv2.line(img, (30, 70), (90, 72), (245, 245, 245), 2)
    c = Context(img, Params())
    light = c.sel("light_lines", "me")
    assert light[68:75, 60].any() and area(light) < 200 and area(light[:60]) == 0
    assert area(c.sel("islands", "me")) == 0                             # 下塗りを計画する前は空
    assert area(Context(img, Params(keep_details=False)).sel("light_lines", "me")) == 0
