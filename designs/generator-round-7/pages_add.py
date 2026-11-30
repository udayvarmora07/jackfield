import json
from common import *

PAGES = []


def add(p):
    PAGES.append(p)
    return p


# ---------------------------------------------------------------- 00 Advanced directory
def directory():
    data = []
    for g, gt, subs in GROUPS:
        data.append({'g': g, 'gt': gt, 'subs': [{'sub': s, 'items': [{'name': n, 'text': t, 'file': f} for (_, n, t, f) in items]} for s, items in subs]})
    body = '''        <div class="tp-row" style="margin: 0 0 20px">
          <label for="dir-q" class="tp-sr">Find a tool</label>
          <input id="dir-q" class="tp-input" type="search" placeholder="Find a tool, for example “budget” or “install”" value="{{ q }}" onInput="{{ onQ }}" style="max-width: 420px">
          <span class="sm-hint" role="status">{{ countText }}</span>
        </div>
        <sc-if value="{{ aiOff }}" hint-placeholder-val="{{ false }}">
          <p class="tp-p" role="status" style="margin: 0 0 16px; padding: 12px 14px; border: 1px dashed var(--line); border-radius: 12px">AI assist is switched off, so its tools are hidden. Turn it on in <a href="ATA-05-What-to-track.dc.html">What to track</a>. Its settings were kept.</p>
        </sc-if>
        <sc-if value="{{ none }}" hint-placeholder-val="{{ false }}">
          <div class="step" style="text-align: left">
            <h2 style="margin: 0 0 4px">No tool matches “{{ q }}”</h2>
            <p class="tp-p">Try another word, or <button type="button" class="sm-btn" style="height: 28px; padding: 0 10px" onClick="{{ clear }}">Show all tools</button>. To find a skill instead, use search at the top (<span class="sm-kbd">/</span>).</p>
          </div>
        </sc-if>
        <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 20px; align-items: start">
          <sc-for list="{{ groups }}" as="g" hint-placeholder-count="4">
            <section class="step" style="padding: 18px 18px 12px">
              <h2 style="margin: 0 0 2px; font-size: 17px">{{ g.g }}</h2>
              <p class="sm-hint" style="margin: 0 0 8px">{{ g.gt }}</p>
              <sc-for list="{{ g.subs }}" as="s" hint-placeholder-count="2">
                <sc-if value="{{ s.sub }}" hint-placeholder-val="{{ false }}"><p class="sm-cap" style="margin: 12px 0 2px">{{ s.sub }}</p></sc-if>
                <sc-for list="{{ s.items }}" as="t" hint-placeholder-count="3">
                  <a href="{{ t.file }}" style="display: block; padding: 9px 10px; margin: 0 -10px; border-radius: 9px; text-decoration: none"><span style="display: block; font-weight: 600; color: var(--ink)">{{ t.name }}</span><span style="display: block; font-size: 13px; line-height: 1.45; color: var(--mute)">{{ t.text }}</span></a>
                </sc-for>
              </sc-for>
            </section>
          </sc-for>
        </div>'''
    code = '''    const DATA = %s;
    const q = (S.q !== undefined && S.stFor === (P.state ?? null)) ? S.q : (st === 'search' ? 'budget' : '');
    const words = q.trim().toLowerCase();
    const aiOff = st === 'AI assist off';
    const groups = DATA.filter(g => !(aiOff && g.g === 'AI assist')).map(g => ({ ...g, subs: g.subs.map(s => ({ ...s, items: s.items.filter(t => !words || (t.name + ' ' + t.text + ' ' + g.g + ' ' + s.sub).toLowerCase().includes(words)) })).filter(s => s.items.length) })).filter(g => g.subs.length);
    const n = groups.reduce((a, g) => a + g.subs.reduce((b, s) => b + s.items.length, 0), 0);
    v.q = q; v.groups = groups; v.none = n === 0; v.aiOff = aiOff;
    v.countText = words ? (n === 1 ? '1 tool' : n + ' tools') : '';
    v.onQ = (e) => set({ q: e.target.value, stFor: P.state ?? null });
    v.clear = () => set({ q: '', stFor: P.state ?? null });''' % json.dumps(data, ensure_ascii=False)
    return add(page(file='TA-00-Advanced.dc.html', title='Advanced · every tool', h1='Advanced',
                    lede='Tools you won’t need every day, grouped by what you want to do. Type to find one.',
                    body=body, code=code, states=['all on', 'search', 'AI assist off'], height=1500,
                    pre=replaced('Round 9 moved every AI tool next to the feature it helps, so Advanced has no AI group. The current directory is <a href="TA-40-Advanced-no-AI.dc.html">TA-40 Advanced</a>.')))


# ---------------------------------------------------------------- Install: shared review card
REVIEW = '''<dl class="tp-kv">
    <dt>Comes from</dt><dd><span class="tp-mono">github.com/anthropics/skills</span>, folder <span class="tp-mono">skills/frontend-design</span></dd>
    <dt>Listed on</dt><dd>skills.sh · 41,800 installs</dd>
    <dt>Content hash</dt><dd><span class="tp-mono">sha256:9f2c…41ab</span></dd>
    <dt>Review expires</dt><dd>In 30 minutes. Trust applies to this exact content only.</dd>
    <dt>What it adds</dt><dd>1 skill, frontend-design: <span class="tp-mono">SKILL.md</span> (182 lines) and <span class="tp-mono">LICENSE.txt</span></dd>
    <dt>Its description</dt><dd>“Create distinctive, production-grade frontend interfaces. Use when building web components, pages or apps.”</dd>
  </dl>
  <p class="sm-cap" style="margin: 16px 0 8px">Checks</p>
  <ul style="list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; font-size: 14px; color: var(--ink-2)">
    <li class="tp-row" style="gap: 10px"><span class="pill ok">Valid</span><span>Name, description and layout follow the skill format.</span></li>
    <sc-if value="{{ risky }}" hint-placeholder-val="{{ false }}">
      <li class="tp-row" style="gap: 10px; align-items: flex-start"><span class="pill bad">Risky</span><span style="flex: 1 1 300px">Runs a script it downloads: <span class="tp-mono">curl -fsSL https://… | sh</span> in <span class="tp-mono">scripts/setup.sh</span>, line 12. <a href="TA-41-Quality-AI.dc.html">Second opinion with AI</a></span></li>
    </sc-if>
    <sc-if value="{{ safe }}" hint-placeholder-val="{{ true }}">
      <li class="tp-row" style="gap: 10px"><span class="pill ok">Nothing risky found</span><span>Jackfield’s scan read both files.</span></li>
    </sc-if>
    <li class="tp-row" style="gap: 10px; align-items: flex-start"><span class="pill unk">Not checked</span><span style="flex: 1 1 300px">skills.sh links audits from Agent Trust Hub, Socket and Snyk, but Jackfield can’t confirm them offline. Nobody vouches for who wrote it.</span></li>
  </ul>
  <details style="margin-top: 14px; border-top: 1px solid var(--line-subtle); padding-top: 8px">
    <summary>Read SKILL.md before you add it</summary>
    <pre class="tp-code"><div><span class="ln">1</span>---</div><div><span class="ln">2</span>name: frontend-design</div><div><span class="ln">3</span>description: Create distinctive, production-grade frontend interfaces…</div><div><span class="ln">4</span>license: Complete terms in LICENSE.txt</div><div><span class="ln">5</span>---</div><div><span class="ln">6</span></div><div><span class="ln">7</span>This skill guides creation of distinctive interfaces that avoid generic looks.</div></pre>
  </details>'''

