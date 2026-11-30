import json
from common import *

PAGES = []


def add(p):
    PAGES.append(p)
    return p


AI_STATES = ['ready', 'result', 'error']


def ai_code(send_label, extra=''):
    return f'''    v.isReady = st === 'ready'; v.isResult = st === 'result'; v.isError = st === 'error';
    v.resStyle = st === 'result' ? '' : 'opacity: .6';
    v.sendLabel = st === 'error' ? 'Try again' : '{send_label}';
    v.send = () => go('result', {{ gone: false }});
    v.dismiss = () => set({{ gone: true }});
''' + extra


def result_step(n, title, inner, sid, ready='The result shows here after you send. Nothing changes until you choose to use it.'):
    return step(n, title, f'''  <sc-if value="{{{{ isReady }}}}" hint-placeholder-val="{{{{ false }}}}"><p class="sm-hint" style="margin: 0">{ready}</p></sc-if>
  <sc-if value="{{{{ isError }}}}" hint-placeholder-val="{{{{ false }}}}"><p class="sm-hint" style="margin: 0">No result. Nothing was changed.</p></sc-if>
  <sc-if value="{{{{ isResult }}}}" hint-placeholder-val="{{{{ true }}}}">
{inner}
  </sc-if>''', sid, '{{ resStyle }}')


