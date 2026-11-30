"""Round 8: the skill-level dialogs the web UI opens but the canvas never drew.

Copy follows skillsmgr/webui/app.js and index.html (checked 2026-11-30):
openShare, openTrash, openPermanentDelete, reviewTrashRow, tableBatch,
openAiEdit, openAiDiagnosis (ai-diagnostic.js) and fixBad (BROKEN_WHY).
"""
import json
from common import *

PAGES = []


def add(p):
    PAGES.append(p)
    return p


SKILL = 'test-driven-development'
LEDE = 'Write the test first, watch it fail, then write the simplest code that makes it pass.'
DANGER = 'background: var(--bad); border-color: var(--bad); color: var(--surface); font-weight: 600'


def agm(name):
    return f'<span class="agm" data-a="{name}" aria-hidden="true"></span>'


def skill_backdrop():
    """A quiet copy of the skill page (A04) behind each dialog."""
    return f'''        <div class="tp-stack" aria-hidden="true" inert>
          <div class="tp-row"><span class="sm-btn">Edit</span><span class="sm-btn">Add to agent</span><span class="sm-btn">Move to Trash</span><span class="sm-btn">Why isn’t it running?</span></div>
          <section class="step"><h2>Copies</h2>
            <ul style="list-style: none; margin: 6px 0 0; padding: 0">
              <li class="tp-row" style="padding: 10px 0; border-top: 1px solid var(--line-subtle)">{agm("Claude Code")}<strong style="color: var(--ink)">Claude Code</strong><span class="pill ok">On</span><span class="tp-mono sm-hint">~/.claude/skills/{SKILL}</span></li>
              <li class="tp-row" style="padding: 10px 0; border-top: 1px solid var(--line-subtle)">{agm("OpenCode")}<strong style="color: var(--ink)">OpenCode</strong><span class="pill ok">On</span><span class="tp-mono sm-hint">~/.config/opencode/skills/{SKILL}</span></li>
              <li class="tp-row" style="padding: 10px 0; border-top: 1px solid var(--line-subtle)">{agm("Codex")}<strong style="color: var(--ink)">Codex</strong><span class="pill off">Not added</span></li>
            </ul>
          </section>
        </div>'''


def dlg(did, title, body, actions, role='dialog', maxw=560, cond='open', desc=None):
    # role="dialog", as in the app (ui-core.js). Focus starts on the first place to tick (app.js openDialog).
    d = f' aria-describedby="{desc}"' if desc else ''
    return f'''  <sc-if value="{{{{ {cond} }}}}" hint-placeholder-val="{{{{ true }}}}">
    <div class="tp-dlg-bg">
      <section class="tp-dlg" role="{role}" aria-modal="true" aria-labelledby="{did}"{d} style="max-width: {maxw}px">
        <h2 id="{did}" tabindex="-1">{title}</h2>
{body}
        <div class="tp-row" style="margin-top: 20px; justify-content: flex-end">{actions}</div>
      </section>
    </div>
  </sc-if>'''


def group(label, picks):
    return f'''          <div role="group" aria-label="{label}">
{picks}
          </div>'''


def pick(key, agent, path, hint=''):
    h = f'<span class="sm-hint" style="display: block">{hint}</span>' if hint else ''
    return f'''          <label class="tp-check" style="display: flex; gap: 12px; align-items: flex-start; padding: 10px 12px; border: 1px solid var(--line); border-radius: 12px; margin-top: 8px; cursor: pointer"><input type="checkbox" checked="{{{{ {key} }}}}" onChange="{{{{ t_{key} }}}}" style="margin-top: 3px">{agm(agent)}<span style="min-width: 0"><strong style="color: var(--ink); font-weight: 600">{agent}</strong><span class="tp-mono sm-hint" style="display: block; overflow-wrap: anywhere">{path}</span>{h}</span></label>'''


def toast(cond, text, with_undo=True, err=False):
    u = '<button type="button" onClick="{{ undo }}">Undo</button>' if with_undo else ''
    style = ' style="border-left: 3px solid var(--bad)"' if err else ''
    return f'''  <sc-if value="{{{{ {cond} }}}}" hint-placeholder-val="{{{{ false }}}}">
    <div role="{'alert' if err else 'status'}" class="sm-undo"{style}><span>{text}</span>{u}<button type="button" class="sm-undo__x" aria-label="Dismiss" onClick="{{{{ dismiss }}}}">{ICON_X}</button></div>
  </sc-if>'''


def pick_code(keys, initial):
    lines = []
    for k in keys:
        lines.append(f"    v.{k} = S.{k} ?? {'true' if k in initial else 'false'}; v.t_{k} = () => set({{ {k}: !v.{k} }});")
    return '\n'.join(lines)


