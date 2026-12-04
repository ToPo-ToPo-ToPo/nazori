"""描く計画の JSON(nazori-plan/1)。エージェントが自分で考えた描き方を、ペンとバケツの手順に書き出す形。

なぞり描きの解析(線を探す・ベタ・バケツ)を使わずに、独自の描き方を Python で書いたとき、その結果をこの形で書き出せば、
ソルバニーのパネル(画面の道具 play)で描く様子として見せられ、コマンド ``nazori play`` で動画と PSD にもできる。
なぞり描きの解析の結果を書き出して(``from_plan``)、順番や色や線を変えてから見せることもできる。

形(座標は画素。原点は左上)::

    {
      "format": "nazori-plan/1",
      "width": 600, "height": 400,
      "palette": [[191, 225, 238], ...],          # 無くてよい。塗りの "ci" が番号で指す(色見本として変えられる)
      "layers": [                                  # 重なりの順(下から)
        {"name": "下塗り", "draw": "bucket"},
        {"name": "線画", "draw": "lines", "blend": "normal", "opacity": 1, "clip": false, "visible": true,
         "mask": {"png": "<base64 の 8bit グレーの PNG。白が見せる所>"}}
      ],
      "steps": [                                   # 描く順(レイヤーをまたいでよい)
        {"layer": "線画", "stroke": {"points": [[x, y, 太さ], ...], "color": [R, G, B]}},
        {"layer": "下塗り", "fill": {"color": [R, G, B], "seed": [x, y],
                                     "mask": {"bbox": [x0, y0, w, h], "bits": "<base64。bbox の中を行ごとに 1 画素 1 bit>"}}},
        {"layer": "下塗り", "fill": {"ci": 0, "alpha": 0.5, "polygon": [[[x, y], ...], ...]}}   # 輪の並び(偶奇で塗る)
      ]
    }

塗りは起点(seed。無ければ形の真ん中)から近い順に流し込むように見せる。書き方の間違いは ``validate`` が場所つきで全部返す。
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

import numpy as np

FORMAT = "nazori-plan/1"
DRAWS = ("lines", "hatch", "bucket")
BLENDS = ("normal", "multiply", "screen", "add")
MAX_SIDE = 4096


# ---------------------------------------------------------------- 作る

def encode_mask(mask: np.ndarray) -> dict | None:
    """2 値の配列(H×W)を {"bbox": [x0, y0, w, h], "bits": base64} にする。空なら None。"""
    m = np.asarray(mask, bool)
    ys, xs = np.nonzero(m)
    if ys.size == 0:
        return None
    x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    bits = np.packbits(m[y0:y1, x0:x1].ravel())
    return {"bbox": [x0, y0, x1 - x0, y1 - y0], "bits": base64.b64encode(bits.tobytes()).decode("ascii")}


def decode_mask(m: dict, W: int, H: int) -> np.ndarray:
    """encode_mask の逆。紙の外は切る。"""
    x0, y0, w, h = (int(v) for v in m["bbox"])
    bits = np.frombuffer(base64.b64decode(m["bits"]), np.uint8)
    sub = np.unpackbits(bits)[: w * h].reshape(h, w).astype(bool)
    out = np.zeros((H, W), bool)
    xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
    if xb > xa and yb > ya:
        out[ya:yb, xa:xb] = sub[ya - y0:yb - y0, xa - x0:xb - x0]
    return out


def mask_of(pix, width: int, height: int) -> np.ndarray:
    """画素の番号の並び(なぞり描きの塗り Patch・BetaFill の pix)を、2 値の配列(H×W)にする。"""
    m = np.zeros(int(width) * int(height), bool)
    m[np.asarray(pix, np.int64)] = True
    return m.reshape(int(height), int(width))


def encode_gray_png(a: np.ndarray) -> dict:
    """0..1 の配列を 8bit グレーの PNG(base64)にする。レイヤーのマスク用。"""
    import cv2
    ok, buf = cv2.imencode(".png", np.clip(np.round(np.asarray(a, np.float32) * 255), 0, 255).astype(np.uint8))
    return {"png": base64.b64encode(buf.tobytes()).decode("ascii")}


def decode_gray_png(m: dict, W: int, H: int) -> np.ndarray:
    import cv2
    img = cv2.imdecode(np.frombuffer(base64.b64decode(m["png"]), np.uint8), cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise ValueError("PNG として読めません")
    if img.shape != (H, W):
        img = cv2.resize(img, (W, H), interpolation=cv2.INTER_LINEAR)
    return img.astype(np.float32) / 255


class DrawPlan:
    """描く計画を組み立てる。

        d = DrawPlan(600, 400)
        d.layer("下塗り", draw="bucket")
        d.layer("線画", draw="lines")
        d.fill("下塗り", mask=sky, color=(190, 225, 240), seed=(300, 40))
        d.stroke("線画", xs, ys, 3.0, (30, 30, 40))
        d.save("nazori/my.plan.json")
    """

    def __init__(self, width: int, height: int, palette: list | None = None):
        self.doc: dict = {"format": FORMAT, "width": int(width), "height": int(height), "layers": [], "steps": []}
        if palette is not None:
            self.doc["palette"] = [[int(v) for v in c] for c in palette]

    def layer(self, name: str, draw: str = "bucket", blend: str = "normal", opacity: float = 1.0, clip: bool = False,
              visible: bool = True, mask: np.ndarray | None = None) -> DrawPlan:
        """レイヤーを足す(下から順に)。mask は 0..1 の配列(見せる所)。"""
        ly = {"name": name, "draw": draw, "blend": blend, "opacity": float(opacity), "clip": bool(clip), "visible": bool(visible)}
        if mask is not None:
            ly["mask"] = encode_gray_png(mask)
        self.doc["layers"].append(ly)
        return self

    def stroke(self, layer: str, xs, ys, widths, color) -> DrawPlan:
        """ペンで引く線。widths は太さ(px。1 つの数なら全部同じ)。"""
        xs, ys = np.asarray(xs, float).ravel(), np.asarray(ys, float).ravel()
        ws = np.broadcast_to(np.asarray(widths, float), xs.shape)
        pts = [[round(float(x), 2), round(float(y), 2), round(float(w), 2)] for x, y, w in zip(xs, ys, ws)]
        self.doc["steps"].append({"layer": layer, "stroke": {"points": pts, "color": [int(v) for v in color]}})
        return self

    def dot(self, layer: str, x: float, y: float, size: float, color) -> DrawPlan:
        """点を 1 つ打つ(点描など)。size は点の直径(px)。長さのほとんど無い線として描く。"""
        return self.stroke(layer, [x, x + 0.01], [y, y], size, color)

    def fill(self, layer: str, *, mask: np.ndarray | None = None, polygon: list | None = None, color=None,
             ci: int | None = None, alpha: float = 1.0, seed: tuple[float, float] | None = None) -> DrawPlan:
        """バケツの塗り。形は mask(2 値の H×W)か polygon(輪の並び。輪は [[x, y], ...])。色は color か ci(色見本の番号)。"""
        f: dict = {}
        if mask is not None:
            enc = encode_mask(mask)
            if enc is None:
                return self                      # 空の塗りは足さない
            f["mask"] = enc
        elif polygon is not None:
            f["polygon"] = [[[round(float(x), 2), round(float(y), 2)] for x, y in ring] for ring in polygon]
        if ci is not None:
            f["ci"] = int(ci)
        else:
            f["color"] = [int(v) for v in color]
        if alpha != 1.0:
            f["alpha"] = float(alpha)
        if seed is not None:
            f["seed"] = [round(float(seed[0]), 2), round(float(seed[1]), 2)]
        self.doc["steps"].append({"layer": layer, "fill": f})
        return self

    @property
    def steps(self) -> int:
        """今までに足した手順の数(多すぎると重くなる。目安は数千まで)。"""
        return len(self.doc["steps"])

    def to_dict(self) -> dict:
        return self.doc

    def save(self, path) -> Path:
        errs = validate(self.doc)
        if errs:
            raise ValueError("描く計画に間違いがあります: " + "; ".join(f"{e['path']}: {e['message']}" for e in errs[:5]))
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        return p


def from_plan(plan) -> DrawPlan:
    """なぞり描きの解析の結果(nazori.plan の Plan)を、描く計画にする。描く順・色・線を変えてから見せるために使う。"""
    from nazori.layers.compose import Painter
    from nazori.model import BetaFill, Patch, Stroke
    d = DrawPlan(plan.W, plan.H, palette=plan.palette or None)
    for lp in plan.layers:
        s = lp.spec
        d.layer(lp.name, draw=s["draw"], blend=s["blend"], opacity=s["opacity"], clip=s["clip"], visible=s["visible"],
                mask=lp.mask)
    W, H = plan.W, plan.H
    for li, it in Painter(plan, None).actions:
        name = plan.layers[li].name
        if isinstance(it, Stroke):
            d.stroke(name, it.xs, it.ys, it.ws, it.color)
        else:
            m = mask_of(it.pix, W, H)
            if isinstance(it, Patch) and it.ci is not None:
                d.fill(name, mask=m, ci=it.ci, alpha=it.alpha, seed=it.seed)
            else:
                d.fill(name, mask=m, color=it.color, alpha=getattr(it, "alpha", 1.0), seed=it.seed)
    return d


# ---------------------------------------------------------------- 確かめる

def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v


def _rgb(c) -> bool:
    return isinstance(c, list) and len(c) == 3 and all(isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 255 for x in c)


def validate(doc) -> list[dict]:
    """間違いを全部、場所つきで返す(空なら正しい)。ブラウザ版の validateDrawPlan と同じ場所を返す。"""
    errs: list[dict] = []

    def err(path: str, msg: str) -> None:
        if len(errs) < 100:
            errs.append({"path": path, "message": msg})

    if not isinstance(doc, dict):
        err("", "描く計画は JSON のオブジェクトにしてください")
        return errs
    if doc.get("format") != FORMAT:
        err("format", f'format は "{FORMAT}" にしてください')
    W, H = doc.get("width"), doc.get("height")
    for k, v in (("width", W), ("height", H)):
        if not (isinstance(v, int) and not isinstance(v, bool) and 8 <= v <= MAX_SIDE):
            err(k, f"{k} は 8〜{MAX_SIDE} の整数(画素)にしてください")
    pal = doc.get("palette", [])
    if not isinstance(pal, list) or not all(_rgb(c) for c in pal):
        err("palette", "palette は [R, G, B](0〜255 の整数)の並びにしてください")
        pal = []
    layers = doc.get("layers")
    names: dict[str, int] = {}
    if not isinstance(layers, list) or not layers:
        err("layers", "layers にレイヤーを 1 つ以上並べてください(下から順に)")
        layers = []
    for i, ly in enumerate(layers):
        at = f"layers[{i}]"
        if not isinstance(ly, dict):
            err(at, "レイヤーはオブジェクトにしてください")
            continue
        nm = ly.get("name")
        if not isinstance(nm, str) or not nm:
            err(f"{at}.name", "name は空でない文字列にしてください")
        elif nm in names:
            err(f"{at}.name", f"「{nm}」は layers[{names[nm]}] と同じ名前です")
        else:
            names[nm] = i
        if ly.get("draw", "bucket") not in DRAWS:
            err(f"{at}.draw", f"draw は {' / '.join(DRAWS)} のどれかにしてください")
        if ly.get("blend", "normal") not in BLENDS:
            err(f"{at}.blend", f"blend は {' / '.join(BLENDS)} のどれかにしてください")
        op = ly.get("opacity", 1)
        if not (_num(op) and 0 <= op <= 1):
            err(f"{at}.opacity", "opacity は 0〜1 の数にしてください")
        for b in ("clip", "visible"):
            if b in ly and not isinstance(ly[b], bool):
                err(f"{at}.{b}", f"{b} は true か false にしてください")
        if ly.get("clip") is True and i == 0:
            err(f"{at}.clip", "一番下のレイヤーはクリッピングできません")
        if "mask" in ly and not (isinstance(ly["mask"], dict) and isinstance(ly["mask"].get("png"), str)):
            err(f"{at}.mask", 'mask は {"png": "<base64 の PNG>"} にしてください')
        extra = set(ly) - {"name", "draw", "blend", "opacity", "clip", "visible", "mask"}
        for k in sorted(extra):
            err(f"{at}.{k}", f"「{k}」という項目はありません")
    steps = doc.get("steps")
    if not isinstance(steps, list) or not steps:
        err("steps", "steps に描く手順を 1 つ以上並べてください")
        steps = []
    for i, st in enumerate(steps):
        at = f"steps[{i}]"
        if not isinstance(st, dict):
            err(at, "手順はオブジェクトにしてください")
            continue
        if st.get("layer") not in names:
            err(f"{at}.layer", f"「{st.get('layer')}」というレイヤーはありません")
        kinds = [k for k in ("stroke", "fill") if k in st]
        if len(kinds) != 1:
            err(at, "手順には stroke か fill のどちらか 1 つを書いてください")
            continue
        body = st[kinds[0]]
        if not isinstance(body, dict):
            err(f"{at}.{kinds[0]}", "オブジェクトにしてください")
            continue
        if kinds[0] == "stroke":
            pts = body.get("points")
            if not (isinstance(pts, list) and pts and all(isinstance(p, list) and len(p) == 3 and all(_num(v) for v in p)
                                                          for p in pts)):
                err(f"{at}.stroke.points", "points は [x, y, 太さ] の並び(1 つ以上)にしてください")
            elif any(p[2] <= 0 for p in pts):
                err(f"{at}.stroke.points", "太さは 0 より大きくしてください")
            if not _rgb(body.get("color")):
                err(f"{at}.stroke.color", "color は [R, G, B](0〜255 の整数)にしてください")
        else:
            if ("mask" in body) == ("polygon" in body):
                err(f"{at}.fill", "形は mask か polygon のどちらか 1 つを書いてください")
            elif "mask" in body:
                m = body["mask"]
                if not (isinstance(m, dict) and isinstance(m.get("bbox"), list) and len(m["bbox"]) == 4
                        and all(isinstance(v, int) and not isinstance(v, bool) for v in m["bbox"])
                        and m["bbox"][2] > 0 and m["bbox"][3] > 0 and isinstance(m.get("bits"), str)):
                    err(f"{at}.fill.mask", 'mask は {"bbox": [x0, y0, w, h], "bits": "<base64>"} にしてください')
            else:
                poly = body["polygon"]
                if not (isinstance(poly, list) and poly and all(
                        isinstance(r, list) and len(r) >= 3 and all(isinstance(p, list) and len(p) == 2 and all(_num(v) for v in p)
                                                                    for p in r) for r in poly)):
                    err(f"{at}.fill.polygon", "polygon は輪の並び(輪は 3 点以上の [x, y])にしてください")
            if ("color" in body) == ("ci" in body):
                err(f"{at}.fill", "色は color か ci のどちらか 1 つを書いてください")
            elif "color" in body and not _rgb(body["color"]):
                err(f"{at}.fill.color", "color は [R, G, B](0〜255 の整数)にしてください")
            elif "ci" in body and not (isinstance(body["ci"], int) and not isinstance(body["ci"], bool)
                                       and 0 <= body["ci"] < len(pal)):
                err(f"{at}.fill.ci", f"ci は palette の番号(0〜{len(pal) - 1})にしてください")
            a = body.get("alpha", 1)
            if not (_num(a) and 0 < a <= 1):
                err(f"{at}.fill.alpha", "alpha は 0 より大きく 1 以下の数にしてください")
            sd = body.get("seed")
            if sd is not None and not (isinstance(sd, list) and len(sd) == 2 and all(_num(v) for v in sd)):
                err(f"{at}.fill.seed", "seed は [x, y] にしてください")
    return errs


# ---------------------------------------------------------------- 読む

def load(source) -> dict:
    """パス・文字・dict から描く計画を読む。間違いは RecipeError(終了コード 2)に場所つきで入れる。"""
    from nazori.errors import InputError, RecipeError
    if isinstance(source, dict):
        doc = source
    else:
        p = Path(source)
        if not p.is_file():
            raise InputError(f"描く計画が見つかりません: {p}", hint="nazori-plan/1 の JSON のパスを渡してください")
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise InputError(f"描く計画を JSON として読めませんでした: {p}", hint=str(e)) from e
    errs = validate(doc)
    if errs:
        raise RecipeError(f"描く計画に {len(errs)} か所の間違いがあります", hint="details の path の所を直してください",
                          details=errs)
    return doc


def to_plan(doc: dict, src: np.ndarray | None = None):
    """描く計画を、なぞり描きの Plan にする(Painter で描き、動画と PSD にするため)。"""
    import cv2

    from nazori.layers.recipe import resolve_recipe
    from nazori.model import LayerPlan, Params, Patch, Plan, Stroke
    W, H = doc["width"], doc["height"]
    specs = resolve_recipe([{k: v for k, v in ly.items() if k != "mask"} | {"draw": ly.get("draw", "bucket")}
                            for ly in doc["layers"]], Params())
    layers = [LayerPlan(s, []) for s in specs]
    for lp, ly in zip(layers, doc["layers"]):
        if "mask" in ly:
            lp.mask = decode_gray_png(ly["mask"], W, H)
    index = {ly["name"]: i for i, ly in enumerate(doc["layers"])}
    pal = [list(c) for c in doc.get("palette", [])]
    area = [0] * len(pal)
    seq = []
    for st in doc["steps"]:
        li = index[st["layer"]]
        if "stroke" in st:
            pts = np.asarray(st["stroke"]["points"], float)
            xs, ys, ws = pts[:, 0].copy(), pts[:, 1].copy(), pts[:, 2].copy()
            if len(xs) == 1:
                xs, ys, ws = np.r_[xs, xs + 0.01], np.r_[ys, ys], np.r_[ws, ws]
            length = float(np.hypot(np.diff(xs), np.diff(ys)).sum())
            item = Stroke(xs, ys, ws, tuple(st["stroke"]["color"]), 0, length, None, layers[li].name)
        else:
            f = st["fill"]
            if "mask" in f:
                m = decode_mask(f["mask"], W, H)
            else:
                m8 = np.zeros((H, W), np.uint8)
                cv2.fillPoly(m8, [np.round(np.asarray(r, float) * 16).astype(np.int32) for r in f["polygon"]], 1,
                             cv2.LINE_8, 4)
                m = m8 > 0
            pix = np.flatnonzero(m.ravel())
            if pix.size == 0:
                continue
            py, px = np.divmod(pix, W)
            sx, sy = f.get("seed") or (float(px.mean()), float(py.mean()))
            pix = pix[np.argsort((px - sx) ** 2 + (py - sy) ** 2, kind="stable")]   # 起点から近い順に流し込む
            ci = f.get("ci")
            if ci is not None:
                area[ci] += pix.size
            item = Patch(pix, (float(sx), float(sy)), None if ci is not None else tuple(f["color"]), ci, float(f.get("alpha", 1)))
        seq.append((li, len(layers[li].items)))
        layers[li].items.append(item)
    paper = src if src is not None and src.shape[:2] == (H, W) else np.full((H, W, 3), 255, np.uint8)
    return Plan(W, H, paper, layers, pal, area, 0, "drawplan" if src is None else "image", seq)
