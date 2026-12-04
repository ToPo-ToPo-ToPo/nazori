"""コマンド。--json を付けると、標準出力に JSON を 1 つだけ出す(エージェント向け)。

    nazori draw 絵.png [--recipe shade] [--out-dir out/絵] [--json]
    nazori sample [--json]
    nazori svg 絵.svg [--size 600] [--out-dir …] [--json]
    nazori play 計画.json [--source 元の絵.png] [--out-dir …] [--json](エージェントが書いた描く計画を描く)
    nazori redraw <前の出力フォルダ> [--set-color 1=R,G,B] [--set-layer 影.opacity=0.5] [--json]
    nazori recipe list | show <名前かパス> | validate <パス> [--json]

終了コード: 0 できた / 2 コマンドかレシピの書き間違い / 3 入力が読めない / 4 追加の部品がない / 5 書き出しに失敗
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from nazori._version import __version__
from nazori.errors import EXIT_OK, EXIT_USAGE, NazoriError, UsageError
from nazori.io.image import fit, load_image
from nazori.io.samples import sample_image
from nazori.layers import recipe as recipes
from nazori.layers.plan import analyze
from nazori.palette import apply_palette, parse_rgb
from nazori.render import render

# 解析の設定(既定値は None にして、指定されたものだけをレシピの params より優先する)
PARAM_FLAGS = [
    ("--mode", dict(choices=["line", "edge"], help="line: イラスト(暗い線を拾う)/ edge: 写真(輪郭を拾う)")),
    ("--size", dict(type=int, help="解析と出力の長い辺(px)。既定 600")),
    ("--sens", dict(type=float, help="線の感度 0..100。既定 50")),
    ("--max-width", dict(type=float, help="線の最大幅(px)。これより太い黒はベタで描く。0 で自動(既定)")),
    ("--colors", dict(type=int, help="下塗りの色の数。既定 12")),
    ("--merge", dict(type=float, help="小さな領域をまとめる強さ 0..100。既定 25")),
    ("--line-scale", dict(type=float, help="線を元の太さの何倍で引くか 0.2..1。既定 0.6")),
    ("--overflow", dict(type=float, help="線が元の線からはみ出してよい幅(px)。-1 で制限しない。既定 1")),
]


class _Parser(argparse.ArgumentParser):
    def error(self, message):  # 書き間違いも、JSON で答えられるように例外にする
        raise UsageError(f"コマンドの書き方が違います: {message}", hint=f"{self.prog} --help で書き方を確かめてください")


def build_parser() -> argparse.ArgumentParser:
    ap = _Parser(prog="nazori", description="画像を、人が描くように線・ベタ・塗りのレイヤーに分けて描き、動画と PSD に書き出す")
    ap.add_argument("--version", action="version", version=f"nazori {__version__}")
    sub = ap.add_subparsers(dest="command", parser_class=_Parser)

    def common_out(p):
        p.add_argument("--json", action="store_true", help="結果を JSON で標準出力に出す(エージェント向け)")
        p.add_argument("--quiet", action="store_true", help="途中の表示を出さない")

    def look_opts(p):
        c = p.add_argument_group("色とレイヤー(解析し直さずに変えられるもの)")
        c.add_argument("--set-color", action="append", default=[], metavar="番号=R,G,B",
                       help="下塗りの色を指定(例: 1=255,240,200 / 3=#e04050)。何度でも書ける")
        c.add_argument("--palette-in", type=Path, help="色見本の JSON(前回の palette.json を書き換えたもの)")
        c.add_argument("--line-color", help="線の色を一色にする(R,G,B か #RRGGBB)。既定は元の絵の色")
        c.add_argument("--set-layer", action="append", default=[], metavar="名前.項目=値",
                       help="レイヤーの見せ方を変える。項目は opacity・blend・clip・visible(例: 影.opacity=0.5、仕上げ.visible=false)")
        v = p.add_argument_group("出力")
        v.add_argument("--no-video", action="store_true", help="動画を作らない(速い)")
        v.add_argument("--gif", action="store_true", help="動画を MP4 ではなく GIF にする")
        v.add_argument("--no-psd", action="store_true", help="PSD を作らない")
        v.add_argument("--duration", type=float, default=20, help="描く部分の長さ(秒)。0 で --speed を使う")
        v.add_argument("--speed", type=float, default=5, help="--duration 0 のときの速さ 1..10")
        v.add_argument("--fps", type=int, default=30)
        v.add_argument("--hold", type=float, default=2.0, help="完成のあと止める秒数")
        common_out(p)

    def draw_opts(p):
        p.add_argument("--recipe", default="default", help="レシピの名前(nazori recipe list)か JSON のパス。既定 default")
        p.add_argument("--out-dir", type=Path, help="出力フォルダ。既定 nazori_out/<入力の名前>")
        p.add_argument("--overwrite", action="store_true", help="出力フォルダに前の結果があれば上書きする")
        g = p.add_argument_group("解析の設定(指定しなければレシピの params、なければ既定)")
        for flag, kw in PARAM_FLAGS:
            g.add_argument(flag, default=None, **kw)
        g.add_argument("--no-keep-details", action="store_true", help="線で囲まれた小さな所(目・白いひげ)を残さない")
        look_opts(p)

    p = sub.add_parser("draw", help="画像を描く(動画・完成画像・PSD・色見本・result.json)")
    p.add_argument("image", type=Path, help="元の画像(PNG・JPEG など)")
    draw_opts(p)
    p = sub.add_parser("sample", help="見本のウサギで描いて、動くか確かめる")
    draw_opts(p)
    p = sub.add_parser("svg", help="SVG に書いてある線と塗りをそのまま描く(線を探さない)")
    p.add_argument("svg", type=Path, help="SVG のファイル(前後に説明文や ``` があってもよい)")
    p.add_argument("--size", type=int, default=600, help="出力の長い辺(px)。既定 600")
    p.add_argument("--out-dir", type=Path, help="出力フォルダ。既定 nazori_out/<入力の名前>")
    p.add_argument("--overwrite", action="store_true", help="出力フォルダに前の結果があれば上書きする")
    look_opts(p)
    p = sub.add_parser("play", help="描く計画の JSON(nazori-plan/1。エージェントが書いた独自の描き方)を描く")
    p.add_argument("plan", type=Path, help="描く計画の JSON(nazori.drawplan で作る)")
    p.add_argument("--source", type=Path, help="元の絵(あれば元の絵との色の差 ΔE を出す。大きさは計画に合わせる)")
    p.add_argument("--out-dir", type=Path, help="出力フォルダ。既定 nazori_out/<計画の名前>")
    p.add_argument("--overwrite", action="store_true", help="出力フォルダに前の結果があれば上書きする")
    look_opts(p)
    p = sub.add_parser("redraw", help="前の出力フォルダの計画から、解析し直さずに描き直す(色・レイヤーの見せ方を変える)")
    p.add_argument("source", type=Path, help="前の出力フォルダ(plan.npz があるもの)")
    p.add_argument("--out-dir", type=Path, help="出力フォルダ。既定 <前の出力フォルダ>_redraw")
    p.add_argument("--overwrite", action="store_true", help="出力フォルダに前の結果があれば上書きする")
    look_opts(p)

    r = sub.add_parser("recipe", help="レシピの一覧・中身・検証")
    rs = r.add_subparsers(dest="recipe_command", parser_class=_Parser)
    p = rs.add_parser("list", help="同梱のレシピの一覧")
    common_out(p)
    p = rs.add_parser("show", help="レシピの中身を JSON で出す(書き換えの元にする)")
    p.add_argument("recipe", help="名前か JSON のパス")
    common_out(p)
    p = rs.add_parser("validate", help="レシピの間違いを全部、場所つきで出す")
    p.add_argument("recipe", help="名前か JSON のパス")
    common_out(p)
    return ap


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in argv
    try:
        out, code = dispatch(build_parser().parse_args(argv))
    except NazoriError as e:
        out, code = {"ok": False, "error": e.to_dict()}, e.exit_code
        if not as_json:
            print(f"失敗: {e.message}", file=sys.stderr)
            if e.hint:
                print(f"  直し方: {e.hint}", file=sys.stderr)
            for d in e.details[:30]:
                print(f"  - {d.get('path', '')}: {d.get('message', '')}", file=sys.stderr)
            return code
    if as_json:
        print(json.dumps(out, ensure_ascii=False))
    else:
        print_human(out)
    return code


def dispatch(args) -> tuple[dict, int]:
    """読み取ったコマンドを動かし、(JSON にする dict, 終了コード) を返す。失敗は NazoriError で投げる。MCP の包みも使う。"""
    if args.command is None:
        raise UsageError("コマンドを指定してください", hint="nazori draw <画像> / nazori sample / nazori recipe list")
    if args.command in ("draw", "sample"):
        return cmd_draw(args)
    if args.command == "svg":
        return cmd_svg(args)
    if args.command == "redraw":
        return cmd_redraw(args)
    if args.command == "play":
        return cmd_play(args)
    if args.command == "recipe":
        return cmd_recipe(args)
    raise UsageError(f"知らないコマンドです: {args.command}")  # pragma: no cover


# ---------------------------------------------------------------- draw / sample

def cmd_draw(args) -> tuple[dict, int]:
    log = (lambda *_: None) if (args.quiet or args.json) else (lambda *a: print(*a, file=sys.stderr))
    label, doc = recipes.load(args.recipe)
    recipes.check(doc)
    overrides = {flag.lstrip("-").replace("-", "_"): getattr(args, flag.lstrip("-").replace("-", "_"))
                 for flag, _ in PARAM_FLAGS}
    if args.no_keep_details:
        overrides["keep_details"] = False
    p = recipes.params_from(doc, overrides=overrides)
    if p.colors < 2:
        raise UsageError("--colors は 2 以上にしてください")
    p.line_scale = min(1.0, max(0.2, p.line_scale))
    if args.command == "sample":
        src = fit(sample_image(), p.size)
        stem, info = "sample", {"path": "sample:bunny"}
    else:
        src = load_image(args.image, p.size)
        stem, info = args.image.stem, {"path": str(args.image)}
    info.update(width=int(src.shape[1]), height=int(src.shape[0]))
    out_dir = args.out_dir or Path("nazori_out") / stem
    line_color = parse_rgb(args.line_color) if args.line_color else None
    t0 = time.time()
    log("解析しています…")
    plan = analyze(src, p, log=log, recipe=doc)
    secs = {"plan": round(time.time() - t0, 2)}
    warnings = apply_palette(plan, args.palette_in, args.set_color)
    apply_layer_overrides(plan, doc, args.set_layer)
    log("書き出しています…")
    res = render(plan, out_dir, video=not args.no_video, gif=args.gif, psd=not args.no_psd,
                 duration=args.duration or None, fps=args.fps, speed=args.speed, hold=args.hold,
                 line_color=line_color, overwrite=args.overwrite, recipe_label=label, recipe_doc=doc, params=p,
                 input_info=info, warnings=warnings, seconds=secs, log=log)
    return res.to_dict(), EXIT_OK


def apply_layer_overrides(plan, doc: dict | None, specs: list[str]) -> None:
    """「名前.項目=値」で、レイヤーの見せ方(opacity・blend・clip・visible)を変える。レシピの写しにも反映する。"""
    names = [lp.name for lp in plan.layers]
    for spec in specs:
        if "=" not in spec or "." not in spec.split("=", 1)[0]:
            raise UsageError(f"--set-layer の書き方が違います: {spec}", hint="名前.項目=値 の形(例: 影.opacity=0.5)")
        left, raw = spec.split("=", 1)
        name, key = left.rsplit(".", 1)
        if name not in names:
            raise UsageError(f"--set-layer: 「{name}」というレイヤーはありません", hint=f"レイヤー: {', '.join(names)}")
        if key == "opacity":
            try:
                val = float(raw)
            except ValueError as e:
                raise UsageError(f"--set-layer: opacity は 0〜1 の数にしてください(今: {raw})") from e
            if not 0 <= val <= 1:
                raise UsageError(f"--set-layer: opacity は 0〜1 にしてください(今: {raw})")
        elif key == "blend":
            if raw not in recipes.BLENDS:
                raise UsageError(f"--set-layer: blend は {' / '.join(recipes.BLENDS)} のどれかにしてください(今: {raw})")
            val = raw
        elif key in ("clip", "visible"):
            if raw.lower() not in ("true", "false"):
                raise UsageError(f"--set-layer: {key} は true か false にしてください(今: {raw})")
            val = raw.lower() == "true"
            if key == "clip" and val and names.index(name) == 0:
                raise UsageError("--set-layer: 一番下のレイヤーはクリッピングできません")
        else:
            raise UsageError(f"--set-layer: 「{key}」は変えられません", hint="変えられるのは opacity・blend・clip・visible")
        plan.layers[names.index(name)].spec[key] = val
        for ly in (doc or {}).get("layers", []):
            if ly.get("name") == name:
                ly[key] = val


# ---------------------------------------------------------------- svg

def cmd_svg(args) -> tuple[dict, int]:
    from nazori.io.svg import plan_svg, read_svg
    log = (lambda *_: None) if (args.quiet or args.json) else (lambda *a: print(*a, file=sys.stderr))
    if args.size < 16:
        raise UsageError("--size は 16 以上にしてください")
    text = read_svg(Path(args.svg))
    t0 = time.time()
    log("SVG を読んでいます…")
    plan = plan_svg(text, args.size)
    secs = {"plan": round(time.time() - t0, 2)}
    warnings = apply_palette(plan, args.palette_in, args.set_color)
    apply_layer_overrides(plan, None, args.set_layer)
    out_dir = args.out_dir or Path("nazori_out") / Path(args.svg).stem
    line_color = parse_rgb(args.line_color) if args.line_color else None
    info = {"path": str(args.svg), "width": plan.W, "height": plan.H}
    res = render(plan, out_dir, video=not args.no_video, gif=args.gif, psd=not args.no_psd,
                 duration=args.duration or None, fps=args.fps, speed=args.speed, hold=args.hold,
                 line_color=line_color, overwrite=args.overwrite, recipe_label="svg", recipe_doc=None, params=None,
                 input_info=info, warnings=warnings, seconds=secs, log=log)
    return res.to_dict(), EXIT_OK


# ---------------------------------------------------------------- play

def cmd_play(args) -> tuple[dict, int]:
    from nazori import drawplan
    log = (lambda *_: None) if (args.quiet or args.json) else (lambda *a: print(*a, file=sys.stderr))
    t0 = time.time()
    doc = drawplan.load(Path(args.plan))
    src = None
    if args.source:
        import cv2
        src = load_image(args.source, 100000)
        if src.shape[:2] != (doc["height"], doc["width"]):
            src = cv2.resize(src, (doc["width"], doc["height"]), interpolation=cv2.INTER_AREA)
    plan = drawplan.to_plan(doc, src)
    secs = {"plan": round(time.time() - t0, 2)}
    warnings = apply_palette(plan, args.palette_in, args.set_color)
    apply_layer_overrides(plan, None, args.set_layer)
    stem = Path(args.plan).name.removesuffix(".json").removesuffix(".plan")
    out_dir = args.out_dir or Path("nazori_out") / stem
    line_color = parse_rgb(args.line_color) if args.line_color else None
    info = {"path": str(args.plan), "width": plan.W, "height": plan.H}
    if args.source:
        info["source"] = str(args.source)
    res = render(plan, out_dir, video=not args.no_video, gif=args.gif, psd=not args.no_psd,
                 duration=args.duration or None, fps=args.fps, speed=args.speed, hold=args.hold,
                 line_color=line_color, overwrite=args.overwrite, recipe_label="plan", recipe_doc=None, params=None,
                 input_info=info, warnings=warnings, seconds=secs, log=log)
    return res.to_dict(), EXIT_OK


# ---------------------------------------------------------------- redraw

def cmd_redraw(args) -> tuple[dict, int]:
    from nazori.planio import load_plan
    log = (lambda *_: None) if (args.quiet or args.json) else (lambda *a: print(*a, file=sys.stderr))
    src_dir = Path(args.source)
    t0 = time.time()
    plan = load_plan(src_dir / "plan.npz")
    prev, doc = {}, None
    if (src_dir / "result.json").is_file():
        prev = json.loads((src_dir / "result.json").read_text(encoding="utf-8"))
    if (src_dir / "recipe.json").is_file():
        doc = json.loads((src_dir / "recipe.json").read_text(encoding="utf-8"))
    secs = {"load": round(time.time() - t0, 2)}
    warnings = apply_palette(plan, args.palette_in, args.set_color)
    apply_layer_overrides(plan, doc, args.set_layer)
    out_dir = args.out_dir or src_dir.with_name(src_dir.name + "_redraw")
    line_color = parse_rgb(args.line_color) if args.line_color else None
    params = recipes.params_from({"params": prev.get("params", {})}) if prev.get("params") else None
    info = dict(prev.get("input", {}), redrawn_from=str(src_dir.resolve()))
    res = render(plan, out_dir, video=not args.no_video, gif=args.gif, psd=not args.no_psd,
                 duration=args.duration or None, fps=args.fps, speed=args.speed, hold=args.hold,
                 line_color=line_color, overwrite=args.overwrite, recipe_label=prev.get("recipe", "?"),
                 recipe_doc=doc, params=params, input_info=info, warnings=warnings, seconds=secs, log=log)
    return res.to_dict(), EXIT_OK


# ---------------------------------------------------------------- recipe

def cmd_recipe(args) -> tuple[dict, int]:
    rc = args.recipe_command
    if rc is None:
        raise UsageError("recipe のあとに list / show / validate を指定してください")
    if rc == "list":
        return {"ok": True, "recipes": recipes.describe()}, EXIT_OK
    label, doc = recipes.load(args.recipe)
    if rc == "show":
        return {"ok": True, "name": label, "recipe": doc}, EXIT_OK
    errs = recipes.validate(doc)
    return {"ok": not errs, "name": label, "errors": errs}, (EXIT_OK if not errs else EXIT_USAGE)


# ---------------------------------------------------------------- 人向けの表示

def print_human(out: dict) -> None:
    if "recipes" in out:
        for r in out["recipes"]:
            print(f"{r['name']}: {r['description']}")
            print(f"    レイヤー(下から): {' / '.join(r['layers'])}")
        return
    if "recipe" in out and isinstance(out["recipe"], dict):
        print(json.dumps(out["recipe"], ensure_ascii=False, indent=2))
        return
    if "errors" in out:
        if out["ok"]:
            print(f"{out['name']}: 正しいレシピです")
        else:
            print(f"{out['name']}: {len(out['errors'])} か所の間違い")
            for e in out["errors"]:
                print(f"  - {e['path']}: {e['message']}")
        return
    print(f"できました(レシピ {out['recipe']}、{out['input'].get('width')}×{out['input'].get('height')} px)")
    for ly in out["layers"]:
        extra = [x for x in (ly["blend"] != "normal" and ly["blend"], ly["clip"] and "クリッピング") if x]
        print(f"  レイヤー「{ly['name']}」: {ly['items']} 個" + (f"({'、'.join(extra)})" if extra else ""))
    m = out["metrics"]
    print(f"  元の絵との色の差 ΔE {m['delta_e']}、線の最大幅 {m['max_width_px']:g} px")
    for k, v in out["files"].items():
        print(f"  {k}: {v}")
    for w in out["warnings"]:
        print(f"  注意: {w}")


if __name__ == "__main__":
    sys.exit(main())
