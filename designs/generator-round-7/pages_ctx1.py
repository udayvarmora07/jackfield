"""Round 9 boards 34-37: skill page, editor, new skill, Skills table with AI in place."""
from ctx_common import *

PAGES = []


def add(p):
    PAGES.append(p)
    return p


SK = 'code-review'
SK_DESC = 'Review a diff for bugs, risky patterns and missing tests before you commit.'


# ------------------------------------------------------------------ shared panels
def improve_panel(foot, extra_body='', extra_foot=''):
    sent = esc('Rewrite this description so the agent picks the skill for the right requests.\n\ncode-review: Review a diff for bugs, risky patterns and missing tests before you commit.\n\nRequests it should win (8 of 12; 4 are held back to check the result):\n- Look over my changes before I push\n- Anything wrong with this diff?\n… 6 more')
    check = mini_egress(sent, '3 rewrites, then 36 trial picks · about 9,800 tokens', 'The saved description and 8 of its 12 saved test requests. The rewrites are then tested on all 12 with your model.')
    result = '''<div class="tp-box"><table class="tp-tbl"><caption class="tp-sr">Rewrites and how often each was picked</caption><thead><tr><th scope="col">Description</th><th scope="col">All 12</th><th scope="col">4 held back</th></tr></thead><tbody>
  <tr><td><strong>Now</strong><br>Review a diff for bugs, risky patterns and missing tests before you commit.</td><td>7</td><td>2</td></tr>
  <tr class="sel"><td><strong>Rewrite A</strong> <span class="pill ok">Better</span><br>Review a diff or pull request for bugs, risky patterns and missing tests. Use before you commit, push or merge.</td><td>11</td><td>4</td></tr>
  <tr><td><strong>Rewrite B</strong> <span class="pill unk">Only on seen requests</span><br>Code review for diffs and pull requests.</td><td>9</td><td>2</td></tr>
</tbody></table></div>
<p class="sm-hint" style="margin: 0">A rewrite is recommended only when it wins more of the 4 requests the AI never saw.</p>'''
    return panel('improve', 'Improve the description', 'Rewrites tested with your model on code-review’s saved requests.', check, result, foot, send='Send and rewrite', extra_body=extra_body, extra_foot=extra_foot)