# ---------------------------------------------------------------- Connection
def connection():
    body = '''        <div class="tp-stack">
          <sc-if value="{{ statusFailed }}" hint-placeholder-val="{{ false }}">
            <div class="tp-verdict bad" role="alert"><div><h3>The test didn’t get an answer</h3><p class="tp-p">Anthropic said the key isn’t valid. Check the key below, then test again. AI assist tools won’t send anything until a test answers.</p></div></div>
          </sc-if>
''' + step('', 'Service', '''  <div class="tp-stack" style="gap: 14px; margin-top: 8px">
    <div><label for="c-svc" class="tp-label">AI service</label><select id="c-svc" class="sm-select" onChange="{{ onSvc }}"><sc-for list="{{ svcs }}" as="s" hint-placeholder-count="7"><option selected="{{ s.on }}">{{ s.name }}</option></sc-for></select></div>
    <div><label for="c-url" class="tp-label">Address</label><input id="c-url" class="tp-input tp-mono" value="{{ url }}"><p class="sm-hint" style="margin: 6px 0 0">{{ urlHint }}</p></div>
    <div><label for="c-model" class="tp-label">Model</label><input id="c-model" class="tp-input tp-mono" value="{{ model }}">
      <sc-if value="{{ hasSuggest }}" hint-placeholder-val="{{ true }}"><div class="tp-row" style="gap: 6px; margin-top: 8px"><span class="sm-hint">Suggested:</span><button type="button" class="tp-chip" aria-pressed="true">claude-haiku-5-5</button><button type="button" class="tp-chip" aria-pressed="false">claude-sonnet-5-5</button><button type="button" class="tp-chip" aria-pressed="false">claude-opus-5-5</button></div></sc-if>
    </div>
    <sc-if value="{{ needsKey }}" hint-placeholder-val="{{ true }}">
      <div><span class="tp-label">Key</span>
        <p class="tp-p" style="margin: 0 0 8px">{{ keyText }}</p>
        <label for="c-key" class="tp-sr">Paste a key</label><input id="c-key" class="tp-input tp-mono" type="password" placeholder="Paste a key to save it in Jackfield instead">
        <p class="sm-hint" style="margin: 6px 0 0">A saved key stays in Jackfield’s settings file on this computer and is never shown again. Changing the service or the address forgets it.</p>
      </div>
    </sc-if>
    <sc-if value="{{ isLocal }}" hint-placeholder-val="{{ false }}"><p class="tp-p" style="margin: 0">No key needed. This service runs on your computer, so nothing leaves it.</p></sc-if>
  </div>''', 'c-1') + '\n' + step('', 'Spending limits', '''  <p class="sm-hint" style="margin: 0 0 12px">Every tool shows its size before it sends. These stop any run or day from going past what you set.</p>
  <div class="tp-grid2">
    <div><label for="c-run" class="tp-label">Most per run</label><input id="c-run" class="tp-input" value="300,000 tokens"></div>
    <div><label for="c-day" class="tp-label">Most per day</label><input id="c-day" class="tp-input" value="2,000,000 tokens"></div>
  </div>
  <p class="tp-p" style="margin: 14px 0 6px">Today: <strong>41,200</strong> of 2,000,000 tokens used.</p>
  <div class="tp-meter" role="img" aria-label="2% of today’s limit used"><span style="width: 2%"></span></div>''', 'c-2') + '\n' + step('', 'Test it', '''  <p class="conn tp-row {{ connCls }}" style="gap: 10px; margin: 6px 0 0; font-size: 14px; color: var(--ink); align-items: flex-start" role="status"><span>{{ connText }}</span></p>
  <div class="tp-row" style="margin-top: 14px"><button type="button" class="sm-btn sm-btn--accent" onClick="{{ test }}">Test the connection</button><span class="sm-hint">Sends one small request that asks for <span class="tp-mono">{"ok": true}</span> as JSON.</span></div>''', 'c-3') + '\n' + step('', 'What leaves your computer', '''  <ul class="tp-p" style="margin: 6px 0 0; padding-left: 18px; display: flex; flex-direction: column; gap: 4px">
    <li>Only what a tool shows you under “What will be sent”, after you press its button.</li>
    <li>Never your key in a request to anything but the service above.</li>
    <li>Never a skill’s text unless that tool says so first. Ask your library, for example, sends names and descriptions only.</li>
  </ul>
  <div class="tp-row" style="margin-top: 16px"><button type="button" class="sm-btn">Stop using AI assist…</button><span class="sm-hint">Forgets the saved key. You can also hide every AI tool in <a href="ATA-05-What-to-track.dc.html">What to track</a>.</span></div>''', 'c-4') + '''
        </div>'''
    code = '''    const SV = [['Anthropic (Claude)', 'https://api.anthropic.com', true], ['OpenAI', 'https://api.openai.com/v1', true], ['OpenRouter', 'https://openrouter.ai/api/v1', true], ['Google Gemini', 'https://generativelanguage.googleapis.com/v1beta/openai', true], ['Ollama (local)', 'http://127.0.0.1:11434/v1', false], ['LM Studio (local)', 'http://127.0.0.1:1234/v1', false], ['Other OpenAI-compatible endpoint', '', false]];
    const svc = S.svc || (st === 'local service' ? 'Ollama (local)' : 'Anthropic (Claude)');
    const cur = SV.find(s => s[0] === svc) || SV[0];
    v.svcs = SV.map(s => ({ name: s[0], on: s[0] === svc }));
    v.onSvc = (e) => set({ svc: e.target.value });
    v.url = cur[1]; v.urlHint = cur[2] ? 'Filled in for this service. Change it only if you use a proxy.' : 'Where the service answers on your computer or network.';
    v.model = svc.startsWith('Anthropic') ? 'claude-haiku-5-5' : svc.startsWith('Ollama') ? 'qwen3:8b' : '';
    v.hasSuggest = svc.startsWith('Anthropic');
    v.needsKey = cur[2] && st !== 'not set up' ? true : cur[2] && st === 'not set up';
    v.isLocal = !cur[2] && svc.includes('local');
    v.keyText = st === 'not set up' ? 'No key found. Set ANTHROPIC_API_KEY before starting Jackfield, or paste one below.' : 'Using the key in ANTHROPIC_API_KEY, ending in …a1b2.';
    const s2 = S.tested || st;
    v.statusFailed = s2 === 'failed';
    v.connCls = s2 === 'works' ? 'ok' : s2 === 'failed' ? 'failed' : 'untested';
    v.connText = s2 === 'works' ? 'Answered just now in 0.9 seconds. claude-haiku-5-5 is ready.' : s2 === 'failed' ? 'No answer: the key was refused. Nothing else was sent.' : s2 === 'not set up' ? 'Not set up yet. Choose a service and a key, then test it.' : 'Not tested yet. AI tools wait until a test answers.';
    v.test = () => set({ tested: 'works' });'''
    return add(page(file='TA-09-Connection.dc.html', title='AI connection', tool='ai-settings', h1='AI connection',
                    lede='Choose the AI service the AI assist tools use, with your own key and your own spending limits. Settings shows a one-line summary of this page.',
                    body=body, code=code, states=['not set up', 'not tested', 'works', 'failed', 'local service'], default='works', height=1700,
                    pre=replaced('Connection settings moved to <a href="TA-39-Settings-AI.dc.html">Settings → AI service</a> (TA-39), and every AI panel offers a short Connect form.')))


