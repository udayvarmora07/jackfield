/* Jackfield wireframe: board runtime.
 * Runs one canvas board (.dc.html: a template with {{ holes }}, <sc-if>, <sc-for>, and a
 * `Component extends DCLogic` script) live inside its own iframe, so the board's own markup,
 * layout, media queries, fixed panels and click logic are what the wireframe shows.
 * It talks to the wireframe shell only through postMessage:
 *   out: {dc:'render', id, st, keys, links, sideways}  {dc:'nav', file}  {dc:'external', href}
 *        {dc:'error', msg}  {dc:'pinres', miss}  {dc:'hlres', text, ok}
 *   in:  {dc:'hl', text}  {dc:'pins', list:[[n, text]]}  {dc:'theme', dark}
 * Board text is data from this repository's design files; nothing here fetches anything. */
(function () {
  'use strict';
  const B = window.__BOARD;
  const post = (m) => { try { window.parent.postMessage(Object.assign({ wf: 1, id: B.id }, m), '*'); } catch (e) { /* no parent */ } };
  window.addEventListener('error', (e) => post({ dc: 'error', msg: String(e.message || e) }));

  let comp = null, queued = false, mounted = false, after = [], prevState = {};
  class DCLogic {
    constructor(p) { this.props = p || {}; this.state = {}; }
    setState(o, cb) {
      if (typeof o === 'function') o = o(this.state, this.props);
      if (!queued) prevState = Object.assign({}, this.state); // what componentDidUpdate compares against
      Object.assign(this.state, o || {});
      if (cb) after.push(cb);
      if (!queued) { queued = true; queueMicrotask(flush); }
    }
  }
  const Component = new Function('DCLogic', B.js + '\nreturn Component;')(DCLogic);

  /* ---- template -> tree (same grammar as designs/generator-round-7/render.js) */
  const toks = B.tpl.split(/(<sc-if\b[^>]*>|<\/sc-if>|<sc-for\b[^>]*>|<\/sc-for>)/);
  let ti = 0;
  function parse(endTag) {
    const nodes = [];
    while (ti < toks.length) {
      const t = toks[ti++];
      if (t === endTag) return nodes;
      if (t.startsWith('<sc-if')) nodes.push({ k: 'if', cond: t.match(/value="\{\{\s*([^}]*?)\s*\}\}"/)[1], kids: parse('</sc-if>') });
      else if (t.startsWith('<sc-for')) { const m = t.match(/list="\{\{\s*([^}]*?)\s*\}\}"\s+as="(\w+)"/); nodes.push({ k: 'for', list: m[1], as: m[2], kids: parse('</sc-for>') }); }
      else nodes.push({ k: 'text', t });
    }
    return nodes;
  }
  const tree = parse(null);

  let V = {}, H = [];
  const get = (path, env) => {
    if (/^(true|false)$/.test(path)) return path === 'true';
    if (/^-?\d/.test(path)) return +path;
    const ps = path.split('.');
    let c = ps[0] in env ? env[ps[0]] : V[ps[0]];
    for (const p of ps.slice(1)) c = c == null ? c : c[p];
    return c;
  };
  const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  const BOOL = new Set(['checked', 'disabled', 'selected', 'open', 'hidden', 'readonly', 'required', 'multiple']);
  function fill(t, env) {
    t = t.replace(/\s(on[A-Z]\w*)="\{\{\s*([^}]*?)\s*\}\}"/g, (all, a, p) => {
      const fn = get(p, env);
      if (typeof fn !== 'function') return '';
      H.push(fn);
      return ` data-dc-${a.slice(2).toLowerCase()}="${H.length - 1}"`;
    });
    t = t.replace(/\s([\w-]+)="\{\{\s*([^}]*?)\s*\}\}"/g, (all, a, p) => {
      const val = get(p, env);
      // a checked/selected hole is marked so the morph syncs that property only where the board drives it
      if (a === 'checked' || a === 'selected') return `${val ? ` ${a}` : ''} data-dc-${a}`;
      if (BOOL.has(a)) return val ? ` ${a}` : '';
      if (val === undefined || val === null) return '';
      return ` ${a}="${esc(val)}"`;
    });
    return t.replace(/\{\{\s*([^}]*?)\s*\}\}/g, (all, p) => esc(get(p, env)));
  }
  function emit(nodes, env) {
    let out = '';
    for (const n of nodes) {
      if (n.k === 'text') out += fill(n.t, env);
      else if (n.k === 'if') { if (get(n.cond, env)) out += emit(n.kids, env); }
      else (get(n.list, env) || []).forEach((it, ix) => { out += emit(n.kids, Object.assign({}, env, { [n.as]: it, $index: ix })); });
    }
    return out;
  }

  /* ---- keep the live DOM (focus, caret, scroll) by morphing instead of replacing */
  function syncAttrs(a, b) {
    for (const at of Array.from(a.attributes)) if (!b.hasAttribute(at.name)) a.removeAttribute(at.name);
    for (const at of Array.from(b.attributes)) if (a.getAttribute(at.name) !== at.value) a.setAttribute(at.name, at.value);
    const tag = a.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') {
      if (b.hasAttribute('value') && a.value !== b.getAttribute('value')) a.value = b.getAttribute('value');
      if (tag === 'TEXTAREA' && a.value !== b.value && document.activeElement !== a) a.value = b.value;
      if (tag === 'INPUT' && b.hasAttribute('data-dc-checked')) a.checked = b.hasAttribute('checked');
    }
    if (tag === 'OPTION' && b.hasAttribute('data-dc-selected')) a.selected = b.hasAttribute('selected');
    if (tag === 'DETAILS') a.open = b.hasAttribute('open');
  }
  const same = (a, b) => a.nodeType === b.nodeType && (a.nodeType !== 1 || (a.tagName === b.tagName && (a.id || '') === (b.id || '')));
  function morphKids(from, to) {
    let f = from.firstChild, t = to.firstChild;
    while (t) {
      const tn = t.nextSibling;
      if (f && same(f, t)) {
        if (f.nodeType === 1) { syncAttrs(f, t); if (f.tagName !== 'TEXTAREA' || document.activeElement !== f) morphKids(f, t); }
        else if (f.nodeValue !== t.nodeValue) f.nodeValue = t.nodeValue;
        f = f.nextSibling;
      } else if (f) { from.replaceChild(t, f); f = t.nextSibling; }
      else from.appendChild(t);
      t = tn;
    }
    while (f) { const n = f.nextSibling; from.removeChild(f); f = n; }
  }

  function render() {
    V = comp.renderVals() || {}; H = [];
    const tpl = document.createElement('template');
    tpl.innerHTML = emit(tree, {});
    morphKids(document.body, tpl.content);
  }
  function report() {
    const keys = {};
    for (const [k, v] of Object.entries(comp.state || {})) if (v === null || ['string', 'number', 'boolean'].includes(typeof v)) keys[k] = v;
    const links = [...new Set(Array.from(document.querySelectorAll('a[href]'), (a) => a.getAttribute('href')).filter((h) => /\.dc\.html/.test(h)).map((h) => (h.match(/((?:ATA-|TA-|A)\d\dP?)-/) || [, h])[1]))];
    post({ dc: 'render', st: typeof comp.state.st === 'string' ? comp.state.st : null, keys, links, sideways: document.documentElement.scrollWidth > window.innerWidth + 1 });
    pinsDraw();
  }
  function flush() {
    queued = false;
    try {
      const prev = comp.props;
      render();
      if (mounted && comp.componentDidUpdate) comp.componentDidUpdate(prev, prevState);
      const cbs = after; after = [];
      cbs.forEach((f) => f());
      report();
    } catch (e) { post({ dc: 'error', msg: String(e && e.stack || e) }); }
  }

  /* ---- events, with React-style bubbling through every handler on the path */
  const TEXTY = (el) => el.tagName === 'TEXTAREA' || (el.tagName === 'INPUT' && !/^(checkbox|radio|file|button|submit|reset)$/.test(el.type));
  function wrap(ev, el) {
    const w = {
      type: ev.type, target: ev.target, currentTarget: el, nativeEvent: ev, relatedTarget: ev.relatedTarget,
      key: ev.key, code: ev.code, shiftKey: ev.shiftKey, ctrlKey: ev.ctrlKey, metaKey: ev.metaKey, altKey: ev.altKey,
      defaultPrevented: false, _stop: false,
      preventDefault() { ev.preventDefault(); w.defaultPrevented = true; },
      stopPropagation() { w._stop = true; ev.stopPropagation(); },
      persist() {}
    };
    return w;
  }
  function fire(ev, name, test) {
    let el = ev.target && ev.target.nodeType === 1 ? ev.target : ev.target && ev.target.parentElement;
    let w = null;
    for (; el && el !== document.documentElement; el = el.parentElement) {
      const id = el.getAttribute && el.getAttribute('data-dc-' + name);
      if (id === null || (test && !test(el))) continue;
      w = w || wrap(ev, el); w.currentTarget = el;
      try { const fn = H[+id]; if (fn) fn(w); } catch (e) { post({ dc: 'error', msg: String(e && e.stack || e) }); }
      if (w._stop) break;
    }
  }
  document.addEventListener('click', (ev) => {
    fire(ev, 'click');
    const a = ev.target.closest && ev.target.closest('a[href]');
    if (!a) return;
    const handled = ev.defaultPrevented;
    ev.preventDefault(); // never navigate the board's own frame away
    if (handled) return;
    const href = a.getAttribute('href');
    const m = href.match(/((?:ATA-|TA-|A)\d\dP?)-[^/#]*\.dc\.html/);
    if (m) { post({ dc: 'nav', file: m[1] }); return; }
    if (/^(https?:|mailto:)/.test(href)) post({ dc: 'external', href });
  });
  document.addEventListener('input', (ev) => { fire(ev, 'input'); if (TEXTY(ev.target)) fire(ev, 'change'); });
  document.addEventListener('change', (ev) => { if (!TEXTY(ev.target)) fire(ev, 'change'); });
  document.addEventListener('keydown', (ev) => fire(ev, 'keydown'));
  document.addEventListener('focusin', (ev) => fire(ev, 'focus'));
  document.addEventListener('focusout', (ev) => fire(ev, 'blur'));
  document.addEventListener('mouseover', (ev) => fire(ev, 'mouseenter', (el) => !(ev.relatedTarget && el.contains(ev.relatedTarget))));
  document.addEventListener('mouseout', (ev) => fire(ev, 'mouseleave', (el) => !(ev.relatedTarget && el.contains(ev.relatedTarget))));
  document.addEventListener('submit', (ev) => ev.preventDefault());

  /* ---- shell overlays: tour highlight and numbered note pins, found by visible text */
  let PINS = [], HL = '';
  function findText(text) {
    if (!text) return null;
    const want = text.toLowerCase();
    const cands = document.body.querySelectorAll('button, a, h1, h2, h3, h4, label, summary, th, strong, b, [role="dialog"], [role="status"], section, aside, li, p, span, td, div');
    let exact = null, best = null;
    for (const el of cands) {
      if (el.closest('.wf-pin') || !el.getClientRects().length) continue;
      const t = (el.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase().replace(/^\d+(?=[^\d\s·.,])/, ''); // a step number drawn aria-hidden before a heading
      if (t === want) { if (!exact || exact.contains(el)) exact = el; continue; }
      if (!t.startsWith(want)) continue;
      if (!best || best.contains(el)) best = el; // deepest match
    }
    return exact || best;
  }
  function pinsDraw() {
    document.querySelectorAll('.wf-pin').forEach((p) => p.remove());
    document.querySelectorAll('.wf-hl').forEach((p) => p.classList.remove('wf-hl'));
    const miss = [];
    for (const [n, text] of PINS) {
      const el = findText(text); if (!el) { miss.push(text); continue; }
      const pin = document.createElement('span'); pin.className = 'wf-pin'; pin.textContent = n; pin.setAttribute('aria-hidden', 'true');
      const r = el.getBoundingClientRect();
      pin.style.left = Math.max(2, r.left + window.scrollX - 10) + 'px'; pin.style.top = Math.max(2, r.top + window.scrollY - 10) + 'px';
      document.body.appendChild(pin);
    }
    if (PINS.length) post({ dc: 'pinres', miss });
    const h = findText(HL);
    if (h) { h.classList.add('wf-hl'); return true; }
    return !HL;
  }
  window.addEventListener('message', (e) => {
    const d = e.data || {};
    if (!d.wf || e.source !== window.parent) return;
    if (d.dc === 'theme' && comp && typeof d.dark === 'boolean') {
      comp.props = Object.assign({}, comp.props, { dark: d.dark });
      comp.setState({});
    }
    if (d.dc === 'pins') { PINS = d.list || []; pinsDraw(); }
    if (d.dc === 'hl') {
      HL = d.text || '';
      const ok = pinsDraw();
      const h = document.querySelector('.wf-hl');
      if (h) reveal(h);
      post({ dc: 'hlres', text: HL, ok });
    }
  });
  window.addEventListener('resize', () => { if (comp) pinsDraw(); });
  /* scroll an element into view inside this frame only (scrollIntoView would also scroll the shell) */
  function reveal(el) {
    for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
      const cs = getComputedStyle(p);
      if (/(auto|scroll)/.test(cs.overflowY) && p.scrollHeight > p.clientHeight) {
        const r = el.getBoundingClientRect(), pr = p.getBoundingClientRect();
        p.scrollTop += r.top - pr.top - p.clientHeight / 2 + r.height / 2;
      }
    }
    const r = el.getBoundingClientRect();
    window.scrollBy(0, r.top - window.innerHeight / 2 + r.height / 2);
  }

  /* ---- mount */
  try {
    comp = new Component(B.props);
    render();
    mounted = true;
    if (comp.componentDidMount) comp.componentDidMount();
    report();
    window.__dcRerender = () => comp.setState({}); // used by check.cjs only
  } catch (e) { post({ dc: 'error', msg: String(e && e.stack || e) }); }
})();
