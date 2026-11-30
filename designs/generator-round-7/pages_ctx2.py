"""Round 9 boards 38-45: AI next to the problem it helps with."""
from ctx_common import *

PAGES = []


def add(p):
    PAGES.append(p)
    return p


def budget_panel(foot):
    rows = [('code-review', '212 → 96', '3 of 3', '3 of 3', True), ('uxui-workflow', '198 → 88', '4 of 4', '4 of 4', True),
            ('api-design', '187 → 91', '2 of 3', '3 of 3', True), ('release-notes', '164 → 79', '1 of 3', '1 of 3', True),
            ('sql-tuning', '158 → 70', '3 of 3', '2 of 3', False)]
    tr = ''.join(f'<tr><td><input type="checkbox"{" checked" if s else ""} aria-label="Use the shorter description for {n}"></td><td><strong>{n}</strong><br><span class="sm-hint">{a} characters</span></td><td>{b} → {c}</td><td><span class="pill {"ok" if s else "warn"}">{"Safe" if s else "Picked less"}</span></td></tr>' for n, a, b, c, s in rows)
    check = mini_egress(esc('Shorten each description to under 100 characters. Keep what it does and when to use it.\n\ncode-review: Review a diff for bugs, risky patterns and missing tests before you commit…\n… 5 more\n\nThen: the trigger test, before and after, for each skill’s saved requests.'),
                        '6 descriptions, then 2 trigger tests · about 24,000 tokens', 'The 6 largest descriptions, then the trigger test with and without the shorter ones.')
    res = f'''<div class="tp-box"><table class="tp-tbl"><caption class="tp-sr">Shorter descriptions</caption><thead><tr><th scope="col"><span class="tp-sr">Use</span></th><th scope="col">Skill</th><th scope="col">Picked</th><th scope="col">Verdict</th></tr></thead><tbody>{tr}</tbody></table></div>
<p class="sm-hint" style="margin: 0">Showing 5 of 6. “Safe” means the skill still won at least as many of its saved requests. sql-tuning lost one, so it isn’t ticked.</p>'''
    return panel('budget', 'Fit Claude Code’s skill list', 'Shorter descriptions, kept only when they still get picked.', check, res, foot, send='Send and shorten', busy='Shortening 6 descriptions, then testing…')


def overlap_panel(foot, a='frontend-design', b='frontend-patterns'):
    check = mini_egress(esc(f'Do these two skills compete for the same requests, or give conflicting instructions? Quote the lines.\n\n[{a} SKILL.md]\n[{b} SKILL.md]\nAsked twice, with the order swapped'),
                        '1 pair × 2 orders · about 6,400 tokens', 'The text of both skills. The pair is asked twice, with the order swapped.')
    res = f'''<p class="tp-row" style="gap: 8px; margin: 0"><span class="pill bad">Compete</span><span class="sm-hint">same answer in both orders</span></p>
<div class="tp-stack" style="gap: 6px"><p class="tp-quote">{a}: “Use for any work on React components.”</p><p class="tp-quote">{b}: “Use whenever you touch a React component.”</p></div>
<p class="tp-p" style="margin: 0"><span class="sm-cap" style="margin-right: 6px">Suggested boundary</span>“Use {a} for look and layout. Use {b} for state, routing and data.”</p>
<p class="sm-hint" style="margin: 0">Every quote is checked against the skill it came from. Nothing is edited.</p>'''
    return panel('overlap', f'Do {a} and {b} compete?', 'Read by your model, with quotes from both skills.', check, res, foot, send='Send and judge', busy='Judging 1 pair…')


