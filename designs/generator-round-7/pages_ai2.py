import json
from common import *
from pages_ai1 import ai_code, result_step, AI_STATES

PAGES = []


def add(p):
    PAGES.append(p)
    return p


# ---------------------------------------------------------------- Trigger test
def trigger():
    rows = [('What changed since v2.2?', 'release-notes', 'release-notes', 'ok', 'Right'),
            ('Review my diff before I push', 'code-review', 'code-review', 'ok', 'Right'),
            ('Draft notes for the 2.3 release', 'release-notes', 'changelog', 'bad', 'Wrong'),
            ('Why is this query slow?', 'sql-tuning', 'sql-tuning', 'ok', 'Right'),
            ('Write a test for slugify first', 'test-driven-development', 'test-driven-development', 'ok', 'Right'),
            ('Tidy up this React component', 'frontend-patterns', 'frontend-design', 'unk', '2 of 3 runs'),
            ('Help me name this function', '(none)', '(none)', 'ok', 'Right: none')]
    tr = ''.join(f'<tr><td>{a}</td><td class="tp-mono">{b}</td><td class="tp-mono">{c}</td><td><span class="pill {d}">{e}</span></td></tr>' for a, b, c, d, e in rows)
    body = '''        <div class="tp-stack">
''' + step(1, 'What to test', '''  <div class="tp-row" style="align-items: flex-end; gap: 16px">
    <div><label for="tt-a" class="tp-label">Agent’s skill list</label><select id="tt-a" class="sm-select" style="min-width: 220px"><option>Claude Code · 58 skills</option><option>Codex · 41 skills</option></select></div>
    <div><label for="tt-r" class="tp-label">Each request runs</label><select id="tt-r" class="sm-select" style="min-width: 140px"><option>3 times</option><option>Once</option><option>5 times</option></select></div>
  </div>
  <p class="tp-label" style="margin: 16px 0 6px">Requests</p>
  <div class="tp-seg" role="group" aria-label="Requests">
    <button type="button" aria-pressed="{{ srcSaved }}" onClick="{{ pickSaved }}">Saved set · 18</button>
    <button type="button" aria-pressed="{{ srcOwn }}" onClick="{{ pickOwn }}">Write my own</button>
    <button type="button" aria-pressed="{{ srcGen }}" onClick="{{ pickGen }}">Make some for a skill</button>
  </div>
  <sc-if value="{{ srcOwn }}" hint-placeholder-val="{{ false }}"><textarea class="tp-area" aria-label="One request per line, then the skill you expect after a tab" style="max-width: none; margin-top: 10px">Draft notes for the 2.3 release	release-notes</textarea></sc-if>
  <sc-if value="{{ srcGen }}" hint-placeholder-val="{{ false }}"><div class="tp-row" style="margin-top: 10px"><select class="sm-select" aria-label="Skill"><option>release-notes</option></select><span class="sm-hint">Writes 6 requests it should win and 2 near misses it shouldn’t.</span></div></sc-if>''', 'tt-1') + '\n' + step(2, 'What will be sent', egress(esc('Which skill, if any, would you use for this request? Answer with its name or none.\n\nSkills (58 names and descriptions)…\n\nRequest: What changed since v2.2?'), size='18 requests × 3 runs · about 31,000 tokens', note='Your requests, and the names and descriptions in the list you chose. Exactly what the agent itself would see first.'), 'tt-2') + '\n' + result_step(3, 'Result', '''    <div class="tp-grid3">
      <div class="tp-stat"><span class="sm-cap">Right skill</span><span class="tp-big">15 of 18</span><span class="sm-hint">requests</span></div>
      <div class="tp-stat"><span class="sm-cap">Since 21 Nov</span><span class="tp-big">+2 · −1</span><span class="sm-hint">2 better, 1 worse</span></div>
      <div class="tp-stat"><span class="sm-cap">Unsure</span><span class="tp-big">1</span><span class="sm-hint">different answers across runs</span></div>
    </div>
    <div class="tp-box" style="margin-top: 12px"><table class="tp-tbl"><caption class="tp-sr">Each request</caption><thead><tr><th scope="col">Request</th><th scope="col">Expected</th><th scope="col">Picked</th><th scope="col">Result</th></tr></thead><tbody>''' + tr + '''</tbody></table></div>
    <p class="sm-hint" style="margin: 8px 0 0">Showing 7 of 18. This is a simulation with your model; the agent itself may choose differently.</p>
    <div class="tp-verdict" style="margin-top: 14px"><div><h3>release-notes is picked for 1 of its 3 requests</h3><p class="tp-p">changelog takes the others. <a href="TA-11-Improve.dc.html">Improve its description</a> or <a href="TA-21-Overlap.dc.html">check the overlap</a>.</p></div></div>
    <div class="tp-row" style="margin-top: 14px"><button type="button" class="sm-btn">Save as the new baseline</button><span class="sm-hint">Next runs are compared with this one.</span></div>''', 'tt-3') + '''
        </div>'''
    code = ai_code('Send and test', '''    const src = S.src || 'saved';
    v.srcSaved = src === 'saved'; v.srcOwn = src === 'own'; v.srcGen = src === 'gen';
    v.pickSaved = () => set({ src: 'saved' }); v.pickOwn = () => set({ src: 'own' }); v.pickGen = () => set({ src: 'gen' });
''')
    return add(page(file='TA-15-Trigger-test.dc.html', title='Trigger test', tool='ai-trigger', h1='Trigger test',
                    lede='An agent picks a skill from names and descriptions alone. This asks your model to do the same for a set of requests, so you see which skill each one would go to.',
                    body=body, code=code, states=AI_STATES, default='result', height=1800, wide=True,
                    pre=replaced('The trigger test now sits in the skill page’s Testing section: <a href="TA-34-Skill-page-AI.dc.html">TA-34</a>.')))


