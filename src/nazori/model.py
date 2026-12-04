"""データの形(設定・線・塗り・計画)と、再生の手間の単位。"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class Params:
    mode: str = "line"     # line: イラスト(暗い線を拾う) / edge: 写真(輪郭を拾う)
    size: int = 600        # 解析する画像の長い辺
    sens: float = 50       # 線の感度 0..100
    max_width: float = 0   # これより太い黒は線ではなく塗り足しで描く。0 なら線の太さを測って自動で決める
    colors: int = 12       # バケツ塗りの色の数
    merge: float = 25      # 小さな領域をまとめる強さ 0..100
    line_scale: float = 0.6  # 線を元の太さの何倍で引くか(ベタの所は元の太さのまま)
    overflow: float = 1.0    # 線が元の線画からはみ出してよい幅(px)。負なら制限しない
    keep_details: bool = True  # ベタに囲まれた細かい所(白いひげ・目の光)を残す


@dataclass
class Stroke:
    xs: np.ndarray
    ys: np.ndarray
    ws: np.ndarray
    color: tuple[int, int, int]
    phase: int             # 0: 線画 / 1: ベタ / 3: 仕上げ
    length: float
    solid: np.ndarray | None = None  # その点が線の最大幅を超える黒(目などのベタ)の中にあるか
    layer: str = "line"    # 描くレイヤーの名前
    mask: tuple | None = None  # (x0, y0, 0..255 の配列)。見せてよい所(SVG で、あとの図形に隠れる部分を切る)

    @property
    def n(self) -> int:
        return len(self.xs)

    def reverse(self) -> None:
        self.xs, self.ys, self.ws = self.xs[::-1].copy(), self.ys[::-1].copy(), self.ws[::-1].copy()
        if self.solid is not None:
            self.solid = self.solid[::-1].copy()


@dataclass
class BetaFill:
    """ベタの塊を、往復の線で塗り足したあとに形どおりに塗りつぶす。"""
    pix: np.ndarray        # 塊の画素(平らにした番号)
    color: tuple[int, int, int]
    seed: tuple[float, float]
    length: float          # 手間(画素数から)


@dataclass
class Region:
    ci: int                # 色見本の番号(0 始まり)
    seed: int              # 流し込みの起点(平らにした画素番号)
    start: int             # order の中での始まり
    length: int            # 画素数


@dataclass
class Patch:
    """バケツで塗る一つの領域。pix は起点から近い順。"""
    pix: np.ndarray
    seed: tuple[float, float]
    color: tuple[int, int, int] | None = None
    ci: int | None = None      # 下塗りの色見本の番号(色見本で色を変えられる)
    alpha: float = 1.0         # 塗りの不透明度(SVG の半透明の塗り)。それまでに塗った色に重ねる

    @property
    def length(self) -> float:
        return float(len(self.pix))


@dataclass
class LayerPlan:
    spec: dict
    items: list                # Stroke / BetaFill / Patch
    mask: np.ndarray | None = None   # 見せてよい所 0..1

    @property
    def name(self) -> str:
        return self.spec["name"]


@dataclass
class Plan:
    W: int
    H: int
    src: np.ndarray
    layers: list[LayerPlan]
    palette: list[list[int]] = field(default_factory=list)   # 下塗り(select: all のバケツ)の色見本
    pal_area: list[int] = field(default_factory=list)
    max_width: float = 0
    source_kind: str = "image"   # image(画像をなぞった)/ svg(SVG をそのまま描いた)/ drawplan(描く計画の JSON)
    # 描く順(レイヤーの番号, そのレイヤーの中の番号)の並び。無ければ、レイヤーの order の順に、レイヤーごとにまとめて描く
    sequence: list[tuple[int, int]] | None = None


LIFT = 5          # ペンを持ち上げて次へ移る手間


FILL_RATE = 55    # 1 単位で塗れる画素数