# ------------------------------------------------------------------ TA-38 needs attention
def attention():
    body = f'''        <div class="tp-stack" style="gap: 12px">
          <article class="ai-item"><span class="pill warn">Two versions</span><div><h3>OpenCode has a different copy of test-driven-development</h3><p class="tp-p">Changed outside Jackfield on 12 Nov. The other 3 places share one version.</p>
            <div class="tp-row" style="margin-top: 10px"><a class="sm-btn sm-btn--sm sm-btn--accent" href="TA-05-Skill-copies.dc.html">Compare the two versions</a></div></div></article>
          <article class="ai-item"><span class="pill bad">Cut from list</span><div><h3>9 skills are cut from Claude Code’s skill list</h3><p class="tp-p">49 of 58 are listed in full. The other 9 show by name only, so Claude Code rarely picks them. The 6 longest descriptions take 22% of the space.</p>
            <div class="tp-row" style="margin-top: 10px">{ai_btn('Fit with AI', 'open_budget', primary=True)}<a class="sm-btn sm-btn--sm" href="TA-41-Quality-AI.dc.html">See the list</a></div>
            <sc-if value="{{{{ aiOff }}}}" hint-placeholder-val="{{{{ false }}}}"><p class="sm-hint" style="margin: 8px 0 0">Shorten the longest descriptions in the editor, or turn some skills off in Claude Code.</p></sc-if></div></article>
          <article class="ai-item"><span class="pill warn">May compete</span><div><h3>frontend-design and frontend-patterns may compete</h3><p class="tp-p">Their descriptions share most of their words, so an agent may pick the wrong one.</p>
            <div class="tp-grid2" style="margin-top: 8px"><p class="tp-quote">Use for any work on React components.</p><p class="tp-quote">Use whenever you touch a React component.</p></div>
            <div class="tp-row" style="margin-top: 10px">{ai_btn('Ask AI to judge', 'open_overlap', primary=True)}<a class="sm-btn sm-btn--sm" href="TA-35-Editor-AI.dc.html">Edit frontend-design</a><button type="button" class="sm-btn sm-btn--sm">Not a problem</button></div></div></article>
          <p class="sm-hint" style="margin: 4px 0 0">Found on your computer, without AI. The AI buttons are a second step you choose.</p>
        </div>'''
    b_foot = '<button type="button" class="sm-btn sm-btn--accent" onClick="{{ apply }}">Use 4 shorter descriptions</button><span class="sm-hint">Saved through the usual edit. One Undo.</span>'
    o_foot = '<a class="sm-btn sm-btn--accent" href="TA-35-Editor-AI.dc.html">Edit frontend-design</a><button type="button" class="sm-btn" onClick="{{ close }}">Close</button>'
    overlay = budget_panel(b_foot) + '\n' + overlap_panel(o_foot) + '\n' + toast('done', 'Shortened 4 descriptions. Every skill fits in Claude Code’s list.')
    code = ctx_code(['budget', 'overlap'], '''    v.apply = () => go('page', { applied: true, gone: false });
    v.done = !!S.applied && !S.gone && st === 'page'; v.undo = () => set({ applied: false });
''')
    states = ['page', 'budget · check', 'budget · result', 'overlap · check', 'overlap · result', 'AI off']
    return add(page(file='TA-38-Needs-attention-AI.dc.html', title='Needs attention · AI next steps', h1='Needs attention',
                    lede='3 things to look at. Each one says what’s wrong and how to fix it.',
                    body=body, code=code, overlay=overlay, states=states, default='budget · result', current='Needs attention', height=1100))


# ------------------------------------------------------------------ TA-39 settings
def settings():
    body = f'''        <div class="tp-stack">
          <section class="step" aria-labelledby="st-a"><h2 id="st-a">Appearance</h2><p class="tp-p" style="margin: 0">Theme follows your system · Text size 100% · Dates as “22 Nov”</p></section>
          <section class="step" aria-labelledby="st-t"><h2 id="st-t">What to track</h2><p class="tp-p" style="margin: 0">Tracking 4 of 6 agents · 2 project folders · {{{{ groupsLine }}}}</p><a href="ATA-05-What-to-track.dc.html" style="font-size: 14px">Open What to track</a></section>
          <section class="step" aria-labelledby="st-ai"><div class="tp-row" style="justify-content: space-between"><h2 id="st-ai" style="margin: 0">AI service</h2><span class="{{{{ aiPill }}}}">{{{{ aiWord }}}}</span></div>
            <p class="tp-p" style="margin: 6px 0 0">AI actions appear next to the features they help: on a skill’s page, in the editor, in New skill, in Needs attention and in reviews. Each one shows what it will send first.</p>
            <label class="tp-row" style="gap: 10px; margin-top: 14px; font-size: 14px; color: var(--ink)"><input type="checkbox" checked="{{{{ aiOn }}}}" onChange="{{{{ toggleAi }}}}" style="width: 16px; height: 16px; accent-color: var(--accent)">Show AI actions</label>
            <p class="sm-hint" style="margin: 4px 0 0 26px">Off hides every AI button on every page and keeps these settings. It’s the same switch as the AI assist group in What to track.</p>
            <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}">
            <hr class="tp-rule" style="margin: 16px 0">
            <div class="tp-grid2">
              <div><label for="st-svc" class="tp-label">Service</label><select id="st-svc" class="sm-select" style="min-width: 0; width: 100%"><option>Anthropic (Claude)</option><option>OpenAI</option><option>OpenRouter</option><option>Google Gemini</option><option>Ollama (local)</option><option>LM Studio (local)</option><option>Other OpenAI-compatible service</option></select></div>
              <div><label for="st-m" class="tp-label">Model</label><input id="st-m" class="tp-input tp-mono" value="claude-haiku-5-5"></div>
            </div>
            <div style="margin-top: 14px"><span class="tp-label">Key</span><p class="tp-p" style="margin: 0">{{{{ keyText }}}}</p></div>
            <div class="tp-grid2" style="margin-top: 14px">
              <div><label for="st-run" class="tp-label">Most per run</label><input id="st-run" class="tp-input" value="300,000 tokens"></div>
              <div><label for="st-day" class="tp-label">Most per day</label><input id="st-day" class="tp-input" value="2,000,000 tokens"></div>
            </div>
            <p class="tp-p" style="margin: 12px 0 6px">Today: <strong>41,200</strong> of 2,000,000 tokens used.</p>
            <div class="tp-meter" role="img" aria-label="2% of today’s limit used"><span style="width: 2%"></span></div>
            <p class="tp-row" style="gap: 10px; margin: 14px 0 0; font-size: 14px; color: var(--ink)" role="status"><span class="{{{{ connPill }}}}">{{{{ connWord }}}}</span>{{{{ connText }}}}</p>
            <div class="tp-row" style="margin-top: 12px"><button type="button" class="sm-btn" onClick="{{{{ test }}}}">Test the connection</button><span class="sm-hint">Sends one tiny request: “Reply with OK”.</span></div>
            <details style="margin-top: 16px; border-top: 1px solid var(--line-subtle); padding-top: 8px"><summary>Past AI runs on this computer (20)</summary>
              <div class="tp-runs"><ul><li><span style="min-width: 120px">Today 10:02</span><span style="flex: 1 1 200px">Shorten · code-review</span><span class="sm-hint">5,200 in · 3,100 out</span></li><li><span style="min-width: 120px">21 Nov 16:40</span><span style="flex: 1 1 200px">Does it help? · code-review</span><span class="sm-hint">54,000 tokens</span></li><li><span style="min-width: 120px">21 Nov 16:12</span><span style="flex: 1 1 200px">Improve the description · api-design</span><span class="sm-hint">Kept yours</span></li></ul></div>
              <p class="sm-hint" style="margin: 6px 0 0">The latest 20, saved in ~/.local/share/jackfield/ai/runs. A run cut off part-way says so.</p></details>
            <details style="margin-top: 8px"><summary>What leaves your computer</summary><ul class="tp-p" style="margin: 8px 0 0; padding-left: 18px"><li>Only what an AI action shows under “What will be sent”, after you press its button.</li><li>Never your key in a request to anything but the service above.</li><li>Never a skill’s text unless that action says so first.</li></ul></details>
            </sc-if>
          </section>
        </div>'''
    code = '''    const on = S.on ?? (st !== 'AI off'); v.aiOn = on; v.toggleAi = () => set({ on: !on });
    v.groupsLine = v.aiOn ? '3 of 3 tool groups on' : '2 of 3 tool groups on';
    v.aiPill = v.aiOn ? (st === 'test failed' ? 'pill bad' : st === 'not set up' ? 'pill unk' : 'pill ok') : 'pill off';
    v.aiWord = v.aiOn ? (st === 'test failed' ? 'Not answering' : st === 'not set up' ? 'Not set up' : 'Ready') : 'Hidden';
    v.keyText = st === 'not set up' ? 'No key found. Set ANTHROPIC_API_KEY before starting Jackfield, or paste one here.' : 'Using the key in ANTHROPIC_API_KEY, ending in …a1b2.';
    const t = S.tested || st;
    v.connPill = t === 'test failed' ? 'pill bad' : t === 'not set up' ? 'pill unk' : 'pill ok';
    v.connWord = t === 'test failed' ? 'No answer' : t === 'not set up' ? 'Not tested' : 'Answered';
    v.connText = t === 'test failed' ? 'The key was refused. AI actions won’t send anything until a test answers.' : t === 'not set up' ? 'Choose a service and a key, then test it.' : 'Just now, in 0.9 seconds.';
    v.test = () => set({ tested: 'connected' });'''
    return add(page(file='TA-39-Settings-AI.dc.html', title='Settings · AI service', h1='Settings',
                    lede='How Jackfield looks, what it tracks, and the AI service its AI actions use.',
                    body=body, code=code, states=['connected', 'not set up', 'test failed', 'AI off'], default='connected', current='Advanced', height=1500))