# ---------------------------------------------------------------- Does it help?
def evals():
    cases = [('Diff drops a null check · answer contains “null”', '3 of 3', '1 of 3'), ('New branch without a test · contains “missing test”', '3 of 3', '2 of 3'),
             ('Whitespace-only change · not_contains “bug”', '3 of 3', '3 of 3'), ('Ask for JSON findings · is_json', '3 of 3', '0 of 3'),
             ('Unrelated file · not_contains “rewrite”', '2 of 3', '2 of 3'), ('Finding names a line · regex “line \\d+”', '2 of 3', '1 of 3')]
    tr = ''.join(f'<tr><td>{a}</td><td>{b}</td><td>{c}</td></tr>' for a, b, c in cases)
    body = '''        <div class="tp-stack">
''' + step(1, 'Choose a skill', '''  <label for="ev-s" class="tp-label">Skill</label>
  <select id="ev-s" class="sm-select"><option>code-review · 6 test cases</option><option>webapp-testing · no test cases</option></select>
  <p class="sm-hint" style="margin: 6px 0 0">Only skills in your Jackfield library can be run. Checks are equals, contains, not_contains, regex or is_json.</p>
  <sc-if value="{{ noCases }}" hint-placeholder-val="{{ false }}">
    <div class="tp-verdict" style="margin-top: 12px"><div><h3>webapp-testing has no test cases yet</h3><p class="tp-p">Add <span class="tp-mono">evals/evals.json</span> to its folder: a few requests, each with checks the answer must pass, such as “mentions the file name”. Checks are plain text rules, so the result is only as good as they are.</p><pre class="raw" style="margin-top: 10px">{ "cases": [ { "prompt": "Test the login form", "contains": ["playwright"] } ] }</pre></div></div>
  </sc-if>''', 'ev-1') + '\n' + step(2, 'What will be sent', egress(esc('Case 1, with the skill: [code-review SKILL.md as instructions] + Find the bug in this diff…\nCase 1, without the skill: Find the bug in this diff…\n… 6 cases × 2 × 3 runs'), size='36 requests · about 54,000 tokens', note='Each test case twice: once with the skill as instructions, once without. Run 3 times in a random order.'), 'ev-2') + '\n' + result_step(3, 'Result', '''    <div class="tp-verdict good"><div><h3>It helps</h3><p class="tp-p">With code-review, answers passed <strong>16 of 18</strong> checks. Without it, <strong>9 of 18</strong>. The gap held across all 3 runs.</p></div></div>
    <div class="tp-box" style="margin-top: 12px"><table class="tp-tbl"><caption class="tp-sr">Checks passed per case</caption><thead><tr><th scope="col">Case</th><th scope="col">With the skill</th><th scope="col">Without</th></tr></thead><tbody>''' + tr + '''</tbody></table></div>
    <p class="sm-hint" style="margin: 8px 0 0">Graded only by the checks in evals.json. No AI judges the answers.</p>''', 'ev-3') + '''
        </div>'''
    code = ai_code('Send and run', "    v.noCases = st === 'no test cases';\n")
    return add(page(file='TA-16-Does-it-help.dc.html', title='Does it help?', tool='ai-evals', h1='Does it help?',
                    lede='Run a skill’s own test cases with and without it. If your model does just as well without it, the skill may not be needed any more.',
                    body=body, code=code, states=AI_STATES + ['no test cases'], default='result', height=1500,
                    pre=replaced('Does it help? now sits in the skill page’s Testing section: <a href="TA-34-Skill-page-AI.dc.html">TA-34</a>.')))


