"""Round 10 (2026-12-07): the AI step inside a dialog, three directions.

Context: the build ships the AI panel as a column beside the skill page and a dock on
other pages (ai-panel.js). A dialog is modal, so a panel would sit on top of a modal.
Round 9 drew the steps in place; here that is Direction A, next to two others.
The hero screen is Add to agent (TA-26 / TA-43): choose agents, see what changes there,
optionally explain it with AI. Copy follows skillsmgr/webui/ai-center.js.
"""
from ctx_common import *

PAGES = []

R10_CSS = r"""
/* Round 10 (2026-12-07): the AI step in a dialog. Tokens only. */
.dlg-pair{display:flex;align-items:stretch;justify-content:center;width:100%;max-width:1040px}
.dlg-pair .tp-dlg{flex:0 1 580px;max-width:580px;max-height:calc(100vh - 96px);overflow:auto}
.dlg-pair.open .tp-dlg{border-top-right-radius:0;border-bottom-right-radius:0;border-right-color:var(--line-subtle)}
.ai-drawer{flex:0 1 440px;min-width:0;box-sizing:border-box;background:var(--raise);border:1px solid var(--line);border-left:0;border-radius:0 18px 18px 0;box-shadow:var(--shadow-panel);padding:22px 20px;max-height:calc(100vh - 96px);overflow:auto;display:flex;flex-direction:column;gap:12px}
.ai-drawer h2{margin:0;font-size:18px;line-height:1.25;font-weight:600;letter-spacing:-.01em;color:var(--ink)}
.ai-drawer .ai-inline{margin-top:0}
@media (max-width:900px){.dlg-pair{flex-direction:column}.ai-drawer{border-left:1px solid var(--line);border-top:0;border-radius:0 0 18px 18px;max-height:none}.dlg-pair.open .tp-dlg{border-radius:18px 18px 0 0;border-right-color:var(--line)}}
.dlg-steps{display:flex;flex-wrap:wrap;gap:8px;list-style:none;margin:0 0 14px;padding:0;font:600 12px/16px var(--font-sans);color:var(--mute)}
.dlg-steps li{display:flex;align-items:center;gap:8px}
.dlg-steps li+li::before{content:"";width:18px;height:1px;background:var(--line)}
.dlg-steps [aria-current="step"]{color:var(--ink)}
.dlg-steps small{font-weight:400;color:var(--mute)}
.dlg-agent{display:flex;gap:12px;align-items:flex-start;padding:10px 12px;border:1px solid var(--line);border-radius:12px;margin-top:8px}
.dlg-facts{margin:8px 0 0 28px;padding:10px 12px;border-radius:10px;background:var(--raise)}
.dlg-facts ul{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:4px;font-size:13px;color:var(--ink-2)}
"""
common.EXTRA_CSS += R10_CSS


def add(p):
    PAGES.append(p)
    return p


FACTS = '''<p class="sm-cap" style="margin: 0 0 6px">What changes in Codex</p>
<ul>
  <li><span class="tp-mono">allowed-tools</span> is ignored, so it won’t limit tools.</li>
  <li><span class="tp-mono">$ARGUMENTS</span> isn’t filled in; Codex shows it as plain text.</li>
  <li>It mentions CLAUDE.md; Codex reads AGENTS.md instead.</li>
</ul>
<p class="sm-hint" style="margin: 6px 0 0">From each agent’s own documentation. No AI was used.</p>'''

OFFER = '<div class="tp-row"><button type="button" class="sm-btn sm-btn--sm" onClick="{{ open_port }}">Explain with AI</button><span class="sm-hint">Suggests a change for each fact. Sends only these facts.</span></div>'

CHECK = mini_egress(
    esc('Explain these 3 differences for someone moving code-review from Claude Code to Codex, and suggest a change for each. Explain only these facts.\n\n1. allowed-tools is not used by Codex…\n2. $ARGUMENTS is not filled in…\n3. The skill mentions CLAUDE.md…'),
    'About 350 tokens in, up to 530 out', 'Only the 3 facts and the skill’s name. Not the skill’s text.')