# ------------------------------------------------------------------ TA-40 advanced
def advanced():
    groups = [('Add skills', 'Bring in skills from outside, or start from a pattern.', [('Install', 'From the skills.sh registry, a package command or a folder.', 'TA-01-Install.dc.html'), ('Templates', 'Starting layouts for new skills. Add your own.', 'TA-02-Templates.dc.html'), ('Profiles', 'Named sets of skills you can turn on together.', 'TA-03-Profiles.dc.html'), ('Update from folder', 'Replace one copy with a newer folder, after a full review.', 'TA-44-Update-review-AI.dc.html'), ('Skill copies', 'Every copy on disk. Select several and act on them at once.', 'TA-45-Skill-copies-AI.dc.html')]),
              ('Check my setup', 'Find out what’s wrong and why.', [('Quality', 'Broken documents, weak descriptions and copies that drifted.', 'TA-41-Quality-AI.dc.html'), ('Where agents look', 'Every folder each agent reads skills from, and which exist.', 'TA-42-Where-agents-look-AI.dc.html'), ('Doctor', 'A full check of Jackfield’s own index and folders.', 'TA-08-Doctor.dc.html')]),
              ('Settings', 'How Jackfield looks and what it shows.', [('Settings', 'Theme, text size, dates, upkeep and the AI service.', 'TA-39-Settings-AI.dc.html'), ('What to track', 'Which agents, project folders and tool groups Jackfield shows.', 'ATA-05-What-to-track.dc.html')])]
    out = []
    for g, t, items in groups:
        lis = ''.join(f'<li style="padding: 10px 0; border-top: 1px solid var(--line-subtle)"><a href="{f}" style="font-weight: 600; color: var(--ink)">{n}</a><span class="sm-hint" style="display: block">{d}</span></li>' for n, d, f in items)
        out.append(f'<section class="step"><h2>{g}</h2><p class="sm-hint" style="margin: 0 0 6px">{t}</p><ul style="list-style: none; margin: 0; padding: 0">{lis}</ul></section>')
    moved = [('Draft a skill', 'New skill → “Describe it, and AI drafts it”', 'TA-36-New-skill-AI.dc.html'),
             ('Edit with AI, Improve a description', 'The editor, and the skill’s page', 'TA-35-Editor-AI.dc.html'),
             ('Shorten, trigger test, Does it help?, Earn its place', 'The skill’s page: Size and Testing', 'TA-34-Skill-page-AI.dc.html'),
             ('Ask your library', 'Skills, when the filter finds nothing', 'TA-37-Skills-ask-AI.dc.html'),
             ('Overlap check, Fit the listing budget', 'Needs attention, and Quality', 'TA-38-Needs-attention-AI.dc.html'),
             ('Explain risk findings', 'Beside each finding: Quality and reviews', 'TA-41-Quality-AI.dc.html'),
             ('Contradiction check', 'Where agents look', 'TA-42-Where-agents-look-AI.dc.html'),
             ('Porting notes', 'Add to agent', 'TA-43-Add-to-agent-AI.dc.html'),
             ('Suggest a profile', 'Profiles → “Suggest one for a project”', 'TA-03-Profiles.dc.html'),
             ('Connection', 'Settings → AI service', 'TA-39-Settings-AI.dc.html')]
    ml = ''.join(f'<li><b>{a}</b><a href="{f}">{b}</a></li>' for a, b, f in moved)
    body = f'''        <div class="tp-grid3" style="align-items: start">{''.join(out)}</div>
        <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}">
        <section class="step" style="margin-top: 16px" aria-labelledby="mv-h"><h2 id="mv-h">Looking for the AI tools?</h2>
          <p class="tp-p" style="margin: 0 0 8px">They now sit next to what they help, so you don’t have to come here and pick the skill again. Search also finds each one by name.</p>
          <ul class="ai-moved" style="list-style: none; margin: 0; padding: 0">{ml}</ul>
        </section>
        </sc-if>'''
    code = "    v.aiOn = st !== 'AI off';"
    return add(page(file='TA-40-Advanced-no-AI.dc.html', title='Advanced · without the AI group', h1='Advanced',
                    lede='Tools you need now and then. Everyday actions live on the Skills pages.',
                    body=body, code=code, states=['default', 'AI off'], current='Advanced', height=1200))


