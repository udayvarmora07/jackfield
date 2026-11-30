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
    return panel('improve', 'Improve with AI', 'Rewrites of the description, tested with your model on code-review’s saved requests.', check, result, foot, send='Send and rewrite', extra_body=extra_body, extra_foot=extra_foot)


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
    <p class="sm-hint" style="margin: 4px 0 0">Its description takes under 1% of the estimated skill list space. This estimate covers personal skills in Claude Code.</p>
    <div class="tp-row" style="margin-top: 10px">{ai_btn('Shorten with AI', 'open_shorten')}</div>
  </section>
  <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}">
  <section class="ai-card" aria-labelledby="c-test"><h2 id="c-test">Testing</h2>
    <div class="ai-line"><div><strong>Which requests pick it?</strong><span class="t">Not tested yet. Writes 6 requests it should win and 2 it shouldn’t.</span></div><button type="button" class="sm-btn sm-btn--sm" onClick="{{{{ open_trigger }}}}">Test with AI</button></div>
    <sc-if value="{{{{ hasCases }}}}" hint-placeholder-val="{{{{ true }}}}"><div class="ai-line"><div><strong>Does it help?</strong><span class="t">{{{{ evLine }}}}</span><sc-if value="{{{{ evStale }}}}" hint-placeholder-val="{{{{ true }}}}"><span class="t" style="margin-top: 4px"><span class="pill warn">Out of date</span> code-review changed on 22 Nov, after this run.</span></sc-if></div><button type="button" class="sm-btn sm-btn--sm" onClick="{{{{ open_evals }}}}">{{{{ evBtn }}}}</button></div></sc-if>
    <sc-if value="{{{{ noCases }}}}" hint-placeholder-val="{{{{ false }}}}"><div class="ai-line"><div><strong>Does it help?</strong><span class="t">No test cases yet. Add <span class="tp-mono">evals/evals.json</span> to the skill’s folder: a few requests, each with checks such as contains or regex. Then this runs them with and without the skill. Only skills in your Jackfield library can be run.</span></div></div></sc-if>
    <div class="ai-line"><div><strong>Does every section earn its place?</strong><span class="t">{{{{ ablateLine }}}}</span></div><sc-if value="{{{{ hasCases }}}}" hint-placeholder-val="{{{{ true }}}}"><button type="button" class="sm-btn sm-btn--sm" onClick="{{{{ open_ablate }}}}">Test with AI</button></sc-if></div>
  </section>
  </sc-if>
  <section class="ai-card" aria-labelledby="c-sim"><h2 id="c-sim">Similar skills</h2>
    <sc-if value="{{{{ hasSimilar }}}}" hint-placeholder-val="{{{{ true }}}}">
    <ul style="list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; font-size: 14px; color: var(--ink-2)">
      <li><a href="A04-Skill-Page.dc.html">security-review</a> <span class="sm-hint">· shares “review”, “diff”, “risky” in its description</span></li>
      <li><a href="A04-Skill-Page.dc.html">review-checklist</a> <span class="sm-hint">· similar name and headings</span></li>
    </ul>
    <p class="sm-hint" style="margin: 6px 0 0">A text match on this computer, not a confirmed overlap. The same pairs appear in Quality.</p>
    <div class="tp-row" style="margin-top: 10px">{ai_btn('Ask AI to judge', 'open_similar')}</div>
    </sc-if>
    <sc-if value="{{{{ noSimilar }}}}" hint-placeholder-val="{{{{ false }}}}"><p class="tp-p" style="margin: 0">No skill’s name, description or headings are close to this one.</p></sc-if>
  </section>
  <section class="ai-card" aria-labelledby="c-chk"><h2 id="c-chk">Checks</h2>
    <p class="tp-row" style="gap: 8px; margin: 0; font-size: 14px; color: var(--ink-2)"><span class="pill ok">Valid</span><span class="pill ok">Nothing risky found</span></p>
    <p class="sm-hint" style="margin: 6px 0 0">Scanned SKILL.md and 2 other files. Nothing to explain, so no AI is offered.</p>
  </section>
  <section class="ai-card" aria-labelledby="c-hist"><h2 id="c-hist">History</h2>
    <ul class="tp-runs" style="list-style: none; margin: 0; padding: 0"><li style="border-top: 0; padding-top: 0"><span style="flex: 1 1 auto">Edited in Claude Code</span><span class="sm-hint">22 Nov</span></li><li><span style="flex: 1 1 auto">Description changed (Improve with AI, claude-haiku-5-5)</span><span class="sm-hint">14 Nov</span></li><li><span style="flex: 1 1 auto">Created</span><span class="sm-hint">28 Oct</span></li></ul>
  </section>