# ---------------------------------------------------------------- Does it earn its place?
def ablate():
    body = '''        <div class="tp-stack">
''' + step(1, 'What to test', '''  <div class="tp-row" style="align-items: flex-end; gap: 16px">
    <div><label for="ab-s" class="tp-label">Skill</label><select id="ab-s" class="sm-select" style="min-width: 220px"><option>uxui-workflow · 6 test cases</option></select></div>
    <div><label for="ab-p" class="tp-label">Leave out</label><select id="ab-p" class="sm-select" style="min-width: 260px"><option>The section “Background” · lines 12–80</option><option>The section “Examples”</option><option>The whole skill</option></select></div>
  </div>''', 'ab-1') + '\n' + step(2, 'What will be sent', egress(esc('Each test case twice: with the whole skill, and with “Background” left out.\n… 6 cases × 2 × 3 runs'), size='36 requests · about 61,000 tokens', note='The skill’s test cases, each run with the whole skill and with the part left out.'), 'ab-2') + '\n' + result_step(3, 'Result', '''    <sc-if value="{{ vRemove }}" hint-placeholder-val="{{ true }}">
      <div class="tp-verdict good"><div><h3>Not worse without “Background”</h3><p class="tp-p">15 of 18 checks passed with it and 15 of 18 without. Leaving it out saves about 2,100 tokens every time the skill loads.</p></div></div>
      <div class="tp-row" style="margin-top: 14px"><a class="sm-btn sm-btn--accent" href="A05-Editor.dc.html" style="text-decoration: none">Review removing it</a><span class="sm-hint">Opens the edit with that section taken out. Nothing changes until you save, and the old copy is kept.</span></div>
    </sc-if>
    <sc-if value="{{ vKeep }}" hint-placeholder-val="{{ false }}">
      <div class="tp-verdict"><div><h3>Keep “Examples”: it helps</h3><p class="tp-p">15 of 18 checks passed with it, 10 of 18 without.</p></div></div>
    </sc-if>
    <sc-if value="{{ vUnsure }}" hint-placeholder-val="{{ false }}">
      <div class="tp-verdict"><div><span class="pill unk" style="margin-bottom: 6px">Can’t tell</span><h3>The results vary too much to decide</h3><p class="tp-p">Nothing is proposed. Run more times, or add test cases that this section is meant to help with.</p></div></div>
    </sc-if>
    <p class="sm-hint" style="margin: 10px 0 0">Results are only as good as the skill’s test cases. “Not worse” allows a drop of up to 10 percentage points, so small losses still count as not worse.</p>''', 'ab-3') + '''
        </div>'''
    code = ai_code('Send and compare', "    v.vKeep = st === 'keep it'; v.vUnsure = st === 'can’t tell'; v.vRemove = !v.vKeep && !v.vUnsure;\n    if (v.vKeep || v.vUnsure) { v.isResult = true; v.resStyle = ''; }\n")
    return add(page(file='TA-17-Earn-its-place.dc.html', title='Does it earn its place?', tool='ai-ablate', h1='Does it earn its place?',
                    lede='Leave out one section of a skill, or the whole skill, and run its test cases. If results aren’t worse, that part can go and every load gets cheaper.',
                    body=body, code=code, states=AI_STATES + ['keep it', 'can’t tell'], default='result', height=1300,
                    pre=replaced('Does it earn its place? now sits in the skill page’s Testing section: <a href="TA-34-Skill-page-AI.dc.html">TA-34</a>.')))