# ------------------------------------------------------------------ TA-41 quality
def quality():
    body = f'''        <div class="tp-stack">
          <section class="step" aria-labelledby="q-b"><div class="tp-row" style="justify-content: space-between"><h2 id="q-b" style="margin: 0">Claude Code’s skill list</h2><span class="pill bad">Over by 12%</span></div>
            <p class="tp-p" style="margin: 8px 0 12px">49 of 58 skills are listed in full. 9 show by name only, so Claude Code rarely picks them.</p>
            <div class="tp-meter over" role="img" aria-label="About 16,800 of 15,000 characters"><span style="width: 100%"></span></div>
            <div class="tp-row" style="margin-top: 12px">{ai_btn('Fit with AI', 'open_budget', primary=True)}<span class="sm-hint">Or shorten descriptions yourself, or set a skill to name-only in Claude Code’s settings.</span></div>
          </section>
          <section class="step" aria-labelledby="q-r"><h2 id="q-r">Risky patterns</h2>
            <p class="sm-hint" style="margin: 0 0 4px">Jackfield’s scan, on your computer. These severities never change.</p>
            <ul style="list-style: none; margin: 0; padding: 0">
              <li style="padding: 12px 0; border-top: 1px solid var(--line-subtle)"><p class="tp-row" style="gap: 10px; margin: 0"><span class="pill bad">High</span><strong style="color: var(--ink)">deploy-helper runs a script it downloads</strong><span class="sm-hint">scripts/setup.sh · line 12</span></p><p class="tp-quote" style="margin-top: 8px">curl -fsSL https://get.example.dev/install | sh</p>
                <sc-if value="{{{{ opined }}}}" hint-placeholder-val="{{{{ false }}}}"><p class="tp-row" style="gap: 10px; margin: 10px 0 0; font-size: 14px; color: var(--ink-2)"><span class="sm-cap">Second opinion</span><span class="pill off">Agrees</span>The script can change at any time.</p></sc-if></li>
              <li style="padding: 12px 0; border-top: 1px solid var(--line-subtle)"><p class="tp-row" style="gap: 10px; margin: 0"><span class="pill warn">Medium</span><strong style="color: var(--ink)">deploy-helper touches a secret</strong><span class="sm-hint">scripts/deploy.sh · line 4</span></p><p class="tp-quote" style="margin-top: 8px">[ -n "$AWS_SECRET_ACCESS_KEY" ] || exit 1</p>
                <sc-if value="{{{{ opined }}}}" hint-placeholder-val="{{{{ false }}}}"><p class="tp-row" style="gap: 10px; margin: 10px 0 0; font-size: 14px; color: var(--ink-2)"><span class="sm-cap">Second opinion</span><span class="pill info">Likely harmless</span>It only checks that the secret is set. Quotes line 4.</p></sc-if></li>
            </ul>
            <div class="tp-row" style="margin-top: 4px">{ai_btn('Get a second opinion', 'open_risk')}</div>
          </section>
          <section class="step" aria-labelledby="q-w"><h2 id="q-w">Weak descriptions</h2><p class="tp-p" style="margin: 0"><strong style="color: var(--ink)">release-notes</strong>: “Writes release notes in the house format.” doesn’t say when to use it.</p>
            <div class="tp-row" style="margin-top: 10px"><a class="sm-btn sm-btn--sm" href="TA-35-Editor-AI.dc.html">Edit</a><sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}"><a class="sm-btn sm-btn--sm" href="TA-35-Editor-AI.dc.html">Improve with AI</a></sc-if></div></section>
        </div>'''
    b_foot = '<button type="button" class="sm-btn sm-btn--accent" onClick="{{ close }}">Use 4 shorter descriptions</button><span class="sm-hint">One Undo.</span>'
    r_check = mini_egress(esc('For each finding, is it a real risk in this skill? You may only say it is likely harmless if you quote the line that shows it.\n\n[2 findings with their lines]\n[file list of deploy-helper]'),
                          'About 1,200 words in, 400 out', 'The 2 findings, the lines they point at and the skill’s file list.')
    r_res = '''<p class="tp-p" style="margin: 0">Opinions are shown beside each finding. An opinion can’t hide a finding or change its severity, and one that doesn’t quote the file is shown as Unclear.</p>'''
    r_foot = '<button type="button" class="sm-btn" onClick="{{ close }}">Close</button>'
    overlay = budget_panel(b_foot) + '\n' + panel('risk', 'Second opinion on 2 findings', 'deploy-helper · it can only argue a finding down, with a quote.', r_check, r_res, r_foot, send='Send for a second opinion', busy='Asking claude-haiku-5-5…')
    code = ctx_code(['budget', 'risk'], "    v.opined = st === 'risk · result';\n")
    states = ['page', 'budget · result', 'risk · check', 'risk · result', 'AI off']
    return add(page(file='TA-41-Quality-AI.dc.html', title='Quality · AI beside each problem', tool='quality', h1='Quality',
                    lede='Broken documents, weak descriptions, risky patterns and copies that drifted.',
                    body=body, code=code, overlay=overlay, states=states, default='risk · result', height=1300))


