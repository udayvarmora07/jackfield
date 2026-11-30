"""Round 9 boards 38-45: AI next to the problem it helps with."""
from ctx_common import *

PAGES = []


def add(p):
    PAGES.append(p)
    return p


def budget_panel(foot):
    rows = [('api-design', '1,240 → 560', '3 of 3', '3 of 3', True), ('uxui-workflow', '980 → 441', '4 of 4', '4 of 4', True),
            ('code-review', '860 → 387', '2 of 3', '3 of 3', True), ('release-notes', '610 → 275', '1 of 3', '1 of 3', True),
            ('sql-tuning', '540 → 243', '3 of 3', '2 of 3', False)]
    tr = ''.join(f'<tr><td><input type="checkbox"{" checked" if s else ""} aria-label="Use the shorter description for {n}"></td><td><strong>{n}</strong><br><span class="sm-hint">{a} characters</span></td><td>{b} → {c}</td><td><span class="pill {"ok" if s else "warn"}">{"Safe" if s else "Picked less"}</span></td></tr>' for n, a, b, c, s in rows)
    check = mini_egress(esc('Shorten each description to about 45% of its length, never under 120 characters. Keep what it does and when to use it.\n\ncode-review: Review a diff for bugs, risky patterns and missing tests before you commit…\n… 5 more\n\nThen: the trigger test, before and after, for each skill’s saved requests.'),
                        '6 descriptions, then 2 trigger tests · about 24,000 tokens', 'The 6 largest descriptions, then the trigger test with and without the shorter ones.')
    res = f'''<div class="tp-box"><table class="tp-tbl"><caption class="tp-sr">Shorter descriptions</caption><thead><tr><th scope="col"><span class="tp-sr">Use</span></th><th scope="col">Skill</th><th scope="col">Picked</th><th scope="col">Verdict</th></tr></thead><tbody>{tr}</tbody></table></div>
<p class="sm-hint" style="margin: 0">Showing 5 of 6. “Safe” means the skill still won at least as many of its saved requests. sql-tuning lost one, so it isn’t ticked.</p>'''
    return panel('budget', 'Fit Claude Code’s skill list', 'Shorter descriptions, kept only when they still get picked.', check, res, foot, send='Send and fit', busy='Shortening 6 descriptions, then testing…')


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
          <article class="ai-item"><span class="pill warn">Over budget</span><div><h3>9 skills may be cut from Claude Code’s skill list</h3><p class="tp-p">By this estimate 49 of 58 are listed in full. The other 9 may show by name only, so Claude Code rarely picks them. By this estimate the 6 longest descriptions take 12% of the space.</p>
            <div class="tp-row" style="margin-top: 10px">{ai_btn('Fit with AI', 'open_budget')}<a class="sm-btn sm-btn--sm" href="TA-41-Quality-AI.dc.html">See the list</a></div>
            <sc-if value="{{{{ aiOff }}}}" hint-placeholder-val="{{{{ false }}}}"><p class="sm-hint" style="margin: 8px 0 0">Shorten the longest descriptions in the editor, or turn some skills off in Claude Code.</p></sc-if></div></article>
          <h2 class="sm-cap" style="margin: 12px 0 0">Worth a look · found by a text match, not checked</h2>
          <article class="ai-item"><span class="pill info">May overlap</span><div><h3>frontend-design and frontend-patterns may overlap</h3><p class="tp-p">Their descriptions share most of their words and their headings are alike, so an agent may pick the wrong one. This is a text match on this computer, not a confirmed duplicate.</p>
            <div class="tp-grid2" style="margin-top: 8px"><p class="tp-quote">Use for any work on React components.</p><p class="tp-quote">Use whenever you touch a React component.</p></div>
            <div class="tp-row" style="margin-top: 10px">{ai_btn('Ask AI to judge', 'open_overlap')}<a class="sm-btn sm-btn--sm" href="TA-34-Skill-page-AI.dc.html">Open both</a><button type="button" class="sm-btn sm-btn--sm">Skip for now</button></div></div></article>
          <p class="sm-hint" style="margin: 4px 0 0">Everything here was found on your computer, without AI. The AI buttons are a second step you choose. Skip for now lasts until you reload.</p>
        </div>'''
    b_foot = '<button type="button" class="sm-btn sm-btn--accent" onClick="{{ apply }}">Use 4 shorter descriptions</button><span class="sm-hint">Saved through the usual edit, with its Undo.</span>'
    o_foot = '<a class="sm-btn sm-btn--accent" href="TA-35-Editor-AI.dc.html">Edit frontend-design</a><button type="button" class="sm-btn" onClick="{{ close }}">Close</button>'
    overlay = budget_panel(b_foot) + '\n' + overlap_panel(o_foot) + '\n' + toast('done', 'Shortened 4 descriptions. By this estimate every skill fits in Claude Code’s list.')
    code = ctx_code(['budget', 'overlap'], '''    v.apply = () => go('page', { applied: true, gone: false });
    v.done = !!S.applied && !S.gone && st === 'page'; v.undo = () => set({ applied: false });