# ------------------------------------------------------------------ TA-34 skill page
def skill_page():
    doc = '''<div class="ai-doc">
  <p>Read the diff and the tests that cover it before you comment. Report what would break, most severe first.</p>
  <h2>Background</h2>
  <p>Most review comments that matter are about behaviour, not style. A missing test for a new branch is a finding; a variable name usually isn’t.</p>
  <h2>Steps</h2>
  <ol><li>Read the diff and the tests that cover it.</li><li>Work through checklist.md.</li><li>Report each finding with its file and line, most severe first.</li></ol>
  <h2>Don’t</h2>
  <ul><li>Rewrite code the user didn’t ask about.</li><li>Comment on whitespace-only changes.</li></ul>
</div>'''
    aside = f'''<div class="tp-stack" style="gap: 12px">
  <section class="ai-card" aria-labelledby="c-size"><h2 id="c-size">Size</h2>
    <p class="tp-p" style="margin: 0"><strong style="color: var(--ink)">About 5,200 tokens</strong> each time it loads. SKILL.md has 412 lines.</p>
    <p class="sm-hint" style="margin: 4px 0 0">Uses about 6% of Claude Code’s skill list space.</p>
    <div class="tp-row" style="margin-top: 10px">{ai_btn('Shorten with AI', 'open_shorten')}</div>
  </section>
  <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}">
  <section class="ai-card" aria-labelledby="c-test"><h2 id="c-test">Testing</h2>
    <div class="ai-line"><div><strong>Which requests pick it?</strong><span class="t">Not tested yet. Writes 6 requests it should win and 2 it shouldn’t.</span></div><button type="button" class="sm-btn sm-btn--sm" onClick="{{{{ open_trigger }}}}">Test with AI</button></div>
    <div class="ai-line"><div><strong>Does it help?</strong><span class="t"><span class="pill ok">Helps</span> 21 Nov: 16 of 18 checks with it, 9 of 18 without.</span></div><button type="button" class="sm-btn sm-btn--sm" onClick="{{{{ open_evals }}}}">Run again</button></div>
    <div class="ai-line"><div><strong>Does every section earn its place?</strong><span class="t">Leave one section out and run its 6 test cases.</span></div><button type="button" class="sm-btn sm-btn--sm" onClick="{{{{ open_ablate }}}}">Test with AI</button></div>
  </section>
  </sc-if>
  <section class="ai-card" aria-labelledby="c-sim"><h2 id="c-sim">Similar skills</h2>
    <p class="tp-p" style="margin: 0"><a href="A04-Skill-Page.dc.html">security-review</a> and <a href="A04-Skill-Page.dc.html">review-checklist</a> have similar names and descriptions.</p>
    <p class="sm-hint" style="margin: 4px 0 0">Found on your computer. They may compete for the same requests.</p>
    <div class="tp-row" style="margin-top: 10px">{ai_btn('Ask AI to judge', 'open_similar')}</div>
  </section>
  <section class="ai-card" aria-labelledby="c-chk"><h2 id="c-chk">Checks</h2>
    <p class="tp-row" style="gap: 8px; margin: 0; font-size: 14px; color: var(--ink-2)"><span class="pill ok">Valid</span><span class="pill ok">Nothing risky found</span></p>
    <p class="sm-hint" style="margin: 6px 0 0">Scanned SKILL.md and 2 other files. Nothing to explain, so no AI is offered.</p>
  </section>
  <section class="ai-card" aria-labelledby="c-hist"><h2 id="c-hist">History</h2>
    <ul class="tp-runs" style="list-style: none; margin: 0; padding: 0"><li style="border-top: 0; padding-top: 0"><span style="flex: 1 1 auto">Edited in Claude Code</span><span class="sm-hint">22 Nov</span></li><li><span style="flex: 1 1 auto">Description changed (Improve with AI, claude-haiku-5-5)</span><span class="sm-hint">14 Nov</span></li><li><span style="flex: 1 1 auto">Created</span><span class="sm-hint">28 Oct</span></li></ul>
  </section>
</div>'''
    body = f'''        <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}"><p class="tp-row" style="gap: 10px; margin: -14px 0 18px; font-size: 13px; color: var(--mute)">Agents pick this skill from its description.<button type="button" class="sm-btn sm-btn--sm" onClick="{{{{ open_improve }}}}">Improve it with AI</button></p></sc-if>
        <div class="tp-row" style="margin: 0 0 18px; gap: 10px">
          <a class="sm-btn sm-btn--accent" href="TA-35-Editor-AI.dc.html">Edit</a>
          <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}"><a class="sm-btn" href="TA-31-Edit-with-AI.dc.html">Edit with AI</a></sc-if>
          <a class="sm-btn" href="TA-43-Add-to-agent-AI.dc.html">Add to agent</a>
          <a class="sm-btn" href="TA-32-Why-didnt-it-run.dc.html">Why isn’t it running?</a>
        </div>
        <ul class="ai-copies" aria-label="Copies">
          <li>{agm("Claude Code")}Claude Code <span class="pill ok">On</span></li><li>{agm("Codex")}Codex <span class="pill ok">On</span></li><li>{agm("OpenCode")}OpenCode <span class="pill ok">On</span></li><li>{agm("Shared folder")}Shared folder <span class="pill off">Not here</span></li>
        </ul>
        <div class="ai-cols">
{doc}
{aside}
        </div>'''

    sh_check = mini_egress(esc('Shorten this skill. Keep essential instructions in SKILL.md and move details into reference files under references/. Link every new file. Don’t change the header.\n\n[SKILL.md of code-review, 412 lines]'),
                           'About 5,200 tokens in, up to 4,000 out', 'The whole SKILL.md of code-review. Other files in its folder are not sent.')
    sh_res = '''<div class="tp-grid2" style="grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px">
  <div class="tp-stat" style="padding: 10px 12px"><span class="sm-cap">Each load</span><span class="tp-big" style="font-size: 22px">1,900</span><span class="sm-hint">tokens, from 5,200</span></div>
  <div class="tp-stat" style="padding: 10px 12px"><span class="sm-cap">SKILL.md</span><span class="tp-big" style="font-size: 22px">120</span><span class="sm-hint">lines, from 412</span></div>
  <div class="tp-stat" style="padding: 10px 12px"><span class="sm-cap">New files</span><span class="tp-big" style="font-size: 22px">2</span><span class="sm-hint">read when needed</span></div>
</div>
<div class="tp-box"><table class="tp-tbl"><caption class="tp-sr">Where each section goes</caption><thead><tr><th scope="col">Section</th><th scope="col">Goes to</th></tr></thead><tbody>
  <tr><td>Steps, Don’t</td><td>Stays in SKILL.md</td></tr><tr><td>Background</td><td class="tp-mono">references/background.md</td></tr><tr><td>Examples</td><td class="tp-mono">references/examples.md</td></tr>
</tbody></table></div>
<p class="sm-hint" style="margin: 0">Opens the same file-by-file review as an update. Nothing changes until you apply it, and the old folder is kept.</p>'''
    sh_foot = '<a class="sm-btn sm-btn--accent" href="TA-44-Update-review-AI.dc.html">Review the change</a><button type="button" class="sm-btn" onClick="{{ retry }}">Try again</button>'

    tr_rows = [('Look over my changes before I push', 'code-review', 'ok', 'Right'), ('Anything wrong with this diff?', 'code-review', 'ok', 'Right'),
               ('Review PR 482', 'code-review', 'ok', 'Right'), ('Check this change for missing tests', 'code-review', 'ok', 'Right'),
               ('Is this commit safe to merge?', 'code-review', 'ok', 'Right'), ('Review the auth changes for security holes', 'security-review', 'warn', 'Went elsewhere'),
               ('Format this file', '(none)', 'ok', 'Right: not taken'), ('Explain what this diff does', '(none)', 'ok', 'Right: not taken')]
    trs = ''.join(f'<tr><td>{a}</td><td class="tp-mono">{b}</td><td><span class="pill {c}">{d}</span></td></tr>' for a, b, c, d in tr_rows)
    tr_check = mini_egress(esc('Which skill, if any, would you use for this request? Answer with its name or none.\n\nSkills (58 names and descriptions in Claude Code)…\n\nRequest: Look over my changes before I push'),
                           '8 requests × 3 runs · about 14,000 tokens', 'First your model writes 6 requests code-review should win and 2 near misses. Then it picks a skill for each from Claude Code’s list, as the agent would.')
    tr_res = f'''<div class="tp-verdict"><div><h3>Picked for 5 of its 6 requests</h3><p class="tp-p">security-review took “Review the auth changes for security holes”. Neither near miss went to code-review.</p></div></div>
<div class="tp-box"><table class="tp-tbl"><caption class="tp-sr">Each request</caption><thead><tr><th scope="col">Request</th><th scope="col">Picked</th><th scope="col">Result</th></tr></thead><tbody>{trs}</tbody></table></div>
<p class="sm-hint" style="margin: 0">A simulation with your model, 3 runs each. The agent itself may choose differently.</p>'''
    tr_foot = '<button type="button" class="sm-btn sm-btn--accent" onClick="{{ close }}">Save as its test requests</button><button type="button" class="sm-btn" onClick="{{ open_improve }}">Improve the description</button>'

    cases = [('Find the bug in a diff that drops a null check', '3 of 3', '1 of 3'), ('Flag a missing test for a new branch', '3 of 3', '2 of 3'),
             ('Report findings most severe first', '3 of 3', '0 of 3'), ('Mention the file and line of each finding', '2 of 3', '1 of 3')]
    ev_rows = ''.join(f'<tr><td>{a}</td><td>{b}</td><td>{c}</td></tr>' for a, b, c in cases)
    ev_check = mini_egress(esc('Case 1, with the skill: [code-review SKILL.md as instructions] + Find the bug in this diff…\nCase 1, without the skill: Find the bug in this diff…\n… 6 cases × 2 × 3 runs'),
                           '36 requests · about 54,000 tokens', 'Each of code-review’s 6 test cases from evals/evals.json, with the skill and without it, 3 times in a random order.')
    ev_res = f'''<div class="tp-verdict good"><div><h3>It still helps</h3><p class="tp-p">With code-review, answers passed <strong>16 of 18</strong> checks. Without it, <strong>9 of 18</strong>. Difference +39 pts, 95% interval +17 to +61 pts.</p></div></div>
<div class="tp-box"><table class="tp-tbl"><caption class="tp-sr">Checks passed per case</caption><thead><tr><th scope="col">Case</th><th scope="col">With</th><th scope="col">Without</th></tr></thead><tbody>{ev_rows}</tbody></table></div>
<p class="sm-hint" style="margin: 0">Showing 4 of 6 cases. Graded only by the checks in evals.json; no AI judges the answers.</p>'''
    ev_foot = '<button type="button" class="sm-btn" onClick="{{ close }}">Done</button><span class="sm-hint">Saved with today’s date. The Testing card shows it.</span>'

    ab_check = '''<div><label class="tp-label" for="ab-p">Leave out</label><select id="ab-p" class="sm-select" style="min-width: 0; width: 100%"><option>The section “Background” · lines 12–80</option><option>The section “Don’t”</option><option>The whole skill</option></select></div>''' + mini_egress(
        esc('Each test case twice: with the whole skill, and with “Background” left out.\n… 6 cases × 2 × 3 runs'), '36 requests · about 61,000 tokens', 'code-review’s 6 test cases, each run with the whole skill and with the part left out.')
    ab_res = '''<div class="tp-verdict good"><div><h3>Not worse without “Background”</h3><p class="tp-p">15 of 18 checks passed with it and 15 of 18 without. Leaving it out saves about 2,100 tokens every time the skill loads.</p></div></div>
<p class="sm-hint" style="margin: 0">Results are only as good as the skill’s test cases. Ties count as “not worse”.</p>'''
    ab_foot = '<a class="sm-btn sm-btn--accent" href="TA-35-Editor-AI.dc.html">Review removing it</a><span class="sm-hint">Opens the editor with that section taken out.</span>'

    si_check = mini_egress(esc('Do these two skills compete for the same requests, or give conflicting instructions? Quote the lines.\n\n[code-review SKILL.md]\n[security-review SKILL.md]\n… 2 pairs, each asked twice with the order swapped'),
                           '2 pairs × 2 orders · about 11,000 tokens', 'The text of code-review and of each similar skill. Each pair is asked twice, with the order swapped.')
    si_res = '''<ul style="list-style: none; margin: 0; padding: 0">
  <li style="padding: 0 0 12px"><p class="tp-row" style="gap: 8px; margin: 0"><span class="pill warn">Overlap</span><strong style="color: var(--ink)">security-review</strong><span class="sm-hint">same in both orders</span></p>
    <p class="tp-quote" style="margin-top: 8px">code-review: “Flag risky patterns such as SQL built from strings.”</p><p class="tp-quote" style="margin-top: 6px">security-review: “Find injection risks in a diff.”</p>
    <p class="tp-p" style="margin: 8px 0 0"><span class="sm-cap" style="margin-right: 6px">Suggested boundary</span>“Leave security findings to security-review; code-review covers bugs and tests.”</p></li>
  <li style="padding: 12px 0 0; border-top: 1px solid var(--line-subtle)"><p class="tp-row" style="gap: 8px; margin: 0"><span class="pill ok">Fine</span><strong style="color: var(--ink)">review-checklist</strong><span class="sm-hint">different jobs</span></p></li>
</ul>
<p class="sm-hint" style="margin: 0">Every quote is checked against the skill it came from. Nothing is edited.</p>'''
    si_foot = '<a class="sm-btn" href="TA-35-Editor-AI.dc.html">Edit code-review</a><button type="button" class="sm-btn" onClick="{{ close }}">Close</button>'

    imp_foot = '<button type="button" class="sm-btn sm-btn--accent" onClick="{{ useA }}">Use rewrite A</button><span class="sm-hint">Saved through the usual edit, to the 3 places that share it.</span>'

    overlay = '\n'.join([
        panel('shorten', 'Shorten code-review', 'Keeps the essentials in SKILL.md and moves detail into reference files.', sh_check, sh_res, sh_foot, send='Send and shorten', busy='Sending SKILL.md to claude-haiku-5-5…'),
        panel('trigger', 'Which requests pick code-review?', 'A simulation with your model of how an agent picks a skill.', tr_check, tr_res, tr_foot, send='Send and test', busy='Testing request 9 of 24…'),
        panel('evals', 'Does code-review still help?', 'Its own test cases, with and without the skill.', ev_check, ev_res, ev_foot, send='Send and run', busy='Running 36 requests…'),
        panel('ablate', 'Does every section earn its place?', 'Leave one part out and compare the results.', ab_check, ab_res, ab_foot, send='Send and compare', busy='Running 36 requests…'),
        panel('similar', 'Do these skills compete?', 'code-review, security-review and review-checklist.', si_check, si_res, si_foot, send='Send and judge', busy='Judging 2 pairs…'),
        improve_panel(imp_foot),
        toast('done', 'Changed the description of code-review in 3 places.'),
    ])
    whiches = ['shorten', 'trigger', 'evals', 'ablate', 'similar', 'improve']
    code = ctx_code(whiches, '''    v.useA = () => go('page', { used: true, gone: false });
    v.done = !!S.used && !S.gone && st === 'page'; v.undo = () => set({ used: false });
''')
    states = ['page', 'shorten · not connected', 'shorten · check', 'shorten · sending', 'shorten · result', 'shorten · error', 'shorten · over limit',
              'trigger · check', 'trigger · result', 'evals · result', 'ablate · check', 'ablate · result', 'similar · result', 'improve · result', 'AI off']
    return add(page(file='TA-34-Skill-page-AI.dc.html', title='Skill page · AI in place', h1=SK, lede=SK_DESC, body=body,
                    code=code, overlay=overlay, states=states, default='shorten · result', current='Skills', height=1500))


