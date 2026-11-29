"""レイヤーつき PSD。"""
from __future__ import annotations

import struct
from pathlib import Path

import numpy as np

PSD_BLEND = {"normal": b"norm", "multiply": b"mul ", "screen": b"scrn", "add": b"lddg"}


def save_psd(path: Path, layers: list[dict], composite: np.ndarray) -> None:
    """レイヤーつきの PSD を書く(8bit RGB、圧縮なし)。layers は下から順で、各項目は
    name / rgba / blend / opacity / clip / visible を持つ。合成方法・不透明度・クリッピング・表示もそのまま書く。

    クリップスタジオ・Photoshop・Krita・GIMP などで開ける。日本語の名前は Unicode の名前欄に入れる。
    """

    H, W = composite.shape[:2]

    def pascal(name: str) -> bytes:
        b = name.encode("ascii", "replace")[:255]
        raw = bytes([len(b)]) + b
        return raw + b"\0" * ((4 - len(raw) % 4) % 4)

    def unicode_name(name: str) -> bytes:
        u = name.encode("utf-16-be")
        body = struct.pack(">I", len(name)) + u
        if len(body) % 2:
            body += b"\0"
        return b"8BIMluni" + struct.pack(">I", len(body)) + body

    recs, chans = b"", b""
    for i, ly in enumerate(layers):
        name, rgba = ly["name"], ly["rgba"]
        plane = [rgba[..., 3], rgba[..., 0], rgba[..., 1], rgba[..., 2]]
        ids = [-1, 0, 1, 2]
        rec = struct.pack(">iiii", 0, 0, H, W) + struct.pack(">H", 4)
        for cid in ids:
            rec += struct.pack(">hI", cid, 2 + W * H)
        extra = struct.pack(">I", 0) + struct.pack(">I", 0) + pascal(f"layer {i + 1}") + unicode_name(name)
        flags = 0 if ly.get("visible", True) else 2
        rec += b"8BIM" + PSD_BLEND[ly.get("blend", "normal")] + bytes(
            [int(round(255 * ly.get("opacity", 1.0))), 1 if ly.get("clip") else 0, flags, 0])
        rec += struct.pack(">I", len(extra)) + extra
        recs += rec
        for pl in plane:
            chans += struct.pack(">H", 0) + np.ascontiguousarray(pl, np.uint8).tobytes()
    info = struct.pack(">h", len(layers)) + recs + chans
    if len(info) % 2:
        info += b"\0"
    layer_info = struct.pack(">I", len(info)) + info
    lmi = layer_info + struct.pack(">I", 0)  # 全体のマスク情報はなし
    out = b"8BPS" + struct.pack(">H", 1) + b"\0" * 6 + struct.pack(">HIIHH", 3, H, W, 8, 3)
    out += struct.pack(">I", 0) + struct.pack(">I", 0) + struct.pack(">I", len(lmi)) + lmi
    out += struct.pack(">H", 0) + b"".join(np.ascontiguousarray(composite[..., c], np.uint8).tobytes() for c in range(3))
    Path(path).write_bytes(out)
