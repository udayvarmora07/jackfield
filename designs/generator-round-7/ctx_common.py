"""Round 9 (2026-11-30): AI in context.

Every AI action opens one side panel on the page the user is on, with the
skill already chosen. Phases are the same everywhere:
not connected -> check (what will be sent) -> sending -> result | error | over limit.
Copy follows skillsmgr/webui/ai-center.js and docs/39; placement follows
designs/ai-in-context.md.
"""
import common
from common import *

CTX_CSS = r"""
/* Round 9 (2026-11-30): AI in context. One side panel for every AI action. Tokens only. */
.ai-panel{position:fixed;top:0;right:0;bottom:0;z-index:7;width:min(460px,100%);box-sizing:border-box;display:flex;flex-direction:column;background:var(--surface);border-left:1px solid var(--line);box-shadow:var(--shadow-panel)}
.ai-panel__h{display:flex;align-items:flex-start;gap:12px;padding:18px 20px 14px;border-bottom:1px solid var(--line-subtle)}
.ai-panel__h h2{margin:0;font-size:18px;line-height:1.25;font-weight:600;letter-spacing:-.01em;color:var(--ink)}
.ai-panel__h p{margin:3px 0 0;font-size:13px;line-height:1.45;color:var(--mute)}
.ai-panel__b{flex:1 1 auto;overflow:auto;padding:16px 20px 20px;display:flex;flex-direction:column;gap:14px}
.ai-panel__b>*{flex-shrink:0}  /* a short sheet scrolls; it never squashes its tables (found on the published wireframe) */
.ai-panel__f{padding:12px 20px;border-top:1px solid var(--line-subtle);display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.ai-panel h3{margin:0 0 6px;font:600 12px/16px var(--font-sans);letter-spacing:.02em;color:var(--mute)}
.ai-panel .tp-kv{grid-template-columns:minmax(0,64px) minmax(0,1fr);font-size:13px}
.ai-panel .sent{font-size:12.5px;max-height:180px;overflow:auto}
.ai-panel .tp-verdict{padding:12px 14px}
.ai-panel .tp-verdict h3{font-size:15px;margin:0 0 2px;color:var(--ink);letter-spacing:-.01em}
.ai-panel .tp-tbl{font-size:13px}
.ai-panel .tp-tbl th,.ai-panel .tp-tbl td{padding:8px 10px}
.ai-src{display:inline-flex;align-items:center;gap:6px;height:22px;padding:0 8px;border-radius:999px;border:1px solid var(--line);background:var(--raise);font:600 11.5px/1 var(--font-sans);color:var(--ink-2);white-space:nowrap}
.ai-busy{display:flex;align-items:center;gap:10px;font-size:14px;color:var(--ink-2)}
.ai-busy i{width:14px;height:14px;border-radius:50%;border:2px solid var(--line);border-top-color:var(--ink);animation:aispin .9s linear infinite}
@keyframes aispin{to{transform:rotate(360deg)}}
@media (prefers-reduced-motion:reduce){.ai-busy i{animation:none;border-top-color:var(--line)}}
.ai-card{background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:16px 18px}
.ai-card h2{margin:0 0 8px;font:600 12px/16px var(--font-sans);letter-spacing:.02em;color:var(--mute)}
.ai-line{display:flex;align-items:flex-start;gap:10px;flex-wrap:wrap;padding:10px 0;border-top:1px solid var(--line-subtle)}
.ai-line:first-of-type{border-top:0;padding-top:2px}
.ai-line>div{flex:1 1 180px;min-width:0}
.ai-line strong{display:block;font-size:14px;font-weight:600;color:var(--ink)}
.ai-line span.t{display:block;font-size:13px;line-height:1.45;color:var(--ink-2);margin-top:2px}
.sm-btn--sm{height:30px;padding:0 11px;font-size:13px}
.ai-cols{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,340px);gap:32px;align-items:start}
@media (max-width:900px){.ai-cols{grid-template-columns:minmax(0,1fr)}}
.ai-doc h2{margin:22px 0 8px;font-size:18px;font-weight:600;letter-spacing:-.01em;color:var(--ink)}
.ai-doc p,.ai-doc li{font-size:15px;line-height:1.65;color:var(--ink-2)}
.ai-doc ul,.ai-doc ol{margin:0;padding-left:22px}
.ai-copies{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 20px;padding:0;list-style:none}
.ai-copies li{display:flex;align-items:center;gap:8px;height:34px;padding:0 12px;border:1px solid var(--line);border-radius:10px;background:var(--surface);font-size:13.5px;color:var(--ink)}
.ai-field-h{display:flex;align-items:flex-end;gap:12px;flex-wrap:wrap;justify-content:space-between}
.ai-field-h>div:first-child{flex:1 1 260px;min-width:0}
.tp-wrap>.tp-content:only-child{max-width:none}
.ai-cols{grid-template-columns:minmax(0,1fr) minmax(0,380px)}
.ai-choice{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px}
.ai-choice button{display:flex;flex-direction:column;align-items:flex-start;gap:4px;padding:16px 18px;border:1px solid var(--line);border-radius:14px;background:var(--surface);color:var(--ink-2);text-align:left;font:400 13.5px/1.45 var(--font-sans);cursor:pointer}
.ai-choice button strong{font-size:15px;font-weight:600;color:var(--ink)}
.ai-choice button[aria-pressed="true"]{border-color:var(--accent);box-shadow:inset 0 0 0 1px var(--accent);background:var(--accent-soft)}
.ai-choice button:focus-visible,.ai-panel button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.ai-item{display:flex;gap:14px;align-items:flex-start;padding:16px 18px;border:1px solid var(--line);border-radius:14px;background:var(--surface)}
.ai-item>div{flex:1 1 auto;min-width:0}
.ai-item h3{margin:0 0 4px;font-size:15px;font-weight:600;color:var(--ink);letter-spacing:-.005em}
.ai-moved li{display:flex;gap:10px;flex-wrap:wrap;padding:8px 0;border-top:1px solid var(--line-subtle);font-size:13.5px;color:var(--ink-2)}
.ai-moved li b{min-width:200px;color:var(--ink);font-weight:600}
@media (max-width:640px){.ai-panel{top:auto;height:86%;border-left:0;border-top:1px solid var(--line);border-radius:18px 18px 0 0}}
/* The panel never covers what it talks about: on wide screens the page moves aside; narrower, a scrim dims it. */
@media (min-width:1100px){.sm-root.has-panel .sm-main{margin-left:24px!important;margin-right:484px!important;max-width:none!important}}
.ai-scrim{display:none}
@media (max-width:1099px){.ai-scrim{display:block;position:fixed;inset:0;z-index:6;background:rgba(0,0,0,.32)}}
.ai-panel .sent{max-height:180px;overflow:auto;box-shadow:inset 0 -10px 8px -8px rgba(0,0,0,.12)}
.ai-panel .ai-scrollhint,.ai-inline .ai-scrollhint{margin:4px 0 0;font-size:12px;color:var(--mute)}
.ai-inline{margin-top:10px;display:flex;flex-direction:column;gap:10px}
.ai-inline .sent{font-size:12.5px;max-height:160px;overflow:auto}
.ai-inline h3{margin:0 0 6px;font:600 12px/16px var(--font-sans);letter-spacing:.02em;color:var(--mute)}
"""
common.EXTRA_CSS += CTX_CSS

