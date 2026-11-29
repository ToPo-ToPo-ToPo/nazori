"""合成と再生(nazori/layers/compose.py)。手で組んだ小さな計画で、重ね方の決まりを確かめる。

紙は 20x10 の白。左半分(x < 10)を塗るバケツの「土台」と、全体を塗るバケツの「上」を重ねる。
"""
import numpy as np
import pytest

from nazori.layers.compose import Painter, blend_rgb
from nazori.layers.recipe import resolve_recipe
from nazori.model import LayerPlan, Params, Patch, Plan, Stroke

W, H = 20, 10
ALL = np.arange(W * H)
LEFT = np.array([y * W + x for y in range(H) for x in range(10)])


def plan(*layers, palette=None) -> Plan:
    specs = resolve_recipe([dict(spec, draw=spec.get("draw", "bucket")) for spec, _ in layers], Params())
    lps = [LayerPlan(s, items) for s, (_, items) in zip(specs, layers)]
    return Plan(W, H, np.full((H, W, 3), 255, np.uint8), lps, palette or [], [], 0)


def fill(pix, color, alpha=1.0, ci=None):
    return Patch(pix, (0.5, 0.5), None if ci is not None else color, ci, alpha)


def done(p: Plan, line_color=None) -> Painter:
    pt = Painter(p, line_color)
    pt.step(pt.total_units() + 1)
    assert pt.finished
    return pt


def px(img, x, y=5):
    return tuple(int(v) for v in img[y, x])


def near(got, want, tol=1):
    return all(abs(g - w) <= tol for g, w in zip(got, want))


def test_blend_formulas():
    b, s = np.array([0.5, 0.2, 1.0]), np.array([0.5, 0.5, 0.5])
    assert np.allclose(blend_rgb(b, s, "normal"), s)
    assert np.allclose(blend_rgb(b, s, "multiply"), b * s)
    assert np.allclose(blend_rgb(b, s, "screen"), 1 - (1 - b) * (1 - s))
    assert np.allclose(blend_rgb(b, s, "add"), np.minimum(1, b + s))


def test_normal_opacity_and_multiply():
    img = done(plan(({"name": "土台"}, [fill(LEFT, (200, 0, 0))]),
                    ({"name": "上", "opacity": 0.5}, [fill(ALL, (0, 0, 200))]))).compose(show_cursor=False)
    assert px(img, 2) == (100, 0, 100) and near(px(img, 15), (127.5, 127.5, 227.5))
    img = done(plan(({"name": "土台"}, [fill(LEFT, (200, 100, 0))]),
                    ({"name": "影", "blend": "multiply"}, [fill(ALL, (128, 128, 128))]))).compose(show_cursor=False)
    assert px(img, 2) == (100, 50, 0) and px(img, 15) == (128, 128, 128)


def test_clipping_shows_only_where_the_base_is_drawn():
    base = ({"name": "土台"}, [fill(LEFT, (200, 100, 0))])
    shade = ({"name": "影", "blend": "multiply", "clip": True}, [fill(ALL, (128, 128, 128))])
    img = done(plan(base, shade)).compose(show_cursor=False)
    assert px(img, 2) == (100, 50, 0)          # 土台の上だけに影
    assert px(img, 15) == (255, 255, 255)      # 土台のない所には出ない
    hidden = plan(({"name": "土台", "visible": False}, base[1]), shade)
    assert px(done(hidden).compose(show_cursor=False), 2) == (255, 255, 255)   # 土台を隠すと影も隠れる
    # クリッピングは、下にある一番近いクリッピングでないレイヤーに付く(影 2 も土台に付く)
    img = done(plan(base, shade, ({"name": "影2", "clip": True}, [fill(ALL, (0, 0, 255))]))).compose(show_cursor=False)
    assert px(img, 2) == (0, 0, 255) and px(img, 15) == (255, 255, 255)


def test_mask_limits_where_a_layer_shows():
    p = plan(({"name": "上"}, [fill(ALL, (0, 0, 0))]))
    p.layers[0].mask = np.zeros((H, W), np.float32)
    p.layers[0].mask[:, 10:] = 1
    pt = done(p)
    img = pt.compose(show_cursor=False)
    assert px(img, 2) == (255, 255, 255) and px(img, 15) == (0, 0, 0)
    rgba = pt.layer_rgba(0)
    assert rgba[5, 2, 3] == 0 and rgba[5, 15, 3] == 255       # PSD に書く一枚にもマスクが入る


def test_palette_and_translucent_fills():
    p = plan(({"name": "下塗り"}, [fill(ALL, None, ci=0), fill(LEFT, (0, 0, 0), alpha=0.5)]), palette=[[200, 100, 50]])
    img = done(p).compose(show_cursor=False)
    assert px(img, 15) == (200, 100, 50)
    assert px(img, 2) == (100, 50, 25)         # 半透明の塗りは、それまでに塗った色に重ねる
    p.palette[0] = [0, 255, 0]                 # 色見本を変えると、描き直すだけで色が変わる
    assert px(done(p).compose(show_cursor=False), 15) == (0, 255, 0)


def stroke(color=(10, 20, 30)):
    xs = np.linspace(2, 18, 17)
    return Stroke(xs, np.full(17, 5.0), np.full(17, 3.0), color, 0, 16.0)


def test_strokes_line_color_and_lines_only():
    p = plan(({"name": "下塗り"}, [fill(ALL, (200, 200, 200))]),
             ({"name": "線画", "draw": "lines"}, [stroke()]),
             ({"name": "仕上げ", "draw": "lines", "color": "bright"}, [stroke((250, 250, 250))]))
    p.layers[2].items[0].ys = np.full(17, 8.0)
    img = done(p).compose(show_cursor=False)
    assert px(img, 10) == (10, 20, 30) and px(img, 10, 8) == (250, 250, 250)
    mono = done(p, line_color=(255, 0, 0)).compose(show_cursor=False)
    assert px(mono, 10) == (255, 0, 0)                       # 線の色を一色にできる
    assert px(mono, 10, 8) == (250, 250, 250)                # 白いペン(color: bright)はそのまま
    lines = done(p).lines_only()
    assert px(lines, 10) == (10, 20, 30) and px(lines, 10, 1) == (255, 255, 255)   # 線とベタだけ


def test_playback_goes_in_order_and_step_by_step():
    p = plan(({"name": "下塗り", "order": 1}, [fill(ALL, (200, 0, 0))]),
             ({"name": "線画", "draw": "lines", "order": 0}, [stroke()]))
    pt = Painter(p, None)
    assert pt.total_units() > 0 and not pt.finished
    pt.step(8)                                               # 線の途中まで
    img = pt.compose(show_cursor=False)
    assert px(img, 3) == (10, 20, 30) and px(img, 17) == (255, 255, 255) and pt.cursor[0] == "pen"
    pt.step(pt.total_units())
    assert pt.finished and pt.cursor is None
    assert px(pt.compose(show_cursor=False), 15, 1) == (200, 0, 0)


@pytest.mark.parametrize("kind", ["pen", "bucket"])
def test_cursor_is_drawn_only_on_request(kind):
    p = plan(({"name": "下塗り"}, [fill(ALL, (255, 255, 255))]))
    pt = done(p)
    pt.cursor = (kind, 10.0, 9.0)
    assert not np.array_equal(pt.compose(), pt.compose(show_cursor=False))
