---
name: nazori
description: イラストの画像や SVG を、人が描くように線・ベタ・塗りのレイヤーに分けて描き、描く様子の動画・完成画像・レイヤーつき PSD を作る。「手描き風に描き直して」「描く様子を動画に」「レイヤーに分けて」「PSD にして」「(SVG で描いた絵を)描いている動画に」と頼まれたときに使う。
---

# なぞり描き(nazori)

元の画像をなぞって、線画 → ベタ → 下塗り(バケツ) → 仕上げ(白いペン) の順に描き直す。AI が絵を生むのではなく、
元の絵の線と色を拾って描く様子を再現する。出力は、描く様子の動画・完成画像・レイヤーつき PSD・色見本。

## 1. 使うとき・使わないとき

| 使う | 使わない(断るか、別の手を提案する) |
|---|---|
| 黒い線のはっきりしたイラスト(キャラクター、絵本風、背景つきの一枚絵) | 写真を線画らしく描くこと(暗い所が太い線になる。どうしてもなら `--mode edge`) |
| 描く様子の動画がほしい | 元の絵がない(nazori は絵を生まない。元の絵を用意してもらうか、単純な絵なら自分で SVG を書く。§3) |
| 自分(エージェント)が SVG で描いた絵を、描く様子にしたい | |
| レイヤーに分けた PSD がほしい | 他人のイラストを公開用に描き直すこと(著作権に触れることがある。自分の絵か使ってよい絵か確かめる) |

## 2. ソルバニーの画面で描く(道具 nazori__draw などがあるとき)

ソルバニーの会話にこの道具を入れると、`nazori__draw` などの道具が使える。描く様子が画面の右のパネルに出て、人がその場で見られる。
**この道具があれば、こちらを先に使う**(§3 のコマンドは、動画が要るとき・パネルが使えないときに使う)。

1. 読めるのは作業フォルダの `nazori/` の中だけ。人が渡した画像(`uploads/` など)は、先に `run` で写す(`cp uploads/cat.png nazori/`)
2. `nazori__draw` に `{"path": "nazori/cat.png"}` を渡す。陰影のある絵は `"recipe": "shade"`、設定は `"params": {"line_scale": 0.45}` など
   (名前と意味は §5 の表と同じ。`--line-scale` は `line_scale`)。描き終わると、結果(§4 と同じ形)と完成画像が返り、
   `nazori/<元の絵の名前>/` に `final.png`・`lines.png`・`layers.psd`・`palette.json`・`recipe.json`・`result.json` が書かれる
3. 描く速さは `"speed"`(1〜10、既定 6)。人が急ぐなら `"instant"`。もう一度見たい・止めたいと言われたら `nazori__playback`
4. 色やレイヤーの見せ方だけを変えるなら `nazori__look`(解析し直さない): `{"colors": [{"index": 1, "rgb": [200, 230, 255]}],
   "layers": [{"name": "影", "opacity": 0.5}]}`。線の太さ・感度・色の数を変えるなら `nazori__draw` をやり直す
5. レシピは `nazori__recipe_list`・`nazori__recipe_show`・`nazori__recipe_validate`。自分で組んだレシピは JSON のまま `recipe` に渡せる
6. 今の様子は `nazori__status`。パネルを閉じられても、次の呼び出しで開き直し、最後に描いた絵から続く

動画(MP4・GIF)はパネルでは作らない。要るときは §3 のコマンドで作る。

**独自の描き方をその場で作る**(なぞり描きの解析やレシピで足りないとき。例: 鉛筆の斜線、点描、描く順を変える):

1. Python で描き方を書き、`nazori.drawplan.DrawPlan` で「ペンの線(stroke)とバケツの塗り(fill)の手順」を `nazori/<名前>.plan.json`
   に書き出す。なぞり描きの解析を土台にするなら `drawplan.from_plan(nazori.plan(img))`。書き方は `${SKILL_DIR}/../../docs/drawplan.md`、
   例は `${SKILL_DIR}/examples/drawplan_pencil.py`。動かし方は `uv run --project "${SKILL_DIR}/../.." python <スクリプト>`
2. `nazori__play` に `{"path": "nazori/<名前>.plan.json", "source": "nazori/<元の絵>"}` を渡す。描く様子がパネルに出て、
   `nazori/<名前>/` に完成画像と PSD が書かれる。計画の間違いは場所つきで返るので、そこを直してもう一度
3. コマンドなら `nazori play <計画.json> --source <元の絵> --out-dir … --json`(動画も作れる)

## 3. 動かし方(コマンド)

このスキルのフォルダ(`${SKILL_DIR}`)の 2 つ上が nazori のリポジトリ。いつも `--json` を付け、
**標準出力の JSON だけ**を読む。終了コードが 0 なら、標準エラー(途中の表示や uv の注意)は読み捨ててよい。