# ------------------------------------------------------------------ TA-35 editor
def editor():
    body_text = esc('Read the diff and the tests that cover it before you comment. Report what would break, most severe first.\n\n## Background\n\nMost review comments that matter are about behaviour, not style.\n\n## Steps\n\n1. Read the diff and the tests that cover it.\n2. Work through checklist.md.\n3. Report each finding with its file and line, most severe first.')
    body = f'''        <div class="ai-cols">
          <div>
            <div class="ai-field-h"><div><label class="tp-label" for="ed-d" style="margin: 0">Description</label><p class="sm-hint" style="margin: 2px 0 0">Agents read this to decide when to use the skill. One or two plain sentences.</p></div>
              {ai_btn('Improve with AI', 'open_improve')}</div>
            <textarea id="ed-d" class="tp-area" style="max-width: none; min-height: 72px; margin-top: 8px">{{{{ desc }}}}</textarea>
            <p class="sm-hint" style="margin: 6px 0 0">{{{{ descCount }}}}</p>
            <div class="ai-field-h" style="margin-top: 22px"><div><span class="tp-label" style="margin: 0">Content</span><p class="sm-hint" style="margin: 2px 0 0">The instructions the agent follows, written in Markdown.</p></div>
              <div class="tp-row" style="gap: 8px"><sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}"><a class="sm-btn sm-btn--sm" href="TA-31-Edit-with-AI.dc.html">Edit with AI</a></sc-if><div class="tp-seg" role="group" aria-label="Editor view"><button type="button" aria-pressed="true">Write</button><button type="button" aria-pressed="false">Preview</button></div></div></div>
            <textarea class="tp-area tp-mono" aria-label="Instructions" style="max-width: none; min-height: 420px; margin-top: 8px">{body_text}</textarea>
            <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}"><p class="sm-hint" style="margin: 6px 0 0">Select some text first to have AI change only that part.</p></sc-if>
          </div>
          <section class="ai-card" aria-labelledby="sv-h"><h2 id="sv-h">Save to</h2>
            <p class="sm-hint" style="margin: 0 0 8px">Every ticked place gets this exact version.</p>
            <label class="tp-check tp-row" style="gap: 10px; padding: 8px 0"><input type="checkbox" checked>{agm("Claude Code")}Claude Code</label>
            <label class="tp-check tp-row" style="gap: 10px; padding: 8px 0"><input type="checkbox" checked>{agm("Codex")}Codex</label>
            <label class="tp-check tp-row" style="gap: 10px; padding: 8px 0"><input type="checkbox" checked>{agm("OpenCode")}OpenCode</label>
          </section>
        </div>'''
    pre = '''        <div class="tp-row" style="justify-content: flex-end; gap: 12px; margin-bottom: -8px">
          <sc-if value="{{ dirty }}" hint-placeholder-val="{{ false }}"><span class="sm-hint" role="status">Unsaved changes</span></sc-if>
          <a class="sm-btn" href="TA-34-Skill-page-AI.dc.html">Cancel</a><button type="button" class="sm-btn sm-btn--accent" disabled="{{ notDirty }}">Save to 3 places</button>
        </div>
'''
    foot = '<button type="button" class="sm-btn sm-btn--accent" onClick="{{ useA }}">Put rewrite A in the field</button><span class="sm-hint">Nothing is saved until you press Save.</span>'
    unsaved = '''        <sc-if value="{{ pUnsaved }}" hint-placeholder-val="{{ false }}"><div class="tp-verdict"><div><h3>You’ve changed the description</h3><p class="tp-p">Improve with AI tests the saved description against its saved requests. Save your change first, or test the saved one.</p></div></div></sc-if>'''
    ufoot = '''        <sc-if value="{{ pUnsaved }}" hint-placeholder-val="{{ false }}"><button type="button" class="sm-btn sm-btn--accent" onClick="{{ open_improve }}">Test the saved description</button><button type="button" class="sm-btn" onClick="{{ close }}">Close</button></sc-if>'''
    p = improve_panel(foot, unsaved, ufoot)
    code = ctx_code(['improve'], '''    v.pUnsaved = phase === 'unsaved changes';
    const used = st === 'page · rewrite used' || !!S.used;
    v.desc = used ? 'Review a diff or pull request for bugs, risky patterns and missing tests. Use before you commit, push or merge.' : (phase === 'unsaved changes' ? 'Review a diff for bugs and missing tests.' : 'Review a diff for bugs, risky patterns and missing tests before you commit.');
    v.descCount = v.desc.length + ' / 1024 · uses about 6% of Claude Code’s skill list space';
    v.dirty = used || phase === 'unsaved changes'; v.notDirty = !v.dirty;
    v.useA = () => go('page', { used: true });
''')
    states = ['page', 'improve · check', 'improve · sending', 'improve · result', 'improve · unsaved changes', 'page · rewrite used', 'AI off']
    return add(page(file='TA-35-Editor-AI.dc.html', title='Editor · AI in place', h1='Editing code-review',
                    lede='Saved to the places ticked under Save to. You can undo a save.', body=body, pre=pre,
                    code=code, overlay=p, states=states, default='improve · result', current='Skills', height=1200))