# ---------------------------------------------------------------- Draft a skill
def draft():
    sent = esc('Write an agent skill from this brief. Return SKILL.md.\n\nBrief: Write release notes from the pull requests merged since the last tag. Group them as Features, Fixes and Chores. Skip bots.\n\nSkills already in Claude Code, so the draft doesn’t compete with them (names and descriptions; up to 10 are compared closely):\nchangelog: Keep CHANGELOG.md up to date…\ncode-review: Review a diff for bugs…\n… 56 more')
    body = '''        <div class="tp-stack">
''' + step(1, 'Describe the skill', '''  <label for="d-brief" class="tp-label">What should it do, and when?</label>
  <textarea id="d-brief" class="tp-area" style="max-width: none">Write release notes from the pull requests merged since the last tag. Group them as Features, Fixes and Chores. Skip bots.</textarea>
  <div class="tp-row" style="margin-top: 12px; align-items: flex-end; gap: 16px">
    <div><label for="d-name" class="tp-label">Name <span class="sm-hint" style="font-weight: 400">(optional)</span></label><input id="d-name" class="tp-input tp-mono" value="release-notes-from-prs" style="max-width: 280px"></div>
    <div><label for="d-scope" class="tp-label">Check it against</label><select id="d-scope" class="sm-select" style="min-width: 220px"><option>Claude Code · 58 skills</option><option>Codex · 41 skills</option></select></div>
  </div>''', 'd-1') + '\n' + step(2, 'What will be sent', egress(sent, size='About 3,200 tokens in, up to 1,600 out', note='Your brief, plus the names and descriptions of the skills it is checked against. No skill text.'), 'd-2') + '\n' + result_step(3, 'The draft', '''    <pre class="tp-code"><div><span class="ln">1</span>---</div><div><span class="ln">2</span>name: release-notes-from-prs</div><div><span class="ln">3</span>description: Write release notes from pull requests merged since the last tag. Use when preparing a release or when asked what changed.</div><div><span class="ln">4</span>---</div><div><span class="ln">5</span></div><div><span class="ln">6</span>## Steps</div><div><span class="ln">7</span>1. Find the last tag: `git describe --tags --abbrev=0`.</div><div><span class="ln">8</span>2. List merged pull requests since then, skipping bots.</div><div><span class="ln">9</span>3. Group them as Features, Fixes and Chores, one line each.</div></pre>
    <p class="sm-cap" style="margin: 16px 0 8px">Checks</p>
    <ul style="list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; font-size: 14px; color: var(--ink-2)">
      <li class="tp-row" style="gap: 10px"><span class="pill ok">Valid</span>Name and description follow the rules.</li>
      <li class="tp-row" style="gap: 10px"><span class="pill ok">Picked 5 of 5</span>For requests it should handle, your model picked it every time.</li>
      <li class="tp-row" style="gap: 10px; align-items: flex-start"><span class="pill warn">Takes 1 request</span><span style="flex: 1 1 300px">“Update the changelog for 2.3” went to it instead of changelog, which got it before. <a href="TA-21-Overlap.dc.html">Check the overlap</a></span></li>
    </ul>
    <div class="tp-row" style="margin-top: 16px"><a class="sm-btn sm-btn--accent" href="A06-New-Skill.dc.html" style="text-decoration: none">Open in New skill</a><button type="button" class="sm-btn" onClick="{{ send }}">Draft again</button></div>
    <p class="sm-hint" style="margin: 10px 0 0">Nothing is created yet. New skill opens with this draft, so you can edit it and choose its agents.</p>
    ''' + past_runs([('Today 10:02', 'release-notes-from-prs · draft 1', '2,310 in · 640 out')]), 'd-3')
    body += '\n        </div>'
    return add(page(file='TA-10-Draft.dc.html', title='Draft a skill', tool='ai-draft', h1='Draft a skill',
                    lede='Describe a skill in a sentence or two. Your AI service drafts it, then Jackfield checks that it would be picked for the right requests and doesn’t take requests from skills you already have.',
                    body=body, code=ai_code('Send and draft'), states=AI_STATES, default='result', height=1750,
                    pre=replaced('Drafting is now a first choice in New skill: <a href="TA-36-New-skill-AI.dc.html">TA-36</a>.')))


