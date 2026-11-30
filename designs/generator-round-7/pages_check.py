import json
from common import *

PAGES = []


def add(p):
    PAGES.append(p)
    return p


# ---------------------------------------------------------------- Quality
def quality():
    F = [
        ('Problem', 'bad', 'Can’t read', 'uxui-workflow', 'Shared folder', 'Its SKILL.md header is broken on line 3, so agents may skip it.', 'Fix it', 'A08-Needs-Attention.dc.html'),
        ('Problem', 'bad', 'Different', 'code-review', 'Codex', 'Codex has a different copy of code-review than Claude Code and OpenCode.', 'Compare copies', 'A08-Needs-Attention.dc.html'),
        ('Problem', 'bad', 'Different', 'webapp-testing', 'Claude Code', 'Claude Code has a different copy of webapp-testing.', 'Compare copies', 'A08-Needs-Attention.dc.html'),
        ('Warning', 'warn', 'Long description', 'code-review', 'All agents', 'The description is 212 characters. Claude Code shows about 200 in its list.', 'Shorten it', 'TA-18-Shorten.dc.html'),
        ('Warning', 'warn', 'Overlap', 'frontend-design', 'Claude Code', 'frontend-design and frontend-patterns describe nearly the same job. An agent may pick the wrong one.', 'Check the overlap', 'TA-21-Overlap.dc.html'),
        ('Warning', 'warn', 'Missing file', 'test-driven-development', 'OpenCode', 'SKILL.md mentions examples/old_test.py, which isn’t in the folder.', 'Open the skill', 'A04-Skill-Page.dc.html'),
        ('Warning', 'warn', 'Linked elsewhere', 'team-conventions', 'Cursor', 'This folder is a link to a place outside your home folder. Jackfield won’t follow it; Cursor will.', 'Where agents look', 'TA-07-Where-agents-look.dc.html'),
        ('Warning', 'warn', 'No “when”', 'release-notes', 'Claude Code', 'The description says what it does but not when to use it, so it is picked less often.', 'Improve it', 'TA-11-Improve.dc.html'),
        ('Warning', 'warn', 'Large', 'uxui-workflow', 'Claude Code', 'SKILL.md is 1,240 lines. Long skills cost more each time they load.', 'Shorten it', 'TA-18-Shorten.dc.html'),
        ('Tip', 'info', 'Tip', 'debugging-and-error-recovery', 'All agents', 'Add an example. Skills with one are followed more closely.', 'Open the skill', 'A04-Skill-Page.dc.html'),
        ('Tip', 'info', 'Tip', 'api-design', 'Codex', 'No license line. Add one if you plan to share it.', 'Edit', 'A05-Editor.dc.html'),
    ]
    code = '''    const F = %s;
    const clean = st === 'all clear';
    const filt = S.filt || (st === 'problems only' ? 'Problem' : 'All');
    const q = (S.q ?? '').toLowerCase();
    const list = clean ? [] : F.filter(f => (filt === 'All' || f[0] === filt) && (!q || (f[3] + ' ' + f[5]).toLowerCase().includes(q)));
    const n = (k) => clean ? 0 : F.filter(f => k === 'All' || f[0] === k).length;
    v.chips = [['All', 'All'], ['Problem', 'Problems'], ['Warning', 'Warnings'], ['Tip', 'Tips']].map(([k, w]) => ({ w, n: n(k), on: filt === k, pick: () => set({ filt: k }) }));
    v.items = list.map(f => ({ cls: 'pill ' + f[1], word: f[2], skill: f[3], agent: f[4], text: f[5], act: f[6], href: f[7] }));
    v.none = list.length === 0 && !clean; v.clean = clean; v.has = list.length > 0;
    v.q = S.q ?? ''; v.onQ = (e) => set({ q: e.target.value });
    v.clear = () => set({ q: '', filt: 'All' });
    v.partial = st === 'partial';
    v.over = !clean;
    v.meterStyle = clean ? 'width: 78%%' : 'width: 100%%';
    v.meterCls = clean ? 'tp-meter' : 'tp-meter over';
    v.budgetWord = clean ? 'Fits' : 'Over by 12%%';
    v.budgetCls = clean ? 'pill ok' : 'pill bad';
    v.budgetText = clean ? 'All 58 skills are listed in full. About 11,700 of roughly 15,000 characters.' : 'Claude Code lists 49 of your 58 skills in full. The other 9 show by name only, so it rarely picks them.';
    v.nameVal = S.nameVal ?? 'Release_Notes';
    v.onName = (e) => set({ nameVal: e.target.value });
    const ok = /^[a-z0-9]+(-[a-z0-9]+)*$/.test(v.nameVal);
    v.nameMsg = ok ? 'Good name. It follows the rules every agent shares.' : 'Use lowercase letters, numbers and dashes, like release-notes.';
    v.nameColor = ok ? 'var(--ink-2)' : 'var(--bad)';''' % json.dumps(F, ensure_ascii=False)
    body = '''        <sc-if value="{{ partial }}" hint-placeholder-val="{{ false }}">
          <p class="tp-p" role="status" style="margin: 0 0 14px; padding: 12px 14px; border: 1px dashed var(--line); border-radius: 12px">This report is partial: Jackfield couldn’t read <span class="tp-mono">~/.cursor/skills/team</span> (permission denied). Everything it could read is below. <a href="TA-08-Doctor.dc.html">Run Doctor</a> for details.</p>
        </sc-if>
        <div class="tp-stack">
          <section class="step" aria-labelledby="q-f">
            <h2 id="q-f">Findings</h2>
            <div class="tp-row" style="justify-content: space-between; margin: 6px 0 12px">
              <div class="tp-row" style="gap: 6px" role="group" aria-label="Show">
                <sc-for list="{{ chips }}" as="c" hint-placeholder-count="4"><button type="button" class="tp-chip" aria-pressed="{{ c.on }}" onClick="{{ c.pick }}">{{ c.w }} <b>{{ c.n }}</b></button></sc-for>
              </div>
              <label for="q-q" class="tp-sr">Filter findings</label><input id="q-q" class="tp-input" type="search" placeholder="Filter by skill or words" value="{{ q }}" onInput="{{ onQ }}" style="max-width: 240px; height: 34px">
            </div>
            <sc-if value="{{ clean }}" hint-placeholder-val="{{ false }}">
              <div class="tp-verdict good"><div><h3>Nothing to fix</h3><p class="tp-p">Checked 142 skills in 5 agents: headers, names, descriptions, files they mention, links and copies. Last checked just now.</p></div></div>
            </sc-if>
            <sc-if value="{{ none }}" hint-placeholder-val="{{ false }}">
              <p class="tp-p">No findings match. <button type="button" class="sm-btn" style="height: 28px; padding: 0 10px" onClick="{{ clear }}">Show all findings</button></p>
            </sc-if>
            <sc-if value="{{ has }}" hint-placeholder-val="{{ true }}">
              <ul style="list-style: none; margin: 0; padding: 0">
                <sc-for list="{{ items }}" as="f" hint-placeholder-count="6">
                  <li class="tp-find">
                    <span><span class="{{ f.cls }}">{{ f.word }}</span></span>
                    <span style="min-width: 0"><strong style="color: var(--ink)">{{ f.skill }}</strong> <span class="sm-hint">· {{ f.agent }}</span><br><span class="tp-p">{{ f.text }}</span></span>
                    <a href="{{ f.href }}" style="font-size: 13.5px; font-weight: 500; white-space: nowrap">{{ f.act }}</a>
                  </li>
                </sc-for>
              </ul>
            </sc-if>
          </section>

          <section class="step" aria-labelledby="q-b">
            <div class="tp-row" style="justify-content: space-between"><h2 id="q-b" style="margin: 0">What Claude Code sees</h2><span class="{{ budgetCls }}">{{ budgetWord }}</span></div>
            <p class="tp-p" style="margin: 8px 0 12px">{{ budgetText }}</p>
            <div class="{{ meterCls }}" role="img" aria-label="Skill list space used"><span style="{{ meterStyle }}"></span></div>
            <div class="tp-row" style="justify-content: space-between; margin-top: 6px; font-size: 12.5px; color: var(--mute)"><span>0</span><span>About 15,000 characters, measured from your Claude Code settings</span></div>
            <p class="sm-hint" style="margin: 12px 0 0"><span class="pill unk" style="margin-right: 6px">Estimate</span>Claude Code doesn’t publish its exact cut-off, so this is a close estimate.</p>
            <sc-if value="{{ over }}" hint-placeholder-val="{{ true }}">
              <details style="margin-top: 12px; border-top: 1px solid var(--line-subtle); padding-top: 8px"><summary>The 9 skills shown by name only</summary><p class="tp-p tp-mono" style="margin: 8px 0 0">release-notes, api-design, sql-tuning, changelog, k8s-debug, perf-budget, i18n-check, flaky-tests, docs-style</p></details>
              <div class="tp-row" style="margin-top: 14px"><a class="sm-btn sm-btn--accent" href="TA-19-Fit-budget.dc.html" style="text-decoration: none">Fit them back in</a><span class="sm-hint">Uses AI assist. You see what’s sent first.</span></div>
            </sc-if>
          </section>

          <div class="tp-grid3">
            <section class="tp-stat" aria-labelledby="q-d"><h2 id="q-d" class="sm-cap">Doctor</h2><p class="tp-p" style="margin: 0">Last run today at 09:12: <strong>2 things to look at</strong>.</p><a href="TA-08-Doctor.dc.html" style="font-size: 13.5px">Open Doctor</a></section>
            <section class="tp-stat" aria-labelledby="q-n"><h2 id="q-n" class="sm-cap">Check a name</h2><label for="q-name" class="tp-sr">Skill name</label><input id="q-name" class="tp-input tp-mono" value="{{ nameVal }}" onInput="{{ onName }}" style="height: 34px"><p class="sm-hint" role="status" style="margin: 0; color: {{ nameColor }}">{{ nameMsg }}</p></section>
            <section class="tp-stat" aria-labelledby="q-c"><h2 id="q-c" class="sm-cap">Largest skills</h2><ol class="tp-p" style="margin: 0; padding-left: 18px; font-size: 13.5px"><li>uxui-workflow · about 14,800 tokens</li><li>api-design · about 6,200</li><li>code-review · about 3,100</li></ol><p class="sm-hint" style="margin: 0">Counted only when a skill loads.</p></section>
          </div>
        </div>'''
    return add(page(file='TA-06-Quality.dc.html', title='Quality', tool='quality', h1='Quality',
                    lede='Everything that could stop a skill from working well, in one list: broken documents, weak descriptions, copies that drifted apart and skills that don’t fit in an agent’s list.',
                    body=body, code=code, states=['findings', 'problems only', 'partial', 'all clear'], height=1650))


