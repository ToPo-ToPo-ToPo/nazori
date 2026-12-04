# 描く計画の JSON(nazori-plan/1)

なぞり描きの解析(線を探す・ベタ・バケツ)やレシピでは足りない描き方を、エージェントが Python で書いて見せるための形。
描き方の結果を「ペンで引く線」と「バケツで塗る形」の手順に書き出せば、次のどれでも描く様子として見せられる。

| 見せる所 | 使うもの |
|---|---|
| ソルバニーのパネル | 画面の道具 `play`(`nazori__play`) |
| 動画・PSD(コマンド) | `nazori play 計画.json --source 元の絵.png --out-dir …` |
| MCP | 道具 `play` |
| ブラウザ版 | 「開く」で計画の JSON を開く |

## 書き方(Python)

`nazori.drawplan.DrawPlan` で組み立てて保存する。座標は画素(原点は左上)。

```python
import numpy as np
from nazori.drawplan import DrawPlan

d = DrawPlan(600, 400, palette=[[190, 225, 240]])       # palette は無くてよい(塗りの ci が番号で指す)
d.layer("下塗り", draw="bucket")                         # 重なりの順(下から)
d.layer("影", draw="bucket", blend="multiply", opacity=0.6, clip=True)
d.layer("線画", draw="lines", mask=None)                 # mask は 0..1 の配列(見せる所)
d.stroke("線画", xs, ys, widths, (30, 30, 40))            # ペン。widths は数か、点ごとの太さ
d.fill("下塗り", mask=sky, ci=0, seed=(300, 40))           # バケツ。形は mask(2 値の配列)か polygon
d.fill("影", polygon=[[(10, 10), (90, 10), (50, 80)]], color=(120, 110, 140), alpha=0.5)
d.save("nazori/my.plan.json")                            # 間違いがあれば保存の前に止める
```

- **描く順**は `stroke`・`fill` を呼んだ順。レイヤーをまたいでよい
- **塗り**は起点(`seed`。無ければ形の真ん中)から近い順に流し込むように見せる。`alpha` が 1 より小さければ、
  同じレイヤーのそれまでに塗った色(無ければ紙の白)に重ねる
- **色見本**: `ci` で塗った色は、あとから `look`(パネル)や `--set-color`(コマンド)で変えられる
- **なぞり描きの解析を土台にする**: `drawplan.from_plan(nazori.plan(img, …))` で、解析の結果を計画にしてから、
  線を足す・順番を変える・色を変える。例は `skills/nazori/examples/drawplan_pencil.py`(線画と下塗りに、鉛筆の斜線を
  乗算・クリッピングで足す)

## 形

```json
{
  "format": "nazori-plan/1",
  "width": 600, "height": 400,
  "palette": [[191, 225, 238]],
  "layers": [
    {"name": "下塗り", "draw": "bucket"},
    {"name": "線画", "draw": "lines", "blend": "normal", "opacity": 1, "clip": false, "visible": true,
     "mask": {"png": "<base64 の 8bit グレーの PNG。白が見せる所>"}}
  ],
  "steps": [
    {"layer": "線画", "stroke": {"points": [[10, 20, 3], [40, 22, 3.5]], "color": [30, 30, 40]}},
    {"layer": "下塗り", "fill": {"ci": 0, "seed": [300, 40], "mask": {"bbox": [0, 0, 600, 120], "bits": "<base64>"}}},
    {"layer": "下塗り", "fill": {"color": [250, 200, 60], "alpha": 0.5, "polygon": [[[0, 0], [50, 0], [25, 40]]]}}
  ]
}
```

| 項目 | 決まり |
|---|---|
| `width`・`height` | 8〜4096 の整数 |
| `layers[].draw` | `lines` / `hatch` / `bucket`(既定 bucket)。線の色を一色にするとき、`lines`・`hatch` のレイヤーの線が変わる |
| `layers[].blend` | `normal` / `multiply` / `screen` / `add` |
| `layers[].clip` | 下にある一番近いクリッピングでないレイヤーの、描いてある所だけに見せる(一番下では使えない) |
| `stroke.points` | `[x, y, 太さ]` の並び。太さは 0 より大きい |
| `fill` | 形は `mask`(`bbox` の中を行ごとに 1 画素 1 bit、上の bit から。`np.packbits` の並び)か `polygon`(輪の並び。偶奇で塗る)の一つ。色は `color` か `ci` の一つ |

間違いは、`nazori.drawplan.validate(doc)`・ブラウザ版・パネルの道具・コマンドのどれも、同じ場所(`steps[3].fill.ci` など)で全部返す。