# ---------------------------------------------------------------- Improve a description
def improve():
    sent = esc('Rewrite this description so the agent picks the skill for the right requests.\n\nrelease-notes: Writes release notes in the house format.\n\nRequests it should win (8 of 12; 4 are held back to check the result):\n- What changed since v2.2?\n- Draft notes for the 2.3 release\n… 6 more')
    body = '''        <div class="tp-stack">
''' + step(1, 'Choose a skill', '''  <label for="im-s" class="tp-label">Skill</label>
  <select id="im-s" class="sm-select"><option>release-notes · picked for 5 of 12 of its requests</option><option>api-design · 7 of 10</option></select>
  <p class="sm-hint" style="margin: 8px 0 0">Uses the saved requests from <a href="TA-15-Trigger-test.dc.html">Trigger test</a>. 4 of the 12 are held back from the AI, so a rewrite can’t just learn the answers.</p>''', 'im-1') + '\n' + step(2, 'What will be sent', egress(sent, size='3 rewrites, then 36 trial picks · about 9,800 tokens', note='The description and 8 of its requests. The rewrites are then tested on all 12 with your model.'), 'im-2') + '\n' + result_step(3, 'Rewrites, tested', '''    <sc-if value="{{ noGain }}" hint-placeholder-val="{{ false }}">
      <div class="tp-verdict"><div><h3>Keep your description</h3><p class="tp-p">None of the 3 rewrites did better on the 4 held-back requests. One looked better only on the requests it had seen, which doesn’t count.</p></div></div>
    </sc-if>
    <sc-if value="{{ gain }}" hint-placeholder-val="{{ true }}">
    <div class="tp-box"><table class="tp-tbl"><caption class="tp-sr">Rewrites and how often each was picked</caption><thead><tr><th scope="col">Description</th><th scope="col">All 12</th><th scope="col">4 held back</th><th scope="col"><span class="tp-sr">Verdict</span></th></tr></thead><tbody>
      <tr><td><strong>Now</strong><br>Writes release notes in the house format.</td><td>5</td><td>1</td><td></td></tr>
      <tr class="sel"><td><strong>Rewrite A</strong><br>Write release notes from merged pull requests. Use when preparing a release, or when asked what changed between versions.</td><td>11</td><td>4</td><td><span class="pill ok">Better</span></td></tr>
      <tr><td><strong>Rewrite B</strong><br>Release notes and changelogs for tagged versions.</td><td>9</td><td>1</td><td><span class="pill unk">Only on seen requests</span></td></tr>
    </tbody></table></div>
    <div class="tp-row" style="margin-top: 16px"><button type="button" class="sm-btn sm-btn--accent" onClick="{{ use }}">Use rewrite A</button><span class="sm-hint">Saves to the 2 places that share release-notes, through the usual edit. You can undo it.</span></div>
    </sc-if>
    ''' + past_runs([('21 Nov 16:40', 'api-design · 3 rewrites', 'Kept yours')]), 'im-3') + '''
        </div>
''' + undo('isUsed', 'Changed the description of release-notes in 2 places.', 'undo', 'dismiss')
    code = ai_code('Send and rewrite', '''    v.noGain = st === 'no better rewrite'; v.gain = !v.noGain;
    if (v.noGain) { v.isResult = true; v.resStyle = ''; }
    v.use = () => set({ used: true, gone: false });
    v.isUsed = !!S.used && !S.gone; v.undo = () => set({ used: false });
''')
    return add(page(file='TA-11-Improve.dc.html', title='Improve a description', tool='ai-improve', h1='Improve a description',
                    lede='Get rewrites of a skill’s description, tested with your own model. One is recommended only when it is picked more often on requests the AI never saw.',
                    body=body, code=code, states=AI_STATES + ['no better rewrite'], default='result', height=1700,
                    pre=replaced('Improve with AI now sits under the Description field in the editor and on the skill page: <a href="TA-35-Editor-AI.dc.html">TA-35</a>.')))


