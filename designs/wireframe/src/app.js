/* Jackfield wireframe: the shell. Picks a view and state, runs its board in an iframe
 * (see runtime.js), and keeps the site map, notes, state chips, AI switch, width and tours. */
const BOARDS = JSON.parse(document.getElementById('boards').textContent);
const RUNTIME = document.getElementById('runtime').textContent;
const LOFI = document.getElementById('lofi').textContent;
const OVERLAY = document.getElementById('overlay').textContent;
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const VIEW = Object.fromEntries(VIEWS.map((v) => [v.id, v]));
const S = { view: 'skills', idx: 0, prevIdx: 0, ai: true, pins: true, lofi: false, phone: false, fit: true, live: null, gen: 0, hl: '', map: true };
window.__wf = { errors: [], navMisses: [], hlResults: [], pinMiss: [], S, VIEWS, TOURS, BOARDS, FILE: null };

/* board file id -> [view, state index]: the first state drawn from that board */
const FILE = {};
for (const v of VIEWS) v.states.forEach((s, i) => { if (!FILE[s.board]) FILE[s.board] = [v.id, i]; });
for (const v of VIEWS) if (v.phone && !FILE[v.phone.board]) FILE[v.phone.board] = [v.id, 0];
__wf.FILE = FILE;

const isAi = (s) => !!s && s.flag === 'ai';
function okIdx(v, i) {
  if (S.ai || !isAi(v.states[i])) return i;
  const off = v.states.findIndex((s) => s.flag === 'off');
  if (off >= 0) return off;
  const plain = v.states.findIndex((s) => !isAi(s));
  return plain >= 0 ? plain : -1;
}
function defaultIdx(v) {
  if (S.ai) return 0;
  const off = v.states.findIndex((s) => s.flag === 'off');
  return off >= 0 ? off : okIdx(v, 0);
}
function stateIdx(v, label) { const i = v.states.findIndex((s) => s.label === label); if (i < 0) __wf.errors.push(`no state “${label}” in ${v.id}`); return i >= 0 ? i : 0; }