# ---------------------------------------------------------------- Fit the listing budget
def budget():
    rows = [('api-design', '1,240', '560', '3 of 3', '3 of 3', True), ('uxui-workflow', '980', '441', '4 of 4', '4 of 4', True),
            ('code-review', '860', '387', '2 of 3', '3 of 3', True), ('debugging-and-error-recovery', '720', '324', '3 of 3', '3 of 3', True),
            ('release-notes', '610', '275', '1 of 3', '1 of 3', True), ('sql-tuning', '540', '243', '3 of 3', '2 of 3', False)]
    tr = ''.join(f'<tr><td><input type="checkbox"{" checked" if s else ""} aria-label="Use the shorter description for {n}"></td><td><strong>{n}</strong></td><td>{a} → {b}</td><td>{c}</td><td>{d}</td><td><span class="pill {"ok" if s else "warn"}">{"Safe" if s else "Picked less"}</span></td></tr>' for n, a, b, c, d, s in rows)
    body = '''        <div class="tp-stack">
          <section class="step" aria-labelledby="fb-0">
            <div class="tp-row" style="justify-content: space-between"><h2 id="fb-0" style="margin: 0">Claude Code’s skill list</h2><span class="{{ pillCls }}">{{ pillWord }}</span></div>
            <p class="tp-p" style="margin: 8px 0 12px">{{ meterText }}</p>
            <div class="{{ meterCls }}" role="img" aria-label="{{ meterText }}"><span style="{{ meterStyle }}"></span></div>
            <p class="sm-hint" style="margin: 8px 0 0">Estimated limit: about 40,000 characters (1% of a 1,000,000-token window, at 4 characters a token). A budget in your Claude Code settings wins. For Codex and others, type the limit below.</p>
          </section>
''' + step(1, 'Which list', '''  <div class="tp-row" style="align-items: flex-end; gap: 16px"><div><label for="fb-a" class="tp-label">Agent</label><select id="fb-a" class="sm-select" style="min-width: 220px"><option>Claude Code · measured</option><option>Codex · type a limit</option></select></div><div><label for="fb-n" class="tp-label">Shorten at most</label><select id="fb-n" class="sm-select" style="min-width: 160px"><option>6 largest</option><option>12 largest</option></select></div></div>''', 'fb-1') + '\n' + step(2, 'What will be sent', egress(esc('Shorten each description to about 45% of its length, never under 120 characters. Keep what it does and when to use it.\n\ncode-review: Review a diff for bugs, risky patterns and missing tests before you commit…\n… 5 more\n\nThen: the trigger test, before and after, for each skill’s saved requests.'), size='6 descriptions, then 2 trigger tests · about 24,000 tokens', note='The 6 largest descriptions, then the trigger test with and without the shorter ones.'), 'fb-2') + '\n' + result_step(3, 'Shorter descriptions', '''    <div class="tp-box"><table class="tp-tbl"><caption class="tp-sr">Proposals</caption><thead><tr><th scope="col"><span class="tp-sr">Use</span></th><th scope="col">Skill</th><th scope="col">Characters</th><th scope="col">Picked before</th><th scope="col">After</th><th scope="col">Verdict</th></tr></thead><tbody>''' + tr + '''</tbody></table></div>
    <p class="sm-hint" style="margin: 8px 0 0">“Safe” means the skill still won at least as many of its requests. sql-tuning lost one, so it isn’t ticked.</p>
    <div class="tp-row" style="margin-top: 14px"><button type="button" class="sm-btn sm-btn--accent" onClick="{{ apply }}">Use 5 shorter descriptions</button><span class="sm-hint">Each is saved through the usual edit, to every place that shares it. One Undo.</span></div>''', 'fb-3') + '''
        </div>
''' + undo('isApplied', 'Shortened 5 descriptions. Every skill fits in Claude Code’s list.', 'undo', 'dismiss')
    code = ai_code('Send and shorten', '''    const applied = !!S.applied && !S.undone;
    v.apply = () => set({ applied: true, undone: false, gone: false });
    v.isApplied = applied && !S.gone; v.undo = () => set({ undone: true });
    v.meterCls = applied ? 'tp-meter' : 'tp-meter over'; v.meterStyle = applied ? 'width: 94%' : 'width: 100%';
    v.pillCls = applied ? 'pill ok' : 'pill warn'; v.pillWord = applied ? 'Fits' : 'Over by about 6%';
    v.meterText = applied ? 'By this estimate all 58 skills are listed in full: about 39,800 of 40,000 characters.' : 'About 42,400 of 40,000 characters. By this estimate 49 of 58 skills are listed in full; 9 may show by name only, so Claude Code rarely picks them.';
''')
    return add(page(file='TA-19-Fit-budget.dc.html', title='Fit the listing budget', tool='ai-budget', h1='Fit the listing budget',
                    lede='Agents show the model a list of skill names and descriptions, and cut it off when it gets too long. This shortens the largest descriptions and keeps only the ones that still get picked.',
                    body=body, code=code, states=AI_STATES, default='result', height=1700, wide=True,
                    pre=replaced('Fit with AI now sits on the Quality budget bar and in Needs attention: <a href="TA-41-Quality-AI.dc.html">TA-41</a>, <a href="TA-38-Needs-attention-AI.dc.html">TA-38</a>.')))


