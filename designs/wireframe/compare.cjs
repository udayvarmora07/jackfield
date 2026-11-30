// Side-by-side check: each wireframe screen against its board (developer-only; Playwright + Chrome).
// usage: node designs/wireframe/compare.cjs [--shots DIR]
// For every desktop view and state, the board is rendered statically by the generator's own
// renderer (designs/generator-round-7/render.js) at the same frame size as the wireframe shows it,
// and every element's box, computed colours, borders, shadows and fonts, and the page text are
// compared with the live wireframe frame (in its default, full-colour mode).
// With --shots, it also writes board.png / wire.png pairs for looking at by eye.
const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');
const { execFileSync } = require('node:child_process');
const { chromium } = require(process.env.PLAYWRIGHT || 'playwright');
const here = __dirname;
const page = 'file://' + path.join(here, 'jackfield-wireframe.html');
const render = path.join(here, '..', 'generator-round-7', 'render.js');
const finalDir = path.join(here, '..', 'final', 'light');
const shots = process.argv.includes('--shots') ? process.argv[process.argv.indexOf('--shots') + 1] : null;
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'wf-compare-'));

// what both sides report: element boxes in document order, and the visible text
const SNAP = () => {
  // spinners rotate; a rotated box measures larger, so freeze motion on both sides first
  const st = document.createElement('style'); st.textContent = ':not(#_),:not(#_)::before,:not(#_)::after{animation:none!important}'; document.head.appendChild(st);
  const out = [];
  for (const el of document.body.querySelectorAll('*')) {
    // the logo's inner shapes are hidden on purpose (a hatched box stands in for the logo)
    if (el.closest('.wf-pin') || /^(SCRIPT|STYLE|LINK)$/.test(el.tagName) || (el.closest('svg.jf-logo') && !el.matches('svg.jf-logo'))) continue;
    const r = el.getBoundingClientRect(), c = getComputedStyle(el);
    out.push([el.tagName, Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height),
      [c.color, c.backgroundColor, c.backgroundImage, c.borderTopColor, c.borderTopWidth, c.borderRadius, c.boxShadow, c.fontFamily, c.fontSize, c.fontWeight, c.opacity].join('|')]);
  }
  const text = document.body.innerText.replace(/\s+/g, ' ').trim();
  st.remove();
  return { out, text };
};
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME || '/usr/bin/google-chrome', args: ['--headless=new'] });
  const wp = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await wp.goto(page);
  await wp.waitForFunction(() => window.__wf && __wf.S.live !== null);
  const views = await wp.evaluate(() => __wf.VIEWS.map((v) => ({ id: v.id, states: v.states.map((s) => ({ label: s.label, board: s.board, props: s.props })) })));
  const sp = await browser.newPage();
  let n = 0, same = 0; const diffs = [];
  for (const v of views) {
    for (let i = 0; i < v.states.length; i++) {
      const s = v.states[i];
      if (s.props.step === 'play') continue; // A16 "play" animates on a timer: compared through its fixed steps
      await wp.evaluate(([id, i]) => __wf.go(id, i), [v.id, i]);
      await wp.waitForFunction(() => __wf.S.live !== null);
      const size = await wp.evaluate(() => { const f = document.querySelector('#frame iframe'); return { w: parseInt(f.style.width, 10), h: parseInt(f.style.height, 10) }; });
      const frame = wp.frames().find((f) => f !== wp.mainFrame());
      await frame.evaluate(() => document.fonts.ready);
      await wp.evaluate(() => __wf.post({ dc: 'pins', list: [] }));
      await wp.waitForTimeout(150);
      const W = await frame.evaluate(SNAP);
      const file = fs.readdirSync(finalDir).find((f) => f.startsWith(s.board + '-'));
      const out = path.join(tmp, `${v.id}-${i}.html`);
      execFileSync(process.execPath, [render, path.join(finalDir, file), JSON.stringify(s.props), '0', out]);
      await sp.setViewportSize({ width: size.w, height: size.h });
      await sp.goto('file://' + out);
      await sp.evaluate(() => document.fonts.ready);
      await sp.waitForTimeout(100);
      const B = await sp.evaluate(SNAP);
      n++;
      let bad = 0, first = null, styleBad = 0, firstStyle = null;
      const len = Math.max(B.out.length, W.out.length);
      for (let k = 0; k < len; k++) {
        const a = B.out[k], b = W.out[k];
        if (!a || !b || a[0] !== b[0] || a.slice(1, 5).some((x, j) => Math.abs(x - b[j + 1]) > 1)) { bad++; if (!first) first = { k, board: a, wire: b }; }
        else if (a[5] !== b[5]) { styleBad++; if (!firstStyle) firstStyle = { k, tag: a[0], board: a[5], wire: b[5] }; }
      }
      const textSame = B.text === W.text;
      if (!bad && !styleBad && textSame) same++;
      else diffs.push({ view: v.id, state: s.label, board: s.board, elements: `${B.out.length}/${W.out.length}`, boxDiffs: bad, styleDiffs: styleBad, textSame, first, firstStyle });
      if (shots) {
        const tag = `${v.id}--${String(i).padStart(2, '0')}`;
        await sp.screenshot({ path: path.join(shots, `${tag}--board.png`) });
        await (await wp.$('#frame')).screenshot({ path: path.join(shots, `${tag}--wire.png`) });
      }
    }
  }
  await browser.close();
  fs.rmSync(tmp, { recursive: true, force: true });
  console.log(`${same} of ${n} states identical in every element's box (±1px), colours, borders, shadows and fonts, and in text.`);
  for (const d of diffs) console.log('DIFF', JSON.stringify(d));
  process.exit(diffs.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