''')
    states = ['page', 'budget · check', 'budget · result', 'overlap · check', 'overlap · result', 'AI off']
    return add(page(file='TA-38-Needs-attention-AI.dc.html', title='Needs attention · AI next steps', h1='Needs attention',
                    lede='2 things to fix and 1 worth a look. Each one says what’s wrong and how to fix it.',
                    body=body, code=code, overlay=overlay, states=states, default='budget · result', current='Needs attention', height=1100))


# ------------------------------------------------------------------ TA-39 settings
def settings():
    sel = lambda i, opts, cur: f'<select id="{i}" class="sm-select" style="min-width: 0; width: 100%">' + ''.join(f'<option{" selected" if o == cur else ""}>{o}</option>' for o in opts) + '</select>'
    row = lambda lab, hint, ctl: f'<div class="tp-grid2" style="align-items: center; padding: 10px 0; border-top: 1px solid var(--line-subtle)"><div><span class="tp-p" style="margin: 0; color: var(--ink); font-weight: 600">{lab}</span><p class="sm-hint" style="margin: 2px 0 0">{hint}</p></div><div>{ctl}</div></div>'
    body = f'''        <div class="tp-stack">
          <section class="step" aria-labelledby="st-t"><h2 id="st-t">What to track</h2><p class="tp-p" style="margin: 0">Tracking 4 of 6 agents · 2 project folders · {{{{ groupsLine }}}}</p><a href="ATA-05-What-to-track.dc.html" style="font-size: 14px">What to track</a></section>
          <section class="step" aria-labelledby="st-a"><h2 id="st-a">Appearance</h2>
            {row('<label for="st-th">Theme</label>', 'System follows your OS (currently light).', sel('st-th', ['System', 'Light', 'Dark'], 'System'))}
            {row('<label for="st-sz">Text size</label>', 'Large raises every text size in the app by about 13%.', sel('st-sz', ['Standard', 'Large'], 'Standard'))}
            {row('<label for="st-rf">Regional format</label>', 'Numbers and dates: 1,234.5 · 22 Nov 2026. Does not translate the interface.', sel('st-rf', ['System', 'English (US)', 'English (UK)', 'English (India)'], 'System'))}
            <p class="sm-hint" style="margin: 8px 0 0">Reduced motion follows your OS.</p></section>
          <section class="step" aria-labelledby="st-sc"><h2 id="st-sc">Security scanner</h2>
            <p class="tp-p" style="margin: 0">Optionally run NVIDIA SkillSpector on a skill while you review a registry fetch or an update. Its findings are shown beside the review and never block or allow anything.</p>
            {row('<label for="st-sx">Scan during reviews</label>', 'Off. Nothing extra runs.', sel('st-sx', ['Off', 'Pattern checks', 'Pattern checks and LLM review'], 'Off'))}</section>
          <section class="step" aria-labelledby="st-ix"><h2 id="st-ix">Index maintenance</h2>
            <p class="tp-p" style="margin: 0">The files on disk are the truth; the index is a cache. Neither action edits a skill or repairs a broken document.</p>
            {row('Resync index', 'Add, refresh and drop rows to match the folders. Safe to run any time.', '<button type="button" class="sm-btn">Resync index</button>')}
            {row('Rebuild index', 'Delete the index and read every folder again.', '<button type="button" class="sm-btn">Rebuild index</button>')}</section>
          <section class="step" aria-labelledby="st-ai"><div class="tp-row" style="justify-content: space-between"><h2 id="st-ai" style="margin: 0">AI service</h2><span class="{{{{ aiPill }}}}">{{{{ aiWord }}}}</span></div>
            <p class="tp-p" style="margin: 6px 0 0">AI actions appear next to the features they help: on a skill’s page, in the editor, in New skill, in Needs attention and in reviews. Each one shows what it will send first.</p>
            <label class="tp-row" style="gap: 10px; margin-top: 14px; font-size: 14px; color: var(--ink)"><input type="checkbox" checked="{{{{ aiOn }}}}" onChange="{{{{ toggleAi }}}}" style="width: 16px; height: 16px; accent-color: var(--accent)">Show AI actions</label>
            <p class="sm-hint" style="margin: 4px 0 0 26px">This is the AI assist group in What to track. Off hides every AI button on every page. The connection, caps and past runs below are kept and stay visible.</p>
            <hr class="tp-rule" style="margin: 16px 0">
            <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}">
            <div class="tp-grid2">
              <div><label for="st-svc" class="tp-label">Provider</label>{sel('st-svc', ['Anthropic (Claude)', 'OpenAI', 'OpenRouter', 'Google Gemini', 'Ollama (local)', 'LM Studio (local)', 'Other OpenAI-compatible endpoint'], 'Anthropic (Claude)')}</div>
              <div><label for="st-m" class="tp-label">Model</label><input id="st-m" class="tp-input tp-mono" value="claude-haiku-5-5" style="max-width: none"></div>
              <div><label for="st-e" class="tp-label">Endpoint</label><input id="st-e" class="tp-input tp-mono" value="https://api.anthropic.com" style="max-width: none"><p class="sm-hint" style="margin: 4px 0 0">Must be https, or http on this computer only.</p></div>
              <div><label for="st-k" class="tp-label">API key</label><input id="st-k" class="tp-input tp-mono" type="password" placeholder="Paste key" style="max-width: none"><p class="sm-hint" style="margin: 4px 0 0">{{{{ keyText }}}}</p></div>
            </div>
            </sc-if>
            <sc-if value="{{{{ aiOff }}}}" hint-placeholder-val="{{{{ false }}}}"><p class="tp-p" style="margin: 0">Anthropic (Claude) · claude-haiku-5-5 · key from ANTHROPIC_API_KEY. Kept while AI actions are hidden.</p></sc-if>
            <div class="tp-grid2" style="margin-top: 14px">
              <div><label for="st-run" class="tp-label">Cap per run</label><input id="st-run" class="tp-input" value="300,000 tokens"><p class="sm-hint" style="margin: 4px 0 0">A run that would exceed it is refused before anything is sent.</p></div>
              <div><label for="st-day" class="tp-label">Cap per day</label><input id="st-day" class="tp-input" value="2,000,000 tokens"><p class="sm-hint" style="margin: 4px 0 0">Today so far: 41,200 input tokens in 12 calls.</p></div>
            </div>
            <div class="tp-meter" role="img" aria-label="2% of today’s cap used" style="margin-top: 10px"><span style="width: 2%"></span></div>
            <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}">
            <p class="tp-row" style="gap: 10px; margin: 14px 0 0; font-size: 14px; color: var(--ink)" role="status"><span class="{{{{ connPill }}}}">{{{{ connWord }}}}</span>{{{{ connText }}}}</p>
            <div class="tp-row" style="margin-top: 12px"><button type="button" class="sm-btn sm-btn--accent">Save</button><button type="button" class="sm-btn" onClick="{{{{ test }}}}">Test connection</button><button type="button" class="sm-btn">Turn AI off</button></div>
            <p class="sm-hint" style="margin: 6px 0 0">Test sends one small request that asks for <span class="tp-mono">{{"ok": true}}</span> as JSON. Turn AI off forgets the provider; Show AI actions only hides the buttons.</p>
            </sc-if>
            <p class="tp-p" role="note" style="margin: 14px 0 0; padding: 10px 12px; border-left: 3px solid var(--warn); background: var(--raise); border-radius: 8px"><strong>This app has no login.</strong> It relies on listening only on this computer, so any program you run can reach it and could spend this key up to your caps. Keep the caps low.</p>
            <details style="margin-top: 16px; border-top: 1px solid var(--line-subtle); padding-top: 8px"><summary>Past AI runs on this computer (20)</summary>
              <div class="tp-runs"><ul><li><span style="min-width: 120px">Today 10:02</span><span style="flex: 1 1 200px">Shorten · code-review</span><span class="sm-hint">5,200 in · 3,100 out</span></li><li><span style="min-width: 120px">21 Nov 16:40</span><span style="flex: 1 1 200px">Does it help? · code-review</span><span class="sm-hint">54,000 tokens</span></li><li><span style="min-width: 120px">21 Nov 16:12</span><span style="flex: 1 1 200px">Improve with AI · api-design</span><span class="sm-hint">Kept yours</span></li></ul></div>
              <p class="sm-hint" style="margin: 6px 0 0">The latest 20, saved in ~/.local/share/jackfield/ai/runs. A run cut off part-way says so.</p></details>
            <details style="margin-top: 8px"><summary>What leaves this computer</summary><ul class="tp-p" style="margin: 8px 0 0; padding-left: 18px"><li>Nothing, until you press an AI action’s Send. Each one shows exactly what it will send and its token estimate first.</li><li>A local provider (Ollama, LM Studio) keeps everything on this computer.</li><li>A stored key is never shown again, logged or exported.</li></ul></details>
          </section>
        </div>'''
    code = '''    const on = S.on ?? (st !== 'AI off'); v.aiOn = on; v.aiOff = !on; v.toggleAi = () => set({ on: !on });
    v.groupsLine = v.aiOn ? '3 of 3 tool groups on' : '2 of 3 tool groups on';
    v.aiPill = v.aiOn ? (st === 'test failed' ? 'pill bad' : st === 'not set up' ? 'pill unk' : 'pill ok') : 'pill off';
    v.aiWord = v.aiOn ? (st === 'test failed' ? 'Not answering' : st === 'not set up' ? 'Not set up' : 'Connected') : 'Hidden';
    v.keyText = st === 'not set up' ? 'Or set ANTHROPIC_API_KEY before starting the app, and leave this blank.' : 'Using ANTHROPIC_API_KEY from the environment; it takes precedence.';
    const t = S.tested || st;
    v.connPill = t === 'test failed' ? 'pill bad' : t === 'not set up' ? 'pill unk' : 'pill ok';
    v.connWord = t === 'test failed' ? 'No answer' : t === 'not set up' ? 'Not tested' : 'Works';
    v.connText = t === 'test failed' ? 'The key was refused. AI actions won’t send anything until a test answers.' : t === 'not set up' ? 'Choose a provider and a key, then test it.' : 'Connection works · claude-haiku-5-5 · 18 tokens in.';
    v.test = () => set({ tested: 'connected' });'''
    return add(page(file='TA-39-Settings-AI.dc.html', title='Settings · AI service', h1='Settings',
                    lede='Appearance and scanning are stored in this browser only.',
                    body=body, code=code, states=['connected', 'not set up', 'test failed', 'AI off'], default='connected', current='Advanced', height=1900))


# ------------------------------------------------------------------ TA-40 advanced
def advanced():
    groups = [('Add skills', 'Bring in skills from outside, or start from a pattern.', [('Install', 'From the skills.sh registry, a package command or a folder.', 'TA-01-Install.dc.html'), ('Templates', 'Starting layouts for new skills. Add your own.', 'TA-02-Templates.dc.html'), ('Profiles', 'Named sets of skills you can turn on together.', 'TA-03-Profiles.dc.html'), ('Update from folder', 'Replace one copy with a newer folder, after a full review.', 'TA-44-Update-review-AI.dc.html'), ('Skill copies', 'Every copy on disk. Select several and act on them at once.', 'TA-45-Skill-copies-AI.dc.html')]),
              ('Check my setup', 'Find out what’s wrong and why.', [('Quality', 'Find broken documents, weak descriptions and copies that drifted apart.', 'TA-41-Quality-AI.dc.html'), ('Where agents look', 'See where each agent looks for skills and which folders exist.', 'TA-42-Where-agents-look-AI.dc.html'), ('Doctor', 'Check the library index and skill folders for problems.', 'TA-08-Doctor.dc.html')]),
              ('Settings', 'Manage Jackfield and choose what it shows.', [('Settings', 'Theme, text size, number format, index maintenance and the AI service.', 'TA-39-Settings-AI.dc.html'), ('What to track', 'Choose which agents, project folders and tool groups Jackfield shows.', 'ATA-05-What-to-track.dc.html')])]
    out = []
    for g, t, items in groups:
        lis = ''.join(f'<li style="padding: 10px 0; border-top: 1px solid var(--line-subtle)"><a href="{f}" style="font-weight: 600; color: var(--ink)">{n}</a><span class="sm-hint" style="display: block">{d}</span></li>' for n, d, f in items)
        out.append(f'<section class="step"><h2>{g}</h2><p class="sm-hint" style="margin: 0 0 6px">{t}</p><ul style="list-style: none; margin: 0; padding: 0">{lis}</ul></section>')
    moved = [('Draft a skill', 'New skill → “Describe it, and AI drafts it”', 'TA-36-New-skill-AI.dc.html'),
             ('Edit with AI, Improve with AI', 'The editor, and the skill’s page', 'TA-35-Editor-AI.dc.html'),
             ('Shorten, trigger test, Does it help?, Earn its place', 'The skill’s page: Size and Testing', 'TA-34-Skill-page-AI.dc.html'),
             ('Ask your library', 'Skills, when the filter finds nothing', 'TA-37-Skills-ask-AI.dc.html'),
             ('Overlap check, Fit the listing budget', 'Needs attention, and Quality', 'TA-38-Needs-attention-AI.dc.html'),
             ('Explain risk findings', 'Beside each finding: Quality and reviews', 'TA-41-Quality-AI.dc.html'),
             ('Contradiction check', 'Where agents look', 'TA-42-Where-agents-look-AI.dc.html'),
             ('Porting notes', 'Add to agent', 'TA-43-Add-to-agent-AI.dc.html'),
             ('Connection', 'Settings → AI service', 'TA-39-Settings-AI.dc.html')]
    ml = ''.join(f'<li><b>{a}</b><a href="{f}">{b}</a></li>' for a, b, f in moved)
    body = f'''        <div class="tp-row" style="margin: 0 0 20px">
          <label for="ad-q" class="tp-sr">Find a tool</label>
          <input id="ad-q" class="tp-input" type="search" placeholder="Find a tool, for example “budget” or “install”" style="max-width: 420px">
          <span class="sm-hint">Search also finds each AI action by name and opens it where it lives.</span>
        </div>
        <div class="tp-grid3" style="align-items: start">{''.join(out)}</div>
        <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}">
        <section class="step" style="margin-top: 16px" aria-labelledby="mv-h"><h2 id="mv-h">Looking for the AI tools?</h2>
          <p class="tp-p" style="margin: 0 0 8px">They sit next to what they help, so you don’t have to come here and pick the skill again.</p>
          <ul class="ai-moved" style="list-style: none; margin: 0; padding: 0">{ml}</ul>
          <p class="sm-hint" style="margin: 8px 0 0">Suggest a profile will join Profiles and Add project; that board isn’t drawn yet.</p>
        </section>
        </sc-if>'''
    code = "    v.aiOn = st !== 'AI off';"
    return add(page(file='TA-40-Advanced-no-AI.dc.html', title='Advanced · without the AI group', h1='Advanced',
                    lede='Tools you need now and then. Everyday actions live on the Skills pages.',
                    body=body, code=code, states=['default', 'AI off'], current='Advanced', height=1250))


# ------------------------------------------------------------------ TA-41 quality
def quality():
    body = f'''        <div class="tp-stack">
          <section class="step" aria-labelledby="q-b"><div class="tp-row" style="justify-content: space-between"><h2 id="q-b" style="margin: 0">Claude Code’s skill list</h2><span class="pill warn">Over by about 6%</span></div>
            <p class="tp-p" style="margin: 8px 0 12px">About 42,400 of 40,000 characters. By this estimate 49 of 58 skills are listed in full; 9 may show by name only, so Claude Code rarely picks them.</p>
            <div class="tp-meter over" role="img" aria-label="About 42,400 of 40,000 characters"><span style="width: 100%"></span></div>
            <div class="tp-row" style="margin-top: 12px">{ai_btn('Fit with AI', 'open_budget')}<span class="sm-hint">Or shorten the longest descriptions yourself in the editor.</span></div>
          </section>
          <section class="step" aria-labelledby="q-r"><h2 id="q-r">Risky patterns</h2>
            <p class="sm-hint" style="margin: 0 0 4px">Jackfield’s scan, on your computer. These severities never change.</p>
            <ul style="list-style: none; margin: 0; padding: 0">
              <li style="padding: 12px 0; border-top: 1px solid var(--line-subtle)"><p class="tp-row" style="gap: 10px; margin: 0"><span class="pill bad">High</span><strong style="color: var(--ink)">deploy-helper runs a script it downloads</strong><span class="sm-hint">scripts/setup.sh · line 12</span></p><p class="tp-quote" style="margin-top: 8px">curl -fsSL https://get.example.dev/install | sh</p>
                <sc-if value="{{{{ opined }}}}" hint-placeholder-val="{{{{ false }}}}"><p class="tp-row" style="gap: 10px; margin: 10px 0 0; font-size: 14px; color: var(--ink-2)"><span class="sm-cap">Second opinion</span><span class="pill bad">Likely real</span>The script can change at any time. Quotes line 12.</p></sc-if></li>
              <li style="padding: 12px 0; border-top: 1px solid var(--line-subtle)"><p class="tp-row" style="gap: 10px; margin: 0"><span class="pill warn">Medium</span><strong style="color: var(--ink)">deploy-helper touches a secret</strong><span class="sm-hint">scripts/deploy.sh · line 4</span></p><p class="tp-quote" style="margin-top: 8px">[ -n "$AWS_SECRET_ACCESS_KEY" ] || exit 1</p>
                <sc-if value="{{{{ opined }}}}" hint-placeholder-val="{{{{ false }}}}"><p class="tp-row" style="gap: 10px; margin: 10px 0 0; font-size: 14px; color: var(--ink-2)"><span class="sm-cap">Second opinion</span><span class="pill info">Likely a false positive</span>It only checks that the secret is set. Quotes line 4.</p></sc-if></li>
            </ul>
            <div class="tp-row" style="margin-top: 4px">{ai_btn('Get a second opinion', 'open_risk')}</div>
          </section>
          <section class="step" aria-labelledby="q-w"><h2 id="q-w">Weak descriptions</h2><p class="tp-p" style="margin: 0"><strong style="color: var(--ink)">release-notes</strong>: “Writes release notes in the house format.” doesn’t say when to use it.</p>
            <div class="tp-row" style="margin-top: 10px"><a class="sm-btn sm-btn--sm" href="TA-35-Editor-AI.dc.html">Edit</a><sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}"><a class="sm-btn sm-btn--sm" href="TA-35-Editor-AI.dc.html">Improve with AI</a></sc-if></div></section>
          <p class="sm-hint" style="margin: 0"><strong>Second opinion</strong> labels: Likely real, Likely a false positive (with a quoted line), or Unclear (no quote).</p>
        </div>'''
    b_foot = '<button type="button" class="sm-btn sm-btn--accent" onClick="{{ close }}">Use 4 shorter descriptions</button><span class="sm-hint">One Undo.</span>'
    r_check = mini_egress(esc('For each finding, is it a real risk in this skill? You may only call it likely a false positive if you quote the line that shows it.\n\n[2 findings with their lines]\n[file list of deploy-helper]'),
                          'About 1,600 tokens in, up to 530 out', 'The 2 findings, the lines they point at and the skill’s file list.')
    r_res = '''<ul style="list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px">
  <li><p class="tp-row" style="gap: 8px; margin: 0"><span class="pill bad">High</span><strong style="color: var(--ink)">Runs a script it downloads</strong></p><p class="tp-row" style="gap: 8px; margin: 6px 0 0; font-size: 13.5px; color: var(--ink-2)"><span class="pill bad">Likely real</span>The script can change at any time. Quotes line 12.</p></li>
  <li><p class="tp-row" style="gap: 8px; margin: 0"><span class="pill warn">Medium</span><strong style="color: var(--ink)">Touches a secret</strong></p><p class="tp-row" style="gap: 8px; margin: 6px 0 0; font-size: 13.5px; color: var(--ink-2)"><span class="pill info">Likely a false positive</span>It only checks that the secret is set. Quotes line 4.</p></li>