# ---------------------------------------------------------------- Suggest a profile
def suggest_profile():
    sent = esc('Suggest a profile of existing skills for this project.\n\nProject facts (read on this computer): Python 78%, TypeScript 15%. Uses FastAPI, pytest, Alembic, Docker. README sections: Setup, API, Deploy.\n\nSkills you have (142 names and descriptions):\napi-design: Design REST endpoints…\ncode-review: Review a diff…\n… 140 more')
    rows = [('api-design', 'The project is a FastAPI service.', True), ('test-driven-development', 'pytest is set up with 214 tests.', True),
            ('sql-tuning', 'Alembic migrations point to a SQL database.', True), ('code-review', 'Useful for any repository.', True),
            ('docker-compose-patterns', 'A docker-compose.yml is in the root.', True), ('frontend-design', 'Only 15% TypeScript, all of it tooling.', False)]
    body = '''        <div class="tp-stack">
''' + step(1, 'Choose a project', '''  <label for="sp-p" class="tp-label">Project folder</label>
  <select id="sp-p" class="sm-select"><option>api · ~/work/api</option><option>web · ~/work/web</option></select>
  <p class="sm-hint" style="margin: 8px 0 0">Jackfield reads file names, package files and README headings on your computer. Your code is never sent.</p>''', 'sp-1') + '\n' + step(2, 'What will be sent', egress(sent, size='About 4,100 tokens in, 400 out', note='A short summary of the project, and your skills’ names and descriptions.'), 'sp-2') + '\n' + result_step(3, 'Suggested profile', '''    <div><label for="sp-n" class="tp-label">Name</label><input id="sp-n" class="tp-input" value="api work" style="max-width: 280px"></div>
    <fieldset style="border: 0; padding: 0; margin: 14px 0 0"><legend class="tp-label">Skills (5 of 6 suggested)</legend>
      <div class="tp-stack" style="gap: 8px">
''' + ''.join(f'''        <label class="tp-check" style="display: flex; gap: 10px; align-items: flex-start; font-size: 14px"><input type="checkbox"{' checked' if c else ''} style="margin-top: 3px"><span><strong style="color: var(--ink)">{n}</strong><br><span class="sm-hint">{r}</span></span></label>
''' for n, r, c in rows) + '''      </div>
    </fieldset>
    <p class="sm-hint" style="margin: 12px 0 0">Only skills you already have are suggested. Names the AI made up are dropped (none this time).</p>
    <div class="tp-row" style="margin-top: 14px"><button type="button" class="sm-btn sm-btn--accent" onClick="{{ save }}">Save as a profile</button><span class="sm-hint">Saving turns nothing on. Do that from <a href="TA-03-Profiles.dc.html">Profiles</a>, with a preview.</span></div>''', 'sp-3') + '''
        </div>
  <sc-if value="{{ saved }}" hint-placeholder-val="{{ false }}"><div role="status" class="sm-undo"><span>Saved the profile api work.</span><a href="TA-03-Profiles.dc.html" style="color: var(--on-toast); font-weight: 600; font-size: 13px; padding: 0 8px">Open Profiles</a><button type="button" class="sm-undo__x" aria-label="Dismiss" onClick="{{ dismiss }}">''' + ICON_X + '''</button></div></sc-if>'''
    code = ai_code('Send and suggest', '''    v.save = () => set({ saved: true, gone: false });
    v.saved = !!S.saved && !S.gone;
''')
    return add(page(file='TA-12-Suggest-profile.dc.html', title='Suggest a profile', tool='ai-profile', h1='Suggest a profile',
                    lede='Pick a project and get a profile of the skills that fit it, chosen only from skills you already have. You edit it before saving.',
                    body=body, code=code, states=AI_STATES, default='result', height=1550,
                    pre=replaced('In Round 9, Suggest a profile belongs on Profiles and Add project. That board isn’t drawn yet; see designs/ai-in-context.md.')))