# --------------------------------------------------------------- TA-26
def add_to_agent():
    facts = '''          <sc-if value="{{ cx }}" hint-placeholder-val="{{ false }}"><div style="margin: 8px 0 0 28px; padding: 10px 12px; border-radius: 10px; background: var(--raise)">
            <p class="sm-cap" style="margin: 0 0 6px">What changes in Codex</p>
            <ul style="margin: 0; padding-left: 18px; font-size: 13px; color: var(--ink-2); line-height: 1.6"><li><span class="tp-mono">allowed-tools</span> is ignored, so it won’t limit tools.</li><li>It mentions CLAUDE.md; Codex reads AGENTS.md instead.</li></ul>
            <p class="sm-hint" style="margin: 6px 0 0">From each agent’s documentation. No AI was used. <a href="TA-43-Add-to-agent-AI.dc.html">Explain with AI</a></p>
          </div></sc-if>'''
    body = f'''        <p id="ag-d" class="tp-p" style="margin-top: 8px">Choose where to copy it. The copy comes from Claude Code. Whether it is on or off, and its supporting files, are copied too.</p>
{group("Agents to add it to", pick("cx", "Codex", "~/.codex/skills") + chr(10) + facts + chr(10) + pick("gm", "Gemini", "~/.gemini/skills") + chr(10) + pick("cc2", "Command Code", "~/.agents/skills"))}'''
    actions = '<button type="button" class="sm-btn" onClick="{{ cancel }}">Cancel</button><button type="button" class="sm-btn sm-btn--primary" disabled="{{ none }}" onClick="{{ confirm }}">{{ confirmLabel }}</button>'
    overlay = (dlg('ag-t', f'Add “{SKILL}” to another agent', body, actions, desc='ag-d') + '\n' + toast('done', '{{ doneText }}') + '\n'
               + toast('partly', '2 copies changed. 1 could not be changed. Undo isn’t available for these copies.', with_undo=False, err=True))
    code = pick_code(['cx', 'gm', 'cc2'], set()) + '''
    v.open = st === 'choose';
    const names = [v.cx && 'Codex', v.gm && 'Gemini', v.cc2 && 'Command Code'].filter(Boolean);
    v.none = names.length === 0;
    v.confirmLabel = 'Add';
    const list = names.length > 1 ? names.slice(0, -1).join(', ') + ' and ' + names[names.length - 1] : (names[0] || 'Codex');
    v.doneText = 'test-driven-development added to ' + list + '.';
    v.confirm = () => go('added', { gone: false }); v.cancel = () => go('closed');
    v.done = st === 'added' && !S.gone; v.undo = () => go('closed'); v.dismiss = () => set({ gone: true });
    v.partly = st === 'partly added' && !S.gone;
    if (st === 'ticked') { v.cx = S.cx ?? true; }'''
    return add(page(file='TA-26-Add-to-agent.dc.html', title='Add to another agent', h1=SKILL, lede=LEDE, body=skill_backdrop(),
                    code=code, overlay=overlay, states=['choose', 'ticked', 'added', 'partly added', 'closed'], current='Skills', height=1000))


# --------------------------------------------------------------- TA-27
def move_to_trash():
    body = f'''        <p id="tr-d" class="tp-p" style="margin-top: 8px">Choose the places to remove it from. Each agent keeps its own trash folder, and every copy you remove here can be restored from Trash &amp; backups or with Undo.</p>
{group("Places to remove it from", pick("tc", "Claude Code", "~/.claude/skills/" + SKILL) + chr(10) + pick("to", "OpenCode", "~/.config/opencode/skills/" + SKILL))}'''
    actions = '<button type="button" class="sm-btn" onClick="{{ cancel }}">Cancel</button><button type="button" class="sm-btn" style="' + DANGER + '" disabled="{{ none }}" onClick="{{ confirm }}">{{ confirmLabel }}</button>'
    overlay = (dlg('tr-t', f'Move “{SKILL}” to the trash?', body, actions, desc='tr-d') + '\n'
               + toast('done', '{{ doneText }}') + '\n'
               + toast('failed', 'test-driven-development moved to the trash in Claude Code. The trash entry could not be confirmed. Check Trash before retrying.', err=True))
    code = pick_code(['tc', 'to'], set()) + '''
    v.open = st === 'choose';
    const n = (v.tc ? 1 : 0) + (v.to ? 1 : 0);
    v.none = n === 0;
    v.confirmLabel = 'Move to trash';
    v.doneText = 'test-driven-development moved to the trash in ' + (n === 2 ? 'Claude Code and OpenCode' : (v.to ? 'OpenCode' : 'Claude Code')) + '.';
    v.confirm = () => go('moved', { gone: false }); v.cancel = () => go('closed');
    v.done = st === 'moved' && !S.gone; v.failed = st === 'one failed' && !S.gone;
    v.undo = () => go('closed'); v.dismiss = () => set({ gone: true });'''
    code += "\n    v.allGone = st === 'moved' && n === 2;"
    body = skill_backdrop() + '''
        <sc-if value="{{ allGone }}" hint-placeholder-val="{{ false }}"><p class="sm-hint" style="margin: 12px 0 0">No copy is left, so the app goes to the Skills list. Undo stays in the message.</p></sc-if>'''
    return add(page(file='TA-27-Move-to-trash.dc.html', title='Move to trash', h1=SKILL, lede=LEDE, body=body,
                    code=code, overlay=overlay, states=['choose', 'moved', 'one failed', 'closed'], current='Skills', height=900))


