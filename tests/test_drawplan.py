"""描く計画の JSON(nazori/drawplan.py と nazori play)。エージェントが書いた独自の描き方を描く道。"""
import json
from pathlib import Path

import numpy as np
import pytest
from conftest import DATA, finish, read_png

import nazori
from nazori import drawplan
from nazori.drawplan import DrawPlan, decode_mask, encode_mask, validate
from nazori.errors import RecipeError

BAD = [
    ({"format": "x", "width": 4, "height": 9000, "layers": [], "steps": []}, {"format", "width", "height", "layers", "steps"}),
    ({"format": "nazori-plan/1", "width": 50, "height": 50, "palette": [[1, 2]],
      "layers": [{"name": "a", "blend": "darken", "opacity": 2, "clip": True, "x": 1}, {"name": "a", "draw": "pen"}],
      "steps": [{"layer": "b", "stroke": {"points": [[1, 2]], "color": [0, 0, 300]}},
                {"layer": "a", "fill": {"color": [0, 0, 0], "ci": 1, "mask": {"bbox": [0, 0, 0, 1], "bits": ""}, "polygon": []}},
                {"layer": "a", "fill": {"polygon": [[[0, 0], [1, 1]]], "ci": 3, "alpha": 0, "seed": [1]}},
                {"layer": "a"}, "x"]},
     {"palette", "layers[0].blend", "layers[0].opacity", "layers[0].clip", "layers[0].x", "layers[1].name", "layers[1].draw",
      "steps[0].layer", "steps[0].stroke.points", "steps[0].stroke.color", "steps[1].fill", "steps[2].fill.polygon",
      "steps[2].fill.ci", "steps[2].fill.alpha", "steps[2].fill.seed", "steps[3]", "steps[4]"}),
]


def small() -> DrawPlan:
    """40x30 の紙: 左半分を赤で塗り、半透明の青を全体に重ね、上に黒い横線を引く。"""
    d = DrawPlan(40, 30, palette=[[0, 0, 255]])
    d.layer("下塗り").layer("線画", draw="lines")
    m = np.zeros((30, 40), bool)
    m[:, :20] = True
    d.stroke("線画", [2, 38], [15, 15], 3, (0, 0, 0))        # 線を先に(レイヤーをまたいだ順に描ける)
    d.fill("下塗り", mask=m, color=(255, 0, 0), seed=(10, 15))
    d.fill("下塗り", polygon=[[[0, 0], [40, 0], [40, 30], [0, 30]]], ci=0, alpha=0.5)
    return d


def test_mask_encoding_round_trip():
    rng = np.random.default_rng(0)
    m = rng.random((23, 37)) > 0.6
    m[:3] = False
    enc = encode_mask(m)
    assert enc["bbox"][1] >= 3 and np.array_equal(decode_mask(enc, 37, 23), m)
    assert encode_mask(np.zeros((5, 5), bool)) is None
    shifted = {"bbox": [30, 20, 10, 10], "bits": encode_mask(np.ones((10, 10), bool))["bits"]}
    assert decode_mask(shifted, 37, 23).sum() == 7 * 3                     # 紙の外は切る


def test_builder_validates_and_draws_in_the_written_order(tmp_path):
    d = small()
    assert validate(d.to_dict()) == []
    path = d.save(tmp_path / "s.plan.json")
    plan = drawplan.to_plan(drawplan.load(path))
    assert [lp.name for lp in plan.layers] == ["下塗り", "線画"] and plan.source_kind == "drawplan"
    assert plan.sequence == [(1, 0), (0, 0), (0, 1)]                      # 書いた順(線 → 赤 → 青)
    pt = nazori.Painter(plan, None)
    assert [type(it).__name__ for _, it in pt.actions] == ["Stroke", "Patch", "Patch"]
    img = finish(plan).compose(show_cursor=False).astype(int)
    assert np.abs(img[25, 5] - (128, 0, 128)).max() <= 2                  # 赤に半透明の青
    assert np.abs(img[25, 35] - (128, 128, 255)).max() <= 2               # 紙の白に半透明の青
    assert img[15, 20].max() < 30                                          # 黒い線
    with pytest.raises(ValueError):
        DrawPlan(40, 30).save(tmp_path / "empty.json")                     # レイヤーも手順も無い


@pytest.mark.parametrize("doc, paths", BAD)
def test_every_mistake_is_reported_with_its_path(doc, paths):
    got = {e["path"] for e in validate(doc)}
    assert paths <= got, sorted(paths - got)
    with pytest.raises(RecipeError) as e:
        drawplan.load(doc)
    assert e.value.exit_code == 2 and e.value.details


def test_nazori_analysis_round_trips_through_the_json(sources, tmp_path):
    p = nazori.plan(sources["blackcat"], nazori.Params(), recipe=nazori.RECIPES["shade"])
    path = drawplan.from_plan(p).save(tmp_path / "cat.plan.json")
    q = drawplan.to_plan(drawplan.load(path), sources["blackcat"])
    assert [lp.name for lp in q.layers] == [lp.name for lp in p.layers]
    assert [lp.spec["blend"] for lp in q.layers] == [lp.spec["blend"] for lp in p.layers]
    a = finish(p).compose(show_cursor=False).astype(int)
    b = finish(q).compose(show_cursor=False).astype(int)
    assert np.abs(a - b).mean() < 0.1                                      # 同じ絵になる