TRUST = '''<label class="tp-check tp-row" style="gap: 10px; margin-top: 16px; font-size: 14px; color: var(--ink)"><input type="checkbox" checked="{{ trusted }}" onChange="{{ toggleTrust }}"><span>{{ trustLabel }}</span></label>'''

INSTALL_CODE = '''    const risky = st === 'risky';
    v.risky = risky; v.safe = !risky;
    v.trusted = !!S.trusted;
    v.toggleTrust = () => set({ trusted: !S.trusted });
    v.trustLabel = risky ? 'I read the finding and still want to add it' : 'I read it and trust this source';
    v.addDisabled = !S.trusted;
    v.addHint = S.trusted ? 'It goes into your Jackfield library. Then choose which agents get it, in the Skills table, with a preview.' : (risky ? 'Tick the box above to add it anyway.' : 'Tick the box above first. You decide what to trust.');
'''


def install_a(file='TA-01-Install.dc.html', title='Install · Steps'):
    body = '''        <sc-if value="{{ isDone }}" hint-placeholder-val="{{ false }}">
          <div class="tp-verdict good" role="status" style="margin-bottom: 16px"><div><h3>Added frontend-design to your library</h3><p class="tp-p">It isn’t on for any agent yet. <a href="ATA-01-Skills.dc.html">Open it in the Skills table</a> to choose where it goes.</p></div></div>
        </sc-if>
        <div class="tp-stack">
''' + step(1, 'Where from', '''  <div class="tp-seg" role="group" aria-label="Where from" style="margin: 6px 0 14px">
    <button type="button" aria-pressed="{{ srcReg }}" onClick="{{ pickReg }}">skills.sh registry</button>
    <button type="button" aria-pressed="{{ srcCmd }}" onClick="{{ pickCmd }}">Package command</button>
    <button type="button" aria-pressed="{{ srcDir }}" onClick="{{ pickDir }}">Folder on this computer</button>
  </div>
  <sc-if value="{{ srcReg }}" hint-placeholder-val="{{ true }}">
    <label for="i-q" class="tp-label">Search skills.sh</label>
    <input id="i-q" class="tp-input" type="search" value="frontend">
    <sc-if value="{{ offline }}" hint-placeholder-val="{{ false }}">
      <p class="tp-p" role="status" style="margin-top: 10px; color: var(--warn)">Couldn’t reach skills.sh. Showing the list saved 3 days ago. <button type="button" class="sm-btn" style="height: 28px; padding: 0 10px" onClick="{{ retry }}">Try again</button></p>
    </sc-if>
    <div class="tp-box" style="margin-top: 12px"><table class="tp-tbl"><caption class="tp-sr">Registry results</caption><thead><tr><th scope="col">Skill</th><th scope="col">From</th><th scope="col">Installs</th><th scope="col"><span class="tp-sr">Action</span></th></tr></thead><tbody>
      <tr class="{{ rowSel }}"><td><strong>frontend-design</strong></td><td class="tp-mono">anthropics/skills</td><td>41,800</td><td><button type="button" class="sm-btn" onClick="{{ review }}">Review</button></td></tr>
      <tr><td><strong>web-design-guidelines</strong></td><td class="tp-mono">vercel-labs/agent-skills</td><td>22,140</td><td><button type="button" class="sm-btn" onClick="{{ review }}">Review</button></td></tr>
      <tr><td><strong>frontend-patterns</strong></td><td class="tp-mono">community/frontend</td><td>2,310</td><td><button type="button" class="sm-btn" onClick="{{ review }}">Review</button></td></tr>
    </tbody></table></div>
  </sc-if>
  <sc-if value="{{ srcCmd }}" hint-placeholder-val="{{ false }}">
    <p role="note" class="tp-p" style="margin: 0 0 12px; color: var(--warn)">Running this package command can execute third-party code and change files. Review the source and command before running it. Jackfield can’t show the files first.</p>
    <div class="tp-grid2">
      <div><label for="i-src" class="tp-label">Source</label><input id="i-src" class="tp-input tp-mono" value="anthropics/skills" style="max-width: none"><p class="sm-hint" style="margin: 4px 0 0">A GitHub repository holding skills.</p></div>
      <div><label for="i-run" class="tp-label">Runner</label><select id="i-run" class="sm-select" style="min-width: 0; width: 100%"><option>npx</option><option>pnpm</option><option>yarn</option><option>bunx</option></select></div>
      <div><label for="i-dest" class="tp-label">Destination</label><select id="i-dest" class="sm-select" style="min-width: 0; width: 100%"><option>Global</option><option>Project</option></select></div>
      <div><label for="i-ag" class="tp-label">Agents</label><input id="i-ag" class="tp-input tp-mono" value="claude-code" style="max-width: none"><p class="sm-hint" style="margin: 4px 0 0">Optional, comma separated.</p></div>
      <div><label for="i-only" class="tp-label">Only this skill</label><input id="i-only" class="tp-input tp-mono" value="frontend-design" style="max-width: none"></div>
      <div role="group" aria-label="Options"><span class="tp-label">Options</span><label class="tp-check tp-row" style="gap: 8px; font-size: 14px"><input type="checkbox"> Copy instead of link</label><label class="tp-check tp-row" style="gap: 8px; font-size: 14px"><input type="checkbox"> List only</label></div>
    </div>
    <div class="tp-row" style="margin-top: 12px; background: var(--raise); border-radius: 10px; padding: 8px 12px"><code class="tp-mono" style="flex: 1 1 300px">npx skills add anthropics/skills --skill frontend-design --agent claude-code --global</code><button type="button" class="sm-btn sm-btn--sm">Copy command</button></div>
    <p class="sm-hint" style="margin: 8px 0 0">Run stays disabled until the preview matches these settings.</p>
    <div class="tp-row" style="margin-top: 12px"><button type="button" class="sm-btn">Preview command</button><button type="button" class="sm-btn sm-btn--primary">Run command</button></div>
  </sc-if>
  <sc-if value="{{ srcDir }}" hint-placeholder-val="{{ false }}">
    <p class="tp-p">Choose a folder that holds a <span class="tp-mono">SKILL.md</span>, or a folder of skill folders.</p>
    <div class="tp-row" style="margin-top: 10px"><button type="button" class="sm-btn" onClick="{{ review }}">Choose a folder…</button><span class="sm-hint">At most 20 skill documents up to 512 KiB each are shown; companion files are not.</span></div>
  </sc-if>''', 'i-1') + '\n' + step(2, 'Review what you’d add', '''  <sc-if value="{{ noReview }}" hint-placeholder-val="{{ false }}">
    <p class="sm-hint" style="margin: 0">Pick a skill above. You’ll see its files, its checks and where it came from before anything is added.</p>
  </sc-if>
  <sc-if value="{{ hasReview }}" hint-placeholder-val="{{ true }}">
  ''' + REVIEW + TRUST + '''
  </sc-if>''', 'i-2', '{{ reviewStyle }}') + '\n' + step(3, 'Add it', '''  <div class="tp-row" style="margin-top: 4px">
    <button type="button" class="sm-btn sm-btn--accent" disabled="{{ addDisabled }}" onClick="{{ addIt }}">Add frontend-design to my library</button>
  </div>
  <p class="sm-hint" style="margin: 10px 0 0">{{ addHint }}</p>''', 'i-3', '{{ reviewStyle }}') + '''
        </div>
  <sc-if value="{{ isDone }}" hint-placeholder-val="{{ false }}"><div role="status" class="sm-undo"><span>Added frontend-design to your library. To remove it, move it to Trash from its page.</span><button type="button" class="sm-undo__x" aria-label="Dismiss" onClick="{{ dismiss }}">''' + ICON_X + '''</button></div></sc-if>'''
    code = INSTALL_CODE + '''    const src = S.src || 'reg';
    v.srcReg = src === 'reg'; v.srcCmd = src === 'cmd'; v.srcDir = src === 'dir';
    v.pickReg = () => set({ src: 'reg' }); v.pickCmd = () => set({ src: 'cmd' }); v.pickDir = () => set({ src: 'dir' });
    v.offline = st === 'offline';
    v.retry = () => go('choose');
    const reviewing = st === 'review' || st === 'risky' || st === 'added';
    v.noReview = !reviewing; v.hasReview = reviewing;
    v.reviewStyle = reviewing ? '' : 'opacity: .6';
    v.rowSel = reviewing ? 'sel' : '';
    v.review = () => go('review');
    v.isDone = st === 'added' && !S.undone;
    v.addIt = () => go('added', { undone: false });
    v.undo = () => go('review', { trusted: false });
    v.dismiss = () => set({ undone: true });
'''
    return add(page(file=file, title=title, tool='install', h1='Install',
                    lede='Bring a skill in from the skills.sh registry, a package command or a folder. You read it and its checks before anything is added.',
                    body=body, code=code, states=['choose', 'offline', 'review', 'risky', 'added'], default='review', height=1700))