# --------------------------------------------------------------- TA-28
def delete_forever():
    body = f'''        <p id="pd-d" class="tp-p" style="margin-top: 8px">This removes the selected copies without moving them to trash. <strong>There is no Undo or trash restore for this action.</strong></p>
{group("Copies to delete", pick("dc", "Claude Code", "~/.claude/skills/" + SKILL) + chr(10) + pick("do", "OpenCode", "~/.config/opencode/skills/" + SKILL))}
        <p class="sm-hint" style="margin: 12px 0 0">Nothing is ticked to start with. Want a way back? Use <strong>Move to Trash</strong> instead. A library backup doesn’t include copies in agent folders.</p>'''
    actions = '<button type="button" class="sm-btn" onClick="{{ cancel }}">Cancel</button><button type="button" class="sm-btn" style="' + DANGER + '" disabled="{{ none }}" onClick="{{ confirm }}">{{ confirmLabel }}</button>'
    overlay = (dlg('pd-t', f'Permanently delete “{SKILL}”?', body, actions, desc='pd-d') + '\n' + toast('done', 'Selected copies permanently deleted.', with_undo=False) + '\n'
               + toast('failed', 'Permission denied: ~/.config/opencode/skills/test-driven-development', with_undo=False, err=True))
    code = pick_code(['dc', 'do'], set()) + '''
    v.open = st === 'choose';
    const n = (v.dc ? 1 : 0) + (v.do ? 1 : 0);
    v.none = n === 0;
    v.confirmLabel = 'Delete permanently';
    v.confirm = () => go('deleted', { gone: false }); v.cancel = () => go('closed');
    v.done = st === 'deleted' && !S.gone; v.dismiss = () => set({ gone: true });
    v.failed = st === 'one failed' && !S.gone;
    v.lastGone = st === 'deleted' && n === 2;'''
    tail = '''
        <sc-if value="{{ failed }}" hint-placeholder-val="{{ false }}"><p role="note" class="tp-p" style="margin: 12px 0 0">Copies are deleted one at a time. The Claude Code copy was already deleted before the OpenCode one failed; the list above shows what is left.</p></sc-if>
        <sc-if value="{{ lastGone }}" hint-placeholder-val="{{ false }}"><p class="sm-hint" style="margin: 12px 0 0">No copy is left, so the app goes to the Skills list.</p></sc-if>
        <details class="step" style="margin-top: 16px"><summary style="font-weight: 600; color: var(--ink)">Permanent removal</summary><p class="sm-hint" style="margin: 6px 0 10px">Deletes selected copies without trash or Undo.</p><button type="button" class="sm-btn" style="''' + DANGER + '''" onClick="{{ reopen }}">Delete permanently</button></details>'''
    pre = ''
    code += "\n    v.reopen = () => go('choose', { gone: false });"
    return add(page(file='TA-28-Delete-permanently.dc.html', title='Delete permanently', h1=SKILL, lede=LEDE, body=skill_backdrop() + tail,
                    code=code, overlay=overlay, pre=pre, states=['choose', 'deleted', 'one failed', 'closed'], current='Skills', height=1000))