```bash
uv run --no-sync --project "${SKILL_DIR}/../.." nazori draw <画像> --out-dir <出力フォルダの絶対パス> --json
```

- 道具の環境が入っていない所(初めて動かすとき)は `--no-sync` を外す(部品を取ってくる)
- `--out-dir` は作業フォルダの中の**絶対パス**で、中身が分かる名前にする(例 `<作業フォルダ>/nazori_out/cat`)。
  相対パスはコマンドを動かした場所から数えるので、シェルの場所が変わると思わぬ所に書く。JSON の `files` は絶対パスで返る
- 描き直すときは、前の結果と比べられるよう新しい名前にする(`…/cat_2`、`…/cat_3`)。比べる必要がないときだけ
  同じ所に `--overwrite` を付ける(付けずに同じ所へ書こうとすると終了コード 5 で断る)
- 動画が要らないときは `--no-video`(速い)。GIF がほしいときは `--gif`。動画の長さは `--duration 秒`(既定 20)
- 動くかだけ確かめるなら `nazori sample --no-video --out-dir nazori_out/sample --json`
- **SVG は書いてある線と塗りをそのまま描く**(線を探さない): `nazori svg <SVG のファイル> --out-dir … --json`。
  言葉のモデルの返事を、前後の説明文や ``` ごとファイルに保存して渡してよい(`<svg>…</svg>` だけを取り出す)。
  線はファイルの順に引き、あとの図形に隠れる部分は描かない。塗りは図形ごとに書いてある色で、半透明もそのまま。
  描けるのは path・rect・circle・ellipse・line・polyline・polygon(文字・埋め込み画像は描かない。グラデーションは
  単色にならないものは塗らない)。SVG には比べる元の画像がないので `delta_e` は null。大きさは `--size`(既定 600)
- 元の絵がないときは、nazori では作れない。人に絵を用意してもらうか、単純な絵なら自分で SVG を書いて `nazori svg` に渡す。
  別の道具で画像を作ったときは、その画像を `nazori draw` に渡せばよい(画像の使ってよい範囲は、作った道具の条件に従う)

## 4. 結果の確かめ方

`--json` の出力(出力フォルダの `result.json` と同じ)を見る。

| キー | 見ること |
|---|---|
| `ok` | true ならできた。false なら `error` を読む(§7) |
| `files` | 書いたファイル。`final`(完成画像)・`lines`(線とベタ)・`psd`・`video`・`palette`(色見本) |
| `metrics.delta_e` | 元の絵との色の差。3 前後ならほぼ同じ、10 を超えるとはっきり違う |
| `metrics.max_width_px` | **元の絵の**線の最大幅(これより太い黒はベタとして描く)。30 は上限で、写真のような絵の合図 |
| `layers[].line_width_px` | **実際に引いた**線の太さ(`median` と、9 割の線が収まる `p90`。px)。線の太さを変えたら、ここで確かめる |
| `layers` | レイヤーごとの数(線の本数・領域の数)と、合成方法・クリッピング。PSD のレイヤーはこの並び・名前・設定と同じ |
| `warnings` | 注意。あれば必ず人に伝える |

画像を見られるなら `files.final` を開いて、元の絵と比べる。見られないなら `delta_e` と `warnings` で判断する。

## 5. 直し方

人の言い方と、効くオプション。一度に変えるのは 1〜2 個にし、変えたら結果を比べる。

**色とレイヤーの見せ方だけを変えるときは `redraw`**(解析し直さないので 1 秒ほどで終わり、色見本の番号も変わらない):

```bash
uv run --no-sync --project "${SKILL_DIR}/../.." nazori redraw <前の出力フォルダ> --set-color 1=200,230,255 \
    --set-layer 影.opacity=0.5 --out-dir <新しい出力フォルダ> --json
