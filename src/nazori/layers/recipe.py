"""レイヤーのレシピ: 読み込み・検証・値の置き換え。

レシピは JSON で、形は次のとおり(書き方の説明は docs/recipe.md)::

    {"recipe_version": 1, "description": "…", "params": {"colors": 12}, "layers": [ {…}, … ]}

layers は下のレイヤーから順に並べる。古い形(layers の配列だけ)も読める。
"""
from __future__ import annotations

import dataclasses
import json
from importlib import resources
from pathlib import Path

from nazori.errors import RecipeError
from nazori.model import Params

RECIPE_VERSION = 1
DRAWS = ("lines", "hatch", "bucket")
BLENDS = ("normal", "multiply", "screen", "add")
COLOR_WORDS = ("source", "bright", "fit")
PRIMITIVES = ("all", "none", "ink", "solid", "light_lines", "islands")
PARAM_NAMES = tuple(f.name for f in dataclasses.fields(Params))
VARS = tuple(f"${n}" for n in PARAM_NAMES)

COMMON_KEYS = {"name", "draw", "select", "color", "blend", "opacity", "clip", "mask", "order", "visible"}
DRAW_KEYS = {
    "lines": {"width", "max_width", "widen", "min_length"},
    "hatch": set(),
    "bucket": {"colors", "merge", "min_area", "ignore_brightness", "brightness_weight"},
}


# ---------------------------------------------------------------- 同梱のレシピ

def names() -> list[str]:
    """同梱のレシピの名前。"""
    return sorted(p.name[:-5] for p in resources.files("nazori.recipes").iterdir() if p.name.endswith(".json"))


def get(name: str) -> dict:
    """同梱のレシピを、形をそろえた dict で返す。"""
    if name not in names():
        raise RecipeError(f"レシピ「{name}」はありません", hint=f"同梱のレシピ: {', '.join(names())}。JSON ファイルのパスも渡せます")
    text = resources.files("nazori.recipes").joinpath(f"{name}.json").read_text(encoding="utf-8")
    return normalize(json.loads(text))


def load(source) -> tuple[str, dict]:
    """名前・ファイルのパス・dict・list のどれかからレシピを読み、(名前, 形をそろえた dict) を返す。"""
    if isinstance(source, (dict, list)):
        return "(dict)", normalize(source)
    s = str(source)
    if s in names():
        return s, get(s)
    p = Path(s)
    if not p.exists():
        raise RecipeError(f"レシピ「{s}」はありません",
                          hint=f"同梱のレシピ({', '.join(names())})の名前か、JSON ファイルのパスを渡してください")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise RecipeError(f"レシピのファイルを JSON として読めませんでした: {p}", hint=str(e)) from e
    return str(p), normalize(data)


def normalize(data) -> dict:
    """古い形(layers の配列だけ)を、今の形にそろえる。"""
    if isinstance(data, list):
        return {"recipe_version": RECIPE_VERSION, "params": {}, "layers": data}
    if not isinstance(data, dict):
        raise RecipeError("レシピは JSON のオブジェクト({ … })か配列([ … ])にしてください")
    out = dict(data)
    out.setdefault("recipe_version", RECIPE_VERSION)
    out.setdefault("params", {})
    out.setdefault("layers", [])
    return out


def describe() -> list[dict]:
    """同梱のレシピの一覧(名前・説明・レイヤーの名前)。"""
    out = []
    for n in names():
        r = get(n)
        out.append({"name": n, "description": r.get("description", ""),
                    "layers": [ly.get("name") for ly in r["layers"]]})
    return out


# ---------------------------------------------------------------- 検証