# --------------------------------------------------------------- TA-29
def restore():
    body = '''        <section class="step" aria-labelledby="rs-l"><h2 id="rs-l">Trash · 3</h2>
          <ul style="list-style: none; margin: 6px 0 0; padding: 0">
            <li class="tp-row" style="padding: 10px 0; border-top: 1px solid var(--line-subtle)"><strong style="color: var(--ink); min-width: 180px">old-notes</strong><span class="sm-hint" style="flex: 1">Claude Code · 28 Nov</span><button type="button" class="sm-btn" onClick="{{ ask }}" aria-label="Restore old-notes in Claude Code">Restore</button></li>
            <li class="tp-row" style="padding: 10px 0; border-top: 1px solid var(--line-subtle)"><strong style="color: var(--ink); min-width: 180px">tmp-skill</strong><span class="sm-hint" style="flex: 1">Your library · 26 Nov</span><button type="button" class="sm-btn" aria-label="Restore tmp-skill in your library">Restore</button></li>
            <li class="tp-row" style="padding: 10px 0; border-top: 1px solid var(--line-subtle)"><strong style="color: var(--ink); min-width: 180px">code-review</strong><span class="sm-hint" style="flex: 1">Codex · older copy, replaced 22 Nov</span><button type="button" class="sm-btn" aria-label="Restore code-review in Codex">Restore</button></li>
          </ul>
        </section>
        <sc-if value="{{ restored }}" hint-placeholder-val="{{ false }}">
          <p role="status" class="tp-row" style="margin: 14px 0 0; padding: 12px 14px; border: 1px solid var(--line); border-radius: 12px; background: var(--accent-soft); color: var(--ink)"><span style="flex: 1">Restored old-notes to Claude Code.</span><span class="pill ok">On</span><a href="A04-Skill-Page.dc.html">Show restored copy</a></p>
        </sc-if>'''
    dbody = '''        <p class="tp-p" style="margin-top: 8px">Restore keeps the supporting files and on/off state. It uses the original folder when Jackfield recorded it. Older copies return to the place’s usual skill folder. If the destination is occupied, both copies stay where they are.</p>
        <dl class="tp-kv" style="margin-top: 14px"><dt>Restore to</dt><dd>''' + agm('Claude Code') + ''' Claude Code</dd><dt>Saved copy</dt><dd>28 Nov, 14:02</dd></dl>
        <sc-if value="{{ occupied }}" hint-placeholder-val="{{ false }}"><p role="alert" tabindex="-1" class="tp-err" style="margin-top: 14px; align-items: flex-start">''' + ICON_ERR + '''<span>cannot restore 'old-notes': a skill with that name already exists</span></p></sc-if>'''
    actions = '<button type="button" class="sm-btn" onClick="{{ cancel }}">Cancel</button><button type="button" class="sm-btn sm-btn--primary" disabled="{{ working }}" onClick="{{ confirm }}">{{ confirmLabel }}</button>'
    overlay = dlg('rs-t', 'Restore old-notes?', dbody, actions)
    code = '''    v.open = ['confirm', 'working', 'destination taken'].includes(st);
    v.working = st === 'working'; v.occupied = st === 'destination taken';
    v.confirmLabel = v.working ? 'Working…' : 'Restore folder';
    v.ask = () => go('confirm'); v.cancel = () => go('trash');
    v.confirm = () => go('restored');
    v.restored = st === 'restored';'''
    return add(page(file='TA-29-Restore.dc.html', title='Restore from trash', h1='Trash &amp; backups',
                    lede='Restore skill folders from Trash or back up your library.',
                    body=body, code=code, overlay=overlay, states=['confirm', 'working', 'destination taken', 'restored', 'trash'],
                    current='Trash &amp; backups', height=900))


