"""描く様子の動画(MP4 / GIF)。"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from nazori.errors import OutputError
from nazori.layers.compose import Painter


def write_video(painter: Painter, out: Path, fps: int, duration: float | None, speed: float, hold: float, log=print) -> None:
    if duration:
        per_frame = painter.total_units() / max(1, duration * fps)
    else:
        per_frame = 2.2 * 1.75 ** speed
    W, H = painter.plan.W, painter.plan.H
    Wv, Hv = W + (W & 1), H + (H & 1)  # 動画は偶数の大きさにする
    gif = out.suffix.lower() == ".gif"
    frames: list = []
    writer = None
    if not gif:
        writer = cv2.VideoWriter(str(out), cv2.VideoWriter_fourcc(*"mp4v"), fps, (Wv, Hv))
        if not writer.isOpened():
            raise OutputError(f"動画を書き出せませんでした: {out}", hint="出力先のフォルダがあるか、.mp4 か .gif かを確かめてください")

    def emit(img: np.ndarray) -> None:
        if (Wv, Hv) != (W, H):
            img = cv2.copyMakeBorder(img, 0, Hv - H, 0, Wv - W, cv2.BORDER_REPLICATE)
        if gif:
            frames.append(img)
        else:
            writer.write(cv2.cvtColor(img, cv2.COLOR_RGB2BGR))

    count = 0
    emit(painter.compose())
    while not painter.finished:
        painter.step(per_frame)
        if not gif or count % 2 == 0:  # GIF は 1 コマおきにして軽くする
            emit(painter.compose())
        count += 1
        if count % (fps * 5) == 0:
            log(f"  {count / fps:.0f} 秒ぶん書き出しました")
    last = painter.compose(show_cursor=False)
    for _ in range(int(hold * (fps / 2 if gif else fps))):
        emit(last)
    if gif:
        from PIL import Image
        ims = [Image.fromarray(f) for f in frames]
        ims[0].save(out, save_all=True, append_images=ims[1:], duration=int(2000 / fps), loop=0, optimize=False)
    else:
        writer.release()
    log(f"動画: {out}({count / fps:.1f} 秒 + 完成の静止 {hold:.1f} 秒)")