# ------------------------------------------------------------------ TA-42 where agents look
def where_look():
    P = [('CLAUDE.md · line 14', 'Use tabs for indentation.', 'AGENTS.md · line 22', 'Indent with 2 spaces.', 'bad', 'Conflict', 'They ask for different indentation in the same files.'),
         ('AGENTS.md · line 40', 'Never commit directly to main.', 'git-workflow skill · line 18', 'Push small fixes straight to main.', 'bad', 'Conflict', 'One forbids what the other tells the agent to do.'),
         ('CLAUDE.md · line 30', 'Run the full test suite before every commit.', 'test-driven-development · line 9', 'Run only the failing test while you iterate.', 'ok', 'Compatible', 'Different moments: while iterating, and before committing.')]
    items = ''.join(f'''<li style="padding: 12px 0; border-top: 1px solid var(--line-subtle)">
      <div class="tp-grid2"><div><p class="sm-cap" style="margin-bottom: 4px">{a}</p><p class="tp-quote">{b}</p></div><div><p class="sm-cap" style="margin-bottom: 4px">{c}</p><p class="tp-quote">{d}</p></div></div>
      <sc-if value="{{{{ judged }}}}" hint-placeholder-val="{{{{ false }}}}"><p class="tp-row" style="gap: 10px; margin: 10px 0 0; font-size: 14px; color: var(--ink-2)"><span class="pill {e}">{f}</span>{g} <span class="sm-hint">3 of 3 votes</span></p></sc-if>
    </li>''' for a, b, c, d, e, f, g in P)
    body = f'''        <div class="tp-stack">
          <section class="step" aria-labelledby="w-p"><h2 id="w-p">Project: api</h2>
            <div class="tp-box"><table class="tp-tbl"><caption class="tp-sr">Folders and instruction files</caption><thead><tr><th scope="col">Agent</th><th scope="col">Reads</th><th scope="col">Found</th></tr></thead><tbody>
              <tr><td>{agm("Claude Code")} Claude Code</td><td class="tp-mono">./CLAUDE.md, ./.claude/skills</td><td><span class="pill ok">Both</span></td></tr>
              <tr><td>{agm("Codex")} Codex</td><td class="tp-mono">./AGENTS.md, ./.codex/skills</td><td><span class="pill ok">AGENTS.md</span> <span class="pill off">No skills folder</span></td></tr>
            </tbody></table></div>
          </section>
          <section class="step" aria-labelledby="w-c"><h2 id="w-c">Lines that may disagree</h2>
            <p class="sm-hint" style="margin: 0">3 pairs found on your computer by matching opposite rules about the same thing. No AI was used.</p>
            <ul style="list-style: none; margin: 6px 0 0; padding: 0">{items}</ul>
            <div class="tp-row" style="margin-top: 6px">{ai_btn('Ask AI to judge', 'open_conflicts')}<sc-if value="{{{{ judged }}}}" hint-placeholder-val="{{{{ false }}}}"><span class="sm-hint">2 conflicts, 1 compatible. The AI can be wrong, so read each pair yourself.</span></sc-if></div>
          </section>
        </div>'''
    check = mini_egress(esc('Do these two instructions conflict? Answer conflict, compatible or unclear, with one sentence.\n\nA (CLAUDE.md line 14): Use tabs for indentation.\nB (AGENTS.md line 22): Indent with 2 spaces.\n… 2 more pairs, 3 votes each'),
                        '3 pairs × 3 votes · about 900 tokens', 'Only the two quoted lines of each pair. Never whole files.')
    res = '<p class="tp-p" style="margin: 0">Verdicts are shown beside each pair on the page. 2 conflicts, 1 compatible.</p>'
    foot = '<a class="sm-btn sm-btn--accent" href="TA-35-Editor-AI.dc.html">Edit git-workflow</a><button type="button" class="sm-btn" onClick="{{ close }}">Close</button>'
    overlay = panel('conflicts', 'Do these lines conflict?', '3 pairs from the api project.', check, res, foot, send='Send and judge', busy='Judging 3 pairs…')
    code = ctx_code(['conflicts'], "    v.judged = st === 'conflicts · result';\n")
    return add(page(file='TA-42-Where-agents-look-AI.dc.html', title='Where agents look · contradictions', tool='workspaces', h1='Where agents look',
                    lede='Every folder and instruction file each agent reads for this project, and lines in them that tell the agent opposite things.',
                    body=body, code=code, overlay=overlay, states=['page', 'conflicts · check', 'conflicts · result', 'AI off'], default='conflicts · result', height=1200))


