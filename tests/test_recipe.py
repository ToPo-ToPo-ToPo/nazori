"""レシピの読み込み・検証・値の置き換え(nazori/layers/recipe.py)。"""
import json

import pytest

import nazori
from nazori.errors import RecipeError
from nazori.layers import recipe as recipes

# 間違いを詰め込んだレシピと、検証が返すはずの場所
BAD = {
    "recipe_version": 1,
    "params": {"colour": 3},
    "layers": [
        {"name": "下塗り", "draw": "bucket", "select": "all", "clip": True},
        {"name": "影", "draw": "paint", "select": {"and": [{"darker": "a"}, "nose"]}, "opacity": 2},
        {"name": "線", "draw": "lines", "select": {"layer": "影"}, "color": "fit", "widht": 1, "order": -1},
        {"name": "線", "draw": "bucket", "select": "ink", "mask": {"grow": ["ink"]}, "blend": "darken"},
    ],
}
BAD_PATHS = {"params.colour", "layers[0].clip", "layers[1].draw", "layers[1].select.and[0].darker",
             "layers[1].select.and[1]", "layers[1].opacity", "layers[2].select.layer", "layers[2].color",
             "layers[2].widht", "layers[3].name", "layers[3].mask.grow", "layers[3].blend"}


def paths(doc) -> set[str]:
    return {e["path"] for e in recipes.validate(doc)}


def test_builtin_recipes_and_examples_are_valid():
    assert {"default", "shade"} <= set(recipes.names())
    for name in recipes.names():
        assert recipes.validate(recipes.get(name)) == [], name
    listed = {r["name"]: r for r in recipes.describe()}
    assert listed["shade"]["layers"] == ["下塗り", "影", "ベタ", "線画", "仕上げ"]
    assert listed["default"]["description"]


def test_every_error_is_reported_with_its_path():
    assert BAD_PATHS <= paths(BAD), sorted(BAD_PATHS - paths(BAD))
    with pytest.raises(RecipeError) as e:
        recipes.check(BAD)
    assert e.value.exit_code == 2 and len(e.value.details) >= len(BAD_PATHS)


@pytest.mark.parametrize("doc, path", [
    ({"layers": []}, "layers"),
    ({"recipe_version": 2, "layers": [{"draw": "lines", "select": "ink"}]}, "recipe_version"),
    ({"layers": [{"draw": "lines"}]}, "layers[0].select"),
    ({"layers": [{"draw": "lines", "select": "ink", "colors": 3}]}, "layers[0].colors"),   # bucket の項目
    ({"layers": [{"draw": "bucket", "select": {"color": [1, 2]}}]}, "layers[0].select.color"),
    ({"layers": [{"draw": "bucket", "select": {"color": [1, 2, 3], "x": 1}}]}, "layers[0].select"),
    ({"layers": [{"draw": "bucket", "select": {"not": "ink", "or": ["ink"]}}]}, "layers[0].select"),
    ({"layers": [{"draw": "bucket", "select": {"grow": ["ink", "two"]}}]}, "layers[0].select.grow[1]"),
    ({"layers": [{"draw": "bucket", "select": {"blur": "ink"}}]}, "layers[0].select"),
    ({"layers": [{"draw": "lines", "select": "ink", "width": "$nope"}]}, "layers[0].width"),
    ({"layers": [{"draw": "lines", "select": "ink", "color": [0, 0, 256]}]}, "layers[0].color"),
    ({"layers": [{"draw": "lines", "select": "ink", "visible": "yes"}]}, "layers[0].visible"),
    ({"layers": [{"name": "", "draw": "lines", "select": "ink"}]}, "layers[0].name"),
    ({"layers": ["線"]}, "layers[0]"),
    ({"params": [], "layers": [{"draw": "lines", "select": "ink"}]}, "params"),
])
def test_single_mistakes(doc, path):
    assert path in paths(doc), recipes.validate(doc)


def test_layer_references_follow_drawing_order():
    later = {"layers": [{"name": "a", "draw": "bucket", "select": {"layer": "b"}, "order": 0},
                        {"name": "b", "draw": "bucket", "select": "all", "order": 1}]}
    assert "layers[0].select.layer" in paths(later)        # 選択範囲は、先に描いたレイヤーしか見られない
    later["layers"][0]["mask"] = later["layers"][0].pop("select")
    later["layers"][0]["select"] = "all"
    assert recipes.validate(later) == []                    # マスクは全部を計画したあとに決めるので、後のレイヤーも見られる


def test_load_from_name_path_dict_and_old_list(tmp_path):
    assert recipes.load("shade")[0] == "shade"
    p = tmp_path / "r.json"
    p.write_text(json.dumps(recipes.get("default"), ensure_ascii=False), encoding="utf-8")
    label, doc = recipes.load(p)
    assert label == str(p) and doc["layers"][0]["name"] == "下塗り"
    label, doc = recipes.load([{"name": "線", "draw": "lines", "select": "ink"}])   # 古い形(配列だけ)
    assert doc["recipe_version"] == 1 and doc["params"] == {} and len(doc["layers"]) == 1
    with pytest.raises(RecipeError):
        recipes.load("no-such-recipe")
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    with pytest.raises(RecipeError):
        recipes.load(broken)


def test_resolve_fills_defaults_and_variables():
    p = nazori.Params(line_scale=0.45, overflow=2)
    specs = recipes.resolve_recipe(recipes.get("default"), p)
    line = next(s for s in specs if s["name"] == "線画")
    assert line["width"] == 0.45
    assert line["mask"]["and"][0]["grow"] == ["ink", 2]
    base = specs[0]
    assert (base["blend"], base["opacity"], base["clip"], base["visible"], base["color"]) == \
        ("normal", 1.0, False, True, "source")
    assert [s["order"] for s in recipes.resolve_recipe([{"draw": "lines"}, {"draw": "hatch"}], p)] == [0, 1]
    with pytest.raises(RecipeError):
        recipes.resolve_recipe([{"draw": "lines", "width": "$nope"}], p)


def test_params_priority_command_over_recipe_over_default():
    doc = {"params": {"colors": 6, "line_scale": 0.8}, "layers": []}
    p = recipes.params_from(doc, overrides={"colors": 8, "sens": None})
    assert (p.colors, p.line_scale, p.sens) == (8, 0.8, 50)