# --------------------------------------------------------------- TA-30
def make_match():
    rows = [('api-design', 'Different', 'warn'), ('code-review', 'Missing', 'off'), ('release-notes', 'Different', 'warn'),
            ('slug-rules', 'Missing', 'off'), ('test-driven-development', 'Missing', 'off')]
    trs = ''.join(f'<tr class="sel"><td><input type="checkbox" checked aria-label="Select {n}"></td><td><strong>{n}</strong></td><td><span class="pill ok">On</span></td><td><span class="pill {c}">{s}</span></td></tr>' for n, s, c in rows)
    body = f'''        <div class="tp-box" aria-hidden="true" inert><table class="tp-tbl"><thead><tr><th></th><th>Skill</th><th>{agm("Claude Code")} Claude Code</th><th>{agm("Codex")} Codex</th></tr></thead><tbody>{trs}</tbody></table></div>
        <div class="tp-bar" style="margin-top: 14px" aria-hidden="true" inert><span style="flex: 1">5 selected</span><span class="sm-btn sm-btn--accent">Make these match in Codex…</span></div>'''
    names = ''.join(f'<li><span class="tp-mono" translate="no">{n}</span>{x}</li>' for n, x in [
        ('api-design', ''), ('code-review', ' — skill file will be on'), ('release-notes', ''),
        ('slug-rules', ' — skill file will be on'), ('test-driven-development', ' — skill file will be on')])
    dbody = f'''        <p class="tp-p" style="margin-top: 8px">5 copies will match their reference versions. The 2 existing folders go to Trash; the other 3 are new.</p>
        <p class="tp-p" style="margin-top: 6px">The list shows the on/off state for 3 new or changed skill files.</p>
        <p class="sm-hint" style="margin: 6px 0 0">Codex ignores <span class="tp-mono">allowed-tools</span>, which 2 of these skills use. <a href="TA-43-Add-to-agent-AI.dc.html">What changes in Codex</a></p>
        <details open style="margin-top: 12px; border-top: 1px solid var(--line-subtle); padding-top: 8px"><summary>See all 5 skills</summary><ul style="margin: 8px 0 0; padding-left: 20px; font-size: 14px; color: var(--ink-2); line-height: 1.8">{names}</ul></details>
        <p class="sm-hint" style="margin: 12px 0 0">Each copy is made from the skill’s reference version, here Claude Code’s. Only rows with an eligible reference and destination are included.</p>'''
    actions = '<button type="button" class="sm-btn" onClick="{{ cancel }}">Cancel</button><button type="button" class="sm-btn sm-btn--primary" onClick="{{ confirm }}">Make these match</button>'
    overlay = (dlg('mm-t', 'Make these match in Codex?', dbody, actions) + '\n' + toast('done', '5 copies changed in Codex.') + '\n'
               + toast('partly', '4 copies changed. 1 could not be changed. Undo isn’t available for these copies. Check Trash for previous copies.', with_undo=False, err=True))
    code = '''    v.open = st === 'confirm';
    v.partly = st === 'partly matched' && !S.gone;
    v.confirm = () => go('matched', { gone: false }); v.cancel = () => go('closed');
    v.done = st === 'matched' && !S.gone; v.undo = () => go('closed'); v.dismiss = () => set({ gone: true });'''
    return add(page(file='TA-30-Make-these-match.dc.html', title='Make these match', h1='Skills',
                    lede='Pick rows and a column, then bring that agent’s copies in line.',
                    body=body, code=code, overlay=overlay, states=['confirm', 'matched', 'partly matched', 'closed'], current='Skills', height=900))


# --------------------------------------------------------------- TA-31
AI_STATES = ['describe', 'preview request', 'working', 'review', 'keep some', 'no change', 'problems', 'error']


