// なぞり描き(nazori.html)を、ソルバニーの画面の道具として動かす(道具の一覧は、リポジトリの直下の tools.json)。
// - 頭脳の呼び出しを、埋め込んだページの操作口 window.nazori に渡す。人は右のパネルで描く様子を見る
// - 読み書きできるのは会話の作業フォルダの nazori/ の中だけ(page.toml の files)。描いた物は nazori/<名前>/ に、
//   Python 版の出力フォルダと同じ名前で書く(final.png・lines.png・layers.psd・palette.json・recipe.json・result.json)
// - 最後に描いた物(元の絵・レシピ・設定・色・レイヤーの見せ方)は nazori/session.json に残す。
//   パネルを閉じて開き直しても、同じ絵から続ける
"use strict";

const DIR = "nazori/";
const SESSION = DIR + "session.json";
const START_LIMIT_MS = 60000;            // page.toml の open_timeout(90 秒)より短く
const frame = document.getElementById("app");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let nz = null;                            // 埋め込んだページの window.nazori
let session = null;                       // { source, kind, name, recipe, params, palette, layers, line_color }

const IMAGE_TYPES = { png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", webp: "image/webp", gif: "image/gif", bmp: "image/bmp" };

function b64(bytes) {
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s);
}

// 作業フォルダの中のパスを nazori/ の下にそろえる(「nazori/」を付け忘れても、その中を見る)
function inDir(path) {
  let p = String(path || "").trim().replace(/^\.\//, "");
  if (!p) throw new Error("path を渡してください(作業フォルダの nazori/ の中のファイル)");
  if (p.startsWith("/") || p.split("/").includes("..")) throw new Error(`作業フォルダの中の相対パスにしてください(今: ${path})`);
  if (!p.startsWith(DIR)) p = DIR + p;
  return p;
}

function safeName(name) {
  const n = String(name || "drawing").replace(/[\\/:*?"<>|\u0000-\u001f]/g, "_").replace(/^\.+/, "").trim();
  return n || "drawing";
}

const stem = (path) => path.split("/").pop().replace(/\.[^.]+$/, "");

async function readOrFail(path) {
  const bytes = await ToolHost.readBytes(path);
  if (bytes === null) {
    throw new Error(`${path} がありません。なぞり描きが読めるのは作業フォルダの nazori/ の中だけです。` +
                    "人が渡した画像(uploads/ など)は、先に run で nazori/ へ写してください(例: cp uploads/cat.png nazori/)");
  }
  return bytes;
}

// 埋め込んだページの中で使える blob の URL(同じ生まれ。CSP の img-src blob: で読める)
function blobURL(bytes, type) {
  const w = frame.contentWindow;
  return w.URL.createObjectURL(new w.Blob([bytes], { type }));
}

async function ready() {
  const t0 = Date.now();
  while (!(frame.contentWindow && frame.contentWindow.nazori)) {
    if (Date.now() - t0 > START_LIMIT_MS) throw new Error("なぞり描きのページが起動しませんでした(web/nazori.html があるか見てください)");
    await sleep(50);
  }
  nz = frame.contentWindow.nazori;
  // 人が画面の「PNG」「PSD」を押したときも、作業フォルダの nazori/ に書く
  nz.setHost({
    label: "ソルバニーの道具(保存は作業フォルダの nazori/)",
    save: async (blob, name) => {
      const path = DIR + (session ? safeName(session.name) + "/" : "") + safeName(name);
      await ToolHost.write(path, blob);
      return path;
    },
  });
  // 最後に描いた物から続ける
  const text = await ToolHost.readText(SESSION);
  if (!text) return;
  try {
    const s = JSON.parse(text);
    await load(s, { play: false });
    await apply(s);
    session = s;
  } catch (e) {
    console.warn("nazori/session.json から戻せませんでした", e);
  }
}

// 元の絵を読み込んで計画する(s.kind が svg なら SVG をそのまま描く)
async function load(s, opt) {
  const bytes = await readOrFail(s.source);
  if (s.kind === "plan") {          // 描く計画の JSON(エージェントが書いた描き方)
    let doc;
    try { doc = JSON.parse(new TextDecoder().decode(bytes)); } catch (e) { throw new Error(`${s.source} を JSON として読めません: ${e.message}`); }
    const errors = nz.validateDrawPlan(doc);
    if (errors.length) { const e = new Error("描く計画に間違いがあります"); e.details = errors; throw e; }
    const o = { ...opt };
    if (s.image) {
      const ext = s.image.split(".").pop().toLowerCase();
      o.source = blobURL(await readOrFail(s.image), IMAGE_TYPES[ext] || "image/png");
    }
    await nz.drawPlan(doc, o);
    return;
  }
  if (s.kind === "svg") {
    if (s.params && s.params.size) nz.setParams({ size: s.params.size });
    await nz.drawSVG(new TextDecoder().decode(bytes), opt);
    return;
  }
  if (typeof s.recipe === "string") nz.useRecipe(s.recipe); else nz.useRecipeDoc(s.recipe);
  if (s.params) nz.setParams(s.params);
  const ext = s.source.split(".").pop().toLowerCase();
  await nz.drawImageURL(blobURL(bytes, IMAGE_TYPES[ext] || "image/png"), opt);
}

// 色見本・レイヤーの見せ方・線の色を戻す(解析し直さない)
async function apply(s) {
  (s.palette || []).forEach((rgb, k) => {
    const now = nz.palette()[k];
    if (now && rgb && now.rgb.join() !== rgb.join()) nz.setColor(k + 1, rgb);
  });
  for (const [name, props] of Object.entries(s.layers || {})) {
    if (nz.layers().some((l) => l.name === name)) nz.setLayer(name, props);
  }
  if (s.line_color !== undefined) nz.setLineColor(s.line_color);
}

async function remember() {
  if (!session) return;
  session.palette = nz.palette().map((c) => c.rgb);
  session.layers = Object.fromEntries(nz.layers().map((l) => [l.name, { opacity: l.opacity, blend: l.blend, clip: l.clip, visible: l.visible }]));
  await ToolHost.write(SESSION, JSON.stringify(session, null, 1));
}

// 描いた物を nazori/<名前>/ に書き、結果(Python 版の result.json に近い形)と完成画像を返す
async function finishAndSave(extra) {
  await nz.done();
  const dir = DIR + safeName(session.name) + "/";
  const out = await nz.outputs();
  const files = {};
  for (const [name, blob] of Object.entries(out)) {
    await ToolHost.write(dir + name, blob);
    files[name.replace(/\.\w+$/, "").replace("layers", "psd")] = dir + name;
  }
  const info = nz.info();
  const result = {
    ok: true, input: { path: session.source, kind: session.kind, width: info.width, height: info.height,
                       ...(session.image ? { source: session.image } : {}) },
    recipe: session.kind === "image" ? info.recipe : session.kind, params: session.kind === "image" ? info.params : {},
    layers: info.layers, palette: info.palette,
    metrics: { delta_e: nz.deltaE(), max_width_px: info.max_width_px },
    files: { ...files, result: dir + "result.json" }, ...(extra || {}),
  };
  await ToolHost.write(dir + "result.json", JSON.stringify(result, null, 2) + "\n");
  await remember();
  const png = new Uint8Array(await out["final.png"].arrayBuffer());
  return { content: [{ type: "text", text: JSON.stringify(result, null, 1) },
                     { type: "image", data: b64(png), mimeType: "image/png" }] };
}

// 描く速さ: "instant" なら描く様子を見せずに仕上げる。数なら 1〜10(既定 6)
function playOpt(speed) {
  if (speed === "instant") return { play: false };
  nz.setSpeed(Number.isFinite(Number(speed)) && speed !== undefined && speed !== null ? Number(speed) : 6);
  return { play: true };
}

const PARAMS = ["mode", "size", "sens", "max_width", "colors", "merge", "line_scale", "overflow", "keep_details"];

async function draw(a) {
  const unknown = Object.keys(a.params || {}).filter((k) => !PARAMS.includes(k));
  if (unknown.length) throw new Error(`params の「${unknown.join("・")}」はありません(使えるもの: ${PARAMS.join(", ")})`);
  const source = inDir(a.path);
  const ext = source.split(".").pop().toLowerCase();
  const kind = ext === "svg" ? "svg" : "image";
  if (kind === "image" && !IMAGE_TYPES[ext]) throw new Error(`読める画像は PNG・JPEG・WebP・GIF・BMP と SVG です(今: ${source})`);
  const s = { source, kind, name: a.name || stem(source), recipe: a.recipe || "default", params: a.params || {} };
  if (kind === "image") {          // レシピは先に確かめる(間違いを場所つきで返す)
    const doc = typeof s.recipe === "string" ? null : nz.normalizeRecipe(s.recipe);
    if (typeof s.recipe === "string" && !nz.RECIPES[s.recipe]) {
      throw new Error(`レシピ「${s.recipe}」はありません(${Object.keys(nz.RECIPES).join(", ")})。recipe_list で一覧を見る`);
    }
    if (doc) {
      const errors = nz.validateRecipe(doc);
      if (errors.length) return { content: [{ type: "text", text: JSON.stringify({ ok: false, errors }, null, 1) }], isError: true };
    }
  }
  const opt = playOpt(a.speed);
  await load(s, opt);
  if (!opt.play) nz.finish();
  session = s;
  if (a.line_color !== undefined) { nz.setLineColor(a.line_color); session.line_color = a.line_color; }
  return await finishAndSave();
}

// 描く計画の JSON(nazori-plan/1)を描く。エージェントが Python(nazori.drawplan)で書いた独自の描き方を、描く様子として見せる
async function play(a) {
  const source = inDir(a.path);
  if (!source.endsWith(".json")) throw new Error(`描く計画は JSON のファイルです(今: ${source})。画像は draw で描く`);
  const s = { source, kind: "plan", name: a.name || stem(source).replace(/\.plan$/, "") };
  if (a.source) s.image = inDir(a.source);
  const opt = playOpt(a.speed);
  try {
    await load(s, opt);
  } catch (e) {
    if (e.details) return { content: [{ type: "text", text: JSON.stringify({ ok: false, errors: e.details }, null, 1) }], isError: true };
    throw e;
  }
  if (!opt.play) nz.finish();
  session = s;
  return await finishAndSave();
}

async function look(a) {
  if (!session) throw new Error("まだ何も描いていません。先に draw で描いてください");
  for (const c of a.colors || []) nz.setColor(c.index, c.rgb);
  for (const l of a.layers || []) {
    const { name, ...props } = l;
    nz.setLayer(name, props);
  }
  if (a.line_color !== undefined) { nz.setLineColor(a.line_color); session.line_color = a.line_color; }
  return await finishAndSave();
}

async function call(name, a) {
  switch (name) {
    case "draw": return await draw(a);
    case "play": return await play(a);
    case "look": return await look(a);
    case "status": {
      const info = nz.info();
      const content = [{ type: "text", text: JSON.stringify({ drawing: session, progress: nz.progress(), ...info }, null, 1) }];
      if (info.layers.length) content.push({ type: "image", data: nz.finalPNG().split(",")[1], mimeType: "image/png" });
      return { content };
    }
    case "playback": {
      if (!session) throw new Error("まだ何も描いていません");
      if (a.speed !== undefined && a.speed !== "instant") nz.setSpeed(Number(a.speed));
      const act = a.action || "play";
      if (act === "play") nz.play(); else if (act === "pause") nz.pause();
      else if (act === "restart") { nz.restart(); nz.play(); } else if (act === "finish") nz.finish();
      else throw new Error("action は play・pause・restart・finish のどれか");
      return nz.progress();
    }
    case "recipe_list":
      return { recipes: Object.entries(nz.RECIPES).map(([key, r]) => ({ name: key, description: r.recipe.description || "",
        layers: r.recipe.layers.map((l) => l.name) })) };
    case "recipe_show": {
      const r = nz.RECIPES[a.name];
      if (!r) throw new Error(`レシピ「${a.name}」はありません(${Object.keys(nz.RECIPES).join(", ")})`);
      return { name: a.name, recipe: r.recipe };
    }
    case "recipe_validate": {
      let doc = a.recipe;
      if (typeof doc === "string") {
        if (nz.RECIPES[doc]) doc = nz.RECIPES[doc].recipe;
        else doc = JSON.parse(new TextDecoder().decode(await readOrFail(inDir(doc))));
      }
      const errors = nz.validateRecipe(nz.normalizeRecipe(doc));
      const out = { ok: errors.length === 0, errors };
      return errors.length ? { content: [{ type: "text", text: JSON.stringify(out, null, 1) }], isError: true } : out;
    }
    default:
      throw new Error(`この道具はありません: ${name}`);
  }
}

// 手元のモデルは、オブジェクトや並びの引数を JSON の文字で渡すことがある(呼び出しの形の写しで文字になる)。
// そういう引数だけ、文字を JSON として読み直す。数の引数の "6" は、使う所で数にする
const JSONISH = ["recipe", "params", "colors", "layers", "line_color"];
function loosen(args) {
  const out = { ...args };
  for (const k of JSONISH) {
    const v = out[k];
    if (typeof v !== "string" || !/^\s*[[{]|^\s*null\s*$/.test(v)) continue;
    try { out[k] = JSON.parse(v); } catch (e) { /* 読めなければそのまま(名前などの文字) */ }
  }
  return out;
}

ToolHost.serve({
  ready,
  call: async (name, args) => {
    nz.setAgent(true);
    try { return await call(name, loosen(args || {})); } finally { nz.setAgent(false); }
  },
});
