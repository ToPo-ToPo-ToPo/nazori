# 描く計画の JSON(nazori-plan/1)と、独自の描き方の書き方

なぞり描きの解析(線を探す・ベタ・バケツ)やレシピでは足りない描き方を、エージェントが Python で書いて見せるための形。
描き方の結果を「ペンで引く線(stroke)」と「バケツで塗る形(fill)」の手順に書き出せば、次のどれでも描く様子として見せられる。

| 見せる所 | 使うもの |
|---|---|
| ソルバニーのパネル | 画面の道具 `play`(`nazori__play`) |
| 動画・PSD(コマンド) | `nazori play 計画.json --source 元の絵.png --out-dir …` |
| MCP | 道具 `play` |
| ブラウザ版 | 「開く」で計画の JSON を開く |

## 1. 例(`skills/nazori/examples/`)

まず近い例を写して、そこから変えるのが早い。どれも `main(…)` の 1 つの関数で、0.5〜1 秒で計画を書き出す。

| 例 | 描き方 | この例で分かる書き方 |
|---|---|---|
| `drawplan_basics.py` | 元の絵なしで、丘と太陽と家を一から描く | レイヤーの並べ方、`polygon` の塗り、穴あきの形、`ci`(色見本)、`seed`、乗算とクリッピングの影 |
| `drawplan_stipple.py` | 点描(暗い所ほど点を多く・大きく) | 元の絵から色を取る、`dot()`、乱数の `seed`、手順の数の抑え方、描く順(上から下へ) |
| `drawplan_sketch.py` | 下書き → 下塗り → 清書 | なぞり描きの解析を土台にする、同じ線を色を変えて二度使う、描く順の並べ替え |
| `drawplan_watercolor.py` | 水彩(半透明を重ね、縁を濃く) | `alpha` の重ね塗り、OpenCV で形を広げる・縮める・縁だけにする |
| `drawplan_brush.py` | 筆と淡墨 | 点ごとの太さ(筆圧)、色見本を作り直す |
| `drawplan_pencil.py` | 線画と下塗りに、鉛筆の斜線を足す | 形の中だけに平行な線を引く、乗算とクリッピングで重ねる、レイヤーのマスク |

動かし方(ソルバニーでは、書き出し先を作業フォルダの `nazori/` の中にする):

```sh
uv run --project <nazori> python skills/nazori/examples/drawplan_stipple.py nazori/cat.png nazori/cat_stipple.plan.json
```

## 2. 基本の形

```python
from nazori.drawplan import DrawPlan

d = DrawPlan(600, 400, palette=[[190, 225, 240]])       # palette は無くてよい(塗りの ci が番号で指す)
d.layer("下塗り", draw="bucket")                         # 重なりの順(下から)
d.layer("影", draw="bucket", blend="multiply", opacity=0.6, clip=True)
d.layer("線画", draw="lines", mask=None)                 # mask は 0..1 の配列(見せる所)
d.stroke("線画", xs, ys, widths, (30, 30, 40))            # ペン。widths は数か、点ごとの太さ
d.dot("線画", x, y, 4, (30, 30, 40))                      # 点(点描)
d.fill("下塗り", mask=sky, ci=0, seed=(300, 40))           # バケツ。形は mask(2 値の配列)か polygon
d.fill("影", polygon=[[(10, 10), (90, 10), (50, 80)]], color=(120, 110, 140), alpha=0.5)
d.save("nazori/my.plan.json")                            # 間違いがあれば、保存の前に止める
print(d.steps)                                           # 手順の数
```

- **描く順**は `stroke`・`dot`・`fill` を呼んだ順。レイヤーをまたいでよい
- **塗り**は起点(`seed`。無ければ形の真ん中)から近い順に流し込むように見せる
- **半透明**(`alpha` < 1)は、同じレイヤーのそれまでに塗った色(無ければ紙の白)に重ねる
- **色見本**: `ci` で塗った色は、あとから `look`(パネル)や `--set-color`(コマンド)で変えられる
- **レイヤー**: `blend`(normal・multiply・screen・add)、`opacity`、`clip`(下にある一番近いクリッピングでない
  レイヤーの描いてある所だけに見せる)、`mask`(0..1。見せる所)、`visible`

## 3. なぞり描きの解析を材料にする

`nazori.plan(img, nazori.Params(...))` の結果から、線と塗りを取り出して使える。

```python
import nazori
from nazori.drawplan import DrawPlan, from_plan, mask_of

img = nazori.load_image("nazori/cat.png", 600)          # RGB の配列(長い辺を 600 px 以下に)
p = nazori.plan(img, nazori.Params(colors=8))          # レシピを変えるなら recipe=nazori.RECIPES["shade"]
layer = {lp.name: lp for lp in p.layers}                # 既定のレシピ: 下塗り・ベタ・線画・仕上げ
```

