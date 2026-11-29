"""書き出しと読み込み: PSD、計画の保存(plan.npz)、色見本。"""
import json

import numpy as np
import pytest
from conftest import DATA

import nazori
from nazori.errors import InputError, UsageError
from nazori.io.svg import plan_svg, read_svg
from nazori.model import BetaFill, Patch, Stroke
from nazori.palette import apply_palette, palette_json, parse_rgb
from nazori.planio import load_plan, save_plan

psd_tools = pytest.importorskip("psd_tools")


def test_psd_keeps_names_blend_opacity_clipping_visibility_and_pixels(tmp_path):
    H, W = 6, 8
    rng = np.random.default_rng(0)
    layers = []
    for k, (name, blend) in enumerate([("下塗り", "normal"), ("影", "multiply"), ("光", "screen"), ("足す", "add")]):
        rgba = rng.integers(0, 256, (H, W, 4), dtype=np.uint8)
        layers.append(dict(name=name, rgba=rgba, blend=blend, opacity=[1.0, 0.5, 0.25, 0.0][k], clip=k in (1, 2),
                           visible=k != 3))
    comp = rng.integers(0, 256, (H, W, 3), dtype=np.uint8)
    path = tmp_path / "a.psd"
    nazori.save_psd(path, layers, comp)
    psd = psd_tools.PSDImage.open(path)
    assert psd.size == (W, H)
    got = list(psd)
    assert [ly.name for ly in got] == ["下塗り", "影", "光", "足す"]                 # 日本語の名前
    assert [ly.blend_mode.name for ly in got] == ["NORMAL", "MULTIPLY", "SCREEN", "LINEAR_DODGE"]
    assert [ly.opacity for ly in got] == [255, 128, 64, 0]
    assert [ly.clipping for ly in got] == [False, True, True, False]
    assert [ly.visible for ly in got] == [True, True, True, False]
    for ly, want in zip(got, layers):
        assert np.array_equal(np.asarray(ly.topil().convert("RGBA")), want["rgba"])
    assert np.array_equal(np.asarray(psd.topil().convert("RGB")), comp)           # 合成済みの絵


def same_items(a, b):
    assert [type(x) for x in a] == [type(x) for x in b]
    for x, y in zip(a, b):
        if isinstance(x, Stroke):
            assert np.allclose(x.xs, y.xs, atol=1e-4) and np.allclose(x.ws, y.ws, atol=1e-4)
            assert x.color == y.color and x.layer == y.layer and (x.mask is None) == (y.mask is None)
            if x.mask is not None:
                assert x.mask[:2] == y.mask[:2] and np.array_equal(x.mask[2], y.mask[2])
        elif isinstance(x, Patch):
            assert np.array_equal(x.pix, y.pix) and x.color == y.color and x.ci == y.ci and x.alpha == y.alpha
        elif isinstance(x, BetaFill):
            assert np.array_equal(x.pix, y.pix) and x.color == y.color


@pytest.mark.parametrize("kind", ["image", "svg"])
def test_plan_round_trip(tmp_path, sources, kind):
    if kind == "image":
        p = nazori.plan(sources["blackcat"], nazori.Params(), recipe=nazori.RECIPES["shade"])
    else:
        p = plan_svg(read_svg(DATA / "cat.svg"), 300)      # 線のマスクと半透明の塗りがある
    save_plan(p, tmp_path / "plan.npz")
    q = load_plan(tmp_path / "plan.npz")
    assert (q.W, q.H, q.max_width, q.source_kind) == (p.W, p.H, p.max_width, kind)
    assert q.palette == p.palette and np.array_equal(q.src, p.src)
    assert [lp.spec for lp in q.layers] == [lp.spec for lp in p.layers]
    for a, b in zip(p.layers, q.layers):
        same_items(a.items, b.items)
        assert (a.mask is None) == (b.mask is None)
        if a.mask is not None:
            assert np.allclose(a.mask, b.mask)


def test_plan_file_errors(tmp_path):
    with pytest.raises(InputError):
        load_plan(tmp_path / "none.npz")
    bad = tmp_path / "bad.npz"
    bad.write_bytes(b"not a plan")
    with pytest.raises(InputError):
        load_plan(bad)
    meta = json.dumps({"format": 99}).encode()
    np.savez(tmp_path / "future.npz", meta=np.frombuffer(meta, np.uint8))
    with pytest.raises(InputError, match="format 99"):
        load_plan(tmp_path / "future.npz")


def test_parse_rgb():
    assert parse_rgb("255,128,0") == (255, 128, 0) == parse_rgb(" 255, 128, 0 ") == parse_rgb("#ff8000")
    for bad in ("red", "256,0,0", "1,2", "#ff80", "#gg0000"):
        with pytest.raises(UsageError):
            parse_rgb(bad)


def test_apply_palette(tmp_path, sources):
    p = nazori.plan(sources["town"], nazori.Params(colors=6))
    n = len(p.palette)
    pal = palette_json(p)
    assert [c["index"] for c in pal["colors"]] == list(range(1, n + 1))
    assert abs(sum(c["share"] for c in pal["colors"]) - 1) < 0.01
    pal["colors"][0]["rgb"] = [1, 2, 3]
    f = tmp_path / "palette.json"
    f.write_text(json.dumps(pal), encoding="utf-8")
    assert apply_palette(p, f, ["2=#0a0b0c"]) == []
    assert p.palette[0] == [1, 2, 3] and p.palette[1] == [10, 11, 12]
    pal["colors"] = pal["colors"][:2]                  # 色の数が違えば注意を返す(分かる所は使う)
    f.write_text(json.dumps(pal), encoding="utf-8")
    assert len(apply_palette(p, f)) == 1
    for bad in ("0=1,2,3", f"{n + 1}=1,2,3", "x=1,2,3", "1:1,2,3", "1=red"):
        with pytest.raises(UsageError):
            apply_palette(p, None, [bad])
    with pytest.raises(InputError):
        apply_palette(p, tmp_path / "none.json")