def install_b():
    body = '''        <div class="tp-stack">
          <section class="step" aria-labelledby="b-1" style="padding: 26px 26px 22px">
            <h2 id="b-1" style="font-size: 18px">What do you want to add?</h2>
            <label for="b-in" class="tp-sr">Paste a name, address, command or folder</label>
            <input id="b-in" class="tp-input tp-mono" style="max-width: none; height: 48px; font-size: 14px; margin-top: 8px" value="https://github.com/anthropics/skills/tree/main/skills/frontend-design">
            <p class="tp-row" style="margin: 10px 0 0; font-size: 13.5px; color: var(--ink-2)"><span class="pill info">GitHub folder</span>Recognised. You can also paste a skills.sh name, an <span class="tp-mono">npx skills add</span> command, or drop a folder here.</p>
          </section>
          <section class="step" aria-labelledby="b-2">
            <h2 id="b-2">frontend-design</h2>
''' + REVIEW + TRUST + '''
            <div class="tp-row" style="margin-top: 16px"><button type="button" class="sm-btn sm-btn--accent" disabled="{{ addDisabled }}">Add to my library</button><span class="sm-hint">{{ addHint }}</span></div>
          </section>
        </div>'''
    return add(page(file='T7-Install-B-Box.dc.html', title='Install · B · One box', tool='install', h1='Install',
                    lede='Paste anything that points at a skill. Jackfield works out what it is and shows you what it would add.',
                    body=body, code=INSTALL_CODE, states=['review', 'risky'], height=1250))