def edit_with_ai():
    body = f'''        <div class="tp-stack" aria-hidden="true" inert>
          <div class="tp-row"><span class="tp-row"><span class="sm-btn">Write</span><span class="sm-btn">Preview</span><span class="sm-btn">Edit with AI</span></span></div>
          <pre class="tp-code"><div><span class="ln">1</span>## Steps</div><div><span class="ln">2</span>1. Write the test first. It fails, because the code doesn’t exist yet.</div><div><span class="ln">3</span>2. Write the simplest code that makes it pass.</div><div><span class="ln">4</span>3. Run the whole suite. Tidy up only while everything is green.</div></pre>
        </div>'''
    diff = '''<pre class="tp-code" style="margin-top: 10px"><div><span class="ln">2</span>1. Write the test first. It fails, because the code doesn’t exist yet.</div><div class="del"><span class="ln">3</span>2. Write the simplest code that makes it pass.</div><div class="add"><span class="ln">3</span>2. Write the simplest code that makes it pass. Don’t add behaviour no test asks for.</div><div><span class="ln">4</span>3. Run the whole suite. Tidy up only while everything is green.</div><div class="add"><span class="ln">5</span>4. When fixing a bug, keep the failing test in the suite.</div></pre>'''
    dbody = f'''        <p class="tp-p" style="margin-top: 6px">{SKILL} in Claude Code <span class="tp-mono">~/.claude/skills/{SKILL}/SKILL.md</span></p>
        <p class="sm-hint" style="margin: 4px 0 0">The proposal will cover the full instructions. Select text in the editor first to change only that part.</p>
        <label class="tp-label" for="ae-i" style="display: block; margin-top: 14px">What should change?</label>
        <textarea id="ae-i" class="tp-input" rows="2" style="width: 100%; box-sizing: border-box" value="{{{{ instr }}}}" placeholder="For example: keep bug tests in the suite"></textarea>
        <label class="tp-label" for="ae-x" style="display: block; margin-top: 10px">Failed request or example (optional)</label>
        <textarea id="ae-x" class="tp-input" rows="2" style="width: 100%; box-sizing: border-box" value="{{{{ example }}}}"></textarea>
        <sc-if value="{{{{ atStart }}}}" hint-placeholder-val="{{{{ false }}}}"><div class="tp-row" style="margin-top: 12px"><button type="button" class="sm-btn" disabled="{{{{ noInstr }}}}" onClick="{{{{ preview }}}}">Preview AI request</button></div></sc-if>
        <sc-if value="{{{{ showSend }}}}" hint-placeholder-val="{{{{ false }}}}"><div style="margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--line-subtle)"><p class="tp-label" style="margin: 0 0 6px">What will be sent</p>
{egress("Instruction: Stop the agent adding features no test asks for…" + chr(10) + "Example: fix the off-by-one in slug() — it also added a cache…" + chr(10) + "Skill: the full SKILL.md of test-driven-development (41 lines)", size="About 830 tokens in, up to 1,200 out", note="Your instruction, the example and this skill’s SKILL.md. No other skill and no supporting files.")}</div></sc-if>
        <sc-if value="{{{{ working }}}}" hint-placeholder-val="{{{{ false }}}}"><p role="status" class="tp-p" style="margin-top: 14px">Preparing edit… Nothing is saved until you review it.</p></sc-if>
        <sc-if value="{{{{ reviewing }}}}" hint-placeholder-val="{{{{ false }}}}"><div style="margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--line-subtle)">
          <h3 style="margin: 0; font-size: 16px">Review changes</h3>
          {diff}
          <fieldset style="border: 0; padding: 0; margin: 12px 0 0"><legend class="tp-label">Changes to keep</legend>
            <label class="tp-check tp-row" style="gap: 10px; font-size: 14px"><input type="checkbox" checked>Change at line 3</label>
            <label class="tp-check tp-row" style="gap: 10px; font-size: 14px; margin-top: 4px"><input type="checkbox" checked="{{{{ keep2 }}}}" onChange="{{{{ toggle2 }}}}">Change at line 5</label>
          </fieldset>
          <sc-if value="{{{{ partial }}}}" hint-placeholder-val="{{{{ false }}}}"><p role="status" class="sm-hint" style="margin: 8px 0 0">Keeping 1 of 2 changes. Update the proposal to check and test exactly what will be saved.</p><button type="button" class="sm-btn" style="margin-top: 8px" onClick="{{{{ onlySelected }}}}">Keep only the selected changes</button></sc-if>
          <details style="margin-top: 12px"><summary>Full proposed instructions</summary><p class="sm-hint">The whole SKILL.md as it would be saved.</p></details>
          <details style="margin-top: 6px"><summary>Compare outputs with AI</summary><p class="sm-hint">Run the same requests with each version, repeated so a difference can hold up. One run is reported as inconclusive.</p></details>
          <sc-if value="{{{{ problems }}}}" hint-placeholder-val="{{{{ false }}}}"><p role="alert" class="tp-err" style="margin-top: 12px; align-items: flex-start">{ICON_ERR}<span>The proposed description is 1,180 characters; the limit is 1,024. It can’t be saved as it is.</span></p><p class="tp-p" style="margin-top: 6px; color: var(--warn)">Risk check: a new line tells the agent to run commands without asking.</p></sc-if>
        </div></sc-if>
        <sc-if value="{{{{ nochange }}}}" hint-placeholder-val="{{{{ false }}}}"><p role="status" class="tp-p" style="margin-top: 14px; padding: 12px 14px; border: 1px solid var(--line); border-radius: 12px">The draft matches the current skill.</p></sc-if>'''
    actions = '<button type="button" class="sm-btn" onClick="{{ cancel }}">Cancel</button><sc-if value="{{ canShowSave }}" hint-placeholder-val="{{ false }}"><button type="button" class="sm-btn sm-btn--primary" disabled="{{ cantSave }}" onClick="{{ save }}">Save reviewed edit</button></sc-if>'
    overlay = dlg('ae-t', 'Edit with AI', dbody, actions, maxw=720, cond='open') + '\n' + toast('saved', 'AI edit saved. The previous folder is available in Trash &amp; backups.', with_undo=False)
    code = '''    v.open = st !== 'saved';
    v.atStart = st === 'describe';
    v.instr = st === 'describe' ? '' : 'Stop the agent adding features no test asks for, and keep bug tests.';
    v.example = st === 'describe' ? '' : 'fix the off-by-one in slug() — it also added a cache nobody asked for';
    v.noInstr = !v.instr;
    v.showSend = st === 'preview request' || st === 'error';
    v.isError = st === 'error';
    v.sendLabel = 'Generate edit';
    v.preview = () => go('preview request');
    v.send = () => go('working');
    v.working = st === 'working';
    v.reviewing = ['review', 'keep some', 'problems'].includes(st);
    v.keep2 = st === 'keep some' ? (S.keep2 ?? false) : (S.keep2 ?? true);
    v.toggle2 = () => set({ keep2: !v.keep2 });
    v.partial = v.reviewing && !v.keep2;
    v.onlySelected = () => go('review', { keep2: true });
    v.problems = st === 'problems';
    v.nochange = st === 'no change';
    v.cantSave = v.partial;
    v.canShowSave = v.reviewing && !v.problems;
    v.save = () => go('saved', { gone: false });
    v.cancel = () => go('describe');
    v.saved = st === 'saved' && !S.gone; v.undo = () => go('describe'); v.dismiss = () => set({ gone: true });'''
    return add(page(file='TA-31-Edit-with-AI.dc.html', title='Edit with AI', h1='Editing ' + SKILL, lede='Unsaved changes stay in the editor while the AI drafts a proposal.', body=body, code=code, overlay=overlay,
                    states=AI_STATES + ['saved'], default='review', current='Skills', height=1500))


