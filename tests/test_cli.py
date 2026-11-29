"""コマンドの試験。エージェントが頼りにする約束(--json の形・終了コード・出力フォルダ)を確かめる。

描き方の中身は test_plan.py・test_golden.py、レシピの決まりは test_recipe.py で見る。
"""
import json
import time
from pathlib import Path

import numpy as np
import pytest
from conftest import DATA, read_png

import nazori


def test_draw_writes_every_file_and_a_matching_result(cli, tmp_path):
    code, r = cli("draw", DATA / "blackcat.png", "--no-video", "--out-dir", tmp_path / "o")
    assert code == 0 and r["ok"] is True
    assert set(r) >= {"version", "input", "recipe", "params", "layers", "palette", "metrics", "files", "warnings"}
    assert r["input"] == {"path": str(DATA / "blackcat.png"), "width": 512, "height": 512}
    assert [ly["name"] for ly in r["layers"]] == ["下塗り", "ベタ", "線画", "仕上げ"]
    assert set(r["files"]) == {"final", "lines", "psd", "palette", "recipe", "plan", "result"}
    assert all(Path(v).is_absolute() and Path(v).is_file() for v in r["files"].values())
    assert json.loads(Path(r["files"]["result"]).read_text(encoding="utf-8")) == r   # result.json と標準出力は同じ
    assert 0 < r["metrics"]["delta_e"] < 6 and r["warnings"] == []
    line = next(ly for ly in r["layers"] if ly["name"] == "線画")
    assert 1 <= line["line_width_px"]["median"] <= line["line_width_px"]["p90"]
    assert r["palette"][0]["index"] == 1 and len(r["palette"][0]["rgb"]) == 3
    saved = json.loads(Path(r["files"]["recipe"]).read_text(encoding="utf-8"))
    assert saved["params"] == r["params"]                                            # 使った設定もレシピの写しに入る


def test_human_output_without_json(capsys, tmp_path):
    from nazori.cli import main
    assert main(["sample", "--no-video", "--no-psd", "--out-dir", str(tmp_path / "o")]) == 0
    out = capsys.readouterr()
    assert "できました" in out.out and "ΔE" in out.out
    assert main(["draw", str(tmp_path / "none.png")]) == 3
    assert "失敗" in capsys.readouterr().err


def test_line_scale_changes_drawn_width(cli, tmp_path):
    widths = []
    for k, scale in enumerate(("1", "0.3")):
        code, r = cli("sample", "--line-scale", scale, "--no-video", "--no-psd", "--out-dir", tmp_path / str(k))
        widths.append(next(ly for ly in r["layers"] if ly["name"] == "線画")["line_width_px"]["median"])
    assert widths[1] < widths[0] * 0.6  # 細くした分が数字で見える


def test_shade_recipe_and_psd(cli, tmp_path):
    psd_tools = pytest.importorskip("psd_tools")
    code, r = cli("draw", DATA / "shaded.png", "--recipe", "shade", "--no-video", "--out-dir", tmp_path / "a")
    assert code == 0 and r["recipe"] == "shade"
    shade = next(ly for ly in r["layers"] if ly["name"] == "影")
    assert shade["blend"] == "multiply" and shade["clip"] is True and shade["items"] > 0
    psd = psd_tools.PSDImage.open(r["files"]["psd"])
    assert [ly.name for ly in psd] == [ly["name"] for ly in r["layers"]]
    assert next(ly for ly in psd if ly.name == "影").clipping is True
    comp = np.asarray(psd.composite(force=True).convert("RGB")).astype(int)
    final = read_png(Path(r["files"]["final"])).astype(int)
    assert np.abs(comp - final).mean() < 0.5  # 他のソフトが重ね直しても同じ絵


def test_video_and_gif(cli, tmp_path):
    import cv2
    code, r = cli("sample", "--duration", "1", "--fps", "8", "--hold", "0", "--no-psd", "--out-dir", tmp_path / "v")
    assert code == 0
    cap = cv2.VideoCapture(r["files"]["video"])
    assert cap.get(cv2.CAP_PROP_FRAME_COUNT) >= 8 and "video" in r["metrics"]["seconds"]
    code, r = cli("sample", "--gif", "--duration", "1", "--fps", "5", "--hold", "0", "--no-psd", "--out-dir", tmp_path / "g")
    assert code == 0 and r["files"]["gif"].endswith(".gif") and "video" not in r["files"]
    from PIL import Image
    assert Image.open(r["files"]["gif"]).n_frames >= 2   # 動く GIF(同じ絵が続くコマはまとめられる)