TO = 'Anthropic (Claude) · claude-haiku-5-5'
TODAY = '41,200 of 2,000,000 tokens used'
SVG_SPARK = ''


def agm(name):
    return f'<span class="agm" data-a="{name}" aria-hidden="true"></span>'


def ai_btn(label, fn, small=True, cond='aiOn'):
    # Rule 2: free facts first. An AI button is never the primary action on a card.
    cls = 'sm-btn' + (' sm-btn--sm' if small else '')
    return f'<sc-if value="{{{{ {cond} }}}}" hint-placeholder-val="{{{{ true }}}}"><button type="button" class="{cls}" onClick="{{{{ {fn} }}}}">{label}</button></sc-if>'


_EG = [0]


def mini_egress(sent, size, note):
    _EG[0] += 1
    i = _EG[0]
    return f'''<section aria-labelledby="eg-{i}"><h3 id="eg-{i}">What will be sent</h3>
  <p class="sm-hint" style="margin: 0 0 8px">{note}</p>
  <pre class="sent" tabindex="0" aria-label="Text that will be sent">{sent}</pre>
  <p class="ai-scrollhint">If the text is cut off, scroll inside the box.</p>
  <dl class="tp-kv" style="margin-top: 10px"><dt>To</dt><dd>{TO}</dd><dt>Size</dt><dd>{size}</dd><dt>Today</dt><dd>{TODAY}</dd></dl>
</section>'''


