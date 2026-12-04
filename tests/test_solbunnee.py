"""ソルバニーの画面の道具として、本物のソルバニーのページのサーバーと本物のブラウザで通す。

ソルバニーの写しを SOLBUNNY_SRC に渡したときだけ回す(ソルバニーの試験が道具に依らないのと同じく、nazori の試験も
ソルバニーに依らない)。node と Playwright も要る。

    SOLBUNNY_SRC=<ソルバニーのリポジトリ> uv run pytest tests/test_solbunnee.py
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
from conftest import DATA

ROOT = Path(__file__).resolve().parents[1]
SRC = os.environ.get("SOLBUNNY_SRC")
pytestmark = pytest.mark.skipif(not SRC, reason="SOLBUNNY_SRC(ソルバニーのリポジトリ)が無い")

BROWSER = r"""
const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch({ args: ['--no-proxy-server'] });
  const page = await browser.newPage({ viewport: { width: 700, height: 900 } });
  page.on('pageerror', e => console.log('pageerror', e.message));
  await page.goto(process.argv[1]);
  process.stdin.on('data', async () => { await browser.close(); process.exit(0); });
})();
"""


def _node_playwright() -> bool:
    if shutil.which("node") is None:
        return False
    return subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode == 0


@pytest.fixture
def host(tmp_path):
    """ソルバニーのページのサーバーを立て、道具の置き場に nazori を置く。(呼ぶ関数, 作業フォルダ, 開いたブラウザ) を返す。"""
    if not _node_playwright():
        pytest.skip("node と Playwright が無い")
    pytest.importorskip("httpx")
    sys.path.insert(0, str(Path(SRC) / "src"))
    from solbunny import pages
    from solbunny.pages import Pages, load_spec

    tool = tmp_path / "tools" / "nazori"            # ソルバニーが道具のリポジトリを取ってきた形(写し)
    tool.mkdir(parents=True)
    for f in ("page.toml", "tools.json"):
        shutil.copy(ROOT / f, tool / f)
    shutil.copytree(ROOT / "web", tool / "web")
    spec = load_spec(tool)
    ws = tmp_path / "work"
    (ws / "nazori").mkdir(parents=True)
    (ws / "uploads").mkdir()
    hub = Pages()
    port = {}
    handler = pages.make_handler(hub, port=lambda: port["n"], tool_dir=lambda n: tool.resolve() if n == "nazori" else None,
                                 workdir=lambda sid: ws)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    httpd.daemon_threads = True
    port["n"] = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    procs = []
    hub.url_for = lambda sid, s, t: f"http://127.0.0.1:{port['n']}/{s.name}/{s.page}?session={sid}&tool={s.name}&k={t}"
    hub.opener = lambda url: procs.append(subprocess.Popen(["node", "-e", BROWSER, url], stdin=subprocess.PIPE))

    def call(name, args=None):
        r = hub.call("s1", spec, name, args or {})
        text = next((c["text"] for c in r["content"] if c["type"] == "text"), "")
        images = [c for c in r["content"] if c["type"] == "image"]
        try:
            data = json.loads(text)
        except ValueError:
            data = text
        return bool(r.get("isError")), data, images

    try:
        yield call, ws, procs
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()
        httpd.shutdown()
        httpd.server_close()


def test_draw_look_and_reopen_through_solbunnee(host):
    call, ws, procs = host
    shutil.copy(DATA / "blackcat.png", ws / "nazori" / "blackcat.png")
    shutil.copy(DATA / "blackcat.png", ws / "uploads" / "mine.png")

    # 描く(描く様子を見せる速さで)。描き終わったら nazori/<名前>/ に書き、完成画像を返す
    err, r, images = call("draw", {"path": "blackcat.png", "recipe": "shade", "speed": 10, "params": {"line_scale": 0.45}})
    assert not err, r
    assert [ly["name"] for ly in r["layers"]] == ["下塗り", "影", "ベタ", "線画", "仕上げ"]
    assert r["params"]["line_scale"] == 0.45 and 0 < r["metrics"]["delta_e"] < 6
    assert images and base64.b64decode(images[0]["data"])[:4] == b"\x89PNG"
    out = ws / "nazori" / "blackcat"
    for name in ("final.png", "lines.png", "layers.psd", "palette.json", "recipe.json", "result.json"):
        assert (out / name).is_file(), name
    assert (out / "layers.psd").read_bytes()[:4] == b"8BPS"
    assert json.loads((out / "result.json").read_text(encoding="utf-8"))["files"]["psd"] == "nazori/blackcat/layers.psd"

    # 見せ方だけを変える(解析し直さない)
    err, r, _ = call("look", {"colors": [{"index": 1, "rgb": [200, 230, 255]}],
                              "layers": [{"name": "影", "opacity": 0.5}, {"name": "仕上げ", "visible": False}]})
    assert not err, r
    assert r["palette"][0]["rgb"] == [200, 230, 255]
    shade = next(ly for ly in r["layers"] if ly["name"] == "影")
    assert shade["opacity"] == 0.5 and shade["clip"] is True

    # 間違いは、場所つきのエラーで返す
    err, r, _ = call("look", {"layers": [{"name": "鼻", "opacity": 0.5}]})
    assert err and "鼻" in r
    err, r, _ = call("draw", {"path": "uploads/mine.png"})          # nazori/ の外は読めない
    assert err and "nazori/ へ写して" in r
    err, r, _ = call("recipe_validate", {"recipe": {"layers": [{"draw": "pen", "select": "nose"}]}})
    assert err and {e["path"] for e in r["errors"]} == {"layers[0].draw", "layers[0].select"}
    err, r, _ = call("recipe_list")
    assert not err and {x["name"] for x in r["recipes"]} >= {"default", "shade"}

    # 人がパネルを閉じても、次の呼び出しで開き直し、残した絵と見せ方から続ける
    procs[0].stdin.write(b"x\n")
    procs[0].stdin.flush()
    procs[0].wait(timeout=20)
    err, r, images = call("status")
    assert not err and len(procs) == 2
    assert r["drawing"]["source"] == "nazori/blackcat.png" and r["palette"][0]["rgb"] == [200, 230, 255]
    assert next(ly for ly in r["layers"] if ly["name"] == "仕上げ")["visible"] is False and images


def test_svg_and_instant(host):
    call, ws, _ = host
    shutil.copy(DATA / "cat.svg", ws / "nazori" / "cat.svg")
    err, r, images = call("draw", {"path": "nazori/cat.svg", "speed": "instant", "name": "neko"})
    assert not err, r
    assert r["recipe"] == "svg" and [ly["name"] for ly in r["layers"]] == ["下塗り", "線画"]
    assert r["metrics"]["delta_e"] is None and len(r["palette"]) == 11
    assert (ws / "nazori" / "neko" / "final.png").is_file() and images


def test_arguments_written_as_json_text(host):
    """手元のモデルが、オブジェクトの引数を JSON の文字で渡しても読める。知らない設定は断る。"""
    call, ws, _ = host
    shutil.copy(DATA / "town.png", ws / "nazori" / "town.png")
    err, r, _ = call("draw", {"path": "town.png", "speed": "instant", "params": '{"colors": 6}', "line_color": "[30, 30, 40]"})
    assert not err, r
    assert r["params"]["colors"] == 6 and len(r["palette"]) <= 6
    err, r, _ = call("draw", {"path": "town.png", "speed": "instant", "params": {"colour": 6}})
    assert err and "colour" in r



def test_agent_written_plan_is_played_in_the_panel(host):
    """エージェントが Python で書いた描き方(描く計画の JSON)を、パネルで描く様子として見せる。"""
    from test_drawplan import BAD

    import nazori
    from nazori import drawplan
    call, ws, procs = host
    shutil.copy(DATA / "town.png", ws / "nazori" / "town.png")
    src = nazori.load_image(DATA / "town.png", 600)
    d = drawplan.from_plan(nazori.plan(src, nazori.Params()))
    d.layer("点描", draw="lines", blend="multiply", opacity=0.6, clip=True)     # エージェントが足した独自の描き方
    for x in range(20, 500, 40):
        d.stroke("点描", [x, x + 0.5], [300, 300], 6, (60, 60, 160))
    d.save(ws / "nazori" / "town.plan.json")
    (ws / "nazori" / "bad.plan.json").write_text(json.dumps(BAD[1][0]), encoding="utf-8")

    err, r, images = call("play", {"path": "town.plan.json", "source": "town.png", "speed": 10})
    assert not err, r
    assert r["recipe"] == "plan" and r["input"]["source"] == "nazori/town.png"
    assert [ly["name"] for ly in r["layers"]][-1] == "点描" and r["layers"][-1]["items"] == 12
    assert 0 < r["metrics"]["delta_e"] < 8 and images
    out = ws / "nazori" / "town"
    assert json.loads((out / "plan.json").read_text(encoding="utf-8"))["format"] == "nazori-plan/1"
    assert (out / "layers.psd").read_bytes()[:4] == b"8BPS"

    err, r, _ = call("look", {"layers": [{"name": "点描", "visible": False}]})   # 見せ方も変えられる
    assert not err and r["layers"][-1]["visible"] is False

    err, r, _ = call("play", {"path": "bad.plan.json"})                         # 間違いは場所つきで返す
    assert err and len(r["errors"]) >= 15 and {"path": "steps[0].layer", "message": "「b」というレイヤーはありません"} in r["errors"]

    procs[0].stdin.write(b"x\n")                                               # 閉じても、計画から続ける
    procs[0].stdin.flush()
    procs[0].wait(timeout=20)
    err, r, _ = call("status")
    assert not err and r["drawing"]["kind"] == "plan" and r["layers"][-1]["visible"] is False