# ---------------------------------------------------------------- Where agents look
def where_agents_look():
    R = [
        ('Claude Code', '~/.claude/skills', 'Your folder', 'yes', '58'),
        ('Claude Code', 'api/.claude/skills', 'Project api', 'yes', '4'),
        ('Codex', '~/.codex/skills', 'Your folder', 'yes', '41'),
        ('Codex', 'api/.codex/skills', 'Project api', 'no', '—'),
        ('OpenCode', '~/.config/opencode/skills', 'Your folder', 'yes', '43'),
        ('OpenCode', 'api/.opencode/skills', 'Project api', 'no', '—'),
        ('Cursor', '~/.cursor/skills', 'Your folder', 'partly', '19'),
        ('Shared folder', '~/.agents/skills', 'Your folder', 'yes', '12'),
    ]
    code = '''    const R = %s;
    const noProj = st === 'no project folder';
    const rows = R.filter(r => !(noProj && r[2].startsWith('Project')));
    v.rows = rows.map(r => ({ agent: r[0], path: r[1], kind: r[2], cls: r[3] === 'yes' ? 'pill ok' : r[3] === 'no' ? 'pill off' : 'pill warn', word: r[3] === 'yes' ? 'Exists' : r[3] === 'no' ? 'Not there' : 'Partly readable', n: r[4] }));
    v.noProj = noProj; v.proj = !noProj;''' % json.dumps(R, ensure_ascii=False)
    body = '''        <div class="tp-row" style="margin: 0 0 16px; gap: 10px">
          <label for="w-p" class="tp-label" style="margin: 0">Project folder</label>
          <select id="w-p" class="sm-select" style="min-width: 220px"><option>api · ~/work/api</option><option>web · ~/work/web</option><option>None</option></select>
          <a href="ATA-08-Add-project.dc.html" style="font-size: 13.5px">Add project folder</a>
        </div>
        <sc-if value="{{ noProj }}" hint-placeholder-val="{{ false }}">
          <p class="tp-p" style="margin: 0 0 14px">No project folder is chosen, so only the folders in your home folder are shown.</p>
        </sc-if>
        <div class="tp-box"><table class="tp-tbl"><caption class="tp-sr">Folders each agent reads skills from</caption><thead><tr><th scope="col">Agent</th><th scope="col">Looks in</th><th scope="col">Kind</th><th scope="col">On disk</th><th scope="col">Skills</th><th scope="col">Actually loaded</th></tr></thead><tbody>
          <sc-for list="{{ rows }}" as="r" hint-placeholder-count="8">
            <tr><td><span class="tp-row" style="gap: 6px; flex-wrap: nowrap"><span class="agm" data-a="{{ r.agent }}" aria-hidden="true"></span><strong>{{ r.agent }}</strong></span></td><td class="tp-mono">{{ r.path }}</td><td>{{ r.kind }}</td><td><span class="{{ r.cls }}">{{ r.word }}</span></td><td>{{ r.n }}</td><td><span class="pill unk">Unknown</span></td></tr>
          </sc-for>
        </tbody></table></div>
        <div class="tp-grid2" style="margin-top: 16px">
          <section class="tp-stat"><h2 class="sm-cap">Why “Unknown”?</h2><p class="tp-p" style="margin: 0">Only the agent itself knows which skills it loaded in a session. Jackfield reads folders and settings, so it says what it saw and never guesses the rest. <a href="A07-Why-Not-Running.dc.html">Why isn’t a skill running?</a></p></section>
          <section class="tp-stat"><h2 class="sm-cap">Partly readable</h2><p class="tp-p" style="margin: 0"><span class="tp-mono">~/.cursor/skills/team</span> can’t be read (permission denied). The other 19 skills in Cursor’s folder are fine.</p></section>
        </div>
        <details style="margin-top: 16px; border-top: 1px solid var(--line-subtle); padding-top: 8px">
          <summary>Details: the rules Jackfield follows for each agent</summary>
          <dl class="tp-kv" style="margin-top: 8px">
            <dt>Claude Code</dt><dd>Your folder and <span class="tp-mono">.claude/skills</span> in the project. Reads one level of folders.</dd>
            <dt>Codex</dt><dd>Your folder and <span class="tp-mono">.codex/skills</span> in the project. Settings can turn a skill off.</dd>
            <dt>OpenCode</dt><dd>Your folder and <span class="tp-mono">.opencode/skills</span> in the project.</dd>
            <dt>Cursor</dt><dd>Your folder. Project folders: not documented, shown as Unknown.</dd>
            <dt>Shared folder</dt><dd>Read by Command Code. Whether other agents read it depends on their settings.</dd>
          </dl>
        </details>'''
    return add(page(file='TA-07-Where-agents-look.dc.html', title='Where agents look', tool='workspaces', h1='Where agents look',
                    lede='Every folder each agent reads skills from, for you and for one project at a time, and whether that folder is really there. This page only reads.',
                    body=body, code=code, states=['with project api', 'no project folder'], height=1100, wide=True))