```

`--set-layer 名前.項目=値` で変えられるのは `opacity`(0〜1)・`blend`・`clip`・`visible`。レイヤーの名前は
`result.json` の `layers[].name`。線の太さ・感度・色の数など、解析の設定を変えるときは `draw` からやり直す。

| 人の言い方・見えたこと | オプション |
|---|---|
| 線が太い・重い | `--line-scale 0.45`(既定 0.6、元の太さは 1)。まだ重ければ 0.3(0.2 が下限) |
| 線が細すぎる・弱い | `--line-scale 0.8` |
| 線が途切れる・薄い線を拾わない | `--sens 65`(既定 50) |
| 余計な線・ゴミを拾う | `--sens 35` |
| 細かい色(小さな花・模様)が消える | `--merge 8`(既定 25)と `--colors 16` |
| 色の数を減らして単純に | `--colors 6` |
| グラデーションや影が段々になる・陰影がある絵 | `--recipe shade` |
| 色を変えたい(例: 背景を水色に) | `palette.json` で番号を探し、`redraw` に `--set-color 番号=R,G,B`(何度でも書ける) |
| 影を薄く・消したい(shade のとき) | `redraw` に `--set-layer 影.opacity=0.5` / `--set-layer 影.visible=false` |
| 白いペンの線が邪魔 | `redraw` に `--set-layer 仕上げ.visible=false` |
| 線を一色にしたい | `--line-color 30,30,40` |
| 線が元の線からはみ出す | `--overflow 0`(既定 1、-1 で制限なし) |
| 目・白いひげなど黒の中の細部を消したい | `--no-keep-details` |
| 線画だけ(塗りなし)がほしい | `--recipe ${SKILL_DIR}/examples/lineart-only.json` |

- 線を細くしても見た目の変化が小さいことがある。線は 1.2 px より細くならず、黒猫のようなベタは元の太さのまま
  だから。`line_width_px.median` が下がっていれば効いている。下がらないなら、細い線が多い絵なので、人にそう伝える
- `draw` からやり直すと色見本の番号が変わることがある。色だけを変えるなら `redraw` を使う

## 6. レシピ(レイヤーの組み立て)

レイヤーの組み方はレシピ(JSON)で決まる。同梱のレシピは `nazori recipe list --json` で見る。

| 名前 | 中身 |
|---|---|
| `default` | 下塗り・ベタ・線画・仕上げの 4 枚 |
| `shade` | 下塗りの上に「影」のレイヤーを乗算で重ね、下塗りにクリッピングする(陰影のある絵向け)。レイヤーは下から 下塗り・影・ベタ・線画・仕上げ |

例は `${SKILL_DIR}/examples/` にある: `cheek.json`(チークのレイヤーを足す)、`thin-lines.json`(細い線と細かい色)、
`lineart-only.json`(塗りなし)。

自分で組むときの手順:

1. 元にするレシピを書き出す: `nazori recipe show shade --json` の `recipe` をファイルに保存する
2. レイヤーを足す・変える(書き方は `${SKILL_DIR}/../../docs/recipe.md`)
3. 確かめる: `nazori recipe validate <ファイル> --json`。`errors` の `path` の所を直し、`ok` が true になるまで繰り返す
4. 描く: `nazori draw <画像> --recipe <ファイル> --out-dir … --json`

レイヤーの項目(要点): `name`・`draw`(lines / hatch / bucket)・`select`(どこに描くか)・`color`
(source / bright / fit / [R,G,B])・`blend`(normal / multiply / screen / add)・`opacity`・`clip`(下のレイヤーに
クリッピング)・`mask`・`order`(描く順)・`visible`。設定は `params` にも書ける(優先は コマンド > params > 既定)。

## 7. 失敗したとき

`ok: false` のとき、`error` に `kind`・`message`・`hint`(直し方)・`details`(場所つきの細かい間違い)が入る。

| 終了コード | kind | すること |
|---|---|---|
| 2 | `usage` / `recipe_invalid` | コマンドかレシピの書き間違い。`hint` と `details[].path` を見て直し、もう一度 |
| 3 | `input_unreadable` | 画像が見つからない・読めない。パスと形式(PNG・JPEG)を確かめる |
| 4 | `missing_extra` | 追加の部品がない。人に入れてよいか聞く |
| 5 | `output_failed` | 出力先に前の結果がある・書けない。`--overwrite` か別の `--out-dir` |

同じ失敗を 2 回続けたら、それ以上は試さずに、`message` と `hint` をそのまま人に伝える。

## 8. 限界(試した結果)

- 黒い線のはっきりしたイラストは、背景の込み入った絵まで描ける(ΔE 3〜9)
- 人混みのような細かい絵は、小さな顔や手が潰れる(ΔE 13 前後)。`--merge` を下げると少し良くなる
- 陰影のある絵は、影が段々になる。`--recipe shade` でなめらかになる(アニメ絵で ΔE 9.9 → 7.7)
- 写真は線画にならない(暗い所が太い線になる)
- 塗りは完全な単色。黒い塊の中の小さな島(黒猫の目など)は、島の中で一番多い色の一色になり、元のわずかな色味
  (目の黄色など)は消えることがある。気になるなら `--set-color` でその色を直す
- 線の数が増えると動画の中で描く時間が延びる。長さは `--duration` で決まるので、描く速さが上がるだけ

## 9. 報告の仕方

人には次を短く伝える。

- 作ったもの(完成画像・動画とその長さ・PSD)と場所
- `delta_e` と `warnings` の中身。描き直したときは、前回との違い(ΔE や `line_width_px` の変化)も
- 見て気づいたこと(元の絵と違う所)と、次に直すなら何を変えるか(§5 から 1 つ)
- PSD はクリップスタジオ・Photoshop・Krita・GIMP で開けて、レイヤーごとに直せること