# ---------------------------------------------------------------- Porting notes
def porting():
    body = '''        <div class="tp-stack">
''' + step(1, 'Which skill, for which agent', '''  <div class="tp-row" style="align-items: flex-end; gap: 16px">
    <div><label for="po-s" class="tp-label">Skill</label><select id="po-s" class="sm-select" style="min-width: 240px"><option>code-review · from Claude Code</option></select></div>
    <div><label for="po-t" class="tp-label">Read by</label><select id="po-t" class="sm-select" style="min-width: 200px"><option>Codex</option><option>OpenCode</option><option>Cursor</option></select></div>
  </div>''', 'po-1') + '\n' + step(2, 'What will differ', '''  <p class="sm-hint" style="margin: 0 0 12px">Found on your computer from each agent’s own documentation. No AI was used.</p>
  <div class="tp-box"><table class="tp-tbl"><caption class="tp-sr">Differences for Codex</caption><thead><tr><th scope="col">In the skill</th><th scope="col">In Codex</th></tr></thead><tbody>
    <tr><td class="tp-mono">allowed-tools: Read, Grep</td><td><span class="pill warn">Ignored</span> Codex doesn’t document this setting, so it won’t limit tools.</td></tr>
    <tr><td class="tp-mono">$ARGUMENTS</td><td><span class="pill warn">Not filled in</span> Codex shows it as plain text.</td></tr>
    <tr><td class="tp-mono">See CLAUDE.md for house rules</td><td><span class="pill warn">Other file</span> Codex reads AGENTS.md instead.</td></tr>
    <tr><td class="tp-mono">scripts/check.sh</td><td><span class="pill ok">Works</span> Copied along with the skill.</td></tr>
  </tbody></table></div>
  <p class="sm-hint" style="margin: 10px 0 0">4 facts found. Each one cites the documentation it comes from, under Details.</p>''', 'po-2') + '\n' + step(3, 'Explain with AI (optional)', '''  <sc-if value="{{ notResult }}" hint-placeholder-val="{{ false }}">
''' + egress(esc('Explain these 4 differences for someone moving code-review from Claude Code to Codex, and suggest a change for each. Explain only these facts.\n\n1. allowed-tools is not documented by Codex…\n2. $ARGUMENTS is not substituted…\n3. Mentions CLAUDE.md; Codex reads AGENTS.md…\n4. scripts/check.sh is copied…'), size='About 350 tokens in, 530 out', note='Only the 4 facts above are sent, not the skill.') + '''
  </sc-if>
  <sc-if value="{{ isResult }}" hint-placeholder-val="{{ true }}">
    <ol class="tp-p" style="margin: 0; padding-left: 20px; display: flex; flex-direction: column; gap: 10px">
      <li><strong>allowed-tools.</strong> Codex will let the skill use any tool you allow it in general. If the limit matters, say it in the steps: “Only read files; don’t edit.”</li>
      <li><strong>$ARGUMENTS.</strong> Replace it with a sentence such as “the file or change the user names”.</li>
      <li><strong>CLAUDE.md.</strong> Write “the project’s instructions file (CLAUDE.md or AGENTS.md)”.</li>
    </ol>
    <p class="sm-hint" style="margin: 12px 0 0">Notes about anything other than the 4 facts are dropped. Fact 4 needs no change, so it has no note.</p>
    <div class="tp-row" style="margin-top: 14px"><a class="sm-btn" href="A05-Editor.dc.html" style="text-decoration: none">Edit the Codex copy</a></div>
  </sc-if>''', 'po-3') + '''
        </div>'''
    code = ai_code('Send and explain', "    v.notResult = st !== 'result';\n")
    return add(page(file='TA-13-Porting-notes.dc.html', title='Porting notes', tool='ai-port', h1='Porting notes',
                    lede='See what changes when another agent reads one of your skills: settings it ignores, placeholders it doesn’t fill in, files it reads instead. The facts come first, without AI.',
                    body=body, code=code, states=AI_STATES, default='result', height=1350,
                    pre=replaced('Porting facts and “Explain with AI” now sit in the Add to agent dialog: <a href="TA-43-Add-to-agent-AI.dc.html">TA-43</a>.')))