# ------------------------------------------------------------------ TA-43 add to agent
def add_agent():
    facts = '''<div style="margin: 8px 0 0 28px; padding: 10px 12px; border-radius: 10px; background: var(--raise)">
            <p class="sm-cap" style="margin: 0 0 6px">What changes in Codex</p>
            <ul style="list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: var(--ink-2)">
              <li><span class="tp-mono">allowed-tools</span> is ignored, so it won’t limit tools.</li>
              <li><span class="tp-mono">$ARGUMENTS</span> isn’t filled in; Codex shows it as plain text.</li>
              <li>It mentions CLAUDE.md; Codex reads AGENTS.md instead.</li>
            </ul>
            <p class="sm-hint" style="margin: 6px 0 0">From each agent’s own documentation. No AI was used.</p>
            <sc-if value="{{ aiOn }}" hint-placeholder-val="{{ true }}">
            <sc-if value="{{ notExplained }}" hint-placeholder-val="{{ true }}"><div class="tp-row" style="margin-top: 8px"><button type="button" class="sm-btn sm-btn--sm" onClick="{{ explain }}">{{ explainLabel }}</button><span class="sm-hint">{{ explainHint }}</span></div></sc-if>
            <sc-if value="{{ explained }}" hint-placeholder-val="{{ false }}"><ol class="tp-p" style="margin: 10px 0 0; padding-left: 20px; font-size: 13.5px; display: flex; flex-direction: column; gap: 6px">
              <li><strong>allowed-tools.</strong> If the limit matters, say it in the steps: “Only read files; don’t edit.”</li>
              <li><strong>$ARGUMENTS.</strong> Replace it with “the file or change the user names”.</li>
              <li><strong>CLAUDE.md.</strong> Write “the project’s instructions file (CLAUDE.md or AGENTS.md)”.</li></ol>
              <p class="sm-hint" style="margin: 6px 0 0">You can edit the Codex copy after adding it. claude-haiku-5-5 · 260 words in.</p></sc-if>
            </sc-if>
          </div>'''
    body_dlg = f'''        <p class="tp-p" style="margin-top: 8px">Choose where to copy it. The copy comes from Claude Code. Whether it is on or off, and its supporting files, are copied too.</p>
          <label class="tp-check" style="display: flex; gap: 12px; align-items: flex-start; padding: 10px 12px; border: 1px solid var(--line); border-radius: 12px; margin-top: 8px"><input type="checkbox" checked style="margin-top: 3px">{agm("Codex")}<span><strong style="color: var(--ink)">Codex</strong><span class="tp-mono sm-hint" style="display: block">~/.codex/skills</span></span></label>
          {facts}
          <label class="tp-check" style="display: flex; gap: 12px; align-items: flex-start; padding: 10px 12px; border: 1px solid var(--line); border-radius: 12px; margin-top: 8px"><input type="checkbox" style="margin-top: 3px">{agm("Gemini")}<span><strong style="color: var(--ink)">Gemini</strong><span class="tp-mono sm-hint" style="display: block">~/.gemini/skills</span></span></label>'''
    overlay = f'''  <div class="tp-dlg-bg">
      <section class="tp-dlg" role="dialog" aria-modal="true" aria-labelledby="aa-t" style="max-width: 600px">
        <h2 id="aa-t" tabindex="-1">Add “code-review” to another agent</h2>
{body_dlg}
        <div class="tp-row" style="margin-top: 20px; justify-content: flex-end"><a class="sm-btn" href="TA-34-Skill-page-AI.dc.html">Cancel</a><button type="button" class="sm-btn sm-btn--primary">Add to 1 agent</button></div>
      </section>
    </div>'''
    body = '''        <div class="tp-stack" aria-hidden="true" inert><div class="tp-row"><span class="sm-btn">Edit</span><span class="sm-btn">Add to agent</span><span class="sm-btn">Why isn’t it running?</span></div><section class="step"><h2>Copies</h2><p class="tp-p">Claude Code · OpenCode</p></section></div>'''
    code = '''    v.aiOn = st !== 'AI off';
    v.explained = st === 'explained'; v.notExplained = !v.explained;
    v.explainLabel = st === 'sending' ? 'Explaining…' : 'Explain with AI';
    v.explainHint = st === 'sending' ? 'Sending only these 3 facts.' : 'Sends only these 3 facts, not the skill.';
    v.explain = () => go('explained');'''
    return add(page(file='TA-43-Add-to-agent-AI.dc.html', title='Add to agent · what changes there', h1='code-review', lede='Review a diff for bugs, risky patterns and missing tests before you commit.',
                    body=body, code=code, overlay=overlay, states=['facts', 'sending', 'explained', 'AI off'], default='explained', current='Skills', height=1000))