</div>'''
    body = f'''        <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}"><p class="tp-row" style="gap: 10px; margin: -14px 0 18px; font-size: 13px; color: var(--mute)">Agents pick this skill from its description.<button type="button" class="sm-btn sm-btn--sm" onClick="{{{{ open_improve }}}}">Improve with AI</button></p></sc-if>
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
    sh_res = '''<sc-if value="{{ shOk }}" hint-placeholder-val="{{ true }}"><p style="margin: 0"><span class="pill warn">Review required</span></p>
<div class="tp-box"><table class="tp-tbl"><caption class="tp-sr">Token counts</caption><thead><tr><th scope="col">Tokens</th><th scope="col">Before</th><th scope="col">After</th></tr></thead><tbody>
  <tr><td>Primary document</td><td>5,200</td><td><strong>1,900</strong></td></tr>
  <tr><td>New references (2 files)</td><td>—</td><td>2,600</td></tr>
  <tr><td>Primary + new references</td><td>5,200</td><td>4,500</td></tr>
</tbody></table></div>
<p class="sm-hint" style="margin: 0">Primary document change: 3,300 tokens saved. Overall: 700 tokens saved. Reference files are read only when the agent needs them. This doesn’t show the meaning is unchanged.</p>
<div class="tp-box"><table class="tp-tbl"><caption class="tp-sr">Where each section goes</caption><thead><tr><th scope="col">Section</th><th scope="col">Goes to</th></tr></thead><tbody>
  <tr><td>Steps, Don’t</td><td>Stays in SKILL.md</td></tr><tr><td>Background</td><td class="tp-mono">references/background.md</td></tr><tr><td>Examples</td><td class="tp-mono">references/examples.md</td></tr>
</tbody></table></div>
<p class="sm-hint" style="margin: 0">Opens the same file-by-file review as an update. Nothing changes until you apply it, and the old folder is kept.</p></sc-if>
<sc-if value="{{ shNoChange }}" hint-placeholder-val="{{ false }}"><p style="margin: 0"><span class="pill off">No change</span></p><p class="tp-p" style="margin: 0">The proposal produced no file changes. code-review is already about as short as the model can make it.</p></sc-if>
<sc-if value="{{ shBlocked }}" hint-placeholder-val="{{ false }}"><p style="margin: 0"><span class="pill bad">Blocked</span></p><p class="tp-p" style="margin: 0">The proposal is blocked by validation: the new SKILL.md links references/examples.md, which the proposal doesn’t include. Review the source and try again.</p>
<p class="tp-issue warn" style="margin: 0">This proposal does not reduce the combined token count: 5,200 → 5,600.</p></sc-if>'''
    sh_foot = '<sc-if value="{{ shOk }}" hint-placeholder-val="{{ true }}"><a class="sm-btn sm-btn--accent" href="TA-44-Update-review-AI.dc.html">Open the review</a></sc-if><button type="button" class="sm-btn" onClick="{{ retry }}">Try again</button><button type="button" class="sm-btn" onClick="{{ close }}">Close</button>'

    tr_rows = [('Look over my changes before I push', 'code-review', 'ok', 'Right'), ('Anything wrong with this diff?', 'code-review', 'ok', 'Right'),
               ('Review PR 482', 'code-review', 'ok', 'Right'), ('Check this change for missing tests', 'code-review', 'ok', 'Right'),
               ('Is this commit safe to merge?', 'code-review', 'ok', 'Right'), ('Review the auth changes for security holes', 'security-review', 'warn', 'Went elsewhere'),
               ('Format this file', '(none)', 'ok', 'Right: not taken'), ('Explain what this diff does', '(none)', 'ok', 'Right: not taken')]
    trs = ''.join(f'<tr><td>{a}</td><td class="tp-mono">{b}</td><td><span class="pill {c}">{d}</span></td></tr>' for a, b, c, d in tr_rows)
    tr_check = mini_egress(esc('Which skill, if any, would you use for this request? Answer with its name or none.\n\nSkills (58 names and descriptions in Claude Code)…\n\nRequest: Look over my changes before I push'),
                           '8 requests × 3 runs · about 14,000 tokens in', 'First your model writes 6 requests code-review should win and 2 near misses. Then it picks a skill for each from Claude Code’s list, as the agent would.')
    tr_res = f'''<div class="tp-verdict"><div><h3>Picked for 5 of its 6 requests</h3><p class="tp-p">security-review took “Review the auth changes for security holes”. Neither near miss went to code-review.</p></div></div>
<div class="tp-box"><table class="tp-tbl"><caption class="tp-sr">Each request</caption><thead><tr><th scope="col">Request</th><th scope="col">Picked</th><th scope="col">Result</th></tr></thead><tbody>{trs}</tbody></table></div>
<p class="sm-hint" style="margin: 0">A simulation with your model, 3 runs each. The agent itself may choose differently.</p>'''
    tr_foot = '<button type="button" class="sm-btn sm-btn--accent" onClick="{{ close }}">Save as its test requests</button><button type="button" class="sm-btn" onClick="{{ open_improve }}">Improve the description</button>'

    cases = [('Diff drops a null check · contains “null”', '3 of 3', '1 of 3'), ('New branch without a test · contains “missing test”', '3 of 3', '2 of 3'),
             ('Ask for JSON findings · is_json', '3 of 3', '0 of 3'), ('Finding names a line · regex “line \\d+”', '2 of 3', '1 of 3')]
    ev_rows = ''.join(f'<tr><td>{a}</td><td>{b}</td><td>{c}</td></tr>' for a, b, c in cases)
    ev_check = mini_egress(esc('Case 1, with the skill: [code-review SKILL.md as instructions] + Find the bug in this diff…\nCase 1, without the skill: Find the bug in this diff…\n… 6 cases × 2 × 3 runs'),
                           '36 requests · about 54,000 tokens', 'Each of code-review’s 6 test cases from evals/evals.json, with the skill and without it, 3 times in a random order.')
    ev_res = f'''<div class="tp-verdict good"><div><h3>It still helps</h3><p class="tp-p">With code-review, <strong>16 of 18</strong> case runs passed (6 cases, 3 runs each). Without it, <strong>9 of 18</strong>. Difference +39 pts, 95% interval +17 to +61 pts.</p></div></div>
<div class="tp-box"><table class="tp-tbl"><caption class="tp-sr">Checks passed per case</caption><thead><tr><th scope="col">Case</th><th scope="col">With</th><th scope="col">Without</th></tr></thead><tbody>{ev_rows}</tbody></table></div>
<p class="sm-hint" style="margin: 0">Showing 4 of 6 cases. Graded only by the checks in evals.json; no AI judges the answers.</p>'''
    ev_foot = '<button type="button" class="sm-btn" onClick="{{ close }}">Done</button><span class="sm-hint">Saved in code-review’s eval folder. The Testing card shows it, dated.</span>'

    ab_check = '''<div><label class="tp-label" for="ab-p">Leave out</label><select id="ab-p" class="sm-select" style="min-width: 0; width: 100%"><option>The section “Background” · lines 12–80</option><option>The section “Don’t”</option><option>The whole skill</option></select></div>''' + mini_egress(
        esc('Each test case twice: with the whole skill, and with “Background” left out.\n… 6 cases × 2 × 3 runs'), '36 requests · about 61,000 tokens', 'code-review’s 6 test cases, each run with the whole skill and with the part left out.')
    ab_res = '''<div class="tp-verdict good"><div><h3>Not worse without “Background”</h3><p class="tp-p">15 of 18 checks passed with it and 15 of 18 without. Leaving it out saves about 2,100 tokens every time the skill loads.</p></div></div>
<p class="sm-hint" style="margin: 0">Results are only as good as the skill’s test cases. “Not worse” allows a drop of up to 10 percentage points.</p>'''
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
    if (phase === 'no change' || phase === 'blocked') v.pRes = true;
    v.panelOpen = v.panelOpen || (which === 'shorten');
    v.shNoChange = phase === 'no change'; v.shBlocked = phase === 'blocked'; v.shOk = !v.shNoChange && !v.shBlocked;
    v.noCases = st === 'page · no test cases'; v.hasCases = !v.noCases;
    v.ablateLine = v.noCases ? 'Needs test cases too.' : 'Leave one section out and run its 6 test cases.';
    v.noSimilar = st === 'page · no similar skills'; v.hasSimilar = !v.noSimilar;
    const fresh = st === 'evals · result' || st === 'page · result up to date';
    v.evStale = !fresh;
    v.evLine = fresh ? 'Today: passed 6 of 6 cases with it, 3 of 6 without.' : 'Last run 21 Nov: passed 5 of 6 cases with it, 3 of 6 without.';
    v.evBtn = fresh ? 'Run again with AI' : 'Run again with AI';
    if (v.noCases) { v.is_shorten = false; v.panelOpen = false; }
