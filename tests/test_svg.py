"""SVG をそのまま描く試験。基準は Chromium が同じ SVG を 600 px で描いた絵(tests/golden/svg_cat_chromium.png)。"""
from pathlib import Path

import numpy as np
from conftest import DATA, GOLDEN, read_png

import nazori
from nazori.io.svg import extract_svg, plan_svg, read_svg


def test_svg_matches_browser_rendering(cli, tmp_path):
    code, r = cli("svg", str(DATA / "cat.svg"), "--no-video", "--out-dir", str(tmp_path / "s"))
    assert code == 0, r
    assert [(ly["name"], ly["items"]) for ly in r["layers"]] == [("下塗り", 32), ("線画", 32)]
    assert len(r["palette"]) == 11 and r["metrics"]["delta_e"] is None
    got = read_png(Path(r["files"]["final"])).astype(int)
    want = read_png(GOLDEN / "svg_cat_chromium.png").astype(int)
    assert got.shape == want.shape
    assert np.abs(got - want).mean() < 3.0  # 違いは線の縁のなめらかさだけ(今は 1.96)
    assert nazori.delta_e(got.astype(np.uint8), want.astype(np.uint8)) < 2.0


def test_hidden_line_parts_are_masked():
    plan = plan_svg(read_svg(DATA / "cat.svg"), 600)
    lines = plan.layers[1].items
    masked = [s for s in lines if s.mask is not None]
    assert masked, "耳の付け根の線は頭に隠れるので、マスクつきになるはず"
    patches = plan.layers[0].items
    assert any(p.alpha < 1 for p in patches)  # ほおは半透明


def test_svg_from_llm_reply_and_errors(cli, tmp_path):
    reply = "こちらです:\n```svg\n<svg viewBox='0 0 100 100'><rect x='10' y='10' width='80' height='60' fill='#4a90d9' " \
            "stroke='black' stroke-width='3'/></svg>\n```\nどうぞ"
    p = tmp_path / "reply.md"
    p.write_text(reply, encoding="utf-8")
    code, r = cli("svg", str(p), "--no-video", "--no-psd", "--size", "200", "--out-dir", str(tmp_path / "a"))
    assert code == 0 and r["input"]["width"] == 200
    assert extract_svg(reply).startswith('<svg xmlns="http://www.w3.org/2000/svg"')
    bad = tmp_path / "bad.txt"
    bad.write_text("SVG はありません", encoding="utf-8")
    assert cli("svg", str(bad), "--out-dir", str(tmp_path / "b"))[0] == 3
    assert cli("svg", str(tmp_path / "none.svg"), "--out-dir", str(tmp_path / "c"))[0] == 3


def test_svg_redraw_keeps_masks(cli, tmp_path):
    code, r = cli("svg", str(DATA / "cat.svg"), "--no-video", "--no-psd", "--out-dir", str(tmp_path / "s"))
    code, r2 = cli("redraw", str(tmp_path / "s"), "--no-video", "--no-psd", "--out-dir", str(tmp_path / "r"))
    assert code == 0
    a = read_png(Path(r["files"]["final"])).astype(int)
    b = read_png(Path(r2["files"]["final"])).astype(int)
    assert np.abs(a - b).mean() < 0.05  # 保存した計画から、同じ絵に描き直せる
    code, r3 = cli("redraw", str(tmp_path / "s"), "--set-color", "1=#ffeedd", "--no-video", "--no-psd",
                   "--out-dir", str(tmp_path / "c"))
    assert code == 0 and r3["palette"][0]["rgb"] == [255, 238, 221]
