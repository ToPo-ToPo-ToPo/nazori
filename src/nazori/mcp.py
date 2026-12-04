"""MCP の包み(追加の部品 nazori[mcp])。コマンドと同じ入出力の道具を、MCP で受け取るエージェントに渡す。

    uv run --project <nazori のフォルダ> --extra mcp nazori-mcp        # 標準入出力で待つ

道具はコマンドをそのまま呼ぶ(引数をコマンドの書き方に直して動かす)ので、結果の JSON・失敗の種類・出力のファイルは
`nazori … --json` と同じになる。失敗したときは、道具の失敗(isError)として、同じ形の JSON を返す。
"""
from __future__ import annotations

import contextlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field

from nazori._version import __version__
from nazori.errors import MissingExtraError, NazoriError, UsageError

try:  # 道具の返り値の型(MCP の部品がないときは build_server で断る)
    from mcp.types import CallToolResult as Result
except ImportError:  # pragma: no cover
    Result = Any

INSTRUCTIONS = """\
なぞり描き(nazori): イラストの画像や SVG を、人が描くように線・ベタ・塗りのレイヤーに分けて描き直し、
描く様子の動画・完成画像・レイヤーつき PSD・色見本を書く。AI が絵を生むのではなく、元の絵の線と色を拾って描く。

- 黒い線のはっきりしたイラスト向け。写真は線画にならない(暗い所が太い線になる)
- パスはすべて絶対パスで渡す。out_dir は中身の分かる名前にし、描き直すときは別の名前にする(比べられるように)
- 結果の delta_e(元の絵との色の差。3 前後でほぼ同じ、10 を超えるとはっきり違う)と warnings を人に伝える
- 色やレイヤーの見せ方(不透明度・合成方法・表示)だけを変えるなら redraw(解析し直さず 1 秒ほど)。
  線の太さ・感度・色の数を変えるなら draw からやり直す
- 線が太い → line_scale 0.45 / 線が途切れる → sens 65 / ゴミを拾う → sens 35 / 細かい色が消える → merge 8 と colors 16 /
  影が段々になる → recipe "shade" / 線画だけ → recipe {"layers": [{"name": "線画", "draw": "lines", "select": "ink"}]}
- レシピ(レイヤーの組み方)は recipe_show で元を取り、書き換えて recipe_validate で確かめてから draw に渡す
"""

Paths = Annotated[str, Field(description="絶対パス")]
OutDir = Annotated[str, Field(description="出力フォルダの絶対パス。前の結果があると断る(overwrite で上書き)")]
Colors = Annotated[list[str] | None, Field(description="下塗りの色を変える。「番号=R,G,B」か「番号=#RRGGBB」(番号は palette.json の index)")]
LayerSets = Annotated[list[str] | None, Field(
    description="レイヤーの見せ方を変える。「名前.項目=値」で、項目は opacity・blend・clip・visible(例: 影.opacity=0.5)")]
RecipeArg = Annotated[str | dict[str, Any] | list[Any], Field(
    description="同梱のレシピの名前(recipe_list)か、JSON ファイルの絶対パスか、レシピそのもの(JSON のオブジェクト)")]


def _server_class():
    try:
        from mcp.server.mcpserver import MCPServer  # mcp 2.x
        return MCPServer
    except ImportError:
        pass
    try:
        from mcp.server.fastmcp import FastMCP  # mcp 1.x
        return FastMCP
    except ImportError as e:
        raise MissingExtraError("MCP の部品(mcp)が入っていません",
                                hint="uv sync --extra mcp(または pip install 'nazori[mcp]')で入れてください") from e


def _abs(path: str, what: str) -> str:
    if not Path(path).expanduser().is_absolute():
        raise UsageError(f"{what}は絶対パスで渡してください(今: {path})",
                         hint="MCP の道具はどこで動いているか分からないので、相対パスは使えません")
    return str(Path(path).expanduser())


def _recipe_name(name: str) -> str:
    """同梱のレシピの名前はそのまま、ファイルは絶対パスに限る。"""
    from nazori.layers import recipe as recipes
    return name if name in recipes.names() else _abs(name, "レシピのファイル ")


def _recipe_flag(recipe) -> list[str]:
    return ["--recipe", _recipe_name(recipe)] if isinstance(recipe, str) else []


def _look(argv: list[str], set_color, set_layer, line_color, palette_in, video, gif, psd, duration, overwrite):
    for c in set_color or []:
        argv += ["--set-color", c]
    for s in set_layer or []:
        argv += ["--set-layer", s]
    if line_color:
        argv += ["--line-color", line_color]
    if palette_in:
        argv += ["--palette-in", _abs(palette_in, "palette_in ")]
    if not video:
        argv.append("--no-video")
    if gif:
        argv.append("--gif")
    if not psd:
        argv.append("--no-psd")
    if duration is not None:
        argv += ["--duration", str(duration)]
    if overwrite:
        argv.append("--overwrite")
    return argv


def _params(argv: list[str], **kw) -> list[str]:
    for k, v in kw.items():
        if k == "keep_details":
            if v is False:
                argv.append("--no-keep-details")
        elif v is not None:
            argv += ["--" + k.replace("_", "-"), str(v)]
    return argv


