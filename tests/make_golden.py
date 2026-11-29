"""基準画像を作り直す。わざと描き方を変えたとき(と、試験の絵を描き直したとき)だけ動かし、差と理由を PR に書く。

    uv run python tests/make_golden.py
"""
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

import nazori  # noqa: E402
from conftest import ALL, DATA, GOLDEN, finish  # noqa: E402

for name in ALL:
    src = nazori.fit(nazori.sample_image(), 600) if name == "bunny" else nazori.load_image(DATA / f"{name}.png", 600)
    for recipe in ("default", "shade"):
        plan = nazori.plan(src, nazori.Params(), recipe=nazori.RECIPES[recipe])
        nazori.save_png(finish(plan).compose(show_cursor=False), GOLDEN / f"{name}_{recipe}.png")
        print(name, recipe)
