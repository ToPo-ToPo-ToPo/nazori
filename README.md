# nazori(なぞり描き)

イラストの画像や SVG を、人が描くように **線画 → ベタ → 下塗り(バケツ) → 仕上げ** の順になぞって描き直し、
描く様子の動画・完成画像・レイヤーつき PSD を作る。AI が絵を生むのではなく、元の絵の線と色を拾って描く。

- レイヤーの組み方はレシピ(JSON)で決まる。影やチークのレイヤーも、部品の組み合わせで書ける(`docs/recipe.md`)
- PSD には合成方法・不透明度・クリッピングがそのまま入り、クリップスタジオ・Photoshop・Krita・GIMP で開ける
- AI エージェント向けに、`--json` で答えるコマンドと手順書(`skills/nazori/SKILL.md`)がある
- 描く処理は手元で完結する(通信しない)

## 入れ方

[uv](https://docs.astral.sh/uv/) を使う。

```sh
git clone <このリポジトリ> nazori
cd nazori
uv sync
uv run nazori sample --no-video      # 見本のウサギで動くか確かめる
```

## 使い方

```sh
uv run nazori draw cat.png                         # nazori_out/cat/ に全部書く
uv run nazori draw cat.png --recipe shade          # 影を乗算のレイヤーに分ける
uv run nazori draw cat.png --line-scale 0.45 --set-color 1=200,230,255 --out-dir out/cat2
uv run nazori redraw nazori_out/cat --set-color 1=200,230,255 --set-layer 影.opacity=0.5   # 解析し直さずに描き直す
uv run nazori recipe list                          # 同梱のレシピ
uv run nazori recipe validate my.json              # 自分のレシピを確かめる
uv run nazori draw cat.png --json                  # 結果を JSON で(エージェント向け)
```

SVG は書いてある線と塗りをそのまま描く(線を探さない。あとの図形に隠れる部分は描かず、半透明の塗りも重ねる):

```sh
uv run nazori svg cat.svg
```

独自の描き方(エージェントが Python で書いたもの)は、描く計画の JSON(`nazori-plan/1`)に書き出して描く
(書き方は `docs/drawplan.md`。ソルバニーのパネルでは道具 `play`):

```sh
uv run python skills/nazori/examples/drawplan_pencil.py cat.png cat.plan.json   # 例: 鉛筆の斜線を足す
uv run nazori play cat.plan.json --source cat.png
```

出力フォルダの中身(名前は固定):

| ファイル | 中身 |
|---|---|
| `result.json` | 結果のまとめ(レイヤーごとの数・色見本・元の絵との色の差 ΔE・時間・注意・ファイルの場所) |
| `final.png` / `lines.png` | 完成画像 / 線とベタだけ |
| `layers.psd` | レイヤーつき PSD |
| `video.mp4` | 描く様子(`--no-video` で作らない。`--gif` で GIF) |
| `palette.json` / `recipe.json` | 下塗りの色見本 / 使ったレシピと設定 |
| `plan.npz` | 解析の結果。`nazori redraw <フォルダ>` が使う(色やレイヤーの見せ方を、解析し直さずに変える) |

終了コード: 0 できた / 2 コマンドかレシピの書き間違い / 3 入力が読めない / 4 追加の部品がない / 5 書き出しに失敗。

Python から:

```python
import nazori

img = nazori.load_image("cat.png", 600)
_, recipe = nazori.recipes.load("shade")
plan = nazori.plan(img, nazori.recipes.params_from(recipe), recipe=recipe)
plan.palette[0] = [200, 230, 255]           # 下塗りの色を変える
result = nazori.render(plan, "out/cat", video=False)
print(result.files["final"], result.metrics["delta_e"])
```

## ブラウザ版(なぞり描きアトリエ)

`web/nazori.html` をブラウザで開くと、描く様子をその場で見られる(部品を入れなくてよい。処理はブラウザの中だけ)。

- Python 版と同じレシピ(同梱の `default`・`shade` と、`skills/nazori/examples/` の例)を選べる。JSON を書き換えて
  「確かめる」と、Python 版の `nazori recipe validate` と同じ場所・同じ文で間違いを示す。保存した JSON は
  `nazori draw 絵.png --recipe recipe.json` でもそのまま使える
- レイヤーごとに表示・合成方法・不透明度・クリッピングを、描き直さずに変えられる。PSD と PNG で保存できる
- SVG を貼ると、書いてある線と塗りをそのまま描く
- 画面の並びと色は SolidCAD に合わせた(上に操作の帯、左に下絵とレイヤー、真ん中に紙、右にレシピ・色・解析の設定、
  下に状態の行。明るい・暗いはシステムに合わせ、帯のボタンで切り替えられる)。外の字やファイルは読まない

レシピを足したり変えたりしたら、ブラウザ版の写しを書き直す(試験はずれていると失敗する):

```sh
uv run python web/sync_recipes.py
```

## AI エージェントから使う

- **ソルバニー**: このリポジトリは、そのままソルバニーの道具のリポジトリになる。ソルバニーの `config.toml` の `tool_repos` に足す:

  ```toml
  tool_repos = ["https://github.com/ToPo-ToPo-ToPo/nazori"]
  ```

  頭脳が依頼に合わせて会話に入れる(初めては人に確かめてから取ってくる)。入れると、描く様子がソルバニーの画面の
  右のパネルに出る(画面の道具。`page.toml`・`tools.json`・`web/host.html`)。頭脳が使う道具は `draw`・`look`・`status`・
  `playback`・`recipe_list`・`recipe_show`・`recipe_validate` と、エージェントが書いた描く計画を見せる `play`。読み書きするのは会話の作業フォルダの `nazori/` の中だけで、
  描いた物は `nazori/<名前>/` に、コマンドの出力と同じ名前で書く。手順書は `skills/nazori/SKILL.md`
- **Claude Code など**: `skills/nazori/` をスキルの置き場に置く(またはリポジトリごと作業フォルダに入れる)。
  コマンドは `uv run --project <このリポジトリ> nazori … --json`
- **MCP で道具を受け取るエージェント**(Claude Desktop など): 追加の部品 `mcp` を入れると、同じ道具を MCP の窓口
  `nazori-mcp`(標準入出力)で渡せる。道具は `draw`・`svg`・`play`・`redraw`・`recipe_list`・`recipe_show`・
  `recipe_validate`。中ではコマンドを `--json` で動かすので、結果の JSON・失敗の種類・出力のファイルはコマンドと同じ。
  失敗は道具の失敗(`isError`)として、`{"ok": false, "error": {...}}` を返す。パスはすべて絶対パスで渡す

  ```sh
  uv sync --extra mcp
  claude mcp add nazori -- uv run --project /絶対パス/nazori --extra mcp nazori-mcp   # Claude Code
  ```

  Claude Desktop などは設定ファイル(`claude_desktop_config.json`)に書く:

  ```json
  {"mcpServers": {"nazori": {"command": "uv",
    "args": ["run", "--project", "/絶対パス/nazori", "--extra", "mcp", "nazori-mcp"]}}}
  ```

## 開発

```sh
uv run pytest                        # 試験(全部。1 分ほど)
uv run pytest tests/test_recipe.py   # 一つだけ
uv run --extra mcp pytest tests/test_mcp.py   # MCP の包み(部品がなければ飛ばす)
```

試験の組み立て(`tests/`):

| ファイル | 見ること |
|---|---|
| `test_recipe.py` | レシピの読み込み・検証(間違いの場所)・`$名前` の置き換え・設定の優先順 |
| `test_select.py` | 選択範囲の演算(and・or・not・grow・shrink・min_area・smooth・color・darker など) |
| `test_detect.py` | 線を拾う・細線化してたどる・線の最大幅・ベタ |
| `test_compose.py` | 合成方法・不透明度・クリッピング・マスク・色見本・再生の順番 |
| `test_drawplan.py` | 描く計画の JSON(作る・確かめる・なぞり描きの解析からの書き出し・`nazori play`) |
| `test_export.py` | PSD(名前・合成方法・クリッピングを他のソフトが読めるか)・計画の保存と読み込み・色見本 |
| `test_plan.py` | 試験の絵で、レイヤーが狙いのものを拾うか(黒猫のひげ・目、町の細かい線、影)と速さ |
| `test_golden.py` | 基準画像との比較(描き方が意図せず変わっていないか)と、元の絵に近いか |
| `test_cli.py` | コマンドの約束(`--json` の形・終了コード・出力フォルダ・`redraw`) |
| `test_svg.py` | SVG をそのまま描く(Chromium で描いた絵との比較) |
| `test_skill.py` | 手順書と例のレシピが、今のコマンドとレシピに合っているか |
| `test_mcp.py` | MCP の包み(追加の部品 `mcp` がなければ飛ばす) |
| `test_web.py` | ブラウザ版(node と Playwright がなければ飛ばす)と、ソルバニーの画面の道具の定義 |
| `test_solbunnee.py` | 本物のソルバニーのページのサーバーとブラウザで、画面の道具を通す(`SOLBUNNY_SRC` にソルバニーの写しを渡したときだけ) |

試験の絵(`tests/data/`)は `tests/data/make_data.py` が図形を並べて描いたもの(黒猫・雨の町・陰影のある絵)と、
自分で書いた SVG(`cat.svg`)。描き方をわざと変えたときは `uv run python tests/make_golden.py` で基準画像を
作り直し、差と理由を PR に書く。

構成:

```
src/nazori/
  cli.py  render.py  errors.py  palette.py  model.py
  mcp.py   MCP の包み(nazori[mcp])
  io/      画像と見本の読み込み
  detect/  線・ベタ・明るい線を拾う、細線化、線をたどる
  draw/    lines(ペン)・hatch(塗り足し)・bucket(バケツ)
  layers/  recipe(読み込みと検証)・select(選択範囲)・plan(計画)・compose(合成と再生)
  export/  png・psd・video
  recipes/ 同梱のレシピ(JSON)
skills/nazori/  エージェント向けの手順書と例
web/            ブラウザ版(nazori.html)、ソルバニーの画面の道具のページ(host.html・host.js)、レシピの写しを書き込む sync_recipes.py
page.toml・tools.json  ソルバニーの画面の道具の定義
docs/           レシピの書き方
```

## ライセンス

MIT(`LICENSE`)。試験の絵も、このリポジトリの中で描いたもので、同じ MIT。
