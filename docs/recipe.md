# レシピの書き方

レシピは、絵をどのレイヤーに分けてどう描くかを書いた JSON。レイヤーを足すときは、機能を足すのではなく、
下の部品(どこに・どう・何色で・どう重ねるか)を組み合わせて書く。

```json
{
  "recipe_version": 1,
  "description": "このレシピの説明",
  "params": {"colors": 12, "line_scale": 0.6},
  "layers": [
    {"name": "下塗り", "draw": "bucket", "select": "all", "order": 2},
    {"name": "影", "draw": "bucket", "select": {"and": [{"darker": 14}, {"not": "ink"}]},
     "color": "fit", "blend": "multiply", "clip": true, "colors": 6, "order": 2.5}
  ]
}
```

- `layers` は**下のレイヤーから順**に並べる(重なり順)。描く順は `order` で決まる(小さいほど先)
- `params` は解析の設定。優先は コマンドの指定 > `params` > 既定
- 古い形(`layers` の配列だけ)も読める
- 書いたら `nazori recipe validate <ファイル>` で確かめる。間違いを全部、場所(`layers[2].select.and[0]` など)つきで返す

## レイヤーの項目

| 項目 | 値 | 既定 | 意味 |
|---|---|---|---|
| `name` | 文字列 | `レイヤー<番号>` | レイヤーの名前(PSD のレイヤー名にもなる)。重ねられない |
| `draw` | `lines` / `hatch` / `bucket` | (必須) | どう描くか(下の表) |
| `select` | 選択範囲 | (必須) | どこに描くか |
| `color` | `source` / `bright` / `fit` / `[R, G, B]` | `source` | 色(下の表) |
| `blend` | `normal` / `multiply` / `screen` / `add` | `normal` | 合成方法(通常 / 乗算 / スクリーン / 加算) |
| `opacity` | 0〜1 | 1 | 不透明度 |
| `clip` | true / false | false | すぐ下の、クリッピングしていないレイヤーの描いてある所だけに表示する |
| `mask` | 選択範囲 | なし | 見せてよい所(表示だけに効く。全部のレイヤーを計画したあとで決まる) |
| `order` | 数 | 並びの番号 | 描く順(小さいほど先) |
| `visible` | true / false | true | 表示するか |

### 描き方(`draw`)ごとの項目

| draw | 描き方 | 使える項目 |
|---|---|---|
| `lines` | 選択範囲を細線化して、ペンで一本ずつ引く | `width`(元の太さの何倍か)・`max_width`(線の最大幅 px)・`widen`(縁の取り残しを線を太くして覆うか)・`min_length`(これより短い線は引かない) |
| `hatch` | 塊ごとに往復の線で塗り足してから、形どおりに塗りつぶす | なし |
| `bucket` | 色ごとの領域に分けて、起点から流し込むように塗る | `colors`(色の数)・`merge`(小領域の統合)・`min_area`(これより小さい領域はまとめる)・`ignore_brightness`(明るさをほぼ無視して色をまとめる。下塗りのみ)・`brightness_weight`(そのときの明るさの重み。既定 0.5) |

`select: "all"` の最初のバケツが「下塗り」になる。下塗りは線の下まで塗り、色見本(`--set-color` で変えられる色)を持つ。

### 色(`color`)

| 値 | 意味 |
|---|---|
| `source` | 元の絵から拾う(線は芯の色、塗りは領域の色) |
| `bright` | 近くの一番明るい色(暗い所の中の白い線に使う) |
| `fit` | 下のレイヤーに `blend` で重ねたとき、元の絵に一番近くなる色を逆算する(`bucket` だけ)。影を乗算で重ねるときに使う |
| `[R, G, B]` | その色(0〜255) |

## 選択範囲

| 書き方 | 意味 |
|---|---|
| `"all"` / `"none"` | 全部 / なし |
| `"ink"` | 暗い線とベタ |
| `"solid"` | 線の最大幅より太い黒(目・黒猫などのベタ) |
| `"light_lines"` | 暗い所の中の明るく細い線(黒猫の白いひげなど) |
| `"islands"` | 線で囲まれた小さな島(下塗りが残したもの。目・目の光) |
| `{"color": [R, G, B], "tol": 40}` | 元の絵でその色に近い所(自動選択ツールにあたる) |
| `{"darker": 12}` / `{"lighter": 12}` | それまでに描いた下のレイヤーより、元の絵が暗い / 明るい所 |
| `{"differs": 15}` | それまでに描いた下のレイヤーと、元の絵の色が違う所 |
| `{"layer": "名前"}` | そのレイヤーの描いてある所(参照レイヤー)。`select` では先に描いたレイヤーだけ |
| `{"and": [...]}` / `{"or": [...]}` / `{"not": 選択}` | かつ / または / 以外 |
| `{"grow": [選択, px]}` | 縁をなめらかに広げる。px が負なら全部 |
| `{"shrink": [選択, px]}` | 縁から px 縮める |
| `{"min_area": [選択, 画素数]}` | 小さな塊を消す |
| `{"smooth": 選択}` | 縁を 3px でぼかす |

`$` で始まる値は設定で置き換わる(例 `"width": "$line_scale"`、`{"grow": ["ink", "$overflow"]}`)。使える名前は
`$mode $size $sens $max_width $colors $merge $line_scale $overflow $keep_details`。

## 例

チークを足す(`skills/nazori/examples/cheek.json` の一部): 元の絵でピンクに近い所を、乗算・不透明度 0.7 で重ね、
下塗りにクリッピングする。

```json
{"name": "チーク", "draw": "bucket",
 "select": {"and": [{"color": [235, 150, 150], "tol": 28}, {"not": "ink"}]},
 "color": "fit", "blend": "multiply", "opacity": 0.7, "clip": true, "colors": 2, "min_area": 15, "order": 2.6}
```

クリッピングは「すぐ下のレイヤーが描いてある所」に限る仕組み。下塗りは絵の全体を塗るので、チークを顔だけに
絞りたいときは、`select` に肌の色の条件(`{"color": [...]}`)を `and` で足す。

## ブラウザ版で試す

`web/nazori.html` の「レシピ」で、同じレシピを選んだり JSON を書き換えたりして、描く様子をその場で見られる。
「確かめる」は `nazori recipe validate` と同じ間違いを示し、「JSON を保存」したものは `nazori draw --recipe` に渡せる。