def test_play_command(cli, tmp_path):
    path = small().save(tmp_path / "s.plan.json")
    code, r = cli("play", path, "--no-video", "--out-dir", tmp_path / "o")
    assert code == 0 and r["recipe"] == "plan" and r["metrics"]["delta_e"] is None
    assert [(ly["name"], ly["items"]) for ly in r["layers"]] == [("下塗り", 2), ("線画", 1)]
    assert r["palette"][0]["rgb"] == [0, 0, 255]
    code, r2 = cli("redraw", tmp_path / "o", "--set-color", "1=255,255,0", "--no-video", "--no-psd")   # 色見本の色を変える
    assert code == 0
    assert np.abs(read_png(Path(r2["files"]["final"]))[25, 35].astype(int) - (255, 255, 128)).max() <= 2
    code, r = cli("play", path, "--source", DATA / "town.png", "--no-video", "--no-psd", "--out-dir", tmp_path / "src")
    assert code == 0 and r["metrics"]["delta_e"] > 0                      # 元の絵があれば色の差を出す
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(BAD[1][0]), encoding="utf-8")
    code, r = cli("play", bad, "--out-dir", tmp_path / "b")
    assert code == 2 and r["error"]["kind"] == "recipe_invalid" and len(r["error"]["details"]) >= 15
    assert cli("play", tmp_path / "none.json", "--out-dir", tmp_path / "n")[0] == 3


EXAMPLES = Path(__file__).parents[1] / "skills" / "nazori" / "examples"


def run_example(name: str, tmp_path, *args, **kw):
    """手順書の例を動かし、書き出した計画を読む(間違いがあれば load が止める)。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, EXAMPLES / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = tmp_path / f"{name}.plan.json"
    mod.main(*map(str, args), str(out), **kw)
    return drawplan.load(out)


def layer_of(doc, name):
    return next(ly for ly in doc["layers"] if ly["name"] == name)


def count(doc, layer, kind=None):
    return sum(1 for s in doc["steps"] if s["layer"] == layer and (kind is None or kind in s))


def test_every_example_is_tested():
    tested = {"drawplan_basics", "drawplan_stipple", "drawplan_sketch", "drawplan_watercolor", "drawplan_brush", "drawplan_pencil"}
    assert {p.stem for p in EXAMPLES.glob("drawplan_*.py")} == tested


def test_example_basics(tmp_path):
    doc = run_example("drawplan_basics", tmp_path)
    assert (doc["width"], doc["height"]) == (480, 320) and len(doc["palette"]) == 5
    assert layer_of(doc, "影")["clip"] is True and count(doc, "線画", "stroke") == 3
    img = finish(drawplan.to_plan(doc)).compose(show_cursor=False).astype(int)
    assert np.abs(img[40, 40] - (190, 225, 242)).max() <= 2                 # 空
    assert np.abs(img[178, 172] - (90, 110, 150)).max() <= 2                # 窓の枠
    assert np.abs(img[187, 182] - (245, 235, 215)).max() <= 2               # 窓の真ん中は穴(壁の色)
    assert img[190, 240].sum() < np.array([245, 235, 215]).sum()            # 家の右側は影で暗い


def test_example_stipple(tmp_path):
    doc = run_example("drawplan_stipple", tmp_path, DATA / "shaded.png", count=500)
    assert count(doc, "点", "stroke") == 500
    ys = [s["stroke"]["points"][0][1] for s in doc["steps"]]
    assert all(b // 8 >= a // 8 for a, b in zip(ys, ys[1:]))               # 上から下へ(8 px の帯ごと)


def test_example_sketch(tmp_path, sources):
    doc = run_example("drawplan_sketch", tmp_path, DATA / "town.png")
    first = [s["layer"] for s in doc["steps"][:5]]
    assert first == ["下書き"] * 5 and doc["steps"][-1]["layer"] == "線画"
    assert count(doc, "下書き") == count(doc, "線画")                       # 同じ線を二度使う


def test_example_watercolor(tmp_path):
    doc = run_example("drawplan_watercolor", tmp_path, DATA / "shaded.png")
    alphas = [s["fill"].get("alpha", 1) for s in doc["steps"] if s["layer"] == "水彩"]
    assert alphas and all(a < 1 for a in alphas) and len(alphas) > 40       # 半透明を重ねる
    assert count(doc, "色鉛筆", "stroke") > 20


def test_example_brush(tmp_path):
    doc = run_example("drawplan_brush", tmp_path, DATA / "blackcat.png")
    ws = [p[2] for s in doc["steps"] if s["layer"] == "筆" for p in s["stroke"]["points"]]
    assert max(ws) > 3 * min(ws)                                            # 筆圧で太さが変わる
    assert all(abs(c[0] - c[1]) <= 4 for c in doc["palette"])               # 色見本は墨の濃淡


def test_example_pencil(tmp_path):
    doc = run_example("drawplan_pencil", tmp_path, DATA / "town.png")
    pencil = layer_of(doc, "鉛筆")
    assert pencil["blend"] == "multiply" and pencil["clip"] is True
    assert count(doc, "鉛筆") > 50 and "mask" in layer_of(doc, "線画")


def test_mask_of_and_dot():
    m = drawplan.mask_of([0, 5, 11], 4, 3)
    assert m.shape == (3, 4) and m.sum() == 3 and m[1, 1] and m[2, 3]
    d = DrawPlan(10, 10).layer("点", draw="lines").dot("点", 5, 5, 3, (1, 2, 3))
    assert d.steps == 1 and len(d.to_dict()["steps"][0]["stroke"]["points"]) == 2