/* ---------------------------------------------------------------- the frame */
const stage = document.getElementById('stage'), frame = document.getElementById('frame');
let iframe = null;
function current() {
  const v = VIEW[S.view];
  const s = S.idx >= 0 ? v.states[S.idx] : null;
  if (!s) return { v, s: null };
  let board = s.board, props = Object.assign({}, s.props), W = BOARDS[board].w, H = BOARDS[board].h, phoneNote = '';
  if (S.phone) {
    if (v.phone) {
      board = v.phone.board; W = BOARDS[board].w; H = BOARDS[board].h;
      props = v.phone.prop && s.board === v.phone.from ? { [v.phone.prop]: s.props[v.phone.prop] } : {};
      if (!v.phone.prop) phoneNote = `Phone board ${board} has one state; it is shown for every state.`;
      else if (s.board !== v.phone.from) phoneNote = `Phone board ${board} has no “${s.label}” state; its default is shown.`;
    } else { W = 390; H = 844; phoneNote = 'No separate phone board: the desktop board at 390px, with its own narrow-width rules.'; }
  }
  if (document.documentElement.dataset.theme === 'dark' || (!document.documentElement.dataset.theme && matchMedia('(prefers-color-scheme: dark)').matches)) props.dark = true;
  return { v, s, board, props, W, H, phoneNote };
}
function srcdoc(board, props) {
  const b = BOARDS[board];
  const data = JSON.stringify({ id: board, tpl: b.tpl, js: b.js, props }).replace(/</g, '\\u003c');
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500;600&display=swap"><style>${b.css}</style>${S.lofi ? `<style>${LOFI}</style>` : ''}<style>${OVERLAY}</style></head><body></body><script>window.__BOARD=${data};<\/script><script>${RUNTIME.replace(/<\/script/gi, '<\\/script')}<\/script></html>`;
}
function layout() {
  if (!iframe) return;
  const W = +iframe.dataset.w, H = +iframe.dataset.h;
  const avail = Math.max(120, stage.clientWidth - 2);
  const k = S.fit ? Math.min(1, avail / W) : 1;
  const top = stage.getBoundingClientRect().top + window.scrollY;
  const room = Math.max(420, window.innerHeight - 40 - Math.min(top, 140));
  const h = Math.min(H, Math.round(room / k));
  iframe.style.width = W + 'px'; iframe.style.height = h + 'px'; iframe.style.transform = `scale(${k})`;
  frame.style.width = Math.floor(W * k) + 'px'; frame.style.height = Math.ceil(h * k) + 'px';
}
function mount() {
  const c = current();
  S.gen++; S.live = null;
  frame.innerHTML = '';
  iframe = null;
  if (!c.s) {
    frame.style.width = 'auto'; frame.style.height = 'auto';
    frame.innerHTML = `<div class="off"><b>${esc(c.v.t)} is an AI action</b>It is hidden while “AI actions” is off. Turn the switch on to see it.</div>`;
    return;
  }
  iframe = document.createElement('iframe');
  iframe.title = `${c.v.t}: board ${c.board}`;
  iframe.dataset.w = c.W; iframe.dataset.h = c.H; iframe.dataset.board = c.board; iframe.dataset.gen = S.gen;
  if (S.lofi) iframe.className = 'lofi';
  iframe.srcdoc = srcdoc(c.board, c.props);
  frame.appendChild(iframe);
  layout();
}
addEventListener('resize', layout);
if (window.matchMedia) {
  const themeMedia = matchMedia('(prefers-color-scheme: dark)');
  themeMedia.addEventListener('change', (event) => {
    if (!document.documentElement.dataset.theme) post({ dc: 'theme', dark: event.matches });
  });
}

/* ---------------------------------------------------------------- messages from the board */
addEventListener('message', (e) => {
  const d = e.data || {};
  if (!d.wf || !iframe || e.source !== iframe.contentWindow) return;
  if (d.dc === 'render') {
    const first = !S.live;
    S.live = d;
    if (first) {
      sendPins();
      if (!document.documentElement.dataset.theme && window.matchMedia) post({ dc: 'theme', dark: matchMedia('(prefers-color-scheme: dark)').matches });
      if (S.hl) post({ dc: 'hl', text: S.hl });
    }
    syncLive();
  } else if (d.dc === 'nav') {
    const id = REPLACED[d.file] || d.file;
    const t = FILE[id];
    if (!t) { __wf.navMisses.push(d.file); toast(`No screen in this wireframe for board ${d.file}.`); return; }
    TOUR.on = false; tourRender();
    go(t[0], t[1]);
  } else if (d.dc === 'error') { __wf.errors.push(`${d.id}: ${d.msg}`); console.error('[board ' + d.id + ']', d.msg); }
  else if (d.dc === 'external') toast('Links outside Jackfield aren’t followed in the wireframe.');
  else if (d.dc === 'hlres') __wf.hlResults.push({ view: S.view, text: d.text, ok: d.ok });
  else if (d.dc === 'pinres') __wf.pinMiss = d.miss;
});
function post(m) { if (iframe && iframe.contentWindow) iframe.contentWindow.postMessage(Object.assign({ wf: 1 }, m), '*'); }
function sendPins() {
  const v = VIEW[S.view];
  post({ dc: 'pins', list: S.pins ? v.notes.map((n, i) => [i + 1, n[1]]).filter((p) => p[1]) : [] });
}
/* the board moved itself to another of its states (a button inside it): light that chip */
function syncLive() {
  const v = VIEW[S.view], d = S.live; if (!d) return;
  const c = current(); if (!c.s) return;
  let live = S.idx;
  if (d.st && !S.phone) { const i = v.states.findIndex((s) => s.board === c.board && s.props.state === d.st); if (i >= 0) live = i; }
  document.querySelectorAll('#notes [data-state]').forEach((b) => b.setAttribute('aria-pressed', String(+b.dataset.state === live)));
  const ph = document.getElementById('phases'); if (ph) ph.outerHTML = phasesHtml(v, live);
}