RESULT = '''<ol class="tp-p" style="margin: 0; padding-left: 20px; font-size: 13.5px; display: flex; flex-direction: column; gap: 6px">
  <li><strong>allowed-tools.</strong> If the limit matters, say it in the steps: “Only read files; don’t edit.”</li>
  <li><strong>$ARGUMENTS.</strong> Replace it with “the file or change the user names”.</li>
  <li><strong>CLAUDE.md.</strong> Write “the project’s instructions file (CLAUDE.md or AGENTS.md)”.</li></ol>
<p class="sm-hint" style="margin: 6px 0 0">Suggestions only; nothing is edited. You can change the Codex copy after adding it. claude-haiku-5-5.</p>'''

BACKGROUND = '''        <div class="tp-stack" aria-hidden="true" inert><div class="tp-row"><span class="sm-btn">Edit</span><span class="sm-btn">Add to agent</span><span class="sm-btn">Why isn’t it running?</span></div><section class="step"><h2>Copies</h2><p class="tp-p">Claude Code · OpenCode</p></section></div>'''

STATES = ['page', 'port · not connected', 'port · check', 'port · sending', 'port · result', 'port · error', 'port · over limit', 'AI off']


def agent_row(name, path, checked):
    return (f'<label class="tp-check dlg-agent"><input type="checkbox"{" checked" if checked else ""} style="margin-top: 3px">{agm(name)}'
            f'<span><strong style="color: var(--ink)">{name}</strong><span class="tp-mono sm-hint" style="display: block">{path}</span></span></label>')


def shell(*, file, title, overlay, code, lede):
    return add(page(file=file, title=title, h1='code-review', lede=lede, body=BACKGROUND, code=code,
                    overlay=overlay, states=STATES, default='port · result', current='Skills', height=1100))


# ---------------------------------------------------------------- A · In place
def direction_a():
    facts = f'''<div class="dlg-facts">{FACTS}
            {inline_ai('port', OFFER, CHECK, RESULT, '', send='Send and explain', busy='Explaining 3 facts…', label='Explain with AI')}
          </div>'''
    overlay = f'''  <div class="tp-dlg-bg">
      <section class="tp-dlg" role="dialog" aria-modal="true" aria-labelledby="aa-t" aria-describedby="aa-d" style="max-width: 600px; max-height: calc(100vh - 96px); overflow: auto">
        <h2 id="aa-t" tabindex="-1">Add “code-review” to another agent</h2>
        <p id="aa-d" class="tp-p" style="margin-top: 8px">Choose where to copy it. The copy comes from Claude Code. Whether it is on or off, and its supporting files, are copied too.</p>
        <div role="group" aria-label="Agents to add it to">
          {agent_row('Codex', '~/.codex/skills', True)}
          {facts}
          {agent_row('Gemini', '~/.gemini/skills', False)}
        </div>
        <div class="tp-row" style="margin-top: 20px; justify-content: flex-end"><a class="sm-btn" href="TA-34-Skill-page-AI.dc.html">Cancel</a><button type="button" class="sm-btn sm-btn--primary">Add</button></div>
      </section>
    </div>'''
    shell(file='TA-46A-Add-to-agent-In-place.dc.html', title='Round 10 · A · In place', overlay=overlay,
          code=ctx_code([], '', inline=['port']),
          lede='Review a diff for bugs, risky patterns and missing tests before you commit.')