def install_c():
    body = '''        <div class="tp-ld" style="grid-template-columns: minmax(0, 300px) minmax(0, 1fr)">
          <div>
            <label for="c-q" class="tp-label">Search skills.sh</label>
            <input id="c-q" class="tp-input" type="search" value="frontend">
            <div class="tp-row" style="gap: 6px; margin: 10px 0"><button type="button" class="tp-chip" aria-pressed="true">Registry</button><button type="button" class="tp-chip" aria-pressed="false">Command</button><button type="button" class="tp-chip" aria-pressed="false">Folder</button></div>
            <div class="tp-list" role="group" aria-label="Results">
              <button type="button" aria-pressed="true"><strong>frontend-design</strong><span>anthropics/skills · 41,800 installs</span></button>
              <button type="button" aria-pressed="false"><strong>web-design-guidelines</strong><span>vercel-labs/agent-skills · 22,140</span></button>
              <button type="button" aria-pressed="false"><strong>frontend-patterns</strong><span>community/frontend · 2,310</span></button>
              <button type="button" aria-pressed="false"><strong>react-best-practices</strong><span>vercel-labs/agent-skills · 19,600</span></button>
            </div>
          </div>
          <section class="step" aria-labelledby="c-2" style="position: sticky; top: 16px">
            <h2 id="c-2" style="font-size: 18px">frontend-design</h2>
''' + REVIEW + TRUST + '''
            <div class="tp-row" style="margin-top: 16px"><button type="button" class="sm-btn sm-btn--accent" disabled="{{ addDisabled }}">Add to my library</button></div>
            <p class="sm-hint" style="margin: 8px 0 0">{{ addHint }}</p>
          </section>
        </div>'''
    return add(page(file='T7-Install-C-Browse.dc.html', title='Install · C · Browse and review', tool='install', h1='Install',
                    lede='Browse on the left, read on the right. Nothing is added until you say so.',
                    body=body, code=INSTALL_CODE, states=['review', 'risky'], height=1150, wide=True))


# ---------------------------------------------------------------- Templates
def templates():
    body = '''        <div class="tp-ld">
          <div class="tp-stack" style="gap: 10px">
            <div class="tp-list" role="group" aria-label="Templates">
              <p class="sm-cap" style="padding: 6px 12px 2px">Built in</p>
              <sc-for list="{{ builtIn }}" as="t" hint-placeholder-count="1"><button type="button" aria-pressed="{{ t.on }}" onClick="{{ t.pick }}"><strong>{{ t.name }}</strong><span>{{ t.note }}</span></button></sc-for>
              <p class="sm-cap" style="padding: 10px 12px 2px">Yours</p>
              <sc-if value="{{ noOwn }}" hint-placeholder-val="{{ false }}"><p class="sm-hint" style="padding: 2px 12px 8px; margin: 0">None yet. Save a layout you reuse.</p></sc-if>
              <sc-for list="{{ own }}" as="t" hint-placeholder-count="2"><button type="button" aria-pressed="{{ t.on }}" onClick="{{ t.pick }}"><strong>{{ t.name }}</strong><span>{{ t.note }}</span></button></sc-for>
            </div>
            <button type="button" class="sm-btn" onClick="{{ newOne }}">New template</button>
          </div>
          <div>
            <sc-if value="{{ viewing }}" hint-placeholder-val="{{ true }}">
              <section class="step" aria-labelledby="tm-h">
                <h2 id="tm-h" style="font-size: 18px">{{ cur.name }}</h2>
                <p class="sm-hint" style="margin: 0 0 12px">{{ cur.where }}</p>
                <pre class="tp-code"><sc-for list="{{ cur.lines }}" as="l" hint-placeholder-count="8"><div><span class="ln">{{ l.n }}</span>{{ l.t }}</div></sc-for></pre>
                <div class="tp-row" style="margin-top: 14px"><a class="sm-btn sm-btn--accent" href="A06-New-Skill.dc.html" style="text-decoration: none">Use for a new skill</a><button type="button" class="sm-btn" onClick="{{ newOne }}">Copy into a new template</button></div>
                <sc-if value="{{ cur.ownFile }}" hint-placeholder-val="{{ false }}"><p class="sm-hint" style="margin: 12px 0 0">To remove one of your templates, delete its file from the templates folder. Jackfield never deletes it for you.</p></sc-if>
              </section>
            </sc-if>
            <sc-if value="{{ making }}" hint-placeholder-val="{{ false }}">
              <section class="step" aria-labelledby="tm-new">
                <h2 id="tm-new" style="font-size: 18px">New template</h2>
                <div class="tp-stack" style="gap: 14px; margin-top: 8px">
                  <div><label for="tm-name" class="tp-label">Name</label><input id="tm-name" class="tp-input" value="{{ newName }}" onInput="{{ onName }}" aria-describedby="tm-rule"><p id="tm-rule" class="sm-hint" style="margin: 6px 0 0; color: {{ ruleColor }}">{{ ruleText }}</p></div>
                  <div><label for="tm-body" class="tp-label">Text</label><textarea id="tm-body" class="tp-area tp-mono" style="max-width: none; min-height: 200px">## When to use it

## Steps
1.

## Example
</textarea><p class="sm-hint" style="margin: 6px 0 0">Write <span class="tp-mono">{name}</span> where the new skill’s name should go. It is the only placeholder.</p></div>
                  <div class="tp-row"><button type="button" class="sm-btn sm-btn--accent" disabled="{{ badName }}" onClick="{{ save }}">Save template</button><button type="button" class="sm-btn" onClick="{{ cancel }}">Cancel</button></div>
                </div>
              </section>
            </sc-if>
          </div>
        </div>
  <sc-if value="{{ saved }}" hint-placeholder-val="{{ false }}"><div role="status" class="sm-undo"><span>Saved the template api-endpoint.</span><button type="button" class="sm-undo__x" aria-label="Dismiss" onClick="{{ dismiss }}">''' + ICON_X + '''</button></div></sc-if>'''
    code = '''    const T = {
      'Default': { note: 'Header and one paragraph', where: 'Built in. It can’t be changed. {name} becomes the new skill’s name.', lines: ['---', 'name: {name}', 'description: A concise one-line summary of what this skill does.', 'metadata:', '  category: uncategorized', '---', '', '# {name}', '', 'Explain what the skill does, when it should be invoked, and how it behaves.'] },
      'review-checklist': { note: 'Yours · 11 lines', where: 'Yours. Saved in ~/.local/share/jackfield/templates/review-checklist.md', own: true, lines: ['---', 'name: {name}', 'description: Review a change for bugs and missing tests.', '---', '', '## Look for', '- Bugs and risky patterns', '- Missing tests', '', '## Report', 'One line per finding, most severe first.'] },
      'api-endpoint': { note: 'Yours · 10 lines', where: 'Yours. Saved in ~/.local/share/jackfield/templates/api-endpoint.md', own: true, lines: ['---', 'name: {name}', 'description: Describe one API endpoint.', '---', '', '## Request', '', '## Response', '', '## Errors'] }
    };
    const empty = st === 'no templates of yours';
    const sel = S.sel || (st === 'yours' ? 'review-checklist' : 'Default');
    const mk = (n) => ({ name: n, note: T[n].note, on: sel === n && st !== 'new', pick: () => set({ sel: n, st: st === 'new' ? 'built-in' : S.st, stFor: P.state ?? null }) });
    v.builtIn = ['Default'].map(mk);
    v.own = empty ? [] : ['review-checklist', 'api-endpoint'].filter(n => n !== 'api-endpoint' || st === 'saved').map(mk);
    if (!empty && st !== 'saved') v.own = [mk('review-checklist')];
    v.noOwn = v.own.length === 0;
    const c = T[sel];
    v.cur = { name: sel, where: c.where, ownFile: !!c.own, lines: c.lines.map((t, i) => ({ n: i + 1, t })) };
    v.making = st === 'new'; v.viewing = !v.making;
    v.newOne = () => go('new', { newName: S.newName ?? 'api-endpoint' });
    const name = S.newName ?? 'api-endpoint';
    const ok = /^[a-z0-9]+(-[a-z0-9]+)*$/.test(name) && name.length <= 64;
    const taken = ['review-checklist'].includes(name);
    v.newName = name; v.onName = (e) => set({ newName: e.target.value });
    v.badName = !ok || taken;
    v.ruleText = !name ? 'Give it a name.' : taken ? 'You already have a template called ' + name + '.' : ok ? 'Lowercase letters, numbers and dashes. ✓' : 'Use lowercase letters, numbers and dashes only, like api-endpoint.';
    v.ruleColor = (!ok || taken) ? 'var(--bad)' : 'var(--mute)';
    v.save = () => go('saved', { sel: 'api-endpoint' });
    v.cancel = () => go('built-in');
    v.saved = st === 'saved' && !S.gone; v.dismiss = () => set({ gone: true });'''
    return add(page(file='TA-02-Templates.dc.html', title='Templates', tool='templates', h1='Templates',
                    lede='Starting layouts for new skills. New skill offers your templates plus the built-in default, which can’t be changed.',
                    body=body, code=code, states=['built-in', 'yours', 'new', 'saved', 'no templates of yours'], height=1100))


