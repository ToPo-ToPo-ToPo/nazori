"""試験の共通の道具。

試験の絵は tests/data/make_data.py が描いたもの(blackcat・town・shaded)と、見本のウサギ(bunny)。
どれもこのリポジトリの中で描いた絵なので、リポジトリと同じ MIT ライセンス。
"""
import json
from pathlib import Path

import numpy as np
import pytest

DATA = Path(__file__).parent / "data"
GOLDEN = Path(__file__).parent / "golden"
IMAGES = ("blackcat", "town", "shaded")   # tests/data の PNG
ALL = ("bunny", *IMAGES)


@pytest.fixture(scope="session")
def sources():
    """試験に使う 4 枚の絵(600 px に合わせたもの)。"""
    import nazori
    out = {"bunny": nazori.fit(nazori.sample_image(), 600)}
    for name in IMAGES:
        out[name] = nazori.load_image(DATA / f"{name}.png", 600)
    return out


@pytest.fixture
def cli(capsys):
    """コマンドを --json で動かし、(終了コード, 標準出力の JSON) を返す。標準出力は JSON 1 つだけのはず。"""
    from nazori.cli import main

    def run(*argv):
        code = main([*map(str, argv), "--json"])
        return code, json.loads(capsys.readouterr().out.strip())
    return run


def read_png(path: Path) -> np.ndarray:
    from PIL import Image
    return np.asarray(Image.open(path).convert("RGB"))


def finish(plan, line_color=None):
    """計画を最後まで描いた Painter を返す。"""
    import nazori
    pt = nazori.Painter(plan, line_color)
    pt.step(pt.total_units() + 1)
    return pt