# ---------------------------------------------------------------- Ask your library
def ask():
    body = '''        <div class="tp-stack">
''' + step(1, 'Your question', '''  <label for="a-q" class="tp-label">What do you want to do?</label>
  <input id="a-q" class="tp-input" style="max-width: none" value="Which skill should I use to review a database migration before I merge it?">''', 'a-1') + '\n' + step(2, 'What will be sent', egress(esc('Question: Which skill should I use to review a database migration before I merge it?\n\nSkills (name, agents, first line of the description):\nsql-tuning · Claude Code, Codex · Read query plans and fix slow queries…\ncode-review · all agents · Review a diff for bugs…\napi-design · Codex · Design REST endpoints…\n… 139 more'), size='142 names and descriptions · about 6,100 tokens', note='Your question, and each skill’s name, agents and first 300 characters of its description. Never a skill’s text.'), 'a-2') + '\n' + result_step(3, 'Answer', '''    <sc-if value="{{ fit }}" hint-placeholder-val="{{ true }}">
    <div class="tp-verdict good"><div><h3>Use sql-tuning, then code-review</h3><p class="tp-p"><a href="A04-Skill-Page.dc.html">sql-tuning</a> checks that the new indexes and queries won’t be slow. <a href="A04-Skill-Page.dc.html">code-review</a> covers the migration file itself and its tests.</p></div></div>
    <p class="tp-p" style="margin-top: 12px">Nothing in your library checks that a migration can be rolled back. <a href="TA-01-Install.dc.html">Find one to install</a></p>
    </sc-if>
    <sc-if value="{{ noFit }}" hint-placeholder-val="{{ false }}">
    <div class="tp-verdict"><div><h3>None of your skills fits this</h3><p class="tp-p">The closest is code-review, which is about diffs in general. <a href="TA-01-Install.dc.html">Look for one on skills.sh</a> or <a href="TA-10-Draft.dc.html">draft one</a>.</p></div></div>
    </sc-if>
    <p class="sm-hint" style="margin: 10px 0 0">Every skill named here is checked against your library, so each link opens a real skill.</p>''', 'a-3') + '''
        </div>'''
    code = ai_code('Ask', "    v.noFit = st === 'nothing fits'; v.fit = !v.noFit;\n    if (v.noFit) { v.isResult = true; v.resStyle = ''; }\n")
    return add(page(file='TA-14-Ask.dc.html', title='Ask your library', tool='ai-ask', h1='Ask your library',
                    lede='Ask in plain words which of your skills fits a task. Only names and short descriptions are sent.',
                    body=body, code=code, states=AI_STATES + ['nothing fits'], default='result', height=1250,
                    pre=replaced('Ask your library now appears in the Skills filter when it finds nothing: <a href="TA-37-Skills-ask-AI.dc.html">TA-37</a>.')))


