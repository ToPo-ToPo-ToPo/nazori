"""色見本の指定と書き出し。"""
from __future__ import annotations

import json
from pathlib import Path

from nazori.errors import InputError, UsageError
from nazori.model import Plan


def parse_rgb(text: str) -> tuple[int, int, int]:
    """「255,128,0」か「#ff8000」を (R, G, B) にする。"""
    t = text.strip()
    try:
        if t.startswith("#") and len(t) == 7:
            return tuple(int(t[i:i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]
        parts = [int(v) for v in t.replace(" ", "").split(",")]
    except ValueError:
        parts = []
    if len(parts) != 3 or not all(0 <= v <= 255 for v in parts):
        raise UsageError(f"色の書き方が違います: {text}", hint="255,128,0 か #ff8000 の形で書いてください")
    return tuple(parts)  # type: ignore[return-value]


def apply_palette(plan: Plan, palette_in: Path | None = None, set_colors: list[str] | None = None) -> list[str]:
    """下塗りの色見本を書き換える。注意の文を返す。"""
    warnings = []
    if palette_in:
        try:
            data = json.loads(Path(palette_in).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise InputError(f"色見本の JSON を読めませんでした: {palette_in}", hint=str(e)) from e
        colors = data.get("colors", [])
        for item in colors:
            k = int(item["index"]) - 1
            if 0 <= k < len(plan.palette):
                plan.palette[k] = [int(v) for v in item["rgb"]]
        if len(colors) != len(plan.palette):
            warnings.append(f"{palette_in} の色の数({len(colors)})と今の色の数({len(plan.palette)})が違います。"
                            "解析の設定を前と同じにしてください")
    for spec in set_colors or []:
        if "=" not in spec:
            raise UsageError(f"--set-color の書き方が違います: {spec}", hint="番号=R,G,B の形(例: 2=255,128,0 か 2=#ff8000)")
        k_s, rgb_s = spec.split("=", 1)
        try:
            k = int(k_s) - 1
        except ValueError as e:
            raise UsageError(f"--set-color の番号が数ではありません: {spec}") from e
        if not 0 <= k < len(plan.palette):
            raise UsageError(f"--set-color: 色 {k + 1} はありません", hint=f"番号は 1〜{len(plan.palette)}")
        plan.palette[k] = list(parse_rgb(rgb_s))
    return warnings


def palette_json(plan: Plan) -> dict:
    """色見本(番号・RGB・16 進・面積の割合)。"""
    total = sum(plan.pal_area) or 1
    return {
        "note": "rgb を書き換えて --palette-in に渡すと、その色で塗り直す。解析の設定は前と同じにすること。",
        "colors": [{"index": k + 1, "rgb": list(c), "hex": "#%02x%02x%02x" % tuple(c),
                    "share": round(plan.pal_area[k] / total, 4)} for k, c in enumerate(plan.palette)],
    }
