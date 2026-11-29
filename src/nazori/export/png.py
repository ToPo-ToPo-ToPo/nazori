"""PNG。"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from nazori.errors import OutputError


def save_png(img: np.ndarray, path: Path) -> None:
    ok, buf = cv2.imencode(".png", cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
    if not ok:
        raise OutputError(f"画像を書き出せませんでした: {path}")
    buf.tofile(str(path))