# ---------------------------------------------------------------- Contradiction check
def conflicts():
    P = [('CLAUDE.md · line 14', 'Use tabs for indentation.', 'AGENTS.md · line 22', 'Indent with 2 spaces.', 'bad', 'Conflict', 'They ask for different indentation in the same files.'),
         ('AGENTS.md · line 40', 'Never commit directly to main.', 'git-workflow skill · line 18', 'Push small fixes straight to main.', 'bad', 'Conflict', 'One forbids what the other tells the agent to do.'),
         ('CLAUDE.md · line 30', 'Run the full test suite before every commit.', 'test-driven-development skill · line 9', 'Run only the failing test while you iterate.', 'ok', 'Compatible', 'Different moments: while iterating, and before committing.')]
    items = ''.join(f'''<li style="padding: 14px 0; border-top: 1px solid var(--line-subtle)">
      <div class="tp-grid2"><div><p class="sm-cap" style="margin-bottom: 4px">{a}</p><p class="tp-quote">{b}</p></div><div><p class="sm-cap" style="margin-bottom: 4px">{c}</p><p class="tp-quote">{d}</p></div></div>
      <sc-if value="{{{{ judged }}}}" hint-placeholder-val="{{{{ true }}}}"><p class="tp-row" style="gap: 10px; margin: 10px 0 0; font-size: 14px; color: var(--ink-2)"><span class="pill {e}">{f}</span>{g} <span class="sm-hint">3 of 3 votes</span></p></sc-if>
    </li>''' for a, b, c, d, e, f, g in P)
    body = '''        <div class="tp-stack">
''' + step(1, 'Which project', '''  <label for="cc-p" class="tp-label">Project folder</label>
  <select id="cc-p" class="sm-select"><option>api · CLAUDE.md, AGENTS.md and 4 project skills</option></select>
  <p class="sm-hint" style="margin: 8px 0 0">Your own skills in Claude Code and Codex are included too.</p>''', 'cc-1') + '\n' + step(2, 'Lines that may disagree', '''  <sc-if value="{{ noneFound }}" hint-placeholder-val="{{ false }}"><div class="tp-verdict good"><div><h3>No lines look like they disagree</h3><p class="tp-p">Checked 2 instruction files and 62 skills for opposite rules about the same thing. A check like this can miss subtle cases.</p></div></div></sc-if>
  <sc-if value="{{ found }}" hint-placeholder-val="{{ true }}">
  <p class="sm-hint" style="margin: 0">3 pairs found on your computer by matching opposite rules about the same thing. No AI was used. The quotes are copied from the files.</p>
  <ul style="list-style: none; margin: 8px 0 0; padding: 0">''' + items + '''</ul>
  </sc-if>''', 'cc-2') + '\n' + step(3, 'Ask AI to judge (optional)', '''  <sc-if value="{{ notJudged }}" hint-placeholder-val="{{ false }}">
''' + egress(esc('Do these two instructions conflict? Answer conflict, compatible or unclear, with one sentence.\n\nA (CLAUDE.md line 14): Use tabs for indentation.\nB (AGENTS.md line 22): Indent with 2 spaces.\n… 2 more pairs, 3 votes each'), size='3 pairs × 3 votes · about 900 tokens', note='Only the two quoted lines of each pair. Never whole files.', send_label='sendLabel') + '''
  </sc-if>
  <sc-if value="{{ judged }}" hint-placeholder-val="{{ false }}"><p class="tp-p">Verdicts are shown beside each pair above. 2 conflicts, 1 compatible. The AI can miss a conflict or see one that isn’t there, so read each pair yourself.</p></sc-if>''', 'cc-3') + '''
        </div>'''
    code = ai_code('Ask AI to judge', '''    v.judged = st === 'result'; v.notJudged = !v.judged;
    v.noneFound = st === 'none found'; v.found = !v.noneFound;
    v.resStyle = '';
''')
    return add(page(file='TA-20-Contradictions.dc.html', title='Contradiction check', tool='ai-conflicts', h1='Contradiction check',
                    lede='Find lines in CLAUDE.md, AGENTS.md and your skills that tell the agent opposite things. The search runs on your computer; an AI judge is optional.',
                    body=body, code=code, states=['ready', 'result', 'error', 'none found'], default='result', height=1500,
                    pre=replaced('The contradiction check now sits on Where agents look: <a href="TA-42-Where-agents-look-AI.dc.html">TA-42</a>.')))