# --------------------------------------------------------------- TA-32
def diagnose():
    dbody = f'''        <p class="tp-p" style="margin: 6px 0 0"><strong class="tp-mono" style="color: var(--ink)">{SKILL}</strong> in Claude Code</p>
        <details style="margin-top: 10px"><summary>Skill folder</summary><code class="tp-mono" style="display: block; margin-top: 6px">~/.claude/skills/{SKILL}</code></details>
        
        <section style="margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--line-subtle)"><h3 class="tp-label" style="margin: 0 0 6px">Discovery on disk</h3>
          <div class="tp-grid2"><label class="tp-p" style="margin: 0">Agent<select class="tp-input" style="width: 100%; margin-top: 4px"><option>Claude Code</option></select></label><label class="tp-p" style="margin: 0">Project path (optional)<input class="tp-input" style="width: 100%; margin-top: 4px; box-sizing: border-box" value="~/code/shop"></label></div>
          <button type="button" class="sm-btn" style="margin-top: 10px" onClick="{{{{ check }}}}">Check discovery</button>
          <sc-if value="{{{{ found }}}}" hint-placeholder-val="{{{{ false }}}}"><div role="status" style="margin: 10px 0 0; padding: 12px 14px; border: 1px solid var(--line); border-radius: 12px"><p class="tp-p" style="margin: 0">By Claude Code’s documented rules, a project copy in ~/code/shop comes before your personal one.</p><p class="tp-p" style="margin: 6px 0 0">Suggested copy <code class="tp-mono">~/code/shop/.claude/skills/{SKILL}</code></p></div></sc-if>
        </section>
        <section style="margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--line-subtle)"><h3 class="tp-label" style="margin: 0 0 6px">Simulate a request</h3>
          <label class="tp-p" style="margin: 0; display: block">Request<textarea class="tp-input" rows="2" style="display: block; width: 100%; margin-top: 4px; box-sizing: border-box">add a failing test for the slug bug, then fix it</textarea></label>
          <label class="tp-check tp-row" style="gap: 8px; font-size: 14px; margin-top: 8px"><input type="checkbox" checked>This request should select {SKILL}</label>
          <sc-if value="{{{{ simStart }}}}" hint-placeholder-val="{{{{ false }}}}"><button type="button" class="sm-btn" style="margin-top: 10px" onClick="{{{{ simPreview }}}}">Preview simulation</button></sc-if>
          <sc-if value="{{{{ simSend }}}}" hint-placeholder-val="{{{{ false }}}}"><div style="margin-top: 10px">{egress("Request: add a failing test for the slug bug, then fix it" + chr(10) + "Skills: names and descriptions of the 23 skills on in Claude Code", size="About 2,500 tokens in, 80 out", note="Your request and the names and descriptions of the skills that are on.", send_label="simLabel", send_fn="simulate")}</div></sc-if>
          <sc-if value="{{{{ simDone }}}}" hint-placeholder-val="{{{{ false }}}}"><div role="status" style="margin-top: 10px; padding: 12px 14px; border: 1px solid var(--line); border-radius: 12px">
            <p class="tp-p" style="margin: 0">Simulated 3 times with claude-haiku-5-5. This scope supplied 23 skill descriptions.</p>
            <ul style="margin: 8px 0 0; padding-left: 20px; font-size: 14px; color: var(--ink-2); line-height: 1.7"><li><strong>bug-triage</strong> · 2</li><li>{SKILL} · 1</li></ul>
            <div class="tp-row" style="margin-top: 10px"><button type="button" class="sm-btn" onClick="{{{{ saveCase }}}}">{{{{ caseLabel }}}}</button><a class="sm-btn" href="TA-31-Edit-with-AI.dc.html">Edit skill using this request</a></div>
            <sc-if value="{{{{ savedNote }}}}" hint-placeholder-val="{{{{ false }}}}"><p role="status" class="sm-hint" style="margin: 8px 0 0">Saved to this scope’s regression prompts.</p></sc-if>
          </div></sc-if>
        </section>
        <details style="margin-top: 14px; padding-top: 10px; border-top: 1px solid var(--line-subtle)"><summary>Observed invocation from an OpenCode trace</summary><p class="sm-hint" style="margin: 6px 0">Select OpenCode 2.3.2 JSONL from one completed run. The file is read in this browser.</p><button type="button" class="sm-btn">Choose a trace…</button></details>'''
    actions = '<button type="button" class="sm-btn" onClick="{{ close }}">Close</button>'
    overlay = dlg('dg-t', 'Why didn’t this skill run?', dbody, actions, maxw=720)
    code = '''    v.open = st !== 'closed';
    v.found = st !== 'start';
    v.check = () => go('discovery checked');
    v.simStart = ['start', 'discovery checked'].includes(st);
    v.simPreview = () => go('preview simulation');
    v.simSend = st === 'preview simulation' || st === 'error';
    v.isError = st === 'error';
    v.simLabel = 'Send and simulate';
    v.simulate = () => go('simulated');
    v.simDone = st === 'simulated';
    v.caseLabel = 'Save regression case'; v.savedNote = !!S.saved;
    v.saveCase = () => set({ saved: true });
    v.close = () => go('closed');'''
    return add(page(file='TA-32-Why-didnt-it-run.dc.html', title='Why didn’t this skill run?', h1=SKILL, lede=LEDE, body=skill_backdrop(),
                    code=code, overlay=overlay, states=['start', 'discovery checked', 'preview simulation', 'simulated', 'error', 'closed'],
                    default='simulated', current='Skills', height=1500))