# ---------------------------------------------------------------- Profiles
def profiles():
    body = '''        <div class="tp-ld">
          <div class="tp-stack" style="gap: 10px">
            <sc-if value="{{ hasProfiles }}" hint-placeholder-val="{{ true }}">
              <div class="tp-list" role="group" aria-label="Profiles">
                <sc-for list="{{ list }}" as="p" hint-placeholder-count="3"><button type="button" aria-pressed="{{ p.on }}" onClick="{{ p.pick }}"><strong>{{ p.name }}</strong><span>{{ p.note }}</span></button></sc-for>
              </div>
            </sc-if>
            <button type="button" class="sm-btn">New profile</button>
            <p class="sm-hint" style="margin: 0">Suggest a profile for a project with AI: not drawn in Round 9 yet (see the plan).</p>
          </div>
          <div class="tp-stack">
            <sc-if value="{{ isEmpty }}" hint-placeholder-val="{{ false }}">
              <section class="step"><h2 style="font-size: 18px">No profiles yet</h2><p class="tp-p">A profile is a named list of skills, like “Frontend work”. Turning it on turns on each of its skills for the agents you pick, with a preview first. It never installs or deletes anything.</p><div class="tp-row" style="margin-top: 14px"><button type="button" class="sm-btn sm-btn--accent">New profile</button></div></section>
            </sc-if>
            <sc-if value="{{ hasProfiles }}" hint-placeholder-val="{{ true }}">
            <section class="step" aria-labelledby="pf-h">
              <div class="tp-row" style="justify-content: space-between; align-items: flex-start">
                <div><h2 id="pf-h" style="font-size: 18px; margin: 0">Frontend work</h2><p class="sm-hint" style="margin: 2px 0 0">For the web project. 6 skills, for Claude Code and Codex.</p></div>
                <div class="tp-row" style="gap: 8px"><button type="button" class="sm-btn">Edit</button><button type="button" class="sm-btn">Delete…</button></div>
              </div>
              <div class="tp-box" style="margin-top: 14px"><table class="tp-tbl"><caption class="tp-sr">Skills in Frontend work</caption><thead><tr><th scope="col">Skill</th><th scope="col"><span class="agm" data-a="Claude Code" aria-hidden="true"></span> Claude Code</th><th scope="col"><span class="agm" data-a="Codex" aria-hidden="true"></span> Codex</th></tr></thead><tbody>
                <tr><td><strong>frontend-design</strong></td><td><span class="pill ok">On</span></td><td><span class="pill off">Off</span></td></tr>
                <tr><td><strong>web-design-guidelines</strong></td><td><span class="pill ok">On</span></td><td><span class="pill ok">On</span></td></tr>
                <tr><td><strong>react-best-practices</strong></td><td><span class="pill off">Off</span></td><td><span class="pill off">Off</span></td></tr>
                <tr><td><strong>webapp-testing</strong></td><td><span class="pill warn">Different</span></td><td><span class="pill ok">On</span></td></tr>
                <tr><td><strong>ui-craft</strong></td><td><span class="pill unk">Not installed</span></td><td><span class="pill unk">Not installed</span></td></tr>
                <tr><td><strong>frontend-patterns</strong></td><td><span class="pill ok">On</span></td><td><span class="pill off">Off</span></td></tr>
              </tbody></table></div>
              <div class="tp-row" style="margin-top: 16px"><button type="button" class="sm-btn sm-btn--accent" onClick="{{ preview }}">Turn on Frontend work…</button><span class="sm-hint">Shows exactly what changes first.</span></div>
            </section>
            </sc-if>
            <sc-if value="{{ isPreview }}" hint-placeholder-val="{{ false }}">
              <section class="step" aria-labelledby="pf-pv" style="border-color: var(--accent)">
                <h2 id="pf-pv" tabindex="-1">Turn on Frontend work</h2>
                <ul class="tp-p" style="margin: 6px 0 0; padding-left: 18px; display: flex; flex-direction: column; gap: 4px">
                  <li><strong>Turns on 4 copies:</strong> frontend-design and frontend-patterns in Codex, react-best-practices in Claude Code and Codex.</li>
                  <li>Already on: 5 copies. Nothing else changes.</li>
                  <li><strong>Can’t turn on</strong> ui-craft: it isn’t installed in either agent. Profiles never install. <a href="TA-01-Install.dc.html">Install it</a></li>
                  <li>webapp-testing is different in Claude Code. It stays as it is; <a href="A08-Needs-Attention.dc.html">fix it in Needs attention</a>.</li>
                </ul>
                <div class="tp-row" style="margin-top: 16px"><button type="button" class="sm-btn sm-btn--primary" onClick="{{ apply }}">Turn on 4 copies</button><button type="button" class="sm-btn" onClick="{{ cancel }}">Cancel</button></div>
              </section>
            </sc-if>
          </div>
        </div>
''' + undo('isApplied', 'Turned on 4 copies for Frontend work.', 'undo', 'dismiss')
    code = '''    const L = [['Frontend work', '6 skills · Claude Code, Codex'], ['Writing docs', '3 skills · Claude Code'], ['Release day', '4 skills · all agents']];
    const sel = S.sel || 'Frontend work';
    v.list = L.map(([n, note]) => ({ name: n, note, on: sel === n, pick: () => set({ sel: n }) }));
    v.isEmpty = st === 'no profiles'; v.hasProfiles = !v.isEmpty;
    v.isPreview = st === 'preview';
    v.preview = () => go('preview'); v.cancel = () => go('view');
    v.apply = () => go('turned on', { gone: false });
    v.isApplied = st === 'turned on' && !S.gone;
    v.undo = () => go('view'); v.dismiss = () => set({ gone: true });'''
    return add(page(file='TA-03-Profiles.dc.html', title='Profiles', tool='profiles', h1='Profiles',
                    lede='Named sets of skills you turn on together, such as everything you use for frontend work. A profile only turns skills on. It never installs, deletes or changes their text.',
                    body=body, code=code, states=['view', 'preview', 'turned on', 'no profiles'], height=1250))


