"""計画(解析)の振る舞い。試験の絵で、レシピのレイヤーが狙いどおりのものを拾うかを確かめる。

基準画像との比較(test_golden.py)は「変わっていないか」を見る。ここは「何を描くか」を見る。
"""
import time

import numpy as np
import pytest
from conftest import finish

import nazori
from nazori.model import BetaFill, Patch, Stroke

_plans: dict = {}


def planned(sources, name, recipe="default", **kw):
    key = (name, recipe, tuple(sorted(kw.items())))
    if key not in _plans:
        _plans[key] = nazori.plan(sources[name], nazori.Params(**kw), recipe=nazori.RECIPES[recipe])
    return _plans[key]


def layer(plan, name):
    return next(lp for lp in plan.layers if lp.name == name)


def test_layers_follow_the_recipe(sources):
    for recipe in ("default", "shade"):
        p = planned(sources, "town", recipe)
        want = [ly["name"] for ly in nazori.recipes.get(recipe)["layers"]]
        assert [lp.name for lp in p.layers] == want
    p = planned(sources, "town")
    assert all(isinstance(it, Patch) and it.ci is not None for it in layer(p, "下塗り").items)
    assert all(isinstance(it, Stroke) for it in layer(p, "線画").items)
    assert layer(p, "線画").mask is not None and layer(p, "下塗り").mask is None


def test_black_cat_solid_islands_and_whiskers(sources):
    p = planned(sources, "blackcat")
    beta = layer(p, "ベタ").items
    assert any(isinstance(it, BetaFill) and it.pix.size > 5000 for it in beta)   # 体と頭はベタ
    finishes = layer(p, "仕上げ").items
    assert sum(np.mean(s.color) > 200 for s in finishes) >= 6                    # 白いひげ(左右 3 本ずつ)を明るいペンで
    assert p.max_width < 20                                                       # 大きなベタに引っ張られない
    img = finish(p).compose(show_cursor=False)
    eye = img[200, 158].astype(int)                                               # 黒の中の目は島として残る
    assert eye[0] > 150 and eye[1] > 150 and eye[2] < 140, eye
    assert img[330, 200].max() < 60                                               # 体は黒のまま


def test_keep_details_off_drops_islands_and_white_pen(sources):
    p = planned(sources, "blackcat", keep_details=False)
    assert layer(p, "仕上げ").items == []


def test_busy_town_has_many_lines_and_regions(sources):
    p = planned(sources, "town")
    assert len(layer(p, "線画").items) > 120          # 屋根・窓・雨の線
    assert len(layer(p, "下塗り").items) > 60          # 窓ひとつひとつが領域
    fewer = planned(sources, "town", merge=80)
    assert len(layer(fewer, "下塗り").items) < len(layer(p, "下塗り").items)   # merge を上げると小さな所をまとめる


def test_shade_recipe_puts_shadows_on_their_own_layer(sources):
    p = planned(sources, "shaded", "shade")
    shade = layer(p, "影")
    assert shade.spec["blend"] == "multiply" and shade.spec["clip"] and shade.items
    assert all(isinstance(it, Patch) and it.color is not None for it in shade.items)
    flat = planned(sources, "shaded", "shade")
    assert len(flat.palette) <= len(planned(sources, "shaded").palette)      # 下塗りは明るさを無視してまとめる


def test_line_scale_and_colors(sources):
    thin = planned(sources, "town", line_scale=0.3)
    thick = planned(sources, "town", line_scale=1.0)
    w = [np.median(np.concatenate([s.ws for s in layer(q, "線画").items])) for q in (thin, thick)]
    assert w[0] < w[1] * 0.6
    assert len(planned(sources, "town", colors=4).palette) <= 4


def test_edge_mode_draws_outlines_of_photos(sources):
    p = planned(sources, "shaded", mode="edge")
    lines = layer(p, "線画").items
    assert lines and layer(p, "ベタ").items == []
    assert np.median(np.concatenate([s.ws for s in lines])) < 2.5             # 写真の輪郭は細い線で引く


@pytest.mark.parametrize("name", ["bunny", "town"])
def test_planning_is_fast_enough(sources, name):
    t = time.time()
    nazori.plan(sources[name], nazori.Params())
    assert time.time() - t < 3.0  # 要件は 600 px で 2 秒。試験の機械の揺れを見込んで少し余裕を持たせる