| 取り出す物 | 中身 |
|---|---|
| `p.W`・`p.H`・`p.src` | 紙の大きさと、元の絵(H×W×3) |
| `p.palette` | 下塗りの色見本([R, G, B] の並び) |
| `lp.items` | そのレイヤーの手順。線は `Stroke`、塗りは `Patch`(下塗り)・`BetaFill`(ベタ) |
| `lp.mask` | レイヤーのマスク(0..1。線画のはみ出しの制限など)。無ければ None |
| `Stroke` | `xs`・`ys`(点の座標)・`ws`(点ごとの太さ)・`color`・`length`・`n`(点の数) |
| `Patch` | `pix`(画素の番号。起点から近い順)・`seed`・`ci`(色見本の番号)か `color` |
| `BetaFill` | `pix`・`color`・`seed`(ベタの塊)。ベタのレイヤーには往復の線(`Stroke`)も入る |

- 画素の番号を形にする: `mask_of(pt.pix, p.W, p.H)`(2 値の H×W)
- 全部をそのまま計画にする: `from_plan(p)`(そこから手順を足す・並べ替える)
- 線のレイヤーだけ使い、塗りは自分で作る、のように一部だけ使ってよい

## 4. よく使う書き方

```python
import cv2
import numpy as np

# 円・楕円を輪(点の並び)に。polygon にも stroke にも使える
t = np.linspace(0, 2 * np.pi, 64)
ring = [[cx + rx * np.cos(a), cy + ry * np.sin(a)] for a in t]

# 形を広げる・縮める・縁だけにする(OpenCV は 0/1 の uint8 で渡す)
m8 = mask.astype(np.uint8)
grown = cv2.dilate(m8, np.ones((5, 5), np.uint8)) > 0
inner = cv2.erode(m8, np.ones((5, 5), np.uint8), iterations=2) > 0
edge = mask & ~inner

# 元の絵の明るさで形を作る(暗い所ほど True)
gray = img.astype(float) @ [0.299, 0.587, 0.114]
dark = gray < 120

# 元の絵から色を取る(線の色・点の色)
color = img[int(y), int(x)]

# 線に筆圧を付ける(入りと抜きを細く)
tt = np.linspace(0, 1, s.n)
widths = s.ws * np.clip(np.sin(np.pi * tt) ** 0.6, 0.15, 1)

# 描く順を決める
lines.sort(key=lambda s: -s.length)                  # 長い線(大きな形)から
lines.sort(key=lambda s: float(s.ys.min()))          # 上から下へ
patches.sort(key=lambda pt: -len(pt.pix))            # 広い所から

# 手で描いた揺れ(乱数は seed を決めて、同じ絵になるように)
rng = np.random.default_rng(7)
xs = s.xs + rng.normal(0, 1.0)
```

## 5. 確かめ方

1. `d.save(…)` は間違いがあると止まる(`nazori.drawplan.validate(doc)` で、場所つきの間違いの並びも取れる)
2. 描いてみる: `nazori play 計画.json --source 元の絵.png --no-video --json` の `metrics.delta_e`(元の絵との色の差)と
   `files.final`(完成画像)を見る。パネルなら `nazori__play` が完成画像を返す
3. 色や重ね方だけを直すなら、計画を作り直さずに `look`(パネル)・`redraw --set-color`・`--set-layer`(コマンド)

## 6. 気をつけること

| こと | 目安・決まり |
|---|---|
| 手順の数 | 数千まで(点描で 4000 ほど)。多いと描く様子が長くなり、ファイルも大きくなる。細かい線はまとめて 1 本にする |
| ファイルの大きさ | 塗りの形は `bbox` の中だけを 1 画素 1 bit で持つ。600 px の絵で数百 KB |
| 座標 | 画素の単位で、原点は左上。画素 (x, y) の真ん中は (x + 0.5, y + 0.5)。紙の外は切る |
| 線の太さ | 0 より大きく。1 px より細い線は薄く見える |
| 半透明の重なり | 重なるのは同じレイヤーの中だけ。別のレイヤーとは、そのレイヤーの `blend`・`opacity` で重なる |
| クリッピング | 一番下のレイヤーには付けられない。土台(下の一番近いクリッピングでないレイヤー)を隠すと一緒に隠れる |
| ci | `palette` の番号(0 から)。`palette` を書かないなら `color` を使う |
| 同じ名前 | レイヤーの名前は重ねられない(PSD のレイヤーの名前になる) |

## 7. JSON の形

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
| `stroke.points` | `[x, y, 太さ]` の並び。太さは 0 より大きい |
| `fill` | 形は `mask`(`bbox` の中を行ごとに 1 画素 1 bit、上の bit から。`np.packbits` の並び)か `polygon`(輪の並び。偶奇で塗る)の一つ。色は `color` か `ci` の一つ。`alpha` は 0 より大きく 1 以下 |

間違いは、`nazori.drawplan.validate(doc)`・ブラウザ版・パネルの道具・コマンドのどれも、同じ場所(`steps[3].fill.ci` など)で全部返す。