# ---------------------------------------------------------------- Update from folder
def update_from_folder():
    body = '''        <div class="tp-stack">
''' + step(1, 'Which copy to update', '''  <div class="tp-row" style="align-items: flex-end; gap: 16px">
    <div><label for="u-skill" class="tp-label">Skill</label><select id="u-skill" class="sm-select"><option>code-review</option><option>uxui-workflow</option></select></div>
  </div>
  <fieldset style="border: 0; padding: 0; margin: 14px 0 0"><legend class="tp-label">Copy</legend>
    <div class="tp-stack" style="gap: 6px">
      <label class="tp-row" style="gap: 10px; font-size: 14px"><input type="radio" name="u-copy" checked><span class="agm" data-a="Claude Code" aria-hidden="true"></span><span>Claude Code</span><span class="tp-mono" style="color: var(--mute)">~/.claude/skills/code-review</span></label>
      <label class="tp-row" style="gap: 10px; font-size: 14px"><input type="radio" name="u-copy"><span class="agm" data-a="Codex" aria-hidden="true"></span><span>Codex</span><span class="tp-mono" style="color: var(--mute)">~/.codex/skills/code-review</span></label>
      <label class="tp-row" style="gap: 10px; font-size: 14px"><input type="radio" name="u-copy"><span class="agm" data-a="Shared folder" aria-hidden="true"></span><span>Shared folder</span><span class="tp-mono" style="color: var(--mute)">~/.agents/skills/code-review</span></label>
    </div>
  </fieldset>
  <p class="sm-hint" style="margin: 10px 0 0">Only this one copy changes. To bring the others along afterwards, use Make match in the Skills table.</p>''', 'u-1') + '\n' + step(2, 'Choose the newer folder and review it', '''  <div class="tp-row"><button type="button" class="sm-btn" onClick="{{ review }}">Choose a folder…</button><span class="tp-mono" style="color: var(--ink-2)">{{ folder }}</span></div>
  <sc-if value="{{ reviewing }}" hint-placeholder-val="{{ true }}">
    <p class="tp-p" style="margin-top: 14px"><strong>3 files change.</strong> SKILL.md changes (6 lines added, 2 removed), checklist.md is new, old-notes.md goes away.</p>
    <div class="tp-box" style="margin-top: 10px"><table class="tp-tbl"><caption class="tp-sr">Files that change</caption><thead><tr><th scope="col">File</th><th scope="col">Change</th></tr></thead><tbody>
      <tr><td class="tp-mono">SKILL.md</td><td><span class="pill info">Changed</span> +6 −2</td></tr>
      <tr><td class="tp-mono">checklist.md</td><td><span class="pill info">New</span> 24 lines</td></tr>
      <tr><td class="tp-mono">old-notes.md</td><td><span class="pill warn">Goes away</span> kept in the snapshot</td></tr>
    </tbody></table></div>
    <p class="sm-cap" style="margin: 14px 0 6px">SKILL.md</p>
    <pre class="tp-code"><div><span class="ln">3</span>description: Review a diff for bugs and missing tests before you commit.</div><div><span class="ln">12</span>## Steps</div><div class="del"><span class="ln">13</span>1. Read the diff.</div><div class="add"><span class="ln">13</span>1. Read the diff and the tests that cover it.</div><div class="add"><span class="ln">14</span>2. Work through checklist.md.</div><div class="del"><span class="ln">14</span>2. Note anything odd.</div><div class="add"><span class="ln">15</span>3. Report findings, most severe first.</div></pre>
    <ul style="list-style: none; margin: 14px 0 0; padding: 0; display: flex; flex-direction: column; gap: 8px; font-size: 14px; color: var(--ink-2)">
      <li class="tp-row" style="gap: 10px"><span class="pill ok">Valid</span>Still a valid skill.</li>
      <li class="tp-row" style="gap: 10px"><span class="pill ok">Nothing risky found</span>Jackfield’s scan read all 3 files.</li>
    </ul>
  </sc-if>''', 'u-2', '{{ s2style }}') + '\n' + step(3, 'Apply', '''  <sc-if value="{{ moved }}" hint-placeholder-val="{{ false }}">
    <p role="alert" class="tp-err" style="margin-bottom: 12px">''' + ICON_ERR + '''<span>The Claude Code copy changed on disk after you reviewed it. Nothing was replaced. Review it again.</span></p>
  </sc-if>
  <div class="tp-row"><button type="button" class="sm-btn sm-btn--accent" disabled="{{ cantApply }}" onClick="{{ apply }}">{{ applyLabel }}</button><button type="button" class="sm-btn" onClick="{{ cancel }}">Cancel review</button></div>
  <p class="sm-hint" style="margin: 10px 0 0">A full copy of the folder as it is now is kept first, so you can roll back. To have AI explain the change or test old vs new, see <a href="TA-44-Update-review-AI.dc.html">TA-44</a>.</p>
  <details style="margin-top: 14px; border-top: 1px solid var(--line-subtle); padding-top: 8px">
    <summary>Earlier versions of this copy (3)</summary>
    <div class="tp-runs"><ul>
      <li><span style="min-width: 130px">22 Nov, 14:05</span><span style="flex: 1 1 200px">Before an edit in Jackfield</span><button type="button" class="sm-btn" style="height: 28px">Review a roll back…</button></li>
      <li><span style="min-width: 130px">12 Nov, 09:40</span><span style="flex: 1 1 200px">Before Update from folder</span><button type="button" class="sm-btn" style="height: 28px">Review a roll back…</button></li>
      <li><span style="min-width: 130px">3 Nov, 18:12</span><span style="flex: 1 1 200px">Before Shorten with AI (claude-haiku-5-5)</span><button type="button" class="sm-btn" style="height: 28px">Review a roll back…</button></li>
    </ul></div>
    <p class="sm-hint" style="margin: 6px 0 0">The newest five are kept for each copy.</p>
  </details>''', 'u-3', '{{ s2style }}') + '''
        </div>
  <sc-if value="{{ isDone }}" hint-placeholder-val="{{ false }}"><div role="status" class="sm-undo"><span>Replaced the Claude Code copy of code-review. To go back, review a roll back under Earlier versions.</span><button type="button" class="sm-undo__x" aria-label="Dismiss" onClick="{{ dismiss }}">''' + ICON_X + '''</button></div></sc-if>'''
    code = '''    const reviewing = st !== 'choose';
    v.reviewing = reviewing; v.folder = reviewing ? '~/src/team-skills/code-review' : 'No folder chosen';
    v.s2style = reviewing ? '' : 'opacity: .6';
    v.review = () => go('review');
    v.moved = st === 'changed on disk';
    v.cantApply = !reviewing || v.moved;
    v.applyLabel = v.moved ? 'Review again first' : 'Replace the Claude Code copy';
    v.apply = () => go('applied', { gone: false });
    v.cancel = () => go('choose');
    v.isDone = st === 'applied' && !S.gone;
    v.undo = () => go('review'); v.dismiss = () => set({ gone: true });'''
    return add(page(file='TA-04-Update-from-folder.dc.html', title='Update from folder', tool='source-update', h1='Update from folder',
                    lede='Replace one copy of a skill with a newer version from a folder, for example one you pulled from your team’s repository. You see every file that changes first.',
                    body=body, code=code, states=['choose', 'review', 'changed on disk', 'applied'], default='review', height=1750))


