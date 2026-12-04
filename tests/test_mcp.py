"""MCP の包みの試験。標準入出力で道具の窓口を立て、MCP の手続きで道具を呼ぶ(追加の部品 mcp が要る)。

    uv run --extra mcp pytest tests/test_mcp.py
"""
import asyncio
import json
import sys
from pathlib import Path

import pytest
from conftest import DATA

mcp = pytest.importorskip("mcp")
from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402

pytestmark = pytest.mark.mcp

TOOLS = {"draw", "svg", "play", "redraw", "recipe_list", "recipe_show", "recipe_validate"}


def _get(obj, *names):
    """mcp 1.x(camelCase)と 2.x(snake_case)の両方で読む。"""
    for n in names:
        if hasattr(obj, n):
            return getattr(obj, n)
    raise AttributeError(names[0])


def _out(res) -> tuple[bool, dict]:
    text = json.loads(res.content[0].text)
    structured = _get(res, "structured_content", "structuredContent")
    assert structured == text  # 文字と structuredContent は同じ JSON
    return bool(_get(res, "is_error", "isError")), text


def session(steps):
    """窓口を立てて steps(s) を動かす。"""
    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "nazori.mcp"])
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                return await steps(s)
    return asyncio.run(go())


def test_mcp_tools(tmp_path):
    out = tmp_path / "cat"

    async def steps(s):
        got = {}
        got["tools"] = {t.name for t in (await s.list_tools()).tools}
        got["list"] = _out(await s.call_tool("recipe_list", {}))
        got["draw"] = _out(await s.call_tool("draw", {"image": str(DATA / "blackcat.png"), "out_dir": str(out),
                                                      "video": False, "psd": False, "line_scale": 0.45}))
        got["again"] = _out(await s.call_tool("draw", {"image": str(DATA / "blackcat.png"), "out_dir": str(out),
                                                       "video": False}))
        got["redraw"] = _out(await s.call_tool("redraw", {"source": str(out), "out_dir": str(tmp_path / "cat2"),
                                                          "set_color": ["1=200,230,255"],
                                                          "set_layer": ["仕上げ.visible=false"], "video": False}))
        got["relative"] = _out(await s.call_tool("draw", {"image": "cat.png", "out_dir": str(out)}))
        got["recipe"] = _out(await s.call_tool("draw", {
            "image": str(DATA / "blackcat.png"), "out_dir": str(tmp_path / "lineart"), "video": False, "psd": False,
            "recipe": {"layers": [{"name": "線画", "draw": "lines", "select": "ink"}]}}))
        got["invalid"] = _out(await s.call_tool("recipe_validate", {
            "recipe": {"layers": [{"name": "a", "draw": "pen", "select": "nose"}]}}))
        got["valid"] = _out(await s.call_tool("recipe_validate", {"recipe": "shade"}))
        got["show"] = _out(await s.call_tool("recipe_show", {"name": "shade"}))
        got["svg"] = _out(await s.call_tool("svg", {
            "svg": "これです:\n```svg\n<svg viewBox='0 0 20 10'><rect x='2' y='2' width='16' height='6' fill='#e04050' "
                   "stroke='black' stroke-width='1'/></svg>\n```", "out_dir": str(tmp_path / "svg"), "video": False}))
        return got

    got = session(steps)
    assert got["tools"] == TOOLS

    err, r = got["list"]
    assert not err and {x["name"] for x in r["recipes"]} >= {"default", "shade"}

    err, r = got["draw"]
    assert not err and r["ok"] and r["params"]["line_scale"] == 0.45
    assert json.loads(Path(r["files"]["result"]).read_text(encoding="utf-8")) == r  # コマンドと同じ result.json
    assert "psd" not in r["files"] and "video" not in r["files"]

    err, r = got["again"]  # 前の結果があるので断る(コマンドの終了コード 5 と同じ)
    assert err and r["error"]["kind"] == "output_failed" and r["error"]["exit"] == 5

    err, r = got["redraw"]
    assert not err and r["palette"][0]["rgb"] == [200, 230, 255]
    assert next(ly for ly in r["layers"] if ly["name"] == "仕上げ")["visible"] is False

    err, r = got["relative"]
    assert err and r["error"]["kind"] == "usage" and "絶対パス" in r["error"]["message"]

    err, r = got["recipe"]  # レシピそのもの(dict)を渡せる
    assert not err and [ly["name"] for ly in r["layers"]] == ["線画"]

    err, r = got["invalid"]
    assert err and {e["path"] for e in r["errors"]} == {"layers[0].draw", "layers[0].select"}
    err, r = got["valid"]
    assert not err and r["ok"] and r["errors"] == []
    err, r = got["show"]
    assert not err and r["recipe"]["layers"][1]["name"] == "影"

    err, r = got["svg"]
    assert not err and r["input"]["path"] == "(SVG の文字)" and r["metrics"]["delta_e"] is None
    assert r["palette"][0]["rgb"] == [224, 64, 80]