def test_existing_output_needs_overwrite(cli, tmp_path):
    out = tmp_path / "o"
    assert cli("sample", "--no-video", "--no-psd", "--out-dir", out)[0] == 0
    code, r = cli("sample", "--no-video", "--no-psd", "--out-dir", out)
    assert code == 5 and r["ok"] is False and r["error"]["kind"] == "output_failed"
    assert "--overwrite" in r["error"]["hint"]
    assert cli("sample", "--no-video", "--no-psd", "--out-dir", out, "--overwrite")[0] == 0


def test_input_errors(cli, tmp_path):
    code, r = cli("draw", tmp_path / "nothing.png", "--out-dir", tmp_path / "o")
    assert code == 3 and r["error"]["kind"] == "input_unreadable"
    bad = tmp_path / "bad.png"
    bad.write_text("これは画像ではない")
    assert cli("draw", bad, "--out-dir", tmp_path / "o")[0] == 3
    assert not (tmp_path / "o").exists()


def test_usage_errors_are_json(cli):
    for argv in (["draw"], ["sample", "--no-such-flag"], ["generate", "a cat"], ["sample", "--colors", "1"],
                 ["recipe"], []):
        code, r = cli(*argv)
        assert code == 2 and r["ok"] is False and r["error"]["kind"] == "usage", argv


def test_recipe_commands(cli, tmp_path):
    code, r = cli("recipe", "list")
    assert code == 0 and {x["name"] for x in r["recipes"]} >= {"default", "shade"}
    code, r = cli("recipe", "show", "shade")
    assert code == 0 and r["recipe"]["layers"][1]["blend"] == "multiply"
    assert cli("recipe", "show", "no-such")[0] == 2
    assert cli("recipe", "validate", "default") == (0, {"ok": True, "name": "default", "errors": []})
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"layers": [{"draw": "pen", "select": "nose"}]}), encoding="utf-8")
    code, r = cli("recipe", "validate", bad)
    assert code == 2 and {e["path"] for e in r["errors"]} == {"layers[0].draw", "layers[0].select"}
    # 描こうとしても、同じ間違いを全部返して止まる(出力フォルダは作らない)
    code, r = cli("draw", DATA / "town.png", "--recipe", bad, "--out-dir", tmp_path / "o")
    assert code == 2 and r["error"]["kind"] == "recipe_invalid" and len(r["error"]["details"]) == 2
    assert not (tmp_path / "o").exists()


def test_params_priority_command_over_recipe_over_default(cli, tmp_path):
    doc = nazori.recipes.get("default")
    doc["params"] = {"colors": 6, "line_scale": 0.8}
    p = tmp_path / "r.json"
    p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    code, r = cli("sample", "--recipe", p, "--colors", "8", "--no-video", "--no-psd", "--out-dir", tmp_path / "o")
    assert code == 0
    assert (r["params"]["colors"], r["params"]["line_scale"], r["params"]["sens"]) == (8, 0.8, 50)


def test_set_color_line_color_and_set_layer(cli, tmp_path):
    code, r = cli("sample", "--set-color", "1=#ff0000", "--line-color", "0,0,255", "--set-layer", "仕上げ.visible=false",
                  "--no-video", "--no-psd", "--out-dir", tmp_path / "o")
    assert code == 0 and r["palette"][0]["rgb"] == [255, 0, 0]
    assert next(ly for ly in r["layers"] if ly["name"] == "仕上げ")["visible"] is False
    img = read_png(Path(r["files"]["lines"]))
    assert (np.abs(img.astype(int) - (0, 0, 255)).sum(-1) < 40).sum() > 1000   # 線が青になる
    for bad in (["--set-color", "99=1,2,3"], ["--set-color", "1=red"], ["--line-color", "blue"],
                ["--set-layer", "影.opacity=0.5"], ["--set-layer", "線画.opacity=2"]):
        code, r = cli("sample", *bad, "--no-video", "--out-dir", tmp_path / "x")
        assert code == 2, bad