# ------------------------------------------------------------------ TA-36 new skill
def new_skill():
    sent = esc('Write an agent skill from this brief. Return SKILL.md.\n\nBrief: Write release notes from the pull requests merged since the last tag. Group them as Features, Fixes and Chores. Skip bots.\n\nSkills already in Claude Code (58 names and descriptions, so the draft doesn’t compete with them):\nchangelog: Keep CHANGELOG.md up to date…\n… 57 more')
    body = f'''        <div class="tp-stack">
          <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}">
          <div class="ai-choice" role="group" aria-label="How do you want to start?">
            <button type="button" aria-pressed="{{{{ isWrite }}}}" onClick="{{{{ pickWrite }}}}"><strong>Write it yourself</strong>Start from a blank skill or a template.</button>
            <button type="button" aria-pressed="{{{{ isDescribe }}}}" onClick="{{{{ pickDescribe }}}}"><strong>Describe it, and AI drafts it</strong>A sentence or two is enough. You check the draft before anything is created.</button>
          </div>
          </sc-if>
          <sc-if value="{{{{ showBrief }}}}" hint-placeholder-val="{{{{ false }}}}">
          <section class="step" aria-labelledby="ns-b"><h2 id="ns-b">Describe the skill</h2>
            <label for="ns-brief" class="tp-label">What should it do, and when?</label>
            <textarea id="ns-brief" class="tp-area" style="max-width: none">Write release notes from the pull requests merged since the last tag. Group them as Features, Fixes and Chores. Skip bots.</textarea>
            <div class="tp-row" style="margin-top: 12px; align-items: flex-end; gap: 16px"><div><label for="ns-scope" class="tp-label">Check it against</label><select id="ns-scope" class="sm-select" style="min-width: 220px"><option>Claude Code · 58 skills</option><option>Codex · 41 skills</option></select></div></div>
            <details style="margin-top: 14px"><summary>What will be sent</summary><p class="sm-hint" style="margin: 8px 0">Your brief, plus the names and descriptions of the skills it is checked against. No skill text.</p><pre class="sent">{sent}</pre><p class="sm-hint" style="margin: 8px 0 0">To {TO} · about 2,400 words in, up to 1,200 out · {TODAY}</p></details>
            <div class="tp-row" style="margin-top: 16px"><button type="button" class="sm-btn sm-btn--accent" onClick="{{{{ draft }}}}">{{{{ draftLabel }}}}</button>
              <sc-if value="{{{{ busy }}}}" hint-placeholder-val="{{{{ false }}}}"><span class="ai-busy" role="status"><i aria-hidden="true"></i>Drafting, then testing which requests pick it…</span></sc-if>
              <sc-if value="{{{{ failed }}}}" hint-placeholder-val="{{{{ false }}}}"><p role="alert" class="tp-err">{ICON_ERR}<span>Couldn’t reach your AI service. Nothing was created. Check it in <a href="TA-39-Settings-AI.dc.html">Settings → AI service</a>.</span></p></sc-if>
            </div>
          </section>
          </sc-if>
          <sc-if value="{{{{ drafted }}}}" hint-placeholder-val="{{{{ false }}}}">
          <div class="tp-verdict"><div style="flex: 1 1 auto"><h3>Drafted from your brief. Check it before you create it.</h3>
            <ul style="list-style: none; margin: 8px 0 0; padding: 0; display: flex; flex-direction: column; gap: 6px; font-size: 14px; color: var(--ink-2)">
              <li class="tp-row" style="gap: 10px"><span class="pill ok">Valid</span>Name and description follow the rules.</li>
              <li class="tp-row" style="gap: 10px"><span class="pill ok">Picked 5 of 5</span>Your model picked it for every request it should handle.</li>
              <li class="tp-row" style="gap: 10px; align-items: flex-start"><span class="pill warn">Takes 1 request</span><span style="flex: 1 1 260px">“Update the changelog for 2.3” went to it instead of changelog.</span></li>
            </ul>
            <div class="tp-row" style="margin-top: 10px"><button type="button" class="sm-btn sm-btn--sm" onClick="{{{{ pickDescribe }}}}">Change the brief</button><button type="button" class="sm-btn sm-btn--sm" onClick="{{{{ draft }}}}">Draft again</button></div></div></div>
          </sc-if>
          <sc-if value="{{{{ showForm }}}}" hint-placeholder-val="{{{{ true }}}}">
          <section class="step" aria-labelledby="ns-f"><h2 id="ns-f">{{{{ formTitle }}}}</h2>
            <div class="tp-stack" style="gap: 14px; margin-top: 6px">
              <div><label class="tp-label" for="ns-n">Name</label><input id="ns-n" class="tp-input tp-mono" value="{{{{ fName }}}}" placeholder="lowercase-with-dashes"></div>
              <div><label class="tp-label" for="ns-d">Description</label><textarea id="ns-d" class="tp-area" style="max-width: none; min-height: 64px">{{{{ fDesc }}}}</textarea></div>
              <fieldset style="border: 0; padding: 0; margin: 0"><legend class="tp-label">Add it to</legend><div class="tp-row" style="gap: 18px"><label class="tp-check tp-row" style="gap: 8px"><input type="checkbox" checked>{agm("Claude Code")}Claude Code</label><label class="tp-check tp-row" style="gap: 8px"><input type="checkbox" checked>{agm("Codex")}Codex</label><label class="tp-check tp-row" style="gap: 8px"><input type="checkbox">{agm("OpenCode")}OpenCode</label></div></fieldset>
              <div><label class="tp-label" for="ns-body">Instructions</label><textarea id="ns-body" class="tp-area tp-mono" style="max-width: none; min-height: 160px">{{{{ fBody }}}}</textarea></div>
            </div>
            <div class="tp-row" style="margin-top: 16px"><button type="button" class="sm-btn sm-btn--accent" disabled="{{{{ cantCreate }}}}">Create in 2 places</button><span class="sm-hint">{{{{ createHint }}}}</span></div>
          </section>
          </sc-if>
        </div>'''
    code = '''    v.aiOn = st !== 'AI off';
    const mode = st === 'AI off' ? 'write' : st;
    v.isWrite = mode === 'write'; v.isDescribe = mode !== 'write';
    v.pickWrite = () => go('write'); v.pickDescribe = () => go('describe');
    v.showBrief = mode === 'describe' || mode === 'drafting' || mode === 'error';
    v.busy = mode === 'drafting'; v.failed = mode === 'error';
    v.draftLabel = mode === 'error' ? 'Try again' : 'Send and draft';
    v.draft = () => go('drafted');
    v.drafted = mode === 'drafted';
    v.showForm = mode === 'write' || mode === 'drafted';
    v.formTitle = v.drafted ? 'The draft, ready to edit' : 'Your skill';
    v.fName = v.drafted ? 'release-notes-from-prs' : '';
    v.fDesc = v.drafted ? 'Write release notes from pull requests merged since the last tag. Use when preparing a release or when asked what changed.' : '';
    v.fBody = v.drafted ? '## Steps\\n1. Find the last tag: git describe --tags --abbrev=0.\\n2. List merged pull requests since then, skipping bots.\\n3. Group them as Features, Fixes and Chores, one line each.' : '';
    v.cantCreate = !v.drafted;
    v.createHint = v.drafted ? 'Nothing is created until you press Create. You can still change anything above.' : 'Give it a name and a description first.';'''
    return add(page(file='TA-36-New-skill-AI.dc.html', title='New skill · two ways to start', h1='New skill',
                    lede='Write it yourself, or describe it in a sentence and let your AI service draft it. Both end in the same form, and nothing is created until you press Create.',
                    body=body, code=code, states=['write', 'describe', 'drafting', 'drafted', 'error', 'AI off'], default='drafted', current='Skills', height=1300))