# ---------------------------------------------------------------- B · A second step
def direction_b():
    foot = '<button type="button" class="sm-btn" onClick="{{ close }}">Back</button><button type="button" class="sm-btn sm-btn--primary">Add to Codex</button>'
    overlay = f'''  <div class="tp-dlg-bg">
      <section class="tp-dlg" role="dialog" aria-modal="true" aria-labelledby="aa-t" style="max-width: 600px; max-height: calc(100vh - 96px); overflow: auto">
        <ol class="dlg-steps" aria-label="Steps">
          <li aria-current="{{{{ stepOne }}}}">Choose agents</li>
          <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}"><li aria-current="{{{{ stepTwo }}}}">Explain with AI <small>optional</small></li></sc-if>
        </ol>
        <sc-if value="{{{{ step1 }}}}" hint-placeholder-val="{{{{ true }}}}">
          <h2 id="aa-t" tabindex="-1">Add “code-review” to another agent</h2>
          <p class="tp-p" style="margin-top: 8px">Choose where to copy it. The copy comes from Claude Code. Whether it is on or off, and its supporting files, are copied too.</p>
          <div role="group" aria-label="Agents to add it to">
            {agent_row('Codex', '~/.codex/skills', True)}
            <div class="dlg-facts">{FACTS}</div>
            {agent_row('Gemini', '~/.gemini/skills', False)}
          </div>
          <div class="tp-row" style="margin-top: 20px; justify-content: flex-end"><a class="sm-btn" href="TA-34-Skill-page-AI.dc.html">Cancel</a>
            <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}"><button type="button" class="sm-btn" onClick="{{{{ open_port }}}}">Explain the changes…</button></sc-if>
            <button type="button" class="sm-btn sm-btn--primary">Add</button></div>
        </sc-if>
        <sc-if value="{{{{ step2 }}}}" hint-placeholder-val="{{{{ false }}}}">
          <h2 id="aa-t" tabindex="-1">Explain the changes for Codex</h2>
          <p class="tp-p" style="margin: 8px 0 12px">Your AI service suggests a change for each of the 3 facts. It sees only those facts. Going back changes nothing.</p>
          {inline_ai('port', '', CHECK, RESULT, foot, send='Send and explain', busy='Explaining 3 facts…', label='Explain with AI')}
        </sc-if>
      </section>
    </div>'''
    extra = "    v.step2 = which === 'port'; v.step1 = !v.step2; v.stepOne = v.step1 ? 'step' : null; v.stepTwo = v.step2 ? 'step' : null;\n"
    shell(file='TA-46B-Add-to-agent-Second-step.dc.html', title='Round 10 · B · A second step', overlay=overlay,
          code=ctx_code([], extra, inline=['port']),
          lede='Review a diff for bugs, risky patterns and missing tests before you commit.')


# ---------------------------------------------------------------- C · A drawer on the dialog
def direction_c():
    foot = '<button type="button" class="sm-btn" onClick="{{ close }}">Close</button>'
    overlay = f'''  <div class="tp-dlg-bg">
      <div class="dlg-pair{{{{ pairOpen }}}}">
        <section class="tp-dlg" role="dialog" aria-modal="true" aria-labelledby="aa-t" aria-describedby="aa-d">
          <h2 id="aa-t" tabindex="-1">Add “code-review” to another agent</h2>
          <p id="aa-d" class="tp-p" style="margin-top: 8px">Choose where to copy it. The copy comes from Claude Code. Whether it is on or off, and its supporting files, are copied too.</p>
          <div role="group" aria-label="Agents to add it to">
            {agent_row('Codex', '~/.codex/skills', True)}
            <div class="dlg-facts">{FACTS}
              <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}"><div class="tp-row" style="margin-top: 8px"><button type="button" class="sm-btn sm-btn--sm" aria-expanded="{{{{ pairExpanded }}}}" aria-controls="aa-drawer" onClick="{{{{ open_port }}}}">Explain with AI</button><span class="sm-hint">Opens beside this dialog. Add stays here.</span></div></sc-if>
            </div>
            {agent_row('Gemini', '~/.gemini/skills', False)}
          </div>
          <div class="tp-row" style="margin-top: 20px; justify-content: flex-end"><a class="sm-btn" href="TA-34-Skill-page-AI.dc.html">Cancel</a><button type="button" class="sm-btn sm-btn--primary">Add</button></div>
        </section>
        <sc-if value="{{{{ is_port }}}}" hint-placeholder-val="{{{{ false }}}}">
          <aside id="aa-drawer" class="ai-drawer" aria-labelledby="dr-t">
            <div class="tp-row" style="justify-content: space-between"><div class="tp-row" style="gap: 8px"><h2 id="dr-t" tabindex="-1">Explain the changes</h2><span class="ai-src">Your AI service</span></div>
              <button type="button" class="sm-btn sm-btn--icon" aria-label="Close the AI step (Escape)" onClick="{{{{ close }}}}">{ICON_X}</button></div>
            {inline_ai('port', '', CHECK, RESULT, foot, send='Send and explain', busy='Explaining 3 facts…', label='Explain with AI')}
          </aside>
        </sc-if>
      </div>
    </div>'''
    extra = "    v.is_port = which === 'port'; v.pairOpen = v.is_port ? ' open' : ''; v.pairExpanded = v.is_port ? 'true' : 'false';\n"
    shell(file='TA-46C-Add-to-agent-Drawer.dc.html', title='Round 10 · C · A drawer on the dialog', overlay=overlay,
          code=ctx_code([], extra, inline=['port']),
          lede='Review a diff for bugs, risky patterns and missing tests before you commit.')


for f in (direction_a, direction_b, direction_c):
    f()