def test_warnings_for_line_less_pictures(cli, tmp_path):
    """線のない写真のような絵は、線の最大幅が上限になり、注意を返す。"""
    y, x = np.mgrid[0:200, 0:200]
    img = np.dstack([x, y, (x + y) // 2]).astype(np.uint8)
    p = tmp_path / "photo.png"
    nazori.save_png(img, p)
    code, r = cli("draw", p, "--no-video", "--no-psd", "--out-dir", tmp_path / "o")
    assert code == 0 and r["warnings"], r["warnings"]


def test_redraw_changes_colors_and_layers_without_planning(cli, tmp_path):
    psd_tools = pytest.importorskip("psd_tools")
    code, r = cli("draw", DATA / "shaded.png", "--recipe", "shade", "--no-video", "--out-dir", tmp_path / "a")
    assert code == 0 and Path(r["files"]["plan"]).is_file()
    t = time.time()
    code, r2 = cli("redraw", tmp_path / "a", "--set-color", "1=#102030", "--set-layer", "影.opacity=0.5",
                   "--set-layer", "仕上げ.visible=false", "--no-video")
    took = time.time() - t
    assert code == 0, r2
    assert took < 2.5  # 要件は 1 秒(試験の機械の揺れを見込んで少し余裕を持たせる)
    assert r2["palette"][0]["rgb"] == [16, 32, 48]
    assert r2["input"]["redrawn_from"] == str((tmp_path / "a").resolve())
    shade = next(ly for ly in r2["layers"] if ly["name"] == "影")
    assert shade["opacity"] == 0.5 and shade["clip"] is True
    assert Path(r2["files"]["final"]).parent.name == "a_redraw"
    psd = psd_tools.PSDImage.open(r2["files"]["psd"])
    assert next(ly for ly in psd if ly.name == "影").opacity == 128
    assert next(ly for ly in psd if ly.name == "仕上げ").visible is False
    recipe = json.loads(Path(r2["files"]["recipe"]).read_text(encoding="utf-8"))
    assert next(ly for ly in recipe["layers"] if ly["name"] == "影")["opacity"] == 0.5
    # 何も変えずに描き直すと、元と同じ絵になる
    code, r3 = cli("redraw", tmp_path / "a", "--no-video", "--out-dir", tmp_path / "same")
    a = read_png(Path(r["files"]["final"])).astype(int)
    b = read_png(Path(r3["files"]["final"])).astype(int)
    assert np.abs(a - b).mean() < 0.05


def test_redraw_errors(cli, tmp_path):
    code, r = cli("redraw", tmp_path / "nothing")
    assert code == 3 and r["error"]["kind"] == "input_unreadable"
    assert cli("sample", "--no-video", "--no-psd", "--out-dir", tmp_path / "s")[0] == 0
    for bad in ("影.opacity=0.5", "線画.opacity=2", "線画.color=red", "線画=1", "下塗り.clip=true"):
        code, r = cli("redraw", tmp_path / "s", "--set-layer", bad, "--no-video", "--overwrite")
        assert code == 2, bad


@pytest.mark.parametrize("arr_kind", ["rgb", "rgba", "gray"])
def test_load_image_accepts_arrays(arr_kind):
    base = np.full((40, 60, 3), 200, np.uint8)
    arr = {"rgb": base, "rgba": np.dstack([base, np.full((40, 60), 255, np.uint8)]), "gray": base[..., 0]}[arr_kind]
    img = nazori.load_image(arr, 30)
    assert img.shape == (20, 30, 3) and img.dtype == np.uint8


def test_load_image_transparency_and_unicode_path(tmp_path):
    rgba = np.zeros((10, 10, 4), np.uint8)
    rgba[..., 0] = 255
    rgba[:5, :, 3] = 255                    # 上半分だけ不透明な赤、下半分は透明
    p = tmp_path / "日本語の名前.png"
    from PIL import Image
    Image.fromarray(rgba).save(p)
    img = nazori.load_image(p, 600)
    assert tuple(img[2, 2]) == (255, 0, 0) and tuple(img[8, 2]) == (255, 255, 255)   # 透明は白い紙