def validate(doc: dict) -> list[dict]:
    """間違いを全部、場所つきで返す(空なら正しい)。各項目は {"path": "layers[2].select", "message": "…"}。"""
    errs: list[dict] = []

    def err(path: str, msg: str) -> None:
        errs.append({"path": path, "message": msg})

    if not isinstance(doc, dict):
        err("", "レシピは JSON のオブジェクトにしてください")
        return errs
    v = doc.get("recipe_version", RECIPE_VERSION)
    if v != RECIPE_VERSION:
        err("recipe_version", f"{v} は読めません(読める版: {RECIPE_VERSION})")
    params = doc.get("params", {})
    if not isinstance(params, dict):
        err("params", "params はオブジェクト({ … })にしてください")
    else:
        for k in params:
            if k not in PARAM_NAMES:
                err(f"params.{k}", f"「{k}」という設定はありません(使えるもの: {', '.join(PARAM_NAMES)})")
    layers = doc.get("layers")
    if not isinstance(layers, list) or not layers:
        err("layers", "layers にレイヤーを 1 つ以上並べてください")
        return errs

    names_seen: dict[str, int] = {}
    orders: dict[str, float] = {}
    for i, ly in enumerate(layers):
        if isinstance(ly, dict):
            nm = ly.get("name", f"レイヤー{i + 1}")
            if nm in names_seen:
                err(f"layers[{i}].name", f"「{nm}」は layers[{names_seen[nm]}] と同じ名前です(名前は重ねられません)")
            names_seen.setdefault(nm, i)
            orders.setdefault(nm, _order_of(ly, i))

    for i, ly in enumerate(layers):
        at = f"layers[{i}]"
        if not isinstance(ly, dict):
            err(at, "レイヤーはオブジェクト({ … })にしてください")
            continue
        draw = ly.get("draw")
        if draw not in DRAWS:
            err(f"{at}.draw", f"draw は {' / '.join(DRAWS)} のどれかにしてください(今: {draw!r})")
        allowed = COMMON_KEYS | DRAW_KEYS.get(draw, set())
        for k in ly:
            if k not in allowed:
                hint = "" if draw not in DRAWS else f"(draw: {draw} で使えるもの: {', '.join(sorted(allowed))})"
                err(f"{at}.{k}", f"「{k}」という項目はありません{hint}")
        nm = ly.get("name", f"レイヤー{i + 1}")
        if not isinstance(nm, str) or not nm:
            err(f"{at}.name", "name は空でない文字列にしてください")
        _check_number(ly, "opacity", at, err, lo=0, hi=1)
        _check_number(ly, "order", at, err)
        for b in ("clip", "visible", "widen", "ignore_brightness"):
            if b in ly and not isinstance(ly[b], bool) and not _is_var(ly[b]):
                err(f"{at}.{b}", f"{b} は true か false にしてください")
        if "blend" in ly and ly["blend"] not in BLENDS:
            err(f"{at}.blend", f"blend は {' / '.join(BLENDS)} のどれかにしてください(今: {ly['blend']!r})")
        if "color" in ly:
            c = ly["color"]
            if not (c in COLOR_WORDS or _is_rgb(c)):
                err(f"{at}.color", f"color は {' / '.join(COLOR_WORDS)} か [R, G, B](0〜255)にしてください")
            elif c == "fit" and draw != "bucket":
                err(f"{at}.color", "color: fit は draw: bucket のときだけ使えます")
        for k in ("width", "max_width", "min_length", "colors", "merge", "min_area", "brightness_weight"):
            _check_number(ly, k, at, err, lo=0)
        if ly.get("clip") is True and i == 0:
            err(f"{at}.clip", "一番下のレイヤーはクリッピングできません(下にレイヤーがありません)")
        my_order = _order_of(ly, i)
        if "select" in ly:
            _check_select(ly["select"], f"{at}.select", err, names_seen, orders, my_order, strict_order=True)
        else:
            err(f"{at}.select", "select(どこに描くか)を書いてください。全体なら \"all\"")
        if "mask" in ly:
            _check_select(ly["mask"], f"{at}.mask", err, names_seen, orders, my_order, strict_order=False)
        for k, val in ly.items():
            _check_vars(val, f"{at}.{k}", err)
    return errs


def _order_of(ly: dict, i: int) -> float:
    o = ly.get("order", i)
    return o if isinstance(o, (int, float)) and not isinstance(o, bool) else i


def _is_var(v) -> bool:
    return isinstance(v, str) and v.startswith("$")


def _is_rgb(c) -> bool:
    return isinstance(c, list) and len(c) == 3 and all(isinstance(x, int) and 0 <= x <= 255 for x in c)


