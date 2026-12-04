"""なぞり描き: 画像やレシピから、人が描くように線・ベタ・塗りをレイヤーに分けて描く。

使い方の例::

    import nazori
    img = nazori.load_image("cat.png", 600)
    _, recipe = nazori.recipes.load("shade")
    plan = nazori.plan(img, nazori.recipes.params_from(recipe), recipe=recipe)
    result = nazori.render(plan, "out/cat", video=False)
    print(result.files["final"], result.metrics["delta_e"])
"""
from __future__ import annotations

from nazori._version import __version__
from nazori.errors import NazoriError
from nazori.export.png import save_png
from nazori.export.psd import save_psd
from nazori.export.video import write_video
from nazori.io.image import fit, load_image
from nazori.io.samples import sample_image
from nazori.layers import recipe as recipes
from nazori.layers.compose import Painter
from nazori.layers.plan import analyze
from nazori.layers.recipe import DEFAULT_RECIPE, RECIPES, SHADE_RECIPE
from nazori.model import Params, Plan
from nazori.render import Result, delta_e, render
from nazori import drawplan  # noqa: E402  描く計画の JSON(エージェントが書いた描き方)

plan = analyze  # 公開の名前は plan(解析して計画を作る)

__all__ = [
    "DEFAULT_RECIPE", "RECIPES", "SHADE_RECIPE", "NazoriError", "Painter", "Params", "Plan", "Result", "__version__",
    "analyze", "delta_e", "drawplan", "fit", "load_image", "plan", "recipes", "render", "sample_image", "save_png", "save_psd",
    "write_video",
]
