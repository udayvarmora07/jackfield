// Checks one .dc.html artboard: logic runs for every `state`, every hole resolves,
// every handler runs without throwing, and re-rendering after it still resolves.
const fs = require('fs');
const file = process.argv[2];
const src = fs.readFileSync(file, 'utf8');
const m = src.match(/<script type="text\/x-dc" data-dc-script data-props='([^']*)'>([\s\S]*?)<\/script>/);
if (!m) { console.log(file + ': NO SCRIPT'); process.exit(1); }
const props = JSON.parse(m[1].replace(/&#39;/g, "'").replace(/&amp;/g, '&'));
const markup = src.slice(src.indexOf('<x-dc>'), src.indexOf('</x-dc>'));
class DCLogic { constructor(p) { this.props = p; this.state = {}; } setState(o) { this.state = Object.assign({}, this.state, typeof o === 'function' ? o(this.state) : o); } forceUpdate() {} }
const Component = new Function('DCLogic', m[2] + '\nreturn Component;')(DCLogic);
const errs = [];
// tokens: sc-for open/close and holes, in order
const tokRe = /<sc-for\s+list="\{\{\s*([\w$.]+)\s*\}\}"\s+as="(\w+)"|<\/sc-for>|\{\{\s*([^}]*?)\s*\}\}/g;
const EMPTY = Symbol('empty');
function resolve(path, env, v) {
  const parts = path.split('.');
  if (env[parts[0]] === EMPTY) return { val: [], skip: true };
  let cur = parts[0] in env ? env[parts[0]] : (parts[0] === '$index' ? 0 : v[parts[0]]);
  if (cur === undefined && !(parts[0] in env) && !(parts[0] in v)) return { missing: parts[0] };
  for (const p of parts.slice(1)) { if (cur == null) return { missing: path }; cur = cur[p]; }
  return { val: cur };
}
function checkRender(v, label) {
  const stack = []; let env = {};
  let t; tokRe.lastIndex = 0;
  while ((t = tokRe.exec(markup))) {
    if (t[1]) {
      const r = resolve(t[1], env, v);
      if (r.missing) errs.push(`${label}: list ${t[1]} missing`);
      else if (!r.skip && !Array.isArray(r.val)) errs.push(`${label}: list ${t[1]} not an array`);
      stack.push(env); env = Object.assign({}, env);
      env[t[2]] = r.val && r.val.length ? r.val[0] : undefined;
      if (env[t[2]] === undefined) env[t[2]] = EMPTY;
    } else if (t[0] === '</sc-for>') { env = stack.pop() || {}; }
    else {
      const h = t[3];
      if (/^(true|false|null|-?\d+(\.\d+)?|'[^']*')$/.test(h)) continue;
      if (!/^[\w$]+(\.[\w$]+)*$/.test(h)) { errs.push(`${label}: hole is an expression: ${h}`); continue; }
      const r = resolve(h, env, v);
      if (r.missing) errs.push(`${label}: hole ${h} undefined`);
      else if (r.val === undefined) errs.push(`${label}: hole ${h} is undefined`);
    }
  }
  if (stack.length) errs.push(label + ': unbalanced sc-for');
}
const states = props.state ? props.state.options : [undefined];
for (const darkv of [false, true]) for (const s of states) {
  const P = { dark: darkv }; if (s !== undefined) P.state = s;
  let c; try { c = new Component(P); } catch (e) { errs.push(`ctor ${s}: ${e.message}`); continue; }
  let v; try { v = c.renderVals(); } catch (e) { errs.push(`render ${s}: ${e.message}`); continue; }
  checkRender(v, `[${s}]`);
  // fire every top-level handler and every handler on the first item of each list
  const fns = [];
  for (const [k, val] of Object.entries(v)) {
    if (typeof val === 'function') fns.push([k, val]);
    if (Array.isArray(val)) val.forEach((it, i) => { if (it && typeof it === 'object') for (const [k2, f2] of Object.entries(it)) if (typeof f2 === 'function') fns.push([`${k}[${i}].${k2}`, f2]); });
  }
  for (const [k] of fns) {
    const c2 = new Component(P); const v0 = c2.renderVals();
    const f = k.includes('[') ? (() => { const mm = k.match(/^(\w+)\[(\d+)\]\.(\w+)$/); return v0[mm[1]][+mm[2]][mm[3]]; })() : v0[k];
    try { f({ target: { value: 'api-endpoint', checked: true }, preventDefault() {} }); const v2 = c2.renderVals(); checkRender(v2, `[${s}] after ${k}`); }
    catch (e) { errs.push(`[${s}] handler ${k}: ${e.message}`); }
  }
}
// structure: balanced sc-if
const opens = (markup.match(/<sc-if\b/g) || []).length, closes = (markup.match(/<\/sc-if>/g) || []).length;
if (opens !== closes) errs.push(`sc-if ${opens} open vs ${closes} close`);
const uniq = [...new Set(errs)];
console.log(file.split('/').pop() + ': ' + (uniq.length ? uniq.length + ' problem(s)\n  ' + uniq.slice(0, 25).join('\n  ') : 'ok'));
process.exit(uniq.length ? 1 : 0);