# ------------------------------------------------------------------ TA-44 update review
def update_review():
    body = f'''        <div class="tp-stack">
          <section class="step" aria-labelledby="ur-f"><h2 id="ur-f">3 files change</h2>
            <p class="tp-p" style="margin: 0 0 10px">From <span class="tp-mono">~/src/team-skills/code-review</span> into the Claude Code copy. SKILL.md changes (6 lines added, 2 removed), checklist.md is new, old-notes.md goes away.</p>
            <pre class="tp-code"><div><span class="ln">12</span>## Steps</div><div class="del"><span class="ln">13</span>1. Read the diff.</div><div class="add"><span class="ln">13</span>1. Read the diff and the tests that cover it.</div><div class="add"><span class="ln">14</span>2. Work through checklist.md.</div><div class="add"><span class="ln">15</span>3. Post findings with gh pr review --comment.</div></pre>
            <p class="tp-row" style="gap: 8px; margin: 12px 0 0"><span class="pill ok">Valid</span><span class="pill ok">Nothing risky found</span></p>
          </section>
          <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}">
          <section class="step" aria-labelledby="ur-x"><div class="tp-row" style="justify-content: space-between"><h2 id="ur-x" style="margin: 0">Explain with AI</h2><span class="ai-src">Your AI service · advisory</span></div>
            <sc-if value="{{{{ bOffer }}}}" hint-placeholder-val="{{{{ false }}}}"><p class="tp-p" style="margin: 6px 0 10px">A plain-words summary of what this update changes and what it lets the skill do. Every claim must quote the file it names.</p><button type="button" class="sm-btn" onClick="{{{{ bCheck }}}}">Explain this change</button></sc-if>
            <sc-if value="{{{{ bCheckOn }}}}" hint-placeholder-val="{{{{ false }}}}"><p class="tp-p" style="margin: 6px 0 0">Each changed file’s diff and the full text of checklist.md, with the risk findings. At most about 4,100 tokens to claude-haiku-5-5.</p><div class="tp-row" style="margin-top: 10px"><button type="button" class="sm-btn sm-btn--accent" onClick="{{{{ bSend }}}}">Send and explain</button><button type="button" class="sm-btn" onClick="{{{{ bCancel }}}}">Cancel</button></div></sc-if>
            <sc-if value="{{{{ bDone }}}}" hint-placeholder-val="{{{{ true }}}}">
              <p class="tp-p" style="margin: 6px 0 0">The update makes the review read tests first, adds a checklist, and posts findings to the pull request. <span class="sm-hint">Summary not checked.</span></p>
              <p style="margin: 10px 0 0"><span class="pill warn">Description is partly accurate</span></p>
              <p class="sm-cap" style="margin: 14px 0 4px">What it can do</p><p class="tp-p" style="margin: 0"><strong style="color: var(--ink)">network</strong>: posts review comments to GitHub. <span class="tp-mono">SKILL.md</span> <q class="tp-mono">gh pr review --comment</q></p>
              <p class="sm-cap" style="margin: 14px 0 4px">Not in the description</p><p class="tp-p" style="margin: 0">Posting to the pull request isn’t mentioned. <span class="tp-mono">SKILL.md</span> <q class="tp-mono">Post findings with gh pr review</q></p>
              <p class="sm-hint" style="margin: 10px 0 0">1 claim dropped because its quote is not in the files. claude-haiku-5-5.</p>
            </sc-if>
          </section>
          <section class="step" aria-labelledby="ur-t"><div class="tp-row" style="justify-content: space-between"><h2 id="ur-t" style="margin: 0">Test old vs new with AI</h2><span class="ai-src">Your AI service</span></div>
            <p class="tp-p" style="margin: 6px 0 10px">Runs the same requests with each version as instructions. Repeats show whether a difference holds up.</p>
            <sc-if value="{{{{ cOffer }}}}" hint-placeholder-val="{{{{ true }}}}"><div class="tp-row"><span class="sm-hint">Uses code-review’s 6 test cases, 3 times each · 36 calls to claude-haiku-5-5.</span><button type="button" class="sm-btn" onClick="{{{{ cRun }}}}">Run the comparison</button></div></sc-if>
            <sc-if value="{{{{ cDone }}}}" hint-placeholder-val="{{{{ false }}}}">
              <p class="tp-row" style="gap: 10px; margin: 0"><span class="pill warn">Inconclusive</span>Proposed compared with current</p>
              <p class="sm-hint" style="margin: 6px 0 0">Proposed passed 89% and Current 83% of graded outputs. Difference +6 pts, 95% interval −11 to +22 pts, over 6 cases × 3 trials: the interval includes zero.</p>
              <p class="sm-hint" style="margin: 6px 0 0">With 6 cases, only a true difference of about 25 points or more would reliably show. More cases narrow this; more repeats help less.</p>
            </sc-if>
          </section>
          </sc-if>
          <div class="tp-row"><button type="button" class="sm-btn sm-btn--accent">Replace the Claude Code copy</button><button type="button" class="sm-btn">Cancel review</button><span class="sm-hint">A full copy of the folder as it is now is kept first.</span></div>
        </div>'''
    code = '''    v.aiOn = st !== 'AI off';
    const b = S.b || (st === 'explained' || st === 'compared' ? 'done' : st === 'explain · check' ? 'check' : 'offer');
    v.bOffer = b === 'offer'; v.bCheckOn = b === 'check'; v.bDone = b === 'done';
    v.bCheck = () => set({ b: 'check' }); v.bSend = () => set({ b: 'done' }); v.bCancel = () => set({ b: 'offer' });
    v.cDone = st === 'compared' || !!S.c; v.cOffer = !v.cDone; v.cRun = () => set({ c: true });'''
    return add(page(file='TA-44-Update-review-AI.dc.html', title='Update review · explain and test', tool='source-update', h1='Review the update to code-review',
                    lede='Every file that changes, the checks Jackfield ran, and two optional AI steps. Nothing is replaced until you press Replace.',
                    body=body, code=code, states=['review', 'explain · check', 'explained', 'compared', 'AI off'], default='compared', height=1500))