# ---------------------------------------------------------------- Overlap check
def overlap():
    body = '''        <div class="tp-stack">
''' + step(1, 'Which skills', '''  <div class="tp-row" style="align-items: flex-end; gap: 16px"><div><label for="ov-a" class="tp-label">Skill list</label><select id="ov-a" class="sm-select" style="min-width: 220px"><option>Claude Code · 58 skills</option></select></div><div><label for="ov-x" class="tp-label">Also compare <span class="sm-hint" style="font-weight: 400">(optional)</span></label><input id="ov-x" class="tp-input tp-mono" placeholder="skill-a, skill-b" style="max-width: 240px"></div></div>
  <p class="sm-hint" style="margin: 8px 0 0">Jackfield first picks likely pairs on your computer (similar names and descriptions): 5 pairs this time, not every possible pair.</p>''', 'ov-1') + '\n' + step(2, 'What will be sent', egress(esc('Do these two skills compete for the same requests, or give conflicting instructions? Quote the lines.\n\n[frontend-design SKILL.md]\n[frontend-patterns SKILL.md]\n… 5 pairs, each asked twice with the order swapped'), size='5 pairs × 2 orders · about 18,000 tokens', note='Both skills’ text, for each of the 5 pairs. Each pair is asked twice with the order swapped.'), 'ov-2') + '\n' + result_step(3, 'Pairs', '''    <ul style="list-style: none; margin: 0; padding: 0">
      <li style="padding: 14px 0; border-top: 1px solid var(--line-subtle)">
        <p class="tp-row" style="gap: 10px; margin: 0"><span class="pill bad">Compete</span><strong style="color: var(--ink)">frontend-design</strong> and <strong style="color: var(--ink)">frontend-patterns</strong><span class="sm-hint">same in both orders</span></p>
        <div class="tp-grid2" style="margin-top: 10px"><p class="tp-quote">“Use for any work on React components.”</p><p class="tp-quote">“Use whenever you touch a React component.”</p></div>
        <p class="tp-p" style="margin: 10px 0 0"><span class="sm-cap" style="margin-right: 6px">Suggested boundary</span>“Use frontend-design for look and layout. Use frontend-patterns for state, routing and data.”</p>
        <a href="TA-11-Improve.dc.html" style="display: inline-block; margin-top: 8px; font-size: 13.5px">Improve frontend-design’s description</a>
      </li>
      <li style="padding: 14px 0; border-top: 1px solid var(--line-subtle)">
        <p class="tp-row" style="gap: 10px; margin: 0"><span class="pill unk">Uncertain</span><strong style="color: var(--ink)">changelog</strong> and <strong style="color: var(--ink)">release-notes</strong><span class="sm-hint">the answer changed with the order</span></p>
        <p class="tp-p" style="margin: 8px 0 0">Your <a href="TA-15-Trigger-test.dc.html">trigger test</a> shows changelog winning release-notes’ requests, so it’s worth a look.</p>
      </li>
      <li style="padding: 14px 0; border-top: 1px solid var(--line-subtle)"><p class="tp-row" style="gap: 10px; margin: 0"><span class="pill ok">Fine</span><strong style="color: var(--ink)">code-review</strong> and <strong style="color: var(--ink)">review-checklist</strong><span class="sm-hint">different jobs</span></p></li>
    </ul>
    <p class="sm-hint" style="margin: 8px 0 0">2 more pairs are fine. Every quote is checked against the skill it came from; quotes that don’t match are dropped (none this time). Nothing is edited.</p>''', 'ov-3') + '''
        </div>'''
    return add(page(file='TA-21-Overlap.dc.html', title='Overlap check', tool='ai-overlap', h1='Overlap check',
                    lede='Find skills that compete for the same requests or give conflicting instructions, so an agent stops picking the wrong one.',
                    body=body, code=ai_code('Send and check'), states=AI_STATES, default='result', height=1550,
                    pre=replaced('The overlap check now sits on the near-duplicate item in Needs attention: <a href="TA-38-Needs-attention-AI.dc.html">TA-38</a>.')))