# ---------------------------------------------------------------- Shorten a skill (real behaviour of ai-concise)
def shorten():
    body = '''    <sc-if value="{{ isOff }}" hint-placeholder-val="{{ false }}">
      <section class="step offcard" aria-labelledby="t-off">
        <h2 id="t-off" tabindex="-1" style="outline-offset: 4px"><span class="offmk" aria-hidden="true"></span>AI assist is switched off</h2>
        <p style="margin: 4px 0 0; font-size: 15px; line-height: 1.55; color: var(--ink-2)">Shorten a skill is part of AI assist, which is switched off in What to track. Its settings are kept, so turning it back on brings everything back as it was.</p>
        <div style="display: flex; align-items: center; gap: 16px; flex-wrap: wrap; margin-top: 18px">
          <button type="button" class="sm-btn sm-btn--accent" onClick="{{ turnOn }}">Turn it on</button>
          <a href="ATA-05-What-to-track.dc.html" style="font-size: 14px; font-weight: 500">Open What to track</a>
        </div>
      </section>
    </sc-if>
    <sc-if value="{{ isOn }}" hint-placeholder-val="{{ true }}">
        <div class="tp-stack">
''' + step(1, 'Choose a skill', '''  <p class="sm-hint" style="margin: 0 0 12px">Largest first.</p>
  <label for="sh-s" class="tp-sr">Skill</label>
  <select id="sh-s" class="sm-select"><option>uxui-workflow · 1,240 lines · about 14,800 tokens</option><option>api-design · 520 lines · about 6,200 tokens</option></select>''', 'sh-1') + '\n' + step(2, 'What will be sent', egress(esc('Shorten this skill. Keep essential instructions in SKILL.md and move details into reference files under references/. Link every new file. Don’t change the header.\n\n[SKILL.md of uxui-workflow, 1,240 lines]'), size='About 14,800 tokens in, up to 4,000 out', note='The whole SKILL.md of this one skill. Other files in its folder are not sent.'), 'sh-2') + '\n' + result_step(3, 'Proposal', '''    <div class="tp-grid3">
      <div class="tp-stat"><span class="sm-cap">Each time it loads</span><span class="tp-big">3,900</span><span class="sm-hint">tokens, from 14,800</span></div>
      <div class="tp-stat"><span class="sm-cap">SKILL.md</span><span class="tp-big">310</span><span class="sm-hint">lines, from 1,240</span></div>
      <div class="tp-stat"><span class="sm-cap">New files</span><span class="tp-big">3</span><span class="sm-hint">read only when needed</span></div>
    </div>
    <div class="tp-box" style="margin-top: 12px"><table class="tp-tbl"><caption class="tp-sr">Where each section goes</caption><thead><tr><th scope="col">Section</th><th scope="col">Goes to</th></tr></thead><tbody>
      <tr><td>Where to start, Ground rules</td><td>Stays in SKILL.md</td></tr>
      <tr><td>Phase 1 · Requirements … Phase 3 · UI</td><td class="tp-mono">references/phases.md</td></tr>
      <tr><td>Checklists</td><td class="tp-mono">references/checklists.md</td></tr>
      <tr><td>Examples</td><td class="tp-mono">references/examples.md</td></tr>
    </tbody></table></div>
    <p class="tp-p" style="margin-top: 12px">SKILL.md links each new file, so the agent can still find every section.</p>
    <div class="tp-row" style="margin-top: 14px"><a class="sm-btn sm-btn--accent" href="TA-04-Update-from-folder.dc.html" style="text-decoration: none">Review the change</a><button type="button" class="sm-btn" onClick="{{ send }}">Try again</button></div>
    <p class="sm-hint" style="margin: 10px 0 0">Opens the same file-by-file review as Update from folder. Nothing changes until you apply it there, and the old folder is kept.</p>''', 'sh-3') + '''
        </div>
    </sc-if>
''' + undo('hasOnUndo', 'AI assist is on. Its settings were kept.', 'undoOn', 'dismissOn')
    code = ai_code('Send and shorten', '''    v.isOff = st === 'switched off'; v.isOn = !v.isOff;
    v.turnOn = () => go('ready', { onUndo: true });
    v.hasOnUndo = !!S.onUndo && st !== 'switched off';
    v.undoOn = () => go('switched off', { onUndo: false });
    v.dismissOn = () => set({ onUndo: false });
''')
    return add(page(file='TA-18-Shorten.dc.html', title='Shorten a skill', tool='ai-concise', h1='Shorten a skill',
                    lede='A long skill costs tokens every time it loads. This keeps the essentials in SKILL.md and moves detail into reference files the agent reads only when it needs them.',
                    body=body, code=code, states=['switched off'] + AI_STATES, default='result', height=1500,
                    pre=replaced('Shorten with AI now sits beside the size figure on the skill page: <a href="TA-34-Skill-page-AI.dc.html">TA-34</a>.')))


for f in (connection, draft, improve, suggest_profile, porting, ask, shorten):
    f()