''')
    states = ['page', 'page · result up to date', 'page · no similar skills', 'page · no test cases', 'shorten · not connected', 'shorten · check', 'shorten · sending', 'shorten · result', 'shorten · no change', 'shorten · blocked', 'shorten · error', 'shorten · over limit',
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
    unsaved = '''        <sc-if value="{{ pUnsaved }}" hint-placeholder-val="{{ false }}"><div class="tp-verdict"><div><h3>You’ve changed the description</h3><p class="tp-p">Improve with AI tests the saved description against its saved requests. Save your change first, or go on with the saved one: the next step shows what will be sent and its cost.</p></div></div></sc-if>'''
    ufoot = '''        <sc-if value="{{ pUnsaved }}" hint-placeholder-val="{{ false }}"><button type="button" class="sm-btn sm-btn--accent" onClick="{{ open_improve }}">Check what will be sent</button><button type="button" class="sm-btn" onClick="{{ close }}">Close</button></sc-if>'''
    p = improve_panel(foot, unsaved, ufoot)
    code = ctx_code(['improve'], '''    v.pUnsaved = phase === 'unsaved changes';
    const used = st === 'page · rewrite used' || !!S.used;
    v.desc = used ? 'Review a diff or pull request for bugs, risky patterns and missing tests. Use before you commit, push or merge.' : (phase === 'unsaved changes' ? 'Review a diff for bugs and missing tests.' : 'Review a diff for bugs, risky patterns and missing tests before you commit.');
    v.descCount = v.desc.length + ' / 1024';
    v.dirty = used || phase === 'unsaved changes'; v.notDirty = !v.dirty;
    v.useA = () => go('page', { used: true });
