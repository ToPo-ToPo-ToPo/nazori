"""計画を絵とファイルにする。書いたファイルと数字を Result で返す(result.json と同じ形)。"""
from __future__ import annotations

import dataclasses
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from nazori._version import __version__
from nazori.errors import OutputError
from nazori.export.png import save_png
from nazori.export.psd import save_psd
from nazori.export.video import write_video
from nazori.layers.compose import Painter
from nazori.model import Params, Plan
from nazori.palette import palette_json

# 出力フォルダの中の名前は固定(エージェントは result.json だけを読めばよい)
FILES = {"final": "final.png", "lines": "lines.png", "psd": "layers.psd", "video": "video.mp4", "gif": "video.gif",
         "palette": "palette.json", "recipe": "recipe.json", "plan": "plan.npz", "result": "result.json"}


@dataclass
class Result:
    ok: bool = True
    version: str = __version__
    input: dict = field(default_factory=dict)
    recipe: str = "default"
    params: dict = field(default_factory=dict)
    layers: list = field(default_factory=list)
    palette: list = field(default_factory=list)
    metrics: dict = field(default_factory=dict)
    files: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


def delta_e(a: np.ndarray, b: np.ndarray) -> float:
    """二つの絵の色の違いの平均(CIELAB での距離)。3 前後ならほぼ同じ、10 を超えるとはっきり違う。"""
    la = cv2.cvtColor(a.astype(np.float32) / 255, cv2.COLOR_RGB2Lab)
    lb = cv2.cvtColor(b.astype(np.float32) / 255, cv2.COLOR_RGB2Lab)
    return float(np.sqrt(((la - lb) ** 2).sum(-1)).mean())


def layer_summary(plan: Plan) -> list[dict]:
    """レイヤーごとのまとめ。線のレイヤーには、実際に引いた線の太さ(中央値と 9 割の線が収まる太さ)も入れる。"""
    out = []
    for lp in plan.layers:
        d = {"name": lp.name, "draw": lp.spec["draw"], "items": len(lp.items), "blend": lp.spec["blend"],
             "opacity": float(lp.spec["opacity"]), "clip": bool(lp.spec["clip"]), "visible": bool(lp.spec["visible"]),
             "order": lp.spec["order"]}
        if lp.spec["draw"] == "lines":
            ws = [w for s in lp.items for w in getattr(s, "ws", [])]
            if ws:
                d["line_width_px"] = {"median": round(float(np.median(ws)), 2), "p90": round(float(np.percentile(ws, 90)), 2)}
        out.append(d)
    return out


def prepare_out_dir(out_dir: Path, overwrite: bool) -> Path:
    """出力フォルダを用意する。前の結果があるときは、overwrite でなければ断る。"""
    out_dir = Path(out_dir)
    if out_dir.exists() and not out_dir.is_dir():
        raise OutputError(f"出力先がフォルダではありません: {out_dir}")
    existing = [n for n in FILES.values() if (out_dir / n).exists()]
    if existing and not overwrite:
        raise OutputError(f"出力先に前の結果があります: {out_dir}",
                          hint="上書きするなら --overwrite を付けるか、別の --out-dir を指定してください",
                          details=[{"path": str(out_dir / n), "message": "既にある"} for n in existing])
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise OutputError(f"出力先のフォルダを作れませんでした: {out_dir}", hint=str(e)) from e
    for n in existing:  # 前の結果を残すと、今回作らなかったファイルが混ざるので消す
        (out_dir / n).unlink()
    return out_dir


def render(plan: Plan, out_dir: Path, *, video: bool = True, gif: bool = False, psd: bool = True,
           duration: float | None = 20, fps: int = 30, speed: float = 5, hold: float = 2.0,
           line_color: tuple[int, int, int] | None = None, overwrite: bool = False,
           recipe_label: str = "default", recipe_doc: dict | None = None, params: Params | None = None,
           input_info: dict | None = None, warnings: list[str] | None = None, seconds: dict | None = None,
           save_plan_file: bool = True, log=None) -> Result:
    """計画を描いて、出力フォルダにファイルを書き、result.json を書いて Result を返す。"""
    log = log or (lambda *_: None)
    out_dir = prepare_out_dir(out_dir, overwrite).resolve()  # result.json のパスは、どこから読んでも分かるよう絶対パスにする
    seconds = dict(seconds or {})
    files: dict[str, str] = {}
    painter = Painter(plan, line_color)
    t0 = time.time()
    if video or gif:
        key = "gif" if gif else "video"
        write_video(painter, out_dir / FILES[key], fps, duration or None, speed, hold, log=log)
        files[key] = str(out_dir / FILES[key])
        seconds["video"] = round(time.time() - t0, 2)
    else:
        painter.step(painter.total_units() + 1)
    t1 = time.time()
    final = painter.compose(show_cursor=False)
    save_png(final, out_dir / FILES["final"])
    files["final"] = str(out_dir / FILES["final"])
    save_png(painter.lines_only(), out_dir / FILES["lines"])
    files["lines"] = str(out_dir / FILES["lines"])
    if psd:
        save_psd(out_dir / FILES["psd"], [dict(name=lp.name, rgba=painter.layer_rgba(i), blend=lp.spec["blend"],
                                               opacity=float(lp.spec["opacity"]), clip=bool(lp.spec["clip"]),
                                               visible=bool(lp.spec["visible"])) for i, lp in enumerate(plan.layers)],
                 final)
        files["psd"] = str(out_dir / FILES["psd"])
    pal = palette_json(plan)
    _write_json(out_dir / FILES["palette"], pal)
    files["palette"] = str(out_dir / FILES["palette"])
    if recipe_doc is not None:
        doc = dict(recipe_doc)
        if params is not None:
            doc["params"] = dataclasses.asdict(params)
        _write_json(out_dir / FILES["recipe"], doc)
        files["recipe"] = str(out_dir / FILES["recipe"])
    if save_plan_file:  # redraw が解析をやり直さずに描き直せるように
        from nazori.planio import save_plan
        save_plan(plan, out_dir / FILES["plan"])
        files["plan"] = str(out_dir / FILES["plan"])
    seconds["images"] = round(time.time() - t1, 2)
    de = delta_e(plan.src, final) if plan.source_kind == "image" else None  # SVG には比べる元の画像がない
    warn = list(warnings or [])
    if plan.max_width >= 30:
        warn.append("線の最大幅が上限の 30 px になりました。線のない写真のような絵かもしれません。--mode edge を試すか、"
                    "線のはっきりした絵を使ってください")
    if de is not None and de > 12:
        warn.append(f"元の絵との色の差(ΔE {de:.1f})が大きめです。陰影が多いなら --recipe shade、"
                    "細部が潰れるなら --merge を下げるか --colors を上げてください")
    files["result"] = str(out_dir / FILES["result"])
    res = Result(
        input=input_info or {"width": plan.W, "height": plan.H},
        recipe=recipe_label,
        params=dataclasses.asdict(params) if params is not None else {},
        layers=layer_summary(plan),
        palette=pal["colors"],
        metrics={"delta_e": None if de is None else round(de, 2), "max_width_px": plan.max_width, "seconds": seconds},
        files=files,
        warnings=warn,
    )
    _write_json(out_dir / FILES["result"], res.to_dict())
    return res


def _write_json(path: Path, data) -> None:
    try:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as e:
        raise OutputError(f"書き出せませんでした: {path}", hint=str(e)) from e
