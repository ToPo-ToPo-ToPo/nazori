"""基準画像との比較。描き方の結果が意図せず変わっていないことを確かめる。

わざと結果を変えたときは tests/make_golden.py で基準を作り直し、差と理由を PR に書く。
"""
import numpy as np
import pytest
from conftest import ALL, GOLDEN, finish, read_png

import nazori

LIMIT = 0.5  # 平均の差(0..255)
_cache: dict = {}


def drawn(sources, name, recipe) -> np.ndarray:
    if (name, recipe) not in _cache:
        plan = nazori.plan(sources[name], nazori.Params(), log=lambda *_: None, recipe=nazori.RECIPES[recipe])
        _cache[name, recipe] = finish(plan).compose(show_cursor=False)
    return _cache[name, recipe]


@pytest.mark.parametrize("recipe", ["default", "shade"])
@pytest.mark.parametrize("name", ALL)
def test_matches_golden(sources, name, recipe):
    got = drawn(sources, name, recipe).astype(int)
    want = read_png(GOLDEN / f"{name}_{recipe}.png").astype(int)
    assert got.shape == want.shape
    diff = np.abs(got - want).mean()
    assert diff <= LIMIT, f"{name}/{recipe}: 平均の差 {diff:.3f} が {LIMIT} を超えた"


@pytest.mark.parametrize("name", ALL)
def test_drawing_resembles_source(sources, name):
    """基準画像とは別に、元の絵に近いこと(基準を作り直したときに、崩れた絵を基準にしていないか)。
    陰影のある絵は、shade のレシピの方が元に近い。"""
    de = {r: nazori.delta_e(sources[name], drawn(sources, name, r)) for r in ("default", "shade")}
    assert max(de.values()) < 6, de
    if name == "shaded":
        assert de["shade"] < de["default"], de