# ---------------------------------------------------------------- Doctor
def doctor():
    C = [
        ('Library index matches the skill folders', 'warn', '2 to tidy', '2 index entries point at folders that no longer exist. Your skill files are fine.', 'Re-read all folders', ''),
        ('No unfinished changes', 'ok', 'Fine', 'Nothing was left half-done by an earlier change.', '', ''),
        ('Every agent folder can be read', 'bad', '1 problem', 'Can’t read ~/.cursor/skills/team: permission denied. Check its permissions, or stop tracking it.', 'Open What to track', 'ATA-05-What-to-track.dc.html'),
        ('Each skill’s copies match', 'info', '2 to review', '2 skills have copies with different text in different agents.', 'Open Needs attention', 'A08-Needs-Attention.dc.html'),
        ('Trash and backups folder works', 'ok', 'Fine', 'Writable. Trash holds 4 items, 1.2 MB.', '', ''),
        ('Jackfield’s own data folder', 'ok', 'Fine', '~/.local/share/jackfield is readable and writable.', '', ''),
    ]
    code = '''    const C = %s;
    const fine = st === 'all fine';
    v.notRun = st === 'not run yet'; v.running = st === 'running';
    v.done = st === 'results' || fine || st === 'tidied';
    const rows = C.map((c, i) => fine || (st === 'tidied' && i === 0) ? [c[0], 'ok', 'Fine', i === 0 ? 'Index and folders match.' : (c[1] === 'ok' ? c[3] : 'Nothing found.'), '', ''] : c);
    v.checks = rows.map((c, i) => ({ name: c[0], cls: 'pill ' + c[1], word: c[2], text: c[3], act: c[4], hasAct: !!c[4] && !c[5], hasLink: !!c[5], href: c[5] || '#', fix: () => go('tidied', { gone: false }) }));
    v.prog = C.map((c, i) => ({ name: c[0], word: i < 3 ? 'Checked' : i === 3 ? 'Checking…' : 'Waiting', cls: i < 3 ? 'pill ok' : i === 3 ? 'pill info' : 'pill off' }));
    v.summary = fine || st === 'tidied' ? (st === 'tidied' ? '1 problem left' : 'All 6 checks are fine') : '1 problem, 1 to tidy, 1 to review';
    v.summaryText = fine ? 'Checked 6 things in 0.8 seconds. Nothing needs you.' : 'Checked 6 things in 1.1 seconds, today at 09:12. Nothing was changed.';
    v.run = () => go('results');
    v.isDone = st === 'tidied' && !S.gone; v.dismiss = () => set({ gone: true }); v.undo = () => go('results');''' % json.dumps(C, ensure_ascii=False)
    body = '''        <div class="tp-stack">
          <sc-if value="{{ notRun }}" hint-placeholder-val="{{ false }}">
            <section class="step"><h2 style="font-size: 18px">Run a full check</h2><p class="tp-p">Reads every tracked folder and Jackfield’s own data, then lists anything that needs you. It changes nothing. Takes a few seconds.</p><div class="tp-row" style="margin-top: 14px"><button type="button" class="sm-btn sm-btn--accent" onClick="{{ run }}">Run the check</button></div></section>
          </sc-if>
          <sc-if value="{{ running }}" hint-placeholder-val="{{ false }}">
            <section class="step" aria-live="polite"><h2 style="font-size: 18px">Checking…</h2><p class="sm-hint" style="margin: 0 0 10px">Only reading. Nothing on disk changes.</p>
              <ul style="list-style: none; margin: 0; padding: 0"><sc-for list="{{ prog }}" as="p" hint-placeholder-count="6"><li class="tp-row" style="padding: 8px 0; border-top: 1px solid var(--line-subtle); gap: 12px"><span class="{{ p.cls }}" style="min-width: 86px">{{ p.word }}</span><span class="tp-p">{{ p.name }}</span></li></sc-for></ul>
            </section>
          </sc-if>
          <sc-if value="{{ done }}" hint-placeholder-val="{{ true }}">
            <section class="step" aria-labelledby="d-r">
              <div class="tp-row" style="justify-content: space-between"><h2 id="d-r" style="margin: 0; font-size: 18px">{{ summary }}</h2><button type="button" class="sm-btn" onClick="{{ run }}">Run again</button></div>
              <p class="sm-hint" style="margin: 4px 0 8px">{{ summaryText }}</p>
              <ul style="list-style: none; margin: 0; padding: 0">
                <sc-for list="{{ checks }}" as="c" hint-placeholder-count="6">
                  <li class="tp-find two">
                    <span><span class="{{ c.cls }}">{{ c.word }}</span></span>
                    <span><strong style="color: var(--ink)">{{ c.name }}</strong><br><span class="tp-p">{{ c.text }}</span>
                      <sc-if value="{{ c.hasAct }}" hint-placeholder-val="{{ false }}"><br><button type="button" class="sm-btn" style="margin-top: 8px; height: 32px" onClick="{{ c.fix }}">{{ c.act }}</button> <span class="sm-hint">Re-reads folders. Your skill files are not changed.</span></sc-if>
                      <sc-if value="{{ c.hasLink }}" hint-placeholder-val="{{ false }}"><br><a href="{{ c.href }}" style="display: inline-block; margin-top: 6px; font-size: 13.5px">{{ c.act }}</a></sc-if>
                    </span>
                  </li>
                </sc-for>
              </ul>
              <details style="margin-top: 8px; border-top: 1px solid var(--line-subtle); padding-top: 8px"><summary>Details: the full report</summary><pre class="raw">{
  "index_rows": 144, "folders": 142, "stale_rows": ["old-notes", "tmp-skill"],
  "transactions": "none pending", "unreadable": ["~/.cursor/skills/team"],
  "duplicates_with_different_text": 2, "trash_items": 4
}</pre></details>
            </section>
          </sc-if>
        </div>
  <sc-if value="{{ isDone }}" hint-placeholder-val="{{ false }}"><div role="status" class="sm-undo"><span>Re-read all folders. The index now matches them.</span><button type="button" class="sm-undo__x" aria-label="Dismiss" onClick="{{ dismiss }}">''' + ICON_X + '''</button></div></sc-if>'''
    return add(page(file='TA-08-Doctor.dc.html', title='Doctor', tool='doctor', h1='Doctor',
                    lede='A full check of Jackfield itself: its index, its own data, and whether it can read every folder it tracks. Use it when something looks wrong and you don’t know why.',
                    body=body, code=code, states=['not run yet', 'running', 'results', 'tidied', 'all fine'], default='results', height=1250))


for f in (quality, where_agents_look, doctor):
    f()