# ---------------------------------------------------------------- Explain risk findings
def explain():
    F = [('bad', 'High', 'Runs a script it downloads', 'scripts/setup.sh · line 12', 'curl -fsSL https://get.example.dev/install | sh', 'bad', 'Likely real', 'Likely a real risk: the script can change at any time.'),
         ('warn', 'Medium', 'Touches a secret', 'scripts/deploy.sh · line 4', '[ -n "$AWS_SECRET_ACCESS_KEY" ] || exit 1', 'info', 'Likely a false positive', 'It only checks that the secret is set; it doesn’t print or send it. Quotes line 4.'),
         ('warn', 'Medium', 'Writes outside its folder', 'SKILL.md · line 31', 'Add the host to ~/.ssh/config', 'unk', 'Unclear', 'Its reason didn’t quote the file, so it isn’t shown.')]
    items = ''.join(f'''<li style="padding: 14px 0; border-top: 1px solid var(--line-subtle)">
        <p class="tp-row" style="gap: 10px; margin: 0"><span class="pill {a}">{b}</span><strong style="color: var(--ink)">{c}</strong><span class="sm-hint">{d}</span></p>
        <p class="tp-quote" style="margin-top: 8px">{esc(e)}</p>
        <sc-if value="{{{{ opined }}}}" hint-placeholder-val="{{{{ true }}}}"><p class="tp-row" style="gap: 10px; margin: 10px 0 0; font-size: 14px; color: var(--ink-2); align-items: flex-start"><span class="sm-cap" style="min-width: 110px; padding-top: 3px">Second opinion</span><span class="pill {f}">{g}</span><span style="flex: 1 1 260px">{h}</span></p></sc-if>
      </li>''' for a, b, c, d, e, f, g, h in F)
    body = '''        <div class="tp-stack">
''' + step(1, 'Choose a skill', '''  <label for="er-s" class="tp-label">Skill</label>
  <select id="er-s" class="sm-select"><option>deploy-helper · Codex</option><option>frontend-design · Claude Code</option></select>''', 'er-1') + '\n' + step(2, 'Findings', '''  <sc-if value="{{ clean }}" hint-placeholder-val="{{ false }}"><div class="tp-verdict good"><div><h3>Nothing risky found</h3><p class="tp-p">Scanned SKILL.md and 3 other files. No AI is needed, so nothing is sent.</p></div></div></sc-if>
  <sc-if value="{{ hasFindings }}" hint-placeholder-val="{{ true }}">
  <p class="sm-hint" style="margin: 0">Jackfield’s scan of SKILL.md and 3 files, on your computer. These severities never change.</p>
  <ul style="list-style: none; margin: 8px 0 0; padding: 0">''' + items + '''</ul>
  </sc-if>''', 'er-2') + '\n' + step(3, 'Second opinion (optional)', '''  <sc-if value="{{ notOpined }}" hint-placeholder-val="{{ false }}">
''' + egress(esc('For each finding, is it a real risk in this skill? You may only call it likely a false positive if you quote the line that shows it.\n\n[3 findings with their lines]\n[file list of deploy-helper]'), size='About 2,300 tokens in, 670 out', note='The 3 findings, the lines they point at and the skill’s file list.') + '''
  </sc-if>
  <sc-if value="{{ opined }}" hint-placeholder-val="{{ false }}"><p class="tp-p">Opinions are shown beside each finding. An opinion can’t hide a finding or change its severity, and one that doesn’t quote the file is shown as Unclear.</p></sc-if>''', 'er-3') + '''
        </div>'''
    code = ai_code('Send for a second opinion', '''    v.opined = st === 'result'; v.notOpined = !v.opined;
    v.clean = st === 'nothing found'; v.hasFindings = !v.clean;
    v.resStyle = '';
''')
    return add(page(file='TA-22-Explain-risk.dc.html', title='Explain risk findings', tool='ai-explain', h1='Explain risk findings',
                    lede='Scan a skill for risky patterns, such as running downloaded scripts or touching secrets. You can then ask your AI for a second opinion on each finding; it can only argue a finding down, with a quote.',
                    body=body, code=code, states=['ready', 'result', 'error', 'nothing found'], default='result', height=1500,
                    pre=replaced('A second opinion now sits beside each risk finding: <a href="TA-41-Quality-AI.dc.html">TA-41</a>.')))


for f in (trigger, evals, ablate, budget, conflicts, overlap, explain):
    f()