# ------------------------------------------------------------------ TA-37 skills table
def skills_table():
    rows = [('code-review', 'Review a diff for bugs, risky patterns and missing tests before you commit.', 3),
            ('sql-tuning', 'Read query plans and fix slow queries.', 2),
            ('security-review', 'Find injection risks, leaked secrets and unsafe defaults in a diff.', 2),
            ('test-driven-development', 'Write the failing test first, then the smallest code that makes it pass.', 4),
            ('release-notes', 'Writes release notes in the house format.', 1),
            ('api-design', 'Design REST endpoints with consistent names, errors and paging.', 1)]
    trs = ''.join(f'<tr><td><a href="TA-34-Skill-page-AI.dc.html" class="tp-mono" style="color: var(--ink); font-weight: 600">{n}</a></td><td>{d}</td><td>{c} agents</td></tr>' for n, d, c in rows)
    body = f'''        <div class="tp-stack">
          <div><label for="sf" class="tp-sr">Filter by name or what it does</label><input id="sf" class="tp-input" type="search" style="max-width: none" value="{{{{ q }}}}" placeholder="Filter by name or what it does"></div>
          <sc-if value="{{{{ hasRows }}}}" hint-placeholder-val="{{{{ true }}}}">
            <div class="tp-box"><table class="tp-tbl"><caption class="tp-sr">Skills</caption><thead><tr><th scope="col">Skill</th><th scope="col">What it does</th><th scope="col">Where</th></tr></thead><tbody>{trs}</tbody></table></div>
            <p class="sm-hint" style="margin: 0">Showing 6 of 142 skills.</p>
          </sc-if>
          <sc-if value="{{{{ noRows }}}}" hint-placeholder-val="{{{{ false }}}}">
            <div class="step"><p class="tp-p" style="margin: 0"><strong style="color: var(--ink)">No skill names or descriptions contain all of these words.</strong> Try fewer words, or clear the filter.</p>
              <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}">
              <div class="tp-row" style="margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--line-subtle)"><button type="button" class="sm-btn" onClick="{{{{ open_ask }}}}">Ask AI which skill fits</button><span class="sm-hint">Sends your words and each skill’s name and short description. Never a skill’s text.</span></div>
              </sc-if>
            </div>
          </sc-if>
        </div>'''
    check = mini_egress(esc('Question: review a database migration before merging\n\nSkills (name, agents, first line of the description):\nsql-tuning · Claude Code, Codex · Read query plans and fix slow queries…\ncode-review · all agents · Review a diff for bugs…\n… 140 more'),
                        '142 names and descriptions · about 4,600 words', 'Your words, and each skill’s name, agents and first 300 characters of its description.')
    res = '''<sc-if value="{{ fit }}" hint-placeholder-val="{{ true }}"><div class="tp-verdict good"><div><h3>Use sql-tuning, then code-review</h3><p class="tp-p"><a href="TA-34-Skill-page-AI.dc.html">sql-tuning</a> checks that new indexes and queries won’t be slow. <a href="TA-34-Skill-page-AI.dc.html">code-review</a> covers the migration file and its tests.</p></div></div>
<p class="tp-p" style="margin: 0">Nothing in your library checks that a migration can be rolled back. <a href="TA-01-Install.dc.html">Find one to install</a></p></sc-if>
<sc-if value="{{ noFit }}" hint-placeholder-val="{{ false }}"><div class="tp-verdict"><div><h3>None of your skills fits this</h3><p class="tp-p">The closest is code-review, which is about diffs in general. <a href="TA-01-Install.dc.html">Look for one to install</a> or <a href="TA-36-New-skill-AI.dc.html">describe a new one</a>.</p></div></div></sc-if>
<p class="sm-hint" style="margin: 0">Every skill named here is checked against your library, so each link opens a real skill.</p>'''
    foot = '<button type="button" class="sm-btn" onClick="{{ close }}">Close</button>'
    overlay = panel('ask', 'Which skill fits?', '“review a database migration before merging”', check, res, foot, send='Ask', busy='Asking claude-haiku-5-5…')
    code = ctx_code(['ask'], '''    v.noFit = st === 'ask · nothing fits'; v.fit = !v.noFit;
    if (v.noFit) v.pRes = true;
    const filtered = st !== 'page';
    v.q = filtered ? 'review a database migration before merging' : '';
    v.hasRows = !filtered; v.noRows = filtered;
''')
    code = code.replace("v.is_ask = which === 'ask';", "v.is_ask = which === 'ask';\n    v.close = () => go('no match');")
    states = ['page', 'no match', 'ask · check', 'ask · result', 'ask · nothing fits', 'AI off · no match']
    return add(page(file='TA-37-Skills-ask-AI.dc.html', title='Skills · ask when the filter finds nothing', h1='Skills',
                    lede='142 skills across 4 agents.',
                    body=body, code=code, overlay=overlay, states=states, default='ask · result', current='Skills', height=1000))


for f in (skill_page, editor, new_skill, skills_table):
    f()