def run_command(argv: list[str], recipe: Any = None) -> dict:
    """コマンドを動かし、--json と同じ dict を返す。失敗は NazoriError で投げる。標準出力は MCP が使うので汚さない。"""
    from nazori.cli import build_parser, dispatch

    with contextlib.redirect_stdout(sys.stderr):
        args = build_parser().parse_args([*argv, "--json"])
        if recipe is not None and not isinstance(recipe, str):
            args.recipe = recipe  # レシピそのもの(dict)を渡す
        out, _ = dispatch(args)
    return out


def _result(out: dict, error: bool):
    """結果の JSON を、文字(読む用)と structuredContent(機械用)の両方で返す。失敗は isError にする。"""
    from mcp.types import CallToolResult
    return CallToolResult.model_validate({"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}],
                                          "structuredContent": out, "isError": error})


def call(build, fix=None) -> Any:
    """build() で (コマンドの引数, レシピ) を作って動かす。どこで失敗しても、コマンドの --json と同じ形で返す。
    fix は返す前に結果の dict を直す関数。"""
    try:
        argv, recipe = build()
        out = run_command(argv, recipe)
    except NazoriError as e:
        return _result({"ok": False, "error": e.to_dict()}, True)
    if fix:
        fix(out)
    return _result(out, out.get("ok") is False)  # recipe_validate の間違いなど


