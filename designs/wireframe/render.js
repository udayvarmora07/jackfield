// Minimal static renderer for .dc.html artboards (sc-if, sc-for, holes) -> plain HTML, for screenshots.
// usage: node render.js <file> <state|-|{json props}> <dark 0|1> <out.html>
const fs = require('fs');
const [file, stateArg, darkArg, out] = process.argv.slice(2);
const src = fs.readFileSync(file, 'utf8');
const m = src.match(/<script type="text\/x-dc" data-dc-script data-props='([^']*)'>([\s\S]*?)<\/script>/);
class DCLogic { constructor(p) { this.props = p; this.state = {}; } setState(o) { Object.assign(this.state, o); } }
const Component = new Function('DCLogic', m[2] + '\nreturn Component;')(DCLogic);
const P = { dark: darkArg === '1' }; if (stateArg.startsWith('{')) Object.assign(P, JSON.parse(stateArg)); else if (stateArg !== '-') P.state = stateArg;
const v = new Component(P).renderVals();
let body = src.slice(src.indexOf('<x-dc>') + 6, src.indexOf('</x-dc>'));
const helmet = body.match(/<helmet>([\s\S]*?)<\/helmet>/)[1];
body = body.replace(/<helmet>[\s\S]*?<\/helmet>/, '');
const toks = body.split(/(<sc-if\b[^>]*>|<\/sc-if>|<sc-for\b[^>]*>|<\/sc-for>)/);
let i = 0;
function parse(endTag) {
  const nodes = [];
  while (i < toks.length) {
    const t = toks[i++];
    if (t === endTag) return nodes;
    if (t.startsWith('<sc-if')) nodes.push({ k: 'if', cond: t.match(/value="\{\{\s*([^}]*?)\s*\}\}"/)[1], kids: parse('</sc-if>') });
    else if (t.startsWith('<sc-for')) { const mm = t.match(/list="\{\{\s*([^}]*?)\s*\}\}"\s+as="(\w+)"/); nodes.push({ k: 'for', list: mm[1], as: mm[2], kids: parse('</sc-for>') }); }
    else nodes.push({ k: 'text', t });
  }
  return nodes;
}
const tree = parse(null);
const get = (path, env) => { if (/^(true|false)$/.test(path)) return path === 'true'; if (/^-?\d/.test(path)) return +path; const ps = path.split('.'); let c = ps[0] in env ? env[ps[0]] : v[ps[0]]; for (const p of ps.slice(1)) c = c == null ? c : c[p]; return c; };
const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const BOOL = new Set(['checked', 'disabled', 'selected', 'open', 'hidden']);
function fill(t, env) {
  // attributes holding a whole hole
  t = t.replace(/\s(on[A-Z]\w*)="\{\{[^}]*\}\}"/g, '');
  t = t.replace(/\s([\w-]+)="\{\{\s*([^}]*?)\s*\}\}"/g, (all, a, p) => {
    const val = get(p, env);
    if (BOOL.has(a)) return val ? ` ${a}` : '';
    if (a === 'class') a = 'class';
    return ` ${a}="${esc(val)}"`;
  });
  return t.replace(/\{\{\s*([^}]*?)\s*\}\}/g, (all, p) => esc(get(p, env)));
}
function render(nodes, env) {
  return nodes.map(n => {
    if (n.k === 'text') return fill(n.t, env);
    if (n.k === 'if') return get(n.cond, env) ? render(n.kids, env) : '';
    const list = get(n.list, env) || [];
    return list.map((it, ix) => render(n.kids, Object.assign({}, env, { [n.as]: it, $index: ix }))).join('');
  }).join('');
}
const html = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">${helmet}</head><body>${render(tree, {})}</body></html>`;
fs.writeFileSync(out, html);