# ------------------------------------------------------------------ TA-45 skill copies
def copies():
    body = f'''        <div class="tp-stack">
          <section class="step" aria-labelledby="cp-h"><h2 id="cp-h">test-driven-development: Claude Code and OpenCode differ</h2>
            <div class="tp-grid2" style="margin-top: 8px">
              <div><p class="sm-cap" style="margin: 0 0 4px">{agm("Claude Code")} Claude Code · 22 Nov</p><pre class="tp-code"><div><span class="ln">9</span>## Steps</div><div class="del"><span class="ln">10</span>1. Write one small test.</div><div><span class="ln">11</span>2. Watch it fail.</div></pre></div>
              <div><p class="sm-cap" style="margin: 0 0 4px">{agm("OpenCode")} OpenCode · 12 Nov</p><pre class="tp-code"><div><span class="ln">9</span>## Steps</div><div class="add"><span class="ln">10</span>1. Write one small test for the next behavior. Run only that test.</div><div><span class="ln">11</span>2. Watch it fail.</div></pre></div>
            </div>
            <p class="sm-hint" style="margin: 8px 0 0">Preview covers SKILL.md text. Supporting files haven’t been compared here.</p>
            <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}">
            <div style="margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--line-subtle)">
              <sc-if value="{{{{ xOffer }}}}" hint-placeholder-val="{{{{ false }}}}"><div class="tp-row"><button type="button" class="sm-btn" onClick="{{{{ xCheck }}}}">Explain changes with AI</button><span class="sm-hint">Uses excerpts from the comparison above, up to 12,000 characters per copy.</span></div></sc-if>
              <sc-if value="{{{{ xCheckOn }}}}" hint-placeholder-val="{{{{ false }}}}"><p class="tp-p" style="margin: 0">Sends 2 excerpts, about 1,100 characters, to claude-haiku-5-5.</p><div class="tp-row" style="margin-top: 10px"><button type="button" class="sm-btn sm-btn--accent" onClick="{{{{ xSend }}}}">Explain changes</button><button type="button" class="sm-btn" onClick="{{{{ xCancel }}}}">Cancel</button></div></sc-if>
              <sc-if value="{{{{ xDone }}}}" hint-placeholder-val="{{{{ true }}}}"><p class="sm-cap" style="margin: 0 0 6px">Explained by your AI service</p>
                <p class="tp-p" style="margin: 0">OpenCode’s copy narrows step 1 to the next behavior and runs only the new test. <strong style="color: var(--ink)">OpenCode</strong> <q class="tp-mono">Run only that test.</q></p>
                <p class="sm-hint" style="margin: 8px 0 0">Review the underlying differences before syncing. claude-haiku-5-5</p></sc-if>
            </div>
            </sc-if>
            <div class="tp-row" style="margin-top: 16px"><button type="button" class="sm-btn sm-btn--accent">Use Claude Code’s version everywhere</button><button type="button" class="sm-btn">Use OpenCode’s version everywhere</button></div>
          </section>
        </div>'''
    code = '''    v.aiOn = st !== 'AI off';
    const x = S.x || (st === 'explained' ? 'done' : st === 'check' ? 'check' : 'offer');
    v.xOffer = x === 'offer'; v.xCheckOn = x === 'check'; v.xDone = x === 'done';
    v.xCheck = () => set({ x: 'check' }); v.xSend = () => set({ x: 'done' }); v.xCancel = () => set({ x: 'offer' });'''
    return add(page(file='TA-45-Skill-copies-AI.dc.html', title='Skill copies · explain the differences', tool='instances', h1='Compare two copies',
                    lede='Two copies of one skill that no longer match. Choose which version wins; AI can explain what differs first.',
                    body=body, code=code, states=['compare', 'check', 'explained', 'AI off'], default='explained', height=1000))


for f in (attention, settings, advanced, quality, where_look, add_agent, update_review, copies):
    f()