def connect_form():
    return '''<div class="tp-verdict"><div><h3>Connect an AI service first</h3><p class="tp-p">This uses your own AI service and key. Set it up here once; every AI action on every page then uses it.</p></div></div>
<div><label class="tp-label" for="cn-s">AI service</label><select id="cn-s" class="sm-select" style="min-width: 0; width: 100%"><option>Anthropic (Claude)</option><option>OpenAI</option><option>OpenRouter</option><option>Google Gemini</option><option>Ollama (local)</option><option>LM Studio (local)</option><option>Other OpenAI-compatible endpoint</option></select></div>
<div><label class="tp-label" for="cn-m">Model</label><input id="cn-m" class="tp-input tp-mono" value="claude-haiku-5-5" style="max-width: none"></div>
<div><label class="tp-label" for="cn-k">API key</label><input id="cn-k" class="tp-input tp-mono" type="password" placeholder="Paste a key" style="max-width: none"><p class="sm-hint" style="margin: 6px 0 0">Or set ANTHROPIC_API_KEY before starting Jackfield. A saved key stays in Jackfield’s settings file on this computer.</p></div>
<p class="sm-hint" style="margin: 0">Spending limits start at 300,000 tokens per run and 2,000,000 per day. Change them in <a href="TA-39-Settings-AI.dc.html">Settings → AI service</a>.</p>'''


