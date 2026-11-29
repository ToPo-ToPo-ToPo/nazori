"""ブラウザ版(web/nazori.html)の試験。

レシピの写しが同梱のレシピと同じかは、いつも確かめる。ブラウザで動かす試験は、node と Playwright があるときだけ
(Chromium で開き、Python 版と同じレイヤー・同じ検証の結果になるかを見る)。
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from conftest import DATA, read_png

import nazori
from nazori.io.svg import plan_svg, read_svg
from nazori.layers import recipe as recipes

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "web"))
import sync_recipes  # noqa: E402

BAD = [
    {"layers": [{"name": "a", "draw": "pen", "select": "nose"}]},
    {"recipe_version": 2, "params": {"colours": 3}, "layers": [{"draw": "lines", "select": {"layer": "x"}, "clip": "yes"}]},
    {"layers": [{"name": "a", "draw": "bucket", "select": {"and": []}, "color": "fit", "opacity": 2, "clip": True}]},
    {"layers": [{"name": "a", "draw": "lines", "select": "all", "color": "fit", "width": "$size2"},
                {"name": "a", "draw": "hatch", "select": {"grow": ["ink"]}, "mask": {"darker": "x"}}]},
    {"layers": [{"name": "b", "draw": "bucket", "select": {"layer": "c"}, "order": 0},
                {"name": "c", "draw": "lines", "select": {"color": [1, 2], "tol": 1, "x": 2}, "order": 1}]},
    {"layers": "x"},
]


def test_recipes_in_sync():
    """ブラウザ版のレシピの写しが、src/nazori/recipes と skills/nazori/examples の JSON と同じ。"""
    assert sync_recipes.main(["--check"]) == 0
    assert {k for k in sync_recipes.collect() if ":" not in k} == set(recipes.names())


def _browser(req: dict, tmp_path: Path) -> dict:
    if shutil.which("node") is None:
        pytest.skip("node がない")
    ok = subprocess.run(["node", "-e", "require('playwright')"], capture_output=True)
    if ok.returncode != 0:
        pytest.skip("Playwright がない")
    f = tmp_path / "req.json"
    f.write_text(json.dumps(req), encoding="utf-8")
    r = subprocess.run(["node", str(ROOT / "tests" / "web_check.js"), str(f)], capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["errors"] == []
    return out


@pytest.mark.web
def test_web_matches_python(tmp_path):
    req = {"validate": BAD + [recipes.get(n) for n in recipes.names()],
           "draw": [{"image": str(DATA / "blackcat.png"), "recipe": r, "out": str(tmp_path / f"cat_{r}.png")}
                    for r in ("default", "shade")],
           "svg": [str(DATA / "cat.svg")]}
    out = _browser(req, tmp_path)

    # 検証: 間違いの場所と文が Python 版と同じ
    for doc, got in zip(req["validate"], out["validate"]):
        assert got == recipes.validate(doc), doc

    # 描く: レイヤーの並び・描き方・重ね方が Python 版と同じで、元の絵に近い
    src = nazori.load_image(DATA / "blackcat.png", 600)
    for r, got in zip(("default", "shade"), out["draw"]):
        _, doc = recipes.load(r)
        spec = recipes.resolve_recipe(doc, recipes.params_from(doc))
        assert [(ly["name"], ly["draw"], ly["blend"], ly["clip"], ly["mask"]) for ly in got["layers"]] == \
            [(s["name"], s["draw"], s["blend"], s["clip"], "mask" in s) for s in spec]
        assert all(ly["items"] > 0 for ly in got["layers"])
        assert nazori.delta_e(read_png(tmp_path / f"cat_{r}.png"), src) < 9

    # SVG: Python 版と同じ 2 枚・同じ色見本
    plan = plan_svg(read_svg(DATA / "cat.svg"), 600)
    got = out["svg"][0]
    assert [ly["name"] for ly in got["layers"]] == [lp.name for lp in plan.layers]
    assert [ly["items"] for ly in got["layers"]] == [len(lp.items) for lp in plan.layers]
    assert got["palette"] == [list(c) for c in plan.palette]