# ---------------------------------------------------------------- Skill copies (batch)
def skill_copies():
    rows = [
        ('code-review', 'Claude Code', '~/.claude/skills/code-review', 'ok', 'On', 'review'),
        ('code-review', 'Codex', '~/.codex/skills/code-review', 'warn', 'Different', 'review'),
        ('debugging-and-error-recovery', 'Claude Code', '~/.claude/skills/debugging-and-error-recovery', 'ok', 'On', ''),
        ('frontend-design', 'Claude Code', '~/.claude/skills/frontend-design', 'ok', 'On', 'frontend'),
        ('frontend-design', 'Codex', '~/.codex/skills/frontend-design', 'ok', 'On', 'frontend'),
        ('ui-craft', 'Cursor', '~/.cursor/skills/ui-craft', 'ok', 'On', 'frontend'),
        ('test-driven-development', 'OpenCode', '~/.config/opencode/skills/test-driven-development', 'ok', 'On', ''),
        ('uxui-workflow', 'Shared folder', '~/.agents/skills/uxui-workflow', 'bad', 'Can’t read', 'design'),
    ]
    code = '''    const ROWS = %s;
    const filt = S.filt || 'All';
    const base = st === 'browse' ? [] : [3, 4, 5];
    const sel = S.sel || base;
    const shown = ROWS.map((r, i) => ({ i, r })).filter(({ r }) => filt === 'All' || r[4] === filt);
    v.rows = shown.map(({ i, r }) => ({ skill: r[0], agent: r[1], path: r[2], cls: 'pill ' + r[3], word: r[4], tag: r[5], hasTag: !!r[5], checked: sel.includes(i), rowCls: sel.includes(i) ? 'sel' : '', label: 'Select ' + r[0] + ' in ' + r[1], toggle: () => set({ sel: sel.includes(i) ? sel.filter(x => x !== i) : sel.concat(i) }) }));
    const count = (w) => ROWS.filter(r => w === 'All' || r[4] === w).length;
    v.chips = ['All', 'On', 'Off', 'Different', 'Can’t read'].map(w => ({ w, n: w === 'All' ? 186 : ({ 'On': 172, 'Off': 11, 'Different': 2, 'Can’t read': 1 })[w], on: filt === w, pick: () => set({ filt: w }) }));
    v.nSel = sel.length; v.hasSel = sel.length > 0 && !['done', 'partly done'].includes(st);
    v.selText = sel.length === 1 ? '1 copy selected' : sel.length + ' copies selected';
    v.clearSel = () => set({ sel: [] });
    v.isPreview = st === 'preview';
    v.preview = () => go('preview', { sel });
    v.cancel = () => go('selected', { sel });
    v.apply = () => go('done', { sel, gone: false });
    v.isDone = st === 'done' && !S.gone;
    v.isPartly = st === 'partly done';
    v.undo = () => go('selected', { sel }); v.dismiss = () => set({ gone: true });''' % json.dumps(rows, ensure_ascii=False)
    body = '''        <div class="tp-row" style="justify-content: space-between; margin-bottom: 12px">
          <div class="tp-row" style="gap: 6px" role="group" aria-label="Show">
            <sc-for list="{{ chips }}" as="c" hint-placeholder-count="5"><button type="button" class="tp-chip" aria-pressed="{{ c.on }}" onClick="{{ c.pick }}">{{ c.w }} <b>{{ c.n }}</b></button></sc-for>
          </div>
          <label for="sc-q" class="tp-sr">Filter copies</label><input id="sc-q" class="tp-input" type="search" placeholder="Filter by name, agent or tag" style="max-width: 260px; height: 34px">
        </div>
        <sc-if value="{{ isPartly }}" hint-placeholder-val="{{ false }}">
          <div class="tp-verdict bad" role="alert" style="margin-bottom: 12px"><div><h3>Turned off 2 of 3 copies</h3><p class="tp-p">Couldn’t change ui-craft in Cursor: its folder is read-only. The other two are off and can be undone. <button type="button" class="sm-btn" style="height: 28px; padding: 0 10px">Try ui-craft again</button></p></div></div>
        </sc-if>
        <div class="tp-box"><table class="tp-tbl tp-cards"><caption class="tp-sr">Skill copies. 186 copies, showing 8.</caption><thead><tr><th scope="col"><span class="tp-sr">Select</span></th><th scope="col">Skill</th><th scope="col">Agent</th><th scope="col">Folder</th><th scope="col">State</th><th scope="col">Tags</th></tr></thead><tbody>
          <sc-for list="{{ rows }}" as="r" hint-placeholder-count="8">
            <tr class="{{ r.rowCls }}"><td><input type="checkbox" checked="{{ r.checked }}" onChange="{{ r.toggle }}" aria-label="{{ r.label }}"></td><td><strong>{{ r.skill }}</strong></td><td><span class="tp-row" style="gap: 6px; flex-wrap: nowrap"><span class="agm" data-a="{{ r.agent }}" aria-hidden="true"></span>{{ r.agent }}</span></td><td class="tp-mono tp-c-path" style="color: var(--mute)">{{ r.path }}</td><td class="tp-c-state"><span class="{{ r.cls }}">{{ r.word }}</span></td><td><sc-if value="{{ r.hasTag }}" hint-placeholder-val="{{ true }}"><span class="pill">{{ r.tag }}</span></sc-if></td></tr>
          </sc-for>
        </tbody></table></div>
        <p class="sm-hint" style="margin: 8px 0 0">Showing 8 of 186 copies. Scroll for more; selection is kept while you filter.</p>
        <sc-if value="{{ hasSel }}" hint-placeholder-val="{{ true }}">
          <div class="tp-bar" role="region" aria-label="Selected copies" style="margin-top: 16px">
            <strong style="margin-right: 4px">{{ selText }}</strong>
            <button type="button" class="sm-btn">Turn on</button>
            <button type="button" class="sm-btn sm-btn--accent" onClick="{{ preview }}">Turn off…</button>
            <button type="button" class="sm-btn">Copy to…</button>
            <button type="button" class="sm-btn">Tags…</button>
            <button type="button" class="sm-btn">Move to Trash…</button>
            <span style="flex: 1 1 auto"></span>
            <button type="button" class="sm-btn" onClick="{{ clearSel }}">Clear</button>
          </div>
        </sc-if>
''' + undo('isDone', 'Turned off 3 copies.', 'undo', 'dismiss')
    overlay = '''  <sc-if value="{{ isPreview }}" hint-placeholder-val="{{ false }}">
    <div class="tp-dlg-bg">
      <section class="tp-dlg" role="dialog" aria-modal="true" aria-labelledby="sc-dlg">
        <h2 id="sc-dlg" tabindex="-1">Turn off 3 copies?</h2>
        <div class="tp-box" style="margin-top: 14px"><table class="tp-tbl"><caption class="tp-sr">What changes</caption><thead><tr><th scope="col">Copy</th><th scope="col">Now</th><th scope="col">After</th></tr></thead><tbody>
          <tr><td><strong>frontend-design</strong> · Claude Code</td><td><span class="pill ok">On</span></td><td><span class="pill off">Off</span></td></tr>
          <tr><td><strong>frontend-design</strong> · Codex</td><td><span class="pill ok">On</span></td><td><span class="pill off">Off</span></td></tr>
          <tr><td><strong>ui-craft</strong> · Cursor</td><td><span class="pill ok">On</span></td><td><span class="pill off">Off</span></td></tr>
        </tbody></table></div>
        <p class="tp-p" style="margin-top: 12px">Nothing else changes. The folders stay where they are: turning a copy off renames its SKILL.md so the agent skips it.</p>
        <div class="tp-row" style="margin-top: 18px; justify-content: flex-end"><button type="button" class="sm-btn" onClick="{{ cancel }}">Cancel</button><button type="button" class="sm-btn sm-btn--primary" onClick="{{ apply }}">Turn off 3 copies</button></div>
        <p class="sm-hint" style="margin: 10px 0 0; text-align: right">Esc cancels. You can undo afterwards.</p>
      </section>
    </div>
  </sc-if>'''
    return add(page(file='TA-05-Skill-copies.dc.html', title='Skill copies', tool='instances', h1='Skill copies',
                    lede='Every copy of every skill, one row per folder on disk. Select several to turn them on or off, copy them, tag them or move them to Trash in one go, with one preview and one Undo.',
                    body=body, code=code, overlay=overlay, states=['browse', 'selected', 'preview', 'done', 'partly done'], default='selected', height=1150, wide=True))


for f in (directory, install_a, install_b, install_c, templates, profiles, update_from_folder, skill_copies):
    f()