/* ---------------------------------------------------------------- navigation */
function go(view, idx, keepHl) {
  const v = VIEW[view] || VIEW['skills'];
  S.view = v.id;
  S.idx = idx === undefined || idx < 0 || idx >= v.states.length ? defaultIdx(v) : okIdx(v, idx);
  if (!keepHl) S.hl = '';
  try { const h = `#${v.id}/${S.idx}`; if (location.hash !== h) history.replaceState(null, '', h); } catch (e) { /* sandboxed */ }
  mount(); renderMap(); renderNotes(); renderWhere();
  window.scrollTo({ top: 0 });
}
function fromHash() {
  const m = (location.hash || '').match(/^#([\w-]+)(?:\/(\d+))?/);
  if (m && VIEW[m[1]]) go(m[1], m[2] !== undefined ? Math.min(+m[2], VIEW[m[1]].states.length - 1) : undefined); else go('skills');
}

/* ---------------------------------------------------------------- site map, where, notes */
const GROUPS = ['Start', 'Everyday', 'Advanced', 'Settings', 'Dialogs'];
function renderMap() {
  const m = document.getElementById('map');
  const n = VIEWS.reduce((a, v) => a + v.states.length, 0);
  const boards = new Set(VIEWS.flatMap((v) => v.states.map((s) => s.board).concat(v.phone ? [v.phone.board] : [])));
  m.innerHTML = GROUPS.map((g) => `<h2>${g}</h2>` + VIEWS.filter((v) => v.g === g).map((v) => `<a href="#${v.id}" data-map="${v.id}" aria-current="${S.view === v.id}"${v.ai && !S.ai ? ' aria-disabled="true"' : ''}><span>${esc(v.t)}</span><span class="ref">${esc(v.refs.split(' ')[0])}</span></a>`).join('')).join('')
    + `<h2>AI side panel</h2>` + AI_ENTRIES.map(([t, view, label]) => `<a href="#${view}" data-map="${view}" data-st="${esc(label)}" aria-current="${S.view === view && VIEW[view].states[S.idx] && VIEW[view].states[S.idx].label === label}"${S.ai ? '' : ' aria-disabled="true"'}><span>${esc(t)}</span><span class="ref">${esc(VIEW[view].states[stateIdx(VIEW[view], label)].board)}</span></a>`).join('')
    + `<p class="count">${VIEWS.filter((v) => v.g !== 'Dialogs').length} screens, ${VIEWS.filter((v) => v.g === 'Dialogs').length} dialogs, ${AI_ENTRIES.length} AI actions; ${n} states from ${boards.size} boards.</p>`;
}
function renderWhere() {
  const c = current();
  const opts = GROUPS.map((g) => `<optgroup label="${g}">${VIEWS.filter((v) => v.g === g).map((v) => `<option value="${v.id}"${v.id === S.view ? ' selected' : ''}>${esc(v.t)}</option>`).join('')}</optgroup>`).join('');
  document.getElementById('where').innerHTML = `<b>${esc(c.v.t)}</b>${c.s ? `<span class="mono">${esc(c.board)} · ${esc(c.s.label)}${S.phone ? ' · phone' : ''}</span>` : ''}${c.phoneNote ? `<span>${esc(c.phoneNote)}</span>` : ''}<label class="sr" for="jump">Go to screen</label><select id="jump">${opts}</select>`;
}
function phasesHtml(v, live) {
  const s = v.states[live];
  if (!s || !/ · /.test(s.label) || /^(page|AI off)/.test(s.label)) return '<div id="phases"></div>';
  const act = s.label.split(' · ')[0];
  const list = v.states.map((x, i) => [x, i]).filter(([x]) => x.board === s.board && x.label.startsWith(act + ' · '));
  return `<div id="phases"><h3>AI panel step</h3><div class="chips">${list.map(([x, i]) => `<button type="button" data-state="${i}" aria-pressed="${i === live}">${esc(x.label.split(' · ')[1])}</button>`).join('')}<small>Same steps for every AI action: not connected, what will be sent, sending, result, error, over the limit. Escape closes the panel.</small></div></div>`;
}
function renderNotes() {
  const c = current(), v = c.v;
  const chips = v.states.map((s, i) => `<button type="button" data-state="${i}" aria-pressed="${i === S.idx}"${isAi(s) && !S.ai ? ' disabled' : ''} title="${esc(s.board)}">${esc(s.label)}${isAi(s) ? '<span class="tag">AI</span>' : ''}</button>`).join('');
  const by = [...new Set(v.states.map((s) => s.board))];
  document.getElementById('notes').innerHTML = `<h2>${esc(v.t)}</h2><p class="board">Canvas: ${esc(v.refs)}</p>
    <h3>States</h3><div class="chips">${chips}<small>${by.length > 1 ? `Boards: ${by.map(esc).join(', ')}. ` : ''}${S.ai ? '' : 'AI states are hidden while AI actions are off.'}</small></div>
    ${phasesHtml(v, S.idx)}
    <h3>Notes</h3><ol>${v.notes.map((n, i) => `<li><span class="pin" aria-hidden="true">${i + 1}</span><span>${esc(n[0])}</span></li>`).join('')}</ol>
    <h3>Data</h3><p class="hint" style="margin:0">${esc(v.data)}</p>`;
  syncLive();
}

/* ---------------------------------------------------------------- controls */
function toast(t) { const el = document.getElementById('toast'); el.textContent = t; el.hidden = false; clearTimeout(toast.tm); toast.tm = setTimeout(() => { el.hidden = true; }, 3500); }
function setAi(on) { S.ai = on; document.getElementById('opt-ai').checked = on; }
document.getElementById('opt-ai').addEventListener('change', (e) => {
  setAi(e.target.checked);
  if (!S.ai) S.prevIdx = S.idx; // remember the state to come back to when AI is switched on again
  go(S.view, S.ai && S.idx < 0 ? S.prevIdx : S.idx);
});
document.getElementById('opt-lofi').addEventListener('change', (e) => { S.lofi = e.target.checked; mount(); });
document.getElementById('opt-pins').addEventListener('change', (e) => { S.pins = e.target.checked; sendPins(); });
const wd = document.getElementById('w-desk'), wp = document.getElementById('w-phone');
function setW(p) { S.phone = p; wd.setAttribute('aria-pressed', String(!p)); wp.setAttribute('aria-pressed', String(p)); mount(); renderWhere(); }
wd.addEventListener('click', () => setW(false)); wp.addEventListener('click', () => setW(true));
const zf = document.getElementById('z-fit'), z1 = document.getElementById('z-100');
function setZ(f) { S.fit = f; zf.setAttribute('aria-pressed', String(f)); z1.setAttribute('aria-pressed', String(!f)); layout(); }
zf.addEventListener('click', () => setZ(true)); z1.addEventListener('click', () => setZ(false));
const mt = document.getElementById('map-toggle');
function setMap(on) { S.map = on; document.getElementById('grid').classList.toggle('nomap', !on); mt.setAttribute('aria-expanded', String(on)); layout(); }
mt.addEventListener('click', () => setMap(!S.map));
if (window.innerWidth < 1500 && window.innerWidth > 1100) setMap(false);
document.getElementById('map').addEventListener('click', (e) => {
  const a = e.target.closest('[data-map]'); if (!a) return;
  e.preventDefault();
  if (a.getAttribute('aria-disabled') === 'true') { toast('Turn “AI actions” on to see this.'); return; }
  TOUR.on = false; tourRender();
  const v = VIEW[a.dataset.map];
  go(v.id, a.dataset.st ? stateIdx(v, a.dataset.st) : undefined);
});
document.getElementById('where').addEventListener('change', (e) => { if (e.target.id === 'jump') { TOUR.on = false; tourRender(); go(e.target.value); const j = document.getElementById('jump'); if (j) j.focus(); } });
document.getElementById('notes').addEventListener('click', (e) => {
  const b = e.target.closest('[data-state]'); if (!b || b.disabled) return;
  go(S.view, +b.dataset.state);
});

/* ---------------------------------------------------------------- tours */
const TOUR = { on: false, i: 0, s: 0 };
function tourRender() {
  const el = document.getElementById('tour');
  if (!TOUR.on) { el.hidden = true; return; }
  const T = TOURS[TOUR.i], st = T.steps[TOUR.s];
  el.hidden = false;
  el.innerHTML = `<div class="t"><b>${esc(T.n)} · step ${TOUR.s + 1} of ${T.steps.length}</b>${esc(st[0])}</div><button type="button" data-tour="prev"${TOUR.s === 0 ? ' disabled' : ''}>Back</button>${TOUR.s < T.steps.length - 1 ? '<button type="button" class="go" data-tour="next">Next</button>' : '<button type="button" class="go" data-tour="end">Finish</button>'}<button type="button" data-tour="end" aria-label="End tour">×</button>`;
}
function tourGo(i, s) {
  TOUR.on = true; TOUR.i = i; TOUR.s = s;
  const [, view, label, hl, ai] = TOURS[i].steps[s];
  setAi(ai === undefined ? true : ai);
  S.hl = hl || '';
  go(view, stateIdx(VIEW[view], label), true);
  tourRender();
}
document.getElementById('tour').addEventListener('click', (e) => {
  const b = e.target.closest('[data-tour]'); if (!b) return;
  const k = b.dataset.tour;
  if (k === 'next') tourGo(TOUR.i, TOUR.s + 1); else if (k === 'prev') tourGo(TOUR.i, TOUR.s - 1);
  else { TOUR.on = false; S.hl = ''; post({ dc: 'hl', text: '' }); tourRender(); }
});
const tm = document.getElementById('tour-menu'), tob = document.getElementById('tour-open');
tm.innerHTML = TOURS.map((t, i) => `<button type="button" data-start="${i}"><b>${esc(t.n)}</b><small>${esc(t.d)} · ${t.steps.length} steps</small></button>`).join('');
tob.addEventListener('click', () => { tm.hidden = !tm.hidden; tob.setAttribute('aria-expanded', String(!tm.hidden)); });
tm.addEventListener('click', (e) => { const b = e.target.closest('[data-start]'); if (!b) return; tm.hidden = true; tob.setAttribute('aria-expanded', 'false'); tourGo(+b.dataset.start, 0); });
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !tm.hidden) { tm.hidden = true; tob.setAttribute('aria-expanded', 'false'); tob.focus(); } });
document.addEventListener('click', (e) => { if (!tm.hidden && !e.target.closest('.rel')) { tm.hidden = true; tob.setAttribute('aria-expanded', 'false'); } });

window.__wf.go = go; window.__wf.tourGo = tourGo; window.__wf.setAi = setAi; window.__wf.setW = setW; window.__wf.post = post;
addEventListener('hashchange', () => { const m = location.hash.match(/^#([\w-]+)(?:\/(\d+))?/); if (m && VIEW[m[1]] && (m[1] !== S.view || +m[2] !== S.idx)) fromHash(); });
if (window.matchMedia && matchMedia('(max-width: 640px)').matches) { S.phone = true; wd.setAttribute('aria-pressed', 'false'); wp.setAttribute('aria-pressed', 'true'); }
fromHash();