def build_server():
    Server = _server_class()
    try:
        app = Server("nazori", instructions=INSTRUCTIONS, version=__version__)
    except TypeError:  # mcp 1.x は版を渡せない
        app = Server("nazori", instructions=INSTRUCTIONS)

    @app.tool(description="画像(PNG・JPEG)を、線画・ベタ・下塗り・仕上げのレイヤーに分けて描き直す。描く様子の動画・"
                          "完成画像・PSD・色見本・result.json を out_dir に書き、結果の JSON を返す")
    def draw(
        image: Paths,
        out_dir: OutDir,
        recipe: RecipeArg = "default",
        mode: Annotated[Literal["line", "edge"] | None, Field(description="line: イラスト(既定)/ edge: 写真の輪郭")] = None,
        size: Annotated[int | None, Field(description="長い辺(px)。既定 600")] = None,
        sens: Annotated[float | None, Field(description="線の感度 0..100。既定 50。上げると薄い線も拾う")] = None,
        max_width: Annotated[float | None, Field(description="線の最大幅(px)。これより太い黒はベタ。0 で自動(既定)")] = None,
        colors: Annotated[int | None, Field(description="下塗りの色の数。既定 12")] = None,
        merge: Annotated[float | None, Field(description="小さな領域をまとめる強さ 0..100。既定 25。下げると細かい色が残る")] = None,
        line_scale: Annotated[float | None, Field(description="線を元の太さの何倍で引くか 0.2..1。既定 0.6")] = None,
        overflow: Annotated[float | None, Field(description="線が元の線からはみ出してよい幅(px)。-1 で制限なし。既定 1")] = None,
        keep_details: Annotated[bool, Field(description="線で囲まれた小さな所(目・白いひげ)を残す")] = True,
        set_color: Colors = None,
        set_layer: LayerSets = None,
        line_color: Annotated[str | None, Field(description="線を一色にする(R,G,B か #RRGGBB)")] = None,
        palette_in: Annotated[str | None, Field(description="色見本の JSON(前の palette.json を書き換えたもの)の絶対パス")] = None,
        video: Annotated[bool, Field(description="描く様子の動画を作る(作らないと速い)")] = True,
        gif: Annotated[bool, Field(description="動画を MP4 ではなく GIF にする")] = False,
        psd: Annotated[bool, Field(description="レイヤーつき PSD を作る")] = True,
        duration: Annotated[float | None, Field(description="描く部分の長さ(秒)。既定 20")] = None,
        overwrite: Annotated[bool, Field(description="out_dir に前の結果があれば上書きする")] = False,
    ) -> Result:
        def build():
            argv = ["draw", _abs(image, "image "), "--out-dir", _abs(out_dir, "out_dir ")] + _recipe_flag(recipe)
            _params(argv, mode=mode, size=size, sens=sens, max_width=max_width, colors=colors, merge=merge,
                    line_scale=line_scale, overflow=overflow, keep_details=keep_details)
            return _look(argv, set_color, set_layer, line_color, palette_in, video, gif, psd, duration, overwrite), recipe
        return call(build)

    @app.tool(description="SVG に書いてある線と塗りを、そのまま描く様子にする(線を探さない)。svg はファイルの絶対パスか、"
                          "SVG の文字そのもの(前後に説明文や ``` があってもよい)。描けるのは path・rect・circle・ellipse・"
                          "line・polyline・polygon。元の画像がないので delta_e は null")
    def svg(
        svg: Annotated[str, Field(description="SVG のファイルの絶対パスか、<svg …>…</svg> の文字")],
        out_dir: OutDir,
        size: Annotated[int, Field(description="出力の長い辺(px)")] = 600,
        set_color: Colors = None,
        set_layer: LayerSets = None,
        line_color: Annotated[str | None, Field(description="線を一色にする(R,G,B か #RRGGBB)")] = None,
        video: bool = True,
        gif: bool = False,
        psd: bool = True,
        duration: Annotated[float | None, Field(description="描く部分の長さ(秒)。既定 20")] = None,
        overwrite: bool = False,
    ) -> Result:
        with tempfile.TemporaryDirectory(prefix="nazori_svg_") as tmp:
            def build():
                if "<svg" in svg.lower():  # SVG の文字そのもの
                    src = Path(tmp) / "input.svg"
                    src.write_text(svg, encoding="utf-8")
                else:
                    src = _abs(svg, "svg ")
                argv = ["svg", str(src), "--out-dir", _abs(out_dir, "out_dir "), "--size", str(size)]
                return _look(argv, set_color, set_layer, line_color, None, video, gif, psd, duration, overwrite), None
            def fix(out):  # 一時ファイルの場所は、すぐ消えるので見せない
                if str(out.get("input", {}).get("path", "")).startswith(tmp):
                    out["input"]["path"] = "(SVG の文字)"
            return call(build, fix)

    @app.tool(description="描く計画の JSON(nazori-plan/1)を描く。なぞり描きの解析では足りないとき、独自の描き方を Python で書き、"
                          "nazori.drawplan で計画を書き出してから、これで動画・完成画像・PSD にする(書き方は docs/drawplan.md)")
    def play(
        plan: Annotated[str, Field(description="描く計画の JSON の絶対パス")],
        out_dir: OutDir,
        source: Annotated[str | None, Field(description="元の絵の絶対パス(あれば元の絵との色の差 delta_e を出す)")] = None,
        set_color: Colors = None,
        set_layer: LayerSets = None,
        line_color: Annotated[str | None, Field(description="線を一色にする(R,G,B か #RRGGBB)")] = None,
        video: bool = True,
        gif: bool = False,
        psd: bool = True,
        duration: Annotated[float | None, Field(description="描く部分の長さ(秒)。既定 20")] = None,
        overwrite: bool = False,
    ) -> Result:
        def build():
            argv = ["play", _abs(plan, "plan "), "--out-dir", _abs(out_dir, "out_dir ")]
            if source:
                argv += ["--source", _abs(source, "source ")]
            return _look(argv, set_color, set_layer, line_color, None, video, gif, psd, duration, overwrite), None
        return call(build)

    @app.tool(description="前の出力フォルダの計画(plan.npz)から、解析し直さずに描き直す。色(set_color)やレイヤーの見せ方"
                          "(set_layer)だけを変えるときに使う。1 秒ほどで終わり、色見本の番号も変わらない")
    def redraw(
        source: Annotated[str, Field(description="前の出力フォルダ(plan.npz があるもの)の絶対パス")],
        out_dir: OutDir,
        set_color: Colors = None,
        set_layer: LayerSets = None,
        line_color: Annotated[str | None, Field(description="線を一色にする(R,G,B か #RRGGBB)")] = None,
        palette_in: Annotated[str | None, Field(description="色見本の JSON の絶対パス")] = None,
        video: bool = True,
        gif: bool = False,
        psd: bool = True,
        duration: Annotated[float | None, Field(description="描く部分の長さ(秒)。既定 20")] = None,
        overwrite: bool = False,
    ) -> Result:
        def build():
            argv = ["redraw", _abs(source, "source "), "--out-dir", _abs(out_dir, "out_dir ")]
            return _look(argv, set_color, set_layer, line_color, palette_in, video, gif, psd, duration, overwrite), None
        return call(build)

    @app.tool(description="同梱のレシピ(レイヤーの組み方)の一覧。名前・説明・レイヤーの並び(下から)")
    def recipe_list() -> Result:
        return call(lambda: (["recipe", "list"], None))

    @app.tool(description="レシピの中身(JSON)。書き換えて自分のレシピを作る元にする")
    def recipe_show(name: Annotated[str, Field(description="同梱のレシピの名前か、JSON ファイルの絶対パス")]) -> Result:
        return call(lambda: (["recipe", "show", _recipe_name(name)], None))

    @app.tool(description="レシピを確かめる。間違いを場所(path)つきで全部返す。間違いがあれば道具の失敗として返す")
    def recipe_validate(recipe: RecipeArg) -> Result:
        def check():
            from nazori.layers import recipe as recipes
            label, doc = recipes.load(_recipe_name(recipe) if isinstance(recipe, str) else recipe)
            errs = recipes.validate(doc)
            return _result({"ok": not errs, "name": label, "errors": errs}, bool(errs))
        try:
            return check()
        except NazoriError as e:
            return _result({"ok": False, "error": e.to_dict()}, True)

    return app


def main() -> int:
    try:
        app = build_server()
    except NazoriError as e:
        print(f"失敗: {e.message}", file=sys.stderr)
        if e.hint:
            print(f"  直し方: {e.hint}", file=sys.stderr)
        return e.exit_code
    app.run("stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
