// Builds designs/wireframe/jackfield-wireframe.html from the finalized canvas boards.
// usage: node designs/wireframe/build.mjs
// Each board in designs/final/light that src/views.js names is copied in as data (its template,
// its script and its stylesheet, minus the font links), so every screen is the board itself.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const finalDir = path.join(here, '..', 'final', 'light');
const src = (f) => fs.readFileSync(path.join(here, 'src', f), 'utf8');

const views = src('views.js');
const replacedBlock = views.slice(views.indexOf('const REPLACED'));
const replaced = new Set([...replacedBlock.slice(0, replacedBlock.indexOf('};')).matchAll(/'([A-Z]+-?\d+P?)':/g)].map((m) => m[1]));
const wanted = [...new Set([...views.slice(0, views.indexOf('const REPLACED')).matchAll(/'((?:A|ATA-|TA-)\d\dP?)'/g)].map((m) => m[1]))].sort();
const files = fs.readdirSync(finalDir);

const boards = {};
for (const id of wanted) {
  if (replaced.has(id)) throw new Error(`views.js uses replaced board ${id}`);
  const f = files.find((x) => x.startsWith(id + '-') && x.endsWith('.dc.html') && !x.startsWith(id + 'P-'));
  if (!f) throw new Error(`no board file for ${id}`);
  const s = fs.readFileSync(path.join(finalDir, f), 'utf8');
  const script = s.match(/<script type="text\/x-dc" data-dc-script data-props='([^']*)'>([\s\S]*?)<\/script>/);
  if (!script) throw new Error(`${f}: no board script`);
  const props = JSON.parse(script[1]);
  let body = s.slice(s.indexOf('<x-dc>') + 6, s.indexOf('</x-dc>'));
  const helmet = body.match(/<helmet>([\s\S]*?)<\/helmet>/)[1];
  body = body.replace(/<helmet>[\s\S]*?<\/helmet>/, '');
  const css = [...helmet.matchAll(/<style[^>]*>([\s\S]*?)<\/style>/g)].map((m) => m[1]).join('\n');
  const title = (s.match(/<title>([^<]*)<\/title>/) || [, id])[1];
  boards[id] = { file: f, title, w: props.$preview.width, h: props.$preview.height, css, tpl: body.trim(), js: script[2] };
}

const json = JSON.stringify(boards).replace(/</g, '\\u003c');
const runtime = src('runtime.js');
if (/<\/script/i.test(runtime)) throw new Error('runtime.js must not contain a closing script tag');
let out = src('shell.html');
const put = (key, val) => { if (!out.includes(key)) throw new Error('missing ' + key); out = out.split(key).join(val); };
put('/*@BOARDS*/', json);
put('/*@RUNTIME*/', runtime);
put('/*@LOFI*/', src('lofi.css'));
put('/*@OVERLAY*/', src('overlay.css'));
put('/*@VIEWS*/', views);
put('/*@APP*/', src('app.js'));
const dest = path.join(here, 'jackfield-wireframe.html');
fs.writeFileSync(dest, out);
console.log(`wrote ${path.relative(process.cwd(), dest)}: ${wanted.length} boards, ${(out.length / 1024).toFixed(0)} KB`);