''')
    states = ['page', 'improve · check', 'improve · sending', 'improve · result', 'improve · unsaved changes', 'page · rewrite used', 'AI off']
    return add(page(file='TA-35-Editor-AI.dc.html', title='Editor · AI in place', h1='Editing code-review',
                    lede='Saved to the places ticked under Save to. You can undo a save.', body=body, pre=pre,
                    code=code, overlay=p, states=states, default='improve · result', current='Skills', height=1200))


# ------------------------------------------------------------------ TA-36 new skill
def new_skill():
    sent = esc('Write an agent skill from this brief. Return SKILL.md.\n\nBrief: Write release notes from the pull requests merged since the last tag. Group them as Features, Fixes and Chores. Skip bots.\n\nSkills already in Claude Code, so the draft doesn’t compete with them (names and descriptions; up to 10 are compared closely):\nchangelog: Keep CHANGELOG.md up to date…\n… 57 more')
    offer = '<div class="tp-row"><button type="button" class="sm-btn sm-btn--accent" onClick="{{ open_draft }}">Check what will be sent</button><span class="sm-hint">Nothing is sent until you press Send on the next step.</span></div>'
    check = mini_egress(sent, 'About 3,200 tokens in, up to 1,600 out', 'Your brief, plus the names and descriptions of the skills it is checked against. No skill text.')
    result = '''<div class="tp-verdict"><div style="flex: 1 1 auto"><h3>Drafted from your brief. Check it in the form below before you create it.</h3>
            <ul style="list-style: none; margin: 8px 0 0; padding: 0; display: flex; flex-direction: column; gap: 6px; font-size: 14px; color: var(--ink-2)">
              <li class="tp-row" style="gap: 10px"><span class="pill ok">Valid</span>Name and description follow the rules.</li>
              <li class="tp-row" style="gap: 10px"><span class="pill ok">Picked 5 of 5</span>Your model picked it for every request it should handle.</li>
              <li class="tp-row" style="gap: 10px; align-items: flex-start"><span class="pill warn">Takes 1 request</span><span style="flex: 1 1 260px">“Update the changelog for 2.3” went to it instead of changelog.</span></li>
            </ul></div></div>'''
    rfoot = '<button type="button" class="sm-btn sm-btn--sm" onClick="{{ open_draft }}">Draft again</button><span class="sm-hint">Change the brief above first if you like.</span>'
    body = f'''        <div class="tp-stack">
          <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}">
          <div class="ai-choice" role="group" aria-label="How do you want to start?">
            <button type="button" aria-pressed="{{{{ isWrite }}}}" onClick="{{{{ pickWrite }}}}"><strong>Write it yourself</strong>Start from the built-in default or one of your templates.</button>
            <button type="button" aria-pressed="{{{{ isDescribe }}}}" onClick="{{{{ pickDescribe }}}}"><strong>Describe it, and AI drafts it</strong>A sentence or two is enough. You check the draft before anything is created.</button>
          </div>
          </sc-if>
          <sc-if value="{{{{ showBrief }}}}" hint-placeholder-val="{{{{ false }}}}">
          <section class="step" aria-labelledby="ns-b"><div class="tp-row" style="justify-content: space-between"><h2 id="ns-b" style="margin: 0">Describe the skill</h2><span class="ai-src">Your AI service</span></div>
            <label for="ns-brief" class="tp-label" style="margin-top: 10px">What should it do, and when?</label>
            <textarea id="ns-brief" class="tp-area" style="max-width: none">Write release notes from the pull requests merged since the last tag. Group them as Features, Fixes and Chores. Skip bots.</textarea>
            <div class="tp-row" style="margin-top: 12px; align-items: flex-end; gap: 16px"><div><label for="ns-scope" class="tp-label">Check it against</label><select id="ns-scope" class="sm-select" style="min-width: 220px"><option>Claude Code · 58 skills</option><option>Codex · 41 skills</option></select></div></div>
            {inline_ai('draft', offer, check, result, rfoot, send='Send and draft', busy='Drafting, then testing which requests pick it…', label='Draft with AI')}
          </section>
          </sc-if>
          <sc-if value="{{{{ showForm }}}}" hint-placeholder-val="{{{{ true }}}}">
          <section class="step" aria-labelledby="ns-f"><h2 id="ns-f">{{{{ formTitle }}}}</h2>
            <div class="tp-stack" style="gap: 14px; margin-top: 6px">
              <div><label class="tp-label" for="ns-n">Name</label><input id="ns-n" class="tp-input tp-mono" value="{{{{ fName }}}}" placeholder="lowercase-with-hyphens"></div>
              <div><label class="tp-label" for="ns-d">Description</label><textarea id="ns-d" class="tp-area" style="max-width: none; min-height: 64px">{{{{ fDesc }}}}</textarea></div>
              <fieldset style="border: 0; padding: 0; margin: 0"><legend class="tp-label">Add it to</legend><div class="tp-row" style="gap: 18px"><label class="tp-check tp-row" style="gap: 8px"><input type="checkbox" checked>{agm("Claude Code")}Claude Code</label><label class="tp-check tp-row" style="gap: 8px"><input type="checkbox">{agm("Codex")}Codex</label><label class="tp-check tp-row" style="gap: 8px"><input type="checkbox">{agm("OpenCode")}OpenCode</label></div></fieldset>
              <div><label class="tp-label" for="ns-body">Instructions</label><textarea id="ns-body" class="tp-area tp-mono" style="max-width: none; min-height: 160px">{{{{ fBody }}}}</textarea></div>
            </div>
            <div class="tp-row" style="margin-top: 16px"><button type="button" class="sm-btn sm-btn--accent" disabled="{{{{ cantCreate }}}}">Create in 1 place</button><span class="sm-hint">{{{{ createHint }}}}</span></div>
          </section>
          </sc-if>
        </div>'''
    code = ctx_code([], '''    const mode = st === 'AI off' ? 'write' : (S.mode || (st === 'write' ? 'write' : 'describe'));
    v.isWrite = mode === 'write'; v.isDescribe = mode === 'describe';
    v.pickWrite = () => set({ mode: 'write' }); v.pickDescribe = () => set({ mode: 'describe' });
    v.showBrief = v.aiOn && v.isDescribe;
    v.drafted = v.i_draft_res;
    v.showForm = v.isWrite || v.drafted;
    v.formTitle = v.drafted ? 'The draft, ready to edit' : 'Your skill';
    v.fName = v.drafted ? 'release-notes-from-prs' : '';
    v.fDesc = v.drafted ? 'Write release notes from pull requests merged since the last tag. Use when preparing a release or when asked what changed.' : '';
    v.fBody = v.drafted ? '## Steps\\n1. Find the last tag: git describe --tags --abbrev=0.\\n2. List merged pull requests since then, skipping bots.\\n3. Group them as Features, Fixes and Chores, one line each.' : '# {name}\\n\\nExplain what the skill does, when it should be invoked, and how it behaves.';
    v.cantCreate = !v.drafted;
    v.createHint = v.drafted ? 'Nothing is created until you press Create. You can still change anything above.' : 'Give it a name and a description first.';
    v.lede = v.aiOn ? 'Write it yourself, or describe it in a sentence and let your AI service draft it. Both end in the same form, and nothing is created until you press Create.' : 'Name it, describe when to use it, and choose where it goes. Nothing is created until you press Create.';
