// Click-through check for the wireframe (developer-only; needs Playwright and Chrome).
// usage: node designs/wireframe/check.cjs [--shots DIR]
//   PLAYWRIGHT=/path/to/node_modules/playwright  CHROME=/usr/bin/google-chrome
// Visits every view and state (desktop and phone), every AI-off fallback and every tour step,
// and fails on a script error, a board link with no screen, a tour highlight that finds
// nothing, a note anchor that finds nothing, or sideways scrolling at 375px or 1440px.
const path = require('node:path');
const fs = require('node:fs');
const { chromium } = require(process.env.PLAYWRIGHT || 'playwright');
const page = 'file://' + path.join(__dirname, 'jackfield-wireframe.html');
const shots = process.argv.includes('--shots') ? process.argv[process.argv.indexOf('--shots') + 1] : null;
const problems = [];
const bad = (m) => { problems.push(m); console.log('FAIL ' + m); };

async function settle(p) {
  await p.waitForFunction(() => window.__wf && __wf.S.live !== null, null, { timeout: 8000 });
  await p.waitForTimeout(120);
}
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME || '/usr/bin/google-chrome', args: ['--headless=new'] });
  for (const width of [1440, 375]) {
    const p = await browser.newPage({ viewport: { width, height: 900 } });
    p.on('pageerror', (e) => bad(`${width}px page error: ${e.message}`));
    p.on('console', (m) => { if (m.type() === 'error' && !/fonts\.(googleapis|gstatic)/.test(m.text())) bad(`${width}px console: ${m.text()}`); });
    await p.goto(page);
    await settle(p);
    if (width === 1440) {
      await p.emulateMedia({ colorScheme: 'light' });
      await p.evaluate(() => __wf.go('skill', __wf.VIEWS.find((v) => v.id === 'skill').states.findIndex((s) => s.label === 'page'))); await settle(p);
      await p.frameLocator('#frame iframe').getByRole('button', { name: 'Shorten with AI' }).first().click();
      await p.waitForFunction(() => __wf.S.live.st === 'shorten · check');
      const board = () => p.frameLocator('#frame iframe').locator('.sm-root');
      const gen = await p.evaluate(() => __wf.S.gen);
      await p.emulateMedia({ colorScheme: 'dark' });
      await board().evaluate((el) => new Promise((resolve, reject) => {
        const end = Date.now() + 3000;
        const check = () => el.classList.contains('dark') ? resolve() : Date.now() > end ? reject(new Error('board stayed light')) : setTimeout(check, 25);
        check();
      }));
      if (await p.evaluate(() => __wf.S.gen) !== gen) bad('system theme change reloaded the board');
      if (await p.evaluate(() => __wf.S.live.st) !== 'shorten · check') bad('system theme change lost the open panel');
      await p.emulateMedia({ colorScheme: 'light' });
      await board().evaluate((el) => new Promise((resolve, reject) => {
        const end = Date.now() + 3000;
        const check = () => el.classList.contains('light') ? resolve() : Date.now() > end ? reject(new Error('board stayed dark')) : setTimeout(check, 25);
        check();
      }));
    }
    const views = await p.evaluate(() => __wf.VIEWS.map((v) => ({ id: v.id, n: v.states.length, notes: v.notes.filter((x) => x[1]).length })));
    let visits = 0;
    for (const phone of width === 1440 ? [false, true] : [true]) {
      await p.evaluate((ph) => __wf.setW(ph), phone);
      for (const v of views) {
        for (let i = 0; i < v.n; i++) {
          await p.evaluate(([id, i]) => { __wf.pinMiss = []; __wf.go(id, i); }, [v.id, i]);
          await settle(p);
          visits++;
          const r = await p.evaluate(() => ({ live: __wf.S.live, FILE: __wf.FILE, side: document.documentElement.scrollWidth > innerWidth + 1, miss: __wf.pinMiss }));
          const tag = `${width}px ${phone ? 'phone' : 'desktop'} ${v.id}#${i}`;
          for (const l of r.live.links || []) {
            const rep = await p.evaluate((l) => (typeof REPLACED !== 'undefined' && REPLACED[l]) || l, l);
            if (!r.FILE[rep]) bad(`${tag}: link to ${l} has no screen`);
          }
          if (r.side) bad(`${tag}: page scrolls sideways`);
          if (!phone && i === 0 && r.miss && r.miss.length) bad(`${tag}: note anchors not found: ${r.miss.join(' | ')}`);
          if (shots && width === 1440 && !phone) {
            const sid = await p.evaluate(() => { const c = __wf.VIEWS.find((x) => x.id === __wf.S.view).states[__wf.S.idx]; return c.board + ' ' + c.label; });
            const el = await p.$('#frame');
            await el.screenshot({ path: path.join(shots, `${v.id}--${String(i).padStart(2, '0')}--${sid.replace(/[^\w-]+/g, '_')}.png`) });
          }
        }
      }
    }
    // AI off: no view may land on an AI state
    await p.evaluate(() => { __wf.setW(false); __wf.setAi(false); });
    for (const v of views) {
      await p.evaluate((id) => __wf.go(id), v.id);
      const s = await p.evaluate(() => { const v = __wf.VIEWS.find((x) => x.id === __wf.S.view); return __wf.S.idx < 0 ? 'hidden' : v.states[__wf.S.idx].flag; });
      if (s === 'ai') bad(`${width}px AI off: ${v.id} shows an AI state`);
      if (s !== 'hidden') await settle(p);
      visits++;
    }
    await p.evaluate(() => __wf.setAi(true));
    // real clicks inside boards: a button steps the AI panel, a link opens a dialog, the top nav moves
    if (width === 1440) {
      const frame = async () => (await p.$('#frame iframe')).contentFrame();
      const idx = (v, label) => p.evaluate(([v, l]) => __wf.VIEWS.find((x) => x.id === v).states.findIndex((s) => s.label === l), [v, label]);
      await p.evaluate(async (i) => __wf.go('skill', i), await idx('skill', 'page')); await settle(p);
      await (await frame()).getByRole('button', { name: 'Shorten with AI' }).first().click();
      await p.waitForTimeout(200);
      const st = await p.evaluate(() => [__wf.S.live.st, document.querySelector('#notes [aria-pressed="true"]')?.textContent]);
      if (st[0] !== 'shorten · check' || !/shorten · check/.test(st[1] || '')) bad(`click: Shorten with AI gave ${JSON.stringify(st)}`);
      await (await frame()).getByRole('button', { name: /^Send/ }).first().click();
      await p.waitForTimeout(200);
      if (!/^shorten · (sending|result)$/.test(await p.evaluate(() => __wf.S.live.st))) bad('click: Send did not move the panel on');
      await p.evaluate(() => __wf.go('skill', 0)); await settle(p);
      await (await frame()).evaluate(() => document.querySelector('a[href^="TA-26-"]').click());
      await p.waitForTimeout(300);
      if (await p.evaluate(() => __wf.S.view) !== 'dlg-add') bad('click: Add to agent link did not open the dialog');
      await p.evaluate(() => __wf.go('skills', 0)); await settle(p);
      await (await frame()).getByRole('link', { name: 'Advanced', exact: true }).first().click();
      await p.waitForTimeout(300);
      if (await p.evaluate(() => __wf.S.view) !== 'advanced') bad('click: top nav Advanced did not move');
      visits += 4;
      // AI-only dialog: switching AI off then on again returns to a real state, not the "hidden" card
      await p.evaluate(() => __wf.go('dlg-edit-ai', 3)); await settle(p);
      await p.click('#opt-ai'); await p.waitForTimeout(150);
      await p.click('#opt-ai'); await settle(p);
      if (await p.evaluate(() => __wf.S.idx) !== 3) bad('AI off then on: Edit with AI did not come back to its state');
      // Lo-fi switch: greyscale frame on, then back to the canvas's own look
      await p.click('#opt-lofi'); await settle(p);
      if (!(await p.evaluate(() => document.querySelector('#frame iframe').classList.contains('lofi')))) bad('Lo-fi switch did not apply');
      await p.click('#opt-lofi'); await settle(p);
      if (await p.evaluate(() => document.querySelector('#frame iframe').classList.contains('lofi'))) bad('Lo-fi switch did not turn off');
      // a checkbox the board doesn't bind keeps the user's tick across a re-render
      await p.evaluate(() => __wf.go('new-skill', __wf.VIEWS.find((v) => v.id === 'new-skill').states.findIndex((s) => s.label === 'write'))); await settle(p);
      const fr = await frame();
      const n = await fr.evaluate(() => { const L = [...document.querySelectorAll('input[type=checkbox]')]; const i = L.findIndex((x) => !x.hasAttribute('data-dc-checked') && !x.checked); if (i < 0) return -1; L[i].click(); window.__ck = i; return L[i].checked ? 1 : 0; });
      if (n !== 1) bad('no unbound checkbox found on New skill (write) to test');
      else {
        await fr.evaluate(() => window.__dcRerender());
        await p.waitForTimeout(100);
        const kept = await fr.evaluate(() => document.querySelectorAll('input[type=checkbox]')[window.__ck].checked);
        if (!kept) bad('a ticked checkbox the board does not bind was cleared by a re-render');
      }
      visits += 3;
    }
    // tours
    const tours = await p.evaluate(() => __wf.TOURS.map((t) => t.steps.map((s) => s[3])));
    for (let t = 0; t < tours.length; t++) {
      for (let s = 0; s < tours[t].length; s++) {
        await p.evaluate(() => { __wf.hlResults = []; });
        await p.evaluate(([t, s]) => __wf.tourGo(t, s), [t, s]);
        await settle(p);
        visits++;
        if (tours[t][s]) {
          await p.waitForFunction(() => __wf.hlResults.length > 0, null, { timeout: 4000 }).catch(() => {});
          const ok = await p.evaluate(() => __wf.hlResults.some((h) => h.ok && h.text));
          if (!ok) bad(`${width}px tour ${t + 1} step ${s + 1}: highlight “${tours[t][s]}” not found`);
        }
        const side = await p.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1);
        if (side) bad(`${width}px tour ${t + 1} step ${s + 1}: page scrolls sideways`);
      }
    }
    const errs = await p.evaluate(() => [__wf.errors, __wf.navMisses]);
    errs[0].forEach((e) => bad(`${width}px board error: ${e}`));
    errs[1].forEach((e) => bad(`${width}px link with no screen: ${e}`));
    console.log(`${width}px: ${visits} visits`);
    await p.close();
  }
  await browser.close();
  console.log(problems.length ? `${problems.length} problems` : 'all clear');
  process.exit(problems.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
