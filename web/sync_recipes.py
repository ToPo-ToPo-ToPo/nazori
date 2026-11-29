"""ブラウザ版(web/nazori.html)に、同梱のレシピと例のレシピを書き込む。

    uv run python web/sync_recipes.py          # 書き込む
    uv run python web/sync_recipes.py --check  # 書き込んだものが今のレシピと同じか確かめる(違えば終了コード 1)

レシピの元は src/nazori/recipes/*.json(同梱)と skills/nazori/examples/*.json(例)。ブラウザ版はこの写しを使うので、
レシピを変えたら、これを動かしてから試験を回す。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "web" / "nazori.html"
MARK = re.compile(r"/\*RECIPES:BEGIN\*/.*?/\*RECIPES:END\*/", re.S)


def collect() -> dict:
    out = {}
    for key, folder, label in (("", ROOT / "src/nazori/recipes", "{}"), ("例:", ROOT / "skills/nazori/examples", "例: {}")):
        for f in sorted(folder.glob("*.json"), key=lambda f: (f.stem != "default", f.stem)):
            out[key + f.stem] = {"label": label.format(f.stem), "source": str(f.relative_to(ROOT)),
                                 "recipe": json.loads(f.read_text(encoding="utf-8"))}
    return out


def render(html: str) -> str:
    block = "/*RECIPES:BEGIN*/" + json.dumps(collect(), ensure_ascii=False, separators=(",", ":")) + "/*RECIPES:END*/"
    if not MARK.search(html):
        raise SystemExit("web/nazori.html に /*RECIPES:BEGIN*/…/*RECIPES:END*/ がありません")
    return MARK.sub(lambda _: block, html, count=1)


def main(argv: list[str]) -> int:
    html = HTML.read_text(encoding="utf-8")
    new = render(html)
    if "--check" in argv:
        if new != html:
            print("web/nazori.html のレシピが古い。uv run python web/sync_recipes.py で書き込み直してください", file=sys.stderr)
            return 1
        return 0
    HTML.write_text(new, encoding="utf-8")
    print(f"書き込みました: {', '.join(collect())}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
