// ブラウザ版(web/nazori.html)を Chromium で動かし、結果を JSON で標準出力に出す。tests/test_web.py が使う。
//   node tests/web_check.js <依頼の JSON ファイル>
// 依頼: {"validate": [レシピ…], "draw": [{"image": "パス", "recipe": "名前"}…], "svg": ["パス"…],
//        "validatePlans": [描く計画…], "plans": [{"path": "描く計画の JSON", "out": "完成画像の PNG"}…]}
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
(async () => {
  const req = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const browser = await chromium.launch();
  const pg = await browser.newPage({ viewport: { width: 1200, height: 900 } });
  const errors = [];
  pg.on('pageerror', e => errors.push(e.message));
  await pg.goto('file://' + path.resolve(__dirname, '..', 'web', 'nazori.html') + '?auto=0');
  await pg.waitForFunction(() => window.nazori);
  const out = { errors, validate: [], draw: [], svg: [] };
  out.recipes = await pg.evaluate(() => Object.keys(nazori.RECIPES));
  for (const doc of req.validate || []) out.validate.push(await pg.evaluate(d => nazori.validateRecipe(d), doc));
  const wait = () => pg.waitForFunction(() => nazori.ready(), null, { timeout: 120000 });
  for (const d of req.draw || []) {
    const url = 'data:image/png;base64,' + fs.readFileSync(d.image).toString('base64');
    await pg.evaluate(([k, u]) => { nazori.useRecipe(k); return nazori.drawImageURL(u); }, [d.recipe, url]);
    await pg.waitForTimeout(50); await wait(); await pg.evaluate(() => nazori.finish());
    const png = await pg.evaluate(() => nazori.finalPNG());
    if (d.out) fs.writeFileSync(d.out, Buffer.from(png.split(',')[1], 'base64'));
    out.draw.push({ layers: await pg.evaluate(() => nazori.layers()) });
  }
  out.validatePlans = [];
  for (const doc of req.validatePlans || []) out.validatePlans.push(await pg.evaluate(d => nazori.validateDrawPlan(d), doc));
  out.plans = [];
  for (const d of req.plans || []) {
    const doc = JSON.parse(fs.readFileSync(d.path, 'utf8'));
    await pg.evaluate(doc => nazori.drawPlan(doc, { play: false }), doc);
    await pg.evaluate(() => nazori.finish());
    const png = await pg.evaluate(() => nazori.finalPNG());
    if (d.out) fs.writeFileSync(d.out, Buffer.from(png.split(',')[1], 'base64'));
    out.plans.push({ layers: await pg.evaluate(() => nazori.layers()), palette: await pg.evaluate(() => nazori.palette()) });
  }
  for (const f of req.svg || []) {
    await pg.evaluate(t => nazori.drawSVG(t), fs.readFileSync(f, 'utf8'));
    await pg.waitForTimeout(50); await wait(); await pg.evaluate(() => nazori.finish());
    out.svg.push({ layers: await pg.evaluate(() => nazori.layers()), palette: await pg.evaluate(() => nazori.state.palette) });
  }
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