def _check_number(ly: dict, key: str, at: str, err, lo=None, hi=None) -> None:
    if key not in ly or _is_var(ly[key]):
        return
    v = ly[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        err(f"{at}.{key}", f"{key} は数にしてください(今: {v!r})")
    elif (lo is not None and v < lo) or (hi is not None and v > hi):
        rng = f"{lo}〜{hi}" if hi is not None else f"{lo} 以上"
        err(f"{at}.{key}", f"{key} は {rng} にしてください(今: {v})")


def _check_vars(v, at: str, err) -> None:
    if _is_var(v):
        if v not in VARS:
            err(at, f"{v} は使えません(使えるもの: {', '.join(VARS)})")
    elif isinstance(v, list):
        for k, x in enumerate(v):
            _check_vars(x, f"{at}[{k}]", err)
    elif isinstance(v, dict):
        for k, x in v.items():
            _check_vars(x, f"{at}.{k}", err)


def _check_select(e, at: str, err, layer_names: dict, orders: dict, my_order: float, strict_order: bool) -> None:
    """選択範囲の式を調べる。参照レイヤーは、計画のときは先に描いたもの(order が小さい)でないと使えない。"""
    if isinstance(e, str):
        if e not in PRIMITIVES:
            err(at, f"「{e}」という選択範囲はありません(使えるもの: {', '.join(PRIMITIVES)})")
        return
    if not isinstance(e, dict) or len(e) == 0:
        err(at, f"選択範囲は名前か {{\"演算\": …}} にしてください(今: {e!r})")
        return
    if "color" in e:
        if not _is_rgb(e["color"]):
            err(f"{at}.color", "color は [R, G, B](0〜255)にしてください")
        if "tol" in e and (isinstance(e["tol"], bool) or not isinstance(e["tol"], (int, float))):
            err(f"{at}.tol", "tol は数にしてください")
        extra = set(e) - {"color", "tol"}
        if extra:
            err(at, f"color と一緒に書けるのは tol だけです(余分: {', '.join(sorted(extra))})")
        return
    if len(e) != 1:
        err(at, f"演算は 1 つずつ書いてください(今: {', '.join(e)})")
        return
    (op, arg), = e.items()
    if op in ("and", "or"):
        if not isinstance(arg, list) or not arg:
            err(f"{at}.{op}", f"{op} には選択範囲の配列を渡してください")
            return
        for k, x in enumerate(arg):
            _check_select(x, f"{at}.{op}[{k}]", err, layer_names, orders, my_order, strict_order)
    elif op in ("not", "smooth"):
        _check_select(arg, f"{at}.{op}", err, layer_names, orders, my_order, strict_order)
    elif op in ("grow", "shrink", "min_area"):
        if not isinstance(arg, list) or len(arg) != 2:
            err(f"{at}.{op}", f"{op} は [選択範囲, 数] にしてください")
            return
        _check_select(arg[0], f"{at}.{op}[0]", err, layer_names, orders, my_order, strict_order)
        if not (_is_var(arg[1]) or (isinstance(arg[1], (int, float)) and not isinstance(arg[1], bool))):
            err(f"{at}.{op}[1]", f"{op} の 2 つ目は数にしてください")
    elif op in ("darker", "lighter", "differs"):
        if isinstance(arg, bool) or not isinstance(arg, (int, float)):
            err(f"{at}.{op}", f"{op} は数(明るさや色の差)にしてください")
    elif op == "layer":
        if arg not in layer_names:
            err(f"{at}.layer", f"「{arg}」というレイヤーはありません")
        elif strict_order and orders.get(arg, 0) >= my_order:
            err(f"{at}.layer", f"「{arg}」はこのレイヤーより後に描くので参照できません(order を小さくしてください)")
    else:
        err(at, f"「{op}」という演算はありません(使えるもの: and, or, not, grow, shrink, min_area, smooth, "
                "color, darker, lighter, differs, layer)")


def check(doc: dict) -> None:
    """間違いがあれば、全部を details に入れて RecipeError にする。"""
    errs = validate(doc)
    if errs:
        raise RecipeError(f"レシピに {len(errs)} か所の間違いがあります", hint="details の path の所を直してください",
                          details=errs)


# ---------------------------------------------------------------- 値の置き換え

def params_from(doc: dict, base: Params | None = None, overrides: dict | None = None) -> Params:
    """設定の優先順は コマンドの指定 > レシピの params > 既定。"""
    vals = dataclasses.asdict(base or Params())
    vals.update(doc.get("params", {}))
    vals.update({k: v for k, v in (overrides or {}).items() if v is not None})
    return Params(**vals)


def resolve_recipe(recipe, p: Params) -> list[dict]:
    """$ つきの値を設定で置き換え、足りない項目を既定値で埋めたレイヤーの一覧を返す。"""
    layers = normalize(recipe)["layers"]
    vals = {f"${k}": v for k, v in dataclasses.asdict(p).items()}

    def sub(v):
        if _is_var(v):
            if v not in vals:
                raise RecipeError(f"レシピの {v} は使えません", hint=f"使えるもの: {', '.join(vals)}")
            return vals[v]
        if isinstance(v, list):
            return [sub(x) for x in v]
        if isinstance(v, dict):
            return {k: sub(x) for k, x in v.items()}
        return v

    out = []
    for i, spec in enumerate(layers):
        s = sub(dict(spec))
        s.setdefault("name", f"レイヤー{i + 1}")
        if s.get("draw") not in DRAWS:
            raise RecipeError(f"レシピ「{s['name']}」の draw は {' / '.join(DRAWS)} のどれかにしてください")
        s.setdefault("select", "all")
        s.setdefault("blend", "normal")
        if s["blend"] not in BLENDS:
            raise RecipeError(f"レシピ「{s['name']}」の blend は {' / '.join(BLENDS)} のどれかにしてください")
        s.setdefault("opacity", 1.0)
        s.setdefault("clip", False)
        s.setdefault("visible", True)
        s.setdefault("order", i)
        s.setdefault("color", "source")
        out.append(s)
    return out


# 前の版と同じ名前でも使えるように(レイヤーの一覧)
DEFAULT_RECIPE: list[dict] = get("default")["layers"]
SHADE_RECIPE: list[dict] = get("shade")["layers"]
RECIPES = {n: get(n)["layers"] for n in names()}
