"""画像の読み込み。"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from nazori.errors import InputError


def load_image(src, size: int = 600) -> np.ndarray:
    """画像を RGB の配列で読み、長い辺を size 以下にする。src はパスか配列(RGB か RGBA)。

    透明な所は白い紙として扱う。日本語のパスでも読める。
    """
    if isinstance(src, np.ndarray):
        img = src
        if img.ndim == 2:
            img = np.dstack([img] * 3)
        if img.shape[2] == 4:
            a = img[:, :, 3:4].astype(np.float32) / 255
            img = (img[:, :, :3] * a + 255 * (1 - a)).astype(np.uint8)
        return fit(np.asarray(img, np.uint8)[:, :, :3], size)
    path = Path(src)
    if not path.is_file():
        raise InputError(f"画像が見つかりません: {path}", hint="パスを確かめてください")
    data = np.fromfile(str(path), np.uint8)  # 日本語のパスでも読めるように
    img = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise InputError(f"画像を読み込めませんでした: {path}", hint="PNG・JPEG・WebP などの画像を渡してください")
    if img.dtype != np.uint8:  # 16 bit の PNG など
        img = (img / (65535 if img.dtype == np.uint16 else img.max() or 1) * 255).astype(np.uint8)
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    if img.shape[2] == 4:  # 透明な所は白い紙として扱う
        a = img[:, :, 3:4].astype(np.float32) / 255
        img = (img[:, :, :3] * a + 255 * (1 - a)).astype(np.uint8)
    img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    return fit(img, size)


def fit(img: np.ndarray, size: int) -> np.ndarray:
    """長い辺を size 以下に縮める(大きくはしない)。"""
    h, w = img.shape[:2]
    sc = min(1.0, size / max(w, h))
    if sc < 1:
        img = cv2.resize(img, (max(8, round(w * sc)), max(8, round(h * sc))), interpolation=cv2.INTER_AREA)
    return np.ascontiguousarray(img)