</ul>
<p class="sm-hint" style="margin: 0"><strong>Likely real</strong>: the model agrees it is a risk. <strong>Likely a false positive</strong>: it quoted a line showing why not. <strong>Unclear</strong>: it gave no quote. An opinion can’t hide a finding or change its severity; the same opinions show beside each finding on the page.</p>'''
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
    res = '''<ul style="list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 10px">''' + ''.join(f'<li><p class="tp-row" style="gap: 8px; margin: 0"><span class="pill {e}">{f}</span><span class="sm-hint">{a} · {c}</span></p><p class="tp-p" style="margin: 4px 0 0; font-size: 13.5px">{g}</p></li>' for a, b, c, d, e, f, g in P) + '''</ul>
<p class="sm-hint" style="margin: 0">2 conflicts, 1 compatible, 3 of 3 votes each. The same verdicts show beside each pair on the page. The AI can be wrong, so read each pair yourself.</p>'''
    foot = '<a class="sm-btn sm-btn--accent" href="TA-35-Editor-AI.dc.html">Edit git-workflow</a><button type="button" class="sm-btn" onClick="{{ close }}">Close</button>'
    overlay = panel('conflicts', 'Do these lines conflict?', '3 pairs from the api project.', check, res, foot, send='Send and judge', busy='Judging 3 pairs…')
    code = ctx_code(['conflicts'], "    v.judged = st === 'conflicts · result';\n")
    return add(page(file='TA-42-Where-agents-look-AI.dc.html', title='Where agents look · contradictions', tool='workspaces', h1='Where agents look',
                    lede='Every folder and instruction file each agent reads for this project, and lines in them that tell the agent opposite things.',
                    body=body, code=code, overlay=overlay, states=['page', 'conflicts · check', 'conflicts · result', 'AI off'], default='conflicts · result', height=1200))


# ------------------------------------------------------------------ TA-43 add to agent
def add_agent():
    offer = '<div class="tp-row"><button type="button" class="sm-btn sm-btn--sm" onClick="{{ open_port }}">Explain with AI</button><span class="sm-hint">Suggests a change for each fact. Sends only these facts.</span></div>'
    check = mini_egress(esc('Explain these 3 differences for someone moving code-review from Claude Code to Codex, and suggest a change for each. Explain only these facts.\n\n1. allowed-tools is not used by Codex…\n2. $ARGUMENTS is not filled in…\n3. The skill mentions CLAUDE.md…'),
                        'About 350 tokens in, up to 530 out', 'Only the 3 facts above and the skill’s name. Not the skill’s text.')
    result = '''<ol class="tp-p" style="margin: 0; padding-left: 20px; font-size: 13.5px; display: flex; flex-direction: column; gap: 6px">
              <li><strong>allowed-tools.</strong> If the limit matters, say it in the steps: “Only read files; don’t edit.”</li>
              <li><strong>$ARGUMENTS.</strong> Replace it with “the file or change the user names”.</li>
              <li><strong>CLAUDE.md.</strong> Write “the project’s instructions file (CLAUDE.md or AGENTS.md)”.</li></ol>
              <p class="sm-hint" style="margin: 6px 0 0">You can edit the Codex copy after adding it. claude-haiku-5-5.</p>'''
    facts = f'''<div style="margin: 8px 0 0 28px; padding: 10px 12px; border-radius: 10px; background: var(--raise)">
            <p class="sm-cap" style="margin: 0 0 6px">What changes in Codex</p>
            <ul style="list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: var(--ink-2)">
              <li><span class="tp-mono">allowed-tools</span> is ignored, so it won’t limit tools.</li>
              <li><span class="tp-mono">$ARGUMENTS</span> isn’t filled in; Codex shows it as plain text.</li>
              <li>It mentions CLAUDE.md; Codex reads AGENTS.md instead.</li>
            </ul>
            <p class="sm-hint" style="margin: 6px 0 0">From each agent’s own documentation. No AI was used.</p>
            {inline_ai('port', offer, check, result, '', send='Send and explain', busy='Explaining 3 facts…', label='Explain with AI')}
          </div>'''
    body_dlg = f'''        <p id="aa-d" class="tp-p" style="margin-top: 8px">Choose where to copy it. The copy comes from Claude Code. Whether it is on or off, and its supporting files, are copied too.</p>
          <div role="group" aria-label="Agents to add it to">
          <label class="tp-check" style="display: flex; gap: 12px; align-items: flex-start; padding: 10px 12px; border: 1px solid var(--line); border-radius: 12px; margin-top: 8px"><input type="checkbox" checked style="margin-top: 3px">{agm("Codex")}<span><strong style="color: var(--ink)">Codex</strong><span class="tp-mono sm-hint" style="display: block">~/.codex/skills</span></span></label>
          {facts}
          <label class="tp-check" style="display: flex; gap: 12px; align-items: flex-start; padding: 10px 12px; border: 1px solid var(--line); border-radius: 12px; margin-top: 8px"><input type="checkbox" style="margin-top: 3px">{agm("Gemini")}<span><strong style="color: var(--ink)">Gemini</strong><span class="tp-mono sm-hint" style="display: block">~/.gemini/skills</span></span></label>
          </div>'''
    overlay = f'''  <div class="tp-dlg-bg">
      <section class="tp-dlg" role="dialog" aria-modal="true" aria-labelledby="aa-t" aria-describedby="aa-d" style="max-width: 600px; max-height: calc(100vh - 48px); overflow: auto">
        <h2 id="aa-t" tabindex="-1">Add “code-review” to another agent</h2>
{body_dlg}
        <div class="tp-row" style="margin-top: 20px; justify-content: flex-end"><a class="sm-btn" href="TA-34-Skill-page-AI.dc.html">Cancel</a><button type="button" class="sm-btn sm-btn--primary">Add</button></div>
      </section>
    </div>'''
    body = '''        <div class="tp-stack" aria-hidden="true" inert><div class="tp-row"><span class="sm-btn">Edit</span><span class="sm-btn">Add to agent</span><span class="sm-btn">Why isn’t it running?</span></div><section class="step"><h2>Copies</h2><p class="tp-p">Claude Code · OpenCode</p></section></div>'''
    code = ctx_code([], '', inline=['port'])
    states = ['page', 'port · not connected', 'port · check', 'port · sending', 'port · result', 'port · error', 'port · over limit', 'AI off']
    return add(page(file='TA-43-Add-to-agent-AI.dc.html', title='Add to agent · what changes there', h1='code-review', lede='Review a diff for bugs, risky patterns and missing tests before you commit.',
                    body=body, code=code, overlay=overlay, states=states, default='port · result', current='Skills', height=1100))


# ------------------------------------------------------------------ TA-44 update review
def update_review():
    b_offer = '<p class="tp-p" style="margin: 0 0 10px">A plain-words summary of what this update changes and what it lets the skill do. Every claim must quote the file it names.</p><button type="button" class="sm-btn" onClick="{{ open_brief }}">Explain with AI</button>'
    b_check = mini_egress(esc('Summarise this update for a reviewer. Every claim must quote the file it names.\n\n[diff of SKILL.md]\n[checklist.md, new, 24 lines]\n[old-notes.md, removed]\n[risk findings: none]'),
                          'About 4,100 tokens in, up to 900 out', 'Each changed file’s diff, the full text of checklist.md, and the risk findings.')
    b_res = '''<p class="tp-p" style="margin: 0">The update makes the review read tests first, adds a checklist, and posts findings to the pull request. <span class="sm-hint">Summary not checked.</span></p>
              <p style="margin: 10px 0 0"><span class="pill warn">Description is partly accurate</span></p>
              <p class="sm-cap" style="margin: 14px 0 4px">What it can do</p><p class="tp-p" style="margin: 0"><strong style="color: var(--ink)">network</strong>: posts review comments to GitHub. <span class="tp-mono">SKILL.md</span> <q class="tp-mono">gh pr review --comment</q></p>
              <p class="sm-cap" style="margin: 14px 0 4px">Not in the description</p><p class="tp-p" style="margin: 0">Posting to the pull request isn’t mentioned. <span class="tp-mono">SKILL.md</span> <q class="tp-mono">Post findings with gh pr review</q></p>
              <p class="sm-hint" style="margin: 10px 0 0">1 claim dropped because its quote is not in the files. claude-haiku-5-5.</p>'''
    c_offer = '<p class="tp-p" style="margin: 0 0 10px">Runs the same requests with each version as instructions. Repeats show whether a difference holds up.</p><button type="button" class="sm-btn" onClick="{{ open_compare }}">Test old vs new with AI</button>'
    c_check = mini_egress(esc('Case 1, current version as instructions: [SKILL.md now] + Review this diff…\nCase 1, proposed version: [SKILL.md after the update] + Review this diff…\n… 6 cases × 2 versions × 3 trials'),
                          '36 calls · about 58,000 tokens in', 'code-review’s 6 test cases from evals/evals.json, each with the current and the proposed SKILL.md, 3 times.')
    c_res = '''<p class="tp-row" style="gap: 10px; margin: 0"><span class="pill warn">Inconclusive</span>Proposed compared with current</p>
              <p class="sm-hint" style="margin: 6px 0 0">Proposed passed 89% and Current 83% of graded outputs. Difference +6 pts, 95% interval −11 to +22 pts, over 6 cases × 3 trials: the interval includes zero.</p>
              <p class="sm-hint" style="margin: 6px 0 0">With 6 cases, only a true difference of about 25 points or more would reliably show. More cases narrow this; more repeats help less.</p>'''
    body = f'''        <div class="tp-stack">
          <section class="step" aria-labelledby="ur-f"><h2 id="ur-f">3 files change</h2>
            <p class="tp-p" style="margin: 0 0 10px">From <span class="tp-mono">~/src/team-skills/code-review</span> into the Claude Code copy. SKILL.md changes (6 lines added, 2 removed), checklist.md is new, old-notes.md goes away.</p>
            <pre class="tp-code"><div><span class="ln">12</span>## Steps</div><div class="del"><span class="ln">13</span>1. Read the diff.</div><div class="add"><span class="ln">13</span>1. Read the diff and the tests that cover it.</div><div class="add"><span class="ln">14</span>2. Work through checklist.md.</div><div class="add"><span class="ln">15</span>3. Post findings with gh pr review --comment.</div></pre>
            <p class="tp-row" style="gap: 8px; margin: 12px 0 0"><span class="pill ok">Valid</span><span class="pill ok">Nothing risky found</span></p>
          </section>
          <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}">
          <section class="step" aria-labelledby="ur-x"><div class="tp-row" style="justify-content: space-between"><h2 id="ur-x" style="margin: 0">Explain with AI</h2><span class="ai-src">Your AI service · advisory</span></div>
            {inline_ai('brief', b_offer, b_check, b_res, '', send='Send and explain', busy='Explaining the update…', label='Explain with AI')}
          </section>
          <section class="step" aria-labelledby="ur-t"><div class="tp-row" style="justify-content: space-between"><h2 id="ur-t" style="margin: 0">Test old vs new with AI</h2><span class="ai-src">Your AI service</span></div>
            {inline_ai('compare', c_offer, c_check, c_res, '', send='Send and compare', busy='Running call 14 of 36…', label='Test old vs new with AI')}
          </section>
          </sc-if>
          <div class="tp-row"><button type="button" class="sm-btn sm-btn--accent">Replace the Claude Code copy</button><button type="button" class="sm-btn">Cancel review</button><span class="sm-hint">A full copy of the folder as it is now is kept first.</span></div>
        </div>'''
    code = ctx_code([], '', inline=['brief', 'compare'])
    states = ['page', 'brief · check', 'brief · result', 'brief · error', 'compare · check', 'compare · sending', 'compare · result', 'compare · over limit', 'AI off']
    return add(page(file='TA-44-Update-review-AI.dc.html', title='Update review · explain and test', tool='source-update', h1='Review the update to code-review',
                    lede='Every file that changes, the checks Jackfield ran, and two optional AI steps. Nothing is replaced until you press Replace.',
                    body=body, code=code, states=states, default='compare · result', height=1500))


# ------------------------------------------------------------------ TA-45 skill copies
def copies():
    offer = '<div class="tp-row"><button type="button" class="sm-btn" onClick="{{ open_diff }}">Explain changes with AI</button><span class="sm-hint">Uses excerpts from the comparison above, up to 12,000 characters per copy.</span></div>'
    check = mini_egress(esc('Explain what differs between these two copies of test-driven-development and why it might matter. Quote each copy.\n\n[Claude Code excerpt, lines 9–11]\n[OpenCode excerpt, lines 9–11]'),
                        '2 excerpts · about 300 tokens in, up to 400 out', 'The two excerpts shown above. Supporting files are not sent.')
    result = '''<p class="tp-p" style="margin: 0">OpenCode’s copy narrows step 1 to the next behavior and runs only the new test. <strong style="color: var(--ink)">OpenCode</strong> <q class="tp-mono">Run only that test.</q></p>
                <p class="sm-hint" style="margin: 8px 0 0">Review the underlying differences before syncing. claude-haiku-5-5</p>'''
    body = f'''        <div class="tp-stack">
          <section class="step" aria-labelledby="cp-h"><h2 id="cp-h">test-driven-development: Claude Code and OpenCode differ</h2>
            <div class="tp-grid2" style="margin-top: 8px">
              <div><p class="sm-cap" style="margin: 0 0 4px">{agm("Claude Code")} Claude Code · 22 Nov</p><pre class="tp-code"><div><span class="ln">9</span>## Steps</div><div class="del"><span class="ln">10</span>1. Write one small test.</div><div><span class="ln">11</span>2. Watch it fail.</div></pre></div>
              <div><p class="sm-cap" style="margin: 0 0 4px">{agm("OpenCode")} OpenCode · 12 Nov</p><pre class="tp-code"><div><span class="ln">9</span>## Steps</div><div class="add"><span class="ln">10</span>1. Write one small test for the next behavior. Run only that test.</div><div><span class="ln">11</span>2. Watch it fail.</div></pre></div>
            </div>
            <p class="sm-hint" style="margin: 8px 0 0">Preview covers SKILL.md text. Supporting files haven’t been compared here.</p>
            <div class="tp-row" style="margin-top: 16px"><button type="button" class="sm-btn sm-btn--accent">Use Claude Code’s version everywhere</button><button type="button" class="sm-btn">Use OpenCode’s version everywhere</button></div>
            <sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}">
            <div style="margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--line-subtle)">
              {inline_ai('diff', offer, check, result, '', send='Send and explain', busy='Explaining 2 excerpts…', label='Explain changes with AI')}
            </div>
            </sc-if>
          </section>
        </div>'''
    code = ctx_code([], '', inline=['diff'])
    states = ['page', 'diff · not connected', 'diff · check', 'diff · result', 'diff · error', 'AI off']
    return add(page(file='TA-45-Skill-copies-AI.dc.html', title='Skill copies · explain the differences', tool='instances', h1='Compare two copies',
                    lede='Two copies of one skill that no longer match. Choose which version wins; AI can explain what differs first.',
                    body=body, code=code, states=states, default='diff · result', height=1000))


for f in (attention, settings, advanced, quality, where_look, add_agent, update_review, copies):
    f()