# --------------------------------------------------------------- TA-33
BROKEN = {
    'not readable text': ('Not readable text', 'The file is not saved as UTF-8 text. This screen offers manual repair because text Undo cannot restore its original bytes.',
                          'Keep a copy of the original file, then open it in a text editor and save it as UTF-8.', '~/.codex/skills/notes-ja/SKILL.md'),
    'can’t be read': ('Can’t be read', 'The app cannot parse this skill’s document. Agent loading is not checked.',
                      'Replace it with a working copy, or repair the first lines by hand.', '~/.codex/skills/notes-ja/SKILL.md'),
    'unusual folder name': ('Unusual folder name', 'The app cannot address this entry using its supported skill names. Agent loading is not checked.',
                            'Rename the folder to lowercase words joined by hyphens.', '~/.codex/skills/Notes JA'),
}


def broken_help():
    keys = list(BROKEN)
    dbody = '''        <p class="tp-p" style="margin-top: 8px">{{ text }}</p>
        <div style="margin-top: 14px; padding: 12px 14px; border-radius: 12px; background: var(--raise); border: 1px solid var(--line)"><strong style="display: block; color: var(--ink); margin-bottom: 4px">What to do</strong><span class="tp-p">{{ how }}</span><code class="tp-mono" style="display: block; margin-top: 8px; overflow-wrap: anywhere">{{ path }}</code></div>
'''
    actions = '<button type="button" class="sm-btn sm-btn--primary" onClick="{{ close }}">Close</button>'
    overlay = dlg('bh-t', '{{ title }}', dbody, actions)
    body = f'''        <div class="tp-stack" aria-hidden="true" inert>
          <p role="note" class="tp-row" style="margin: 0; padding: 12px 14px; border: 1px solid var(--line); border-radius: 12px"><span class="pill bad">{{ pill }}</span><span style="flex: 1">{{ title }}. {{ short }}</span><span class="sm-btn">Show me how</span></p>
        </div>'''
    table = json.dumps({k: list(v) for k, v in BROKEN.items()}, ensure_ascii=False)
    code = f'''    const T = {table};
    v.open = st !== 'closed';
    const row = T[st] || T['{keys[0]}'];
    v.short = row[0]; v.text = row[1]; v.how = row[2]; v.path = row[3];
    v.pill = st === 'unusual folder name' ? 'Unusual name' : 'Can’t read';
    // A damaged copy with a working copy elsewhere is replaced without this dialog, so “Can’t be read” here means no agent has one.
    v.title = st === 'unusual folder name' ? 'Codex can’t read “Notes JA”' : st === 'not readable text' ? 'Codex can’t read “notes-ja”' : 'No agent can read “notes-ja”';
    v.close = () => go('closed');'''
    return add(page(file='TA-33-Broken-copy-help.dc.html', title='Broken copy help', h1='notes-ja', lede='Notes in Japanese for release reviews.', body=body, code=code, overlay=overlay,
                    states=keys + ['closed'], current='Skills', height=800))


for f in (add_to_agent, move_to_trash, delete_forever, restore, make_match, edit_with_ai, diagnose, broken_help):
    f()