def panel(which, title, sub, check, result, result_foot, send='Send', busy='Sending to claude-haiku-5-5…', extra_body='', extra_foot=''):
    """One side panel. Shows when `is_<which>`; phase flags come from ctx_code()."""
    return f'''  <sc-if value="{{{{ is_{which} }}}}" hint-placeholder-val="{{{{ false }}}}">
    <div class="ai-scrim" aria-hidden="true" onClick="{{{{ close }}}}"></div>
    <aside class="ai-panel" aria-labelledby="pn-{which}" aria-describedby="pn-{which}-k">
      <div class="ai-panel__h"><div style="flex: 1 1 auto; min-width: 0"><div class="tp-row" style="gap: 8px"><h2 id="pn-{which}" tabindex="-1">{title}</h2><span class="ai-src">Your AI service</span></div><p>{sub}</p></div>
        <button type="button" class="sm-btn sm-btn--icon" aria-label="Close (Escape)" onClick="{{{{ close }}}}">{ICON_X}</button></div>
      <p id="pn-{which}-k" class="tp-sr">Opening moves focus here. Escape closes the panel and returns focus to the button that opened it.</p>
      <div class="ai-panel__b">
        <sc-if value="{{{{ pNot }}}}" hint-placeholder-val="{{{{ false }}}}">{connect_form()}</sc-if>
        <sc-if value="{{{{ pCheck }}}}" hint-placeholder-val="{{{{ false }}}}">{check}</sc-if>
        <sc-if value="{{{{ pBusy }}}}" hint-placeholder-val="{{{{ false }}}}"><p class="ai-busy" role="status"><i aria-hidden="true"></i>{busy}</p><p class="sm-hint" style="margin: 0">You can keep working while it runs. Nothing changes until you choose to use the result.</p></sc-if>
        <sc-if value="{{{{ pRes }}}}" hint-placeholder-val="{{{{ false }}}}">{result}</sc-if>
        <sc-if value="{{{{ pErr }}}}" hint-placeholder-val="{{{{ false }}}}"><p role="alert" class="tp-err">{ICON_ERR}<span>Couldn’t reach your AI service: the request timed out after 60 seconds. Nothing was changed.</span></p><p class="sm-hint" style="margin: 0">Check the service in <a href="TA-39-Settings-AI.dc.html">Settings → AI service</a>, or try again.</p></sc-if>
        <sc-if value="{{{{ pOver }}}}" hint-placeholder-val="{{{{ false }}}}"><div class="tp-verdict bad" role="alert"><div><h3>This would go past today’s limit</h3><p class="tp-p">It needs about 54,000 tokens and 11,800 are left of your 2,000,000-token daily limit. Nothing was sent.</p></div></div><p class="sm-hint" style="margin: 0">Raise the limit in <a href="TA-39-Settings-AI.dc.html">Settings → AI service</a>, or try again tomorrow.</p></sc-if>
{extra_body}
      </div>
      <div class="ai-panel__f">
        <sc-if value="{{{{ pNot }}}}" hint-placeholder-val="{{{{ false }}}}"><button type="button" class="sm-btn sm-btn--accent" onClick="{{{{ connect }}}}">Test and save</button><button type="button" class="sm-btn" onClick="{{{{ close }}}}">Cancel</button></sc-if>
        <sc-if value="{{{{ pCheck }}}}" hint-placeholder-val="{{{{ false }}}}"><button type="button" class="sm-btn sm-btn--accent" onClick="{{{{ send }}}}">{send}</button><button type="button" class="sm-btn" onClick="{{{{ close }}}}">Cancel</button></sc-if>
        <sc-if value="{{{{ pBusy }}}}" hint-placeholder-val="{{{{ false }}}}"><button type="button" class="sm-btn" onClick="{{{{ close }}}}">Stop</button><span class="sm-hint">Stop hides the result and changes nothing here. A request already sent may still be billed.</span></sc-if>
        <sc-if value="{{{{ pRes }}}}" hint-placeholder-val="{{{{ false }}}}">{result_foot}</sc-if>
        <sc-if value="{{{{ pErr }}}}" hint-placeholder-val="{{{{ false }}}}"><button type="button" class="sm-btn sm-btn--accent" onClick="{{{{ retry }}}}">Try again</button><button type="button" class="sm-btn" onClick="{{{{ close }}}}">Close</button></sc-if>
        <sc-if value="{{{{ pOver }}}}" hint-placeholder-val="{{{{ false }}}}"><button type="button" class="sm-btn" onClick="{{{{ close }}}}">Close</button></sc-if>
{extra_foot}
      </div>
    </aside>
  </sc-if>'''


def inline_ai(which, offer, check, result, result_foot='', send='Send', busy='Sending to claude-haiku-5-5…', label='AI step'):
    """The panel's phases, drawn in place: used inside a dialog, a review or a form,
    where a side panel would sit on top of a modal. Same To / Size / Today block,
    same Stop, error, over-limit and Connect states (designs/ai-in-context.md rule 3)."""
    f = lambda ph: f'{{{{ i_{which}_{ph} }}}}'
    hp = lambda v: f'hint-placeholder-val="{{{{ {v} }}}}"'
    return f'''<div class="ai-inline" role="region" aria-label="{label}">
  <sc-if value="{f('idle')}" {hp('true')}>{offer}</sc-if>
  <sc-if value="{f('not')}" {hp('false')}><div class="tp-stack" style="gap: 10px">{connect_form()}<div class="tp-row"><button type="button" class="sm-btn sm-btn--accent" onClick="{{{{ connect }}}}">Test and save</button><button type="button" class="sm-btn" onClick="{{{{ close }}}}">Cancel</button></div></div></sc-if>
  <sc-if value="{f('check')}" {hp('false')}>{check}<div class="tp-row" style="margin-top: 12px"><button type="button" class="sm-btn sm-btn--accent" onClick="{{{{ send }}}}">{send}</button><button type="button" class="sm-btn" onClick="{{{{ close }}}}">Cancel</button></div></sc-if>
  <sc-if value="{f('busy')}" {hp('false')}><p class="ai-busy" role="status"><i aria-hidden="true"></i>{busy}</p><div class="tp-row" style="margin-top: 8px"><button type="button" class="sm-btn" onClick="{{{{ close }}}}">Stop</button><span class="sm-hint">Stop hides the result and changes nothing here. A request already sent may still be billed.</span></div></sc-if>
  <sc-if value="{f('res')}" {hp('false')}>{result}<div class="tp-row" style="margin-top: 10px">{result_foot}</div></sc-if>
  <sc-if value="{f('err')}" {hp('false')}><p role="alert" class="tp-err">{ICON_ERR}<span>Couldn’t reach your AI service: the request timed out after 60 seconds. Nothing was changed.</span></p><div class="tp-row" style="margin-top: 8px"><button type="button" class="sm-btn" onClick="{{{{ retry }}}}">Try again</button><a href="TA-39-Settings-AI.dc.html" style="font-size: 13.5px">Settings → AI service</a></div></sc-if>
  <sc-if value="{f('over')}" {hp('false')}><div class="tp-verdict bad" role="alert"><div><h3>This would go past today’s limit</h3><p class="tp-p">It needs about 54,000 tokens and 11,800 are left of your 2,000,000-token daily limit. Nothing was sent.</p></div></div></sc-if>
</div>'''