''', inline=['draft'])
    states = ['write', 'describe', 'draft · not connected', 'draft · check', 'draft · sending', 'draft · result', 'draft · error', 'draft · over limit', 'AI off']
    return add(page(file='TA-36-New-skill-AI.dc.html', title='New skill · two ways to start', h1='New skill',
                    lede='{{ lede }}', body=body, code=code, states=states, default='draft · result', current='Skills', height=1400))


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
                        '142 names and descriptions · about 6,100 tokens', 'Your words, and each skill’s name, agents and first 300 characters of its description.')
    res = '''<sc-if value="{{ fit }}" hint-placeholder-val="{{ true }}"><div class="tp-verdict good"><div><h3>Use sql-tuning, then code-review</h3><p class="tp-p"><a href="TA-34-Skill-page-AI.dc.html">sql-tuning</a> checks that new indexes and queries won’t be slow. <a href="TA-34-Skill-page-AI.dc.html">code-review</a> covers the migration file and its tests.</p></div></div>
<p class="tp-p" style="margin: 0">The model found no skill that checks a migration can be rolled back. That is its reading of the descriptions; check before you rely on it. <a href="TA-01-Install.dc.html">Search the registry in Install</a></p></sc-if>
<sc-if value="{{ noFit }}" hint-placeholder-val="{{ false }}"><div class="tp-verdict"><div><h3>None of your skills fits this</h3><p class="tp-p">The closest is code-review, which is about diffs in general. <a href="TA-01-Install.dc.html">Look for one to install</a> or <a href="TA-36-New-skill-AI.dc.html">describe a new one</a>.</p></div></div></sc-if>
<p class="sm-hint" style="margin: 0">Names that aren’t in your library are dropped, so each link opens a real skill. What the model says is missing isn’t checked.</p>'''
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