def ctx_code(whiches, extra='', inline=()):
    """State is 'page', 'AI off', or '<which> · <phase>'. `whiches` open the side panel;
    `inline` ones draw the same phases in place (inline_ai) and never move the page."""
    opens = '\n'.join(f"    v.open_{w} = () => go('{w} · check', {{ gone: false }}); v.is_{w} = which === '{w}';" for w in whiches)
    opens += ''.join(f"""
    v.open_{w} = () => go('{w} · check', {{ gone: false }});
    v.i_{w}_not = which === '{w}' && v.pNot; v.i_{w}_check = which === '{w}' && v.pCheck; v.i_{w}_busy = which === '{w}' && v.pBusy;
    v.i_{w}_res = which === '{w}' && v.pRes; v.i_{w}_err = which === '{w}' && v.pErr; v.i_{w}_over = which === '{w}' && v.pOver;
    v.i_{w}_idle = v.aiOn && which !== '{w}';""" for w in inline)
    panel_list = json.dumps(list(whiches))
    return f'''    const PANELS = {panel_list};
    const parts = String(st).split(' · ');
    const which = parts.length > 1 ? parts[0] : ''; const phase = parts.length > 1 ? parts[1] : '';
    v.aiOn = st !== 'AI off' && !String(st).startsWith('AI off');
    v.aiOff = !v.aiOn;
    v.pNot = phase === 'not connected'; v.pCheck = phase === 'check'; v.pBusy = phase === 'sending';
    v.pRes = phase === 'result'; v.pErr = phase === 'error'; v.pOver = phase === 'over limit';
    v.close = () => go('page');
    v.panelOpen = PANELS.includes(which) && phase !== '';
    v.send = () => go(which + ' · result');
    v.connect = () => go(which + ' · check');
    v.retry = () => go(which + ' · check');
    v.dismiss = () => set({{ gone: true }});
{opens}
''' + extra


def toast(cond, text, with_undo=True, err=False):
    u = '<button type="button" onClick="{{ undo }}">Undo</button>' if with_undo else ''
    style = ' style="border-left: 3px solid var(--bad)"' if err else ''
    return f'''  <sc-if value="{{{{ {cond} }}}}" hint-placeholder-val="{{{{ false }}}}">
    <div role="{'alert' if err else 'status'}" class="sm-undo"{style}><span>{text}</span>{u}<button type="button" class="sm-undo__x" aria-label="Dismiss" onClick="{{{{ dismiss }}}}">{ICON_X}</button></div>
  </sc-if>'''


# Round 9: the tool sidebar (common.sidebar) has no AI group; Round 9 boards point at their Round 9 twins.
common.SIDE_FILES.update({'source-update': 'TA-44-Update-review-AI.dc.html', 'instances': 'TA-45-Skill-copies-AI.dc.html',
                          'quality': 'TA-41-Quality-AI.dc.html', 'workspaces': 'TA-42-Where-agents-look-AI.dc.html'})
