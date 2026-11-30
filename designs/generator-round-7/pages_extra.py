import json
from common import *

PAGES = []


def add(p):
    PAGES.append(p)
    return p


KEYS = [('/', 'Search skills, actions and pages'), ('Ctrl K', 'Search, from anywhere (⌘ K on a Mac)'), ('?', 'Show these shortcuts'),
        ('Esc', 'Close search, a panel or a dialog; cancel a confirm'), ('↑ ↓', 'Move through search results'), ('Enter', 'Open the highlighted result'),
        ('Ctrl S', 'Save while editing (⌘ S on a Mac)'), ('J  K', 'Needs attention: next and previous item'), ('F', 'Needs attention: fix the current item, with a preview')]


def kbd_rows():
    out = []
    for k, d in KEYS:
        ks = ''.join(f'<span class="sm-kbd" style="margin-right: 4px">{p}</span>' for p in k.split())
        out.append(f'<tr><td style="white-space: nowrap">{ks}</td><td>{d}</td></tr>')
    return ''.join(out)


def help_page():
    words = [('ok', 'On', 'The agent has this skill and it is switched on.'), ('off', 'Off', 'The skill is there but switched off. Its files are kept.'),
             ('off', 'Off in agent settings', 'The agent’s own settings switch it off. Change it there, or from the side panel.'),
             ('warn', 'Different', 'This copy’s text differs from the other agents’ copies.'), ('warn', 'Version 1 / Version 2', 'Copies are split evenly between two versions. You choose which wins.'),
             ('bad', 'Can’t read', 'The file is damaged or can’t be opened.'), ('info', 'Linked elsewhere', 'A link to a folder Jackfield won’t follow. The agent may still read it.'),
             ('off', 'Not a skill', 'A file or hidden folder that isn’t a skill, such as README.md.'), ('unk', 'Unknown', 'Jackfield can’t see this, for example whether an agent loaded a skill in a session.'),
             ('off', '–', 'This agent doesn’t have the skill.')]
    wr = ''.join(f'<tr><td style="white-space: nowrap"><span class="pill {c}">{w}</span></td><td>{d}</td></tr>' for c, w, d in words)
    body = '''        <div class="tp-stack">
          <section class="step" aria-labelledby="h-k"><h2 id="h-k">Keyboard shortcuts</h2><p class="sm-hint" style="margin: 0 0 10px">They never fire while you type in a field.</p>
            <div class="tp-box"><table class="tp-tbl"><caption class="tp-sr">Keyboard shortcuts</caption><tbody>''' + kbd_rows() + '''</tbody></table></div></section>
          <section class="step" aria-labelledby="h-w"><h2 id="h-w">What the words in the table mean</h2>
            <div class="tp-box" style="margin-top: 8px"><table class="tp-tbl"><caption class="tp-sr">Status words</caption><tbody>''' + wr + '''</tbody></table></div></section>
          <div class="tp-grid2">
            <section class="tp-stat" aria-labelledby="h-s"><h2 id="h-s" class="sm-cap">Is it safe to click?</h2><p class="tp-p" style="margin: 0">Anything that changes files shows what will change first. Most changes then offer Undo; where Undo isn’t possible, such as Delete permanently, the dialog says so before you confirm. Removed skills go to <a href="A09-Trash-Backups.dc.html">Trash</a> until you empty it.</p></section>
            <section class="tp-stat" aria-labelledby="h-a"><h2 id="h-a" class="sm-cap">About Jackfield</h2><dl class="tp-kv" style="grid-template-columns: minmax(0, 110px) minmax(0, 1fr)"><dt>Version</dt><dd>1.1.0</dd><dt>Its data</dt><dd class="tp-mono">~/.local/share/jackfield</dd><dt>Reachable</dt><dd>Only from this computer (127.0.0.1) unless you start it otherwise. No account, nothing in the cloud.</dd></dl></section>
          </div>
          <p class="tp-p">Something wrong? Run <a href="TA-08-Doctor.dc.html">Doctor</a> first. Its report shows what Jackfield saw. It doesn’t include your skills’ text, but it does list folder paths and skill names, so read it before you share it.</p>
        </div>'''
    overlay = '''  <sc-if value="{{ sheet }}" hint-placeholder-val="{{ false }}">
    <div class="tp-dlg-bg">
      <section class="tp-dlg" role="dialog" aria-modal="true" aria-labelledby="h-dlg" style="max-width: 520px">
        <div class="tp-row" style="justify-content: space-between"><h2 id="h-dlg" tabindex="-1">Keyboard shortcuts</h2><button type="button" class="sm-btn sm-btn--icon" aria-label="Close" onClick="{{ close }}">''' + ICON_X + '''</button></div>
        <div class="tp-box" style="margin-top: 12px"><table class="tp-tbl"><caption class="tp-sr">Keyboard shortcuts</caption><tbody>''' + kbd_rows() + '''</tbody></table></div>
        <p class="sm-hint" style="margin: 10px 0 0"><a href="TA-23-Help.dc.html">All help</a> · Esc closes</p>
      </section>
    </div>
  </sc-if>'''
    code = "    v.sheet = st === 'shortcuts sheet' && !S.closed; v.close = () => set({ closed: true });"
    return add(page(file='TA-23-Help.dc.html', title='Help and shortcuts', h1='Help',
                    lede='Shortcuts, what each word in the Skills table means, and where Jackfield keeps things. Press ? anywhere to see the shortcuts.',
                    body=body, code=code, overlay=overlay, states=['page', 'shortcuts sheet'], current='', height=1400))


def backups():
    crumbs = '<nav aria-label="Breadcrumb" style="display: flex; gap: 8px; font-size: 13px; color: var(--mute); margin-bottom: 6px"><a href="A09-Trash-Backups.dc.html" style="color: var(--mute)">Trash &amp; backups</a><span aria-hidden="true">/</span><span aria-current="page">Backups</span></nav>'
    body = '''        <div class="tp-stack">
          <section class="step" id="b-d" aria-labelledby="b-dh"><h2 id="b-dh">Download a backup</h2>
            <div class="tp-grid2" style="margin-top: 8px">
              <div class="tp-stat"><strong style="color: var(--ink)">Your skills</strong><p class="tp-p" style="margin: 0">Every skill in your Jackfield library, with all its files. About 0.9 MB.</p><button type="button" class="sm-btn" style="align-self: flex-start">Download skills</button></div>
              <div class="tp-stat"><strong style="color: var(--ink)">Everything</strong><p class="tp-p" style="margin: 0">Your skills plus Trash, templates, tags and profiles. About 1.2 MB. Never your AI key.</p><button type="button" class="sm-btn" style="align-self: flex-start">Download everything</button></div>
            </div>
            <p class="sm-hint" style="margin: 10px 0 0">Copies in agent folders (such as ~/.claude/skills) are not in a backup. Last download: 20 Nov.</p>
          </section>
''' + step('', 'Load a backup', '''  <div class="tp-row"><button type="button" class="sm-btn" onClick="{{ choose }}">Choose a backup file…</button><span class="tp-mono" style="color: var(--ink-2)">{{ fileName }}</span></div>
  <sc-if value="{{ reviewing }}" hint-placeholder-val="{{ true }}">
    <fieldset style="border: 0; padding: 0; margin: 14px 0 0"><legend class="tp-label">Load</legend>
      <label class="tp-row" style="gap: 8px; font-size: 14px"><input type="radio" name="b-mode" checked>Skills only</label>
      <label class="tp-row" style="gap: 8px; font-size: 14px; margin-top: 4px"><input type="radio" name="b-mode">Everything in it (also Trash, templates, tags and profiles)</label>
    </fieldset>
    <p class="tp-label" style="margin: 16px 0 6px">What would change in your library</p>
    <div class="tp-grid3">
      <div class="tp-stat"><span class="sm-cap">Added</span><span class="tp-big">12</span><span class="sm-hint">not in your library now</span></div>
      <div class="tp-stat"><span class="sm-cap">Different here</span><span class="tp-big">3</span><span class="sm-hint">kept as they are unless you tick below</span></div>
      <div class="tp-stat"><span class="sm-cap">Unchanged</span><span class="tp-big">127</span><span class="sm-hint">already the same</span></div>
    </div>
    <details style="margin-top: 12px; border-top: 1px solid var(--line-subtle); padding-top: 8px" open><summary>The 3 skills that differ</summary>
      <div class="tp-box" style="margin-top: 8px"><table class="tp-tbl"><caption class="tp-sr">Replaced skills</caption><thead><tr><th scope="col">Skill</th><th scope="col">Now</th><th scope="col">In the backup</th></tr></thead><tbody>
        <tr><td><strong>code-review</strong></td><td>Edited 22 Nov</td><td>From 18 Nov · 2 lines different</td></tr>
        <tr><td><strong>api-design</strong></td><td>Edited 21 Nov</td><td>From 19 Nov · 14 lines different</td></tr>
        <tr><td><strong>release-notes</strong></td><td>Edited 20 Nov</td><td>From 20 Nov · description different</td></tr>
      </tbody></table></div>
    </details>
    <label class="tp-check tp-row" style="gap: 10px; margin-top: 14px; font-size: 14px; color: var(--ink)"><input type="checkbox" checked="{{ replace }}" onChange="{{ toggleReplace }}"><span>Replace these 3 with the backup’s copies</span></label>
    <sc-if value="{{ replace }}" hint-placeholder-val="{{ false }}"><p class="tp-p" style="margin: 6px 0 0 26px; color: var(--warn)">Your current copies of these 3 are overwritten and don’t go to Trash. <a href="#b-d">Download a backup</a> first if you may want them.</p></sc-if>
    <sc-if value="{{ stale }}" hint-placeholder-val="{{ false }}"><p role="alert" class="tp-err" style="margin-top: 12px">''' + ICON_ERR + '''<span>Your library changed after this review, so nothing was loaded. Review it again.</span></p></sc-if>
    <div class="tp-row" style="margin-top: 16px"><button type="button" class="sm-btn sm-btn--accent" onClick="{{ load }}">{{ loadLabel }}</button><button type="button" class="sm-btn" onClick="{{ cancel }}">Cancel</button></div>
    <p class="sm-hint" style="margin: 10px 0 0">Only your Jackfield library changes. Agent folders don’t, until you copy skills to them from the Skills table.</p>
  </sc-if>''', 'b-l') + '''
        </div>
  <sc-if value="{{ loaded }}" hint-placeholder-val="{{ false }}"><div role="status" class="sm-undo"><span>{{ loadedText }}</span><button type="button" class="sm-undo__x" aria-label="Dismiss" onClick="{{ dismiss }}">''' + ICON_X + '''</button></div></sc-if>'''
    code = '''    v.reviewing = st !== 'choose';
    v.fileName = v.reviewing ? 'jackfield-backup-2026-11-20.tar.gz · 1.2 MB' : 'No file chosen';
    v.choose = () => go('review');
    v.stale = st === 'changed since review';
    v.replace = !!S.replace; v.toggleReplace = () => set({ replace: !S.replace });
    v.loadLabel = v.stale ? 'Review again' : (v.replace ? 'Add 12 and replace 3' : 'Add 12 skills');
    v.loadedText = S.replace ? 'Loaded the backup: added 12 skills, replaced 3.' : 'Loaded the backup: added 12 skills. The 3 that differ were kept as they were.';
    v.load = () => v.stale ? go('review') : go('loaded', { gone: false });
    v.cancel = () => go('choose');
    v.loaded = st === 'loaded' && !S.gone; v.dismiss = () => set({ gone: true });'''
    return add(page(file='TA-24-Backups.dc.html', title='Backups', h1='Backups',
                    lede='Download your library, or load a backup. Loading always shows what would be added and replaced first.',
                    body=body, code=code, states=['choose', 'review', 'changed since review', 'loaded'], default='review', current='Trash &amp; backups', height=1500,
                    pre=''))


def empty_trash():
    row = lambda n, w: f'<li class="tp-row" style="padding: 10px 0; border-top: 1px solid var(--line-subtle)"><strong style="color: var(--ink)">{n}</strong><span class="sm-hint">{w}</span></li>'
    body = '''        <section class="step" aria-labelledby="et-t"><h2 id="et-t">Library trash · 3</h2>
          <ul style="list-style: none; margin: 6px 0 0; padding: 0">''' + row('tmp-skill', 'Your library · 26 Nov') + row('code-review', 'Your library · older copy, replaced 22 Nov') + row('draft-pr-notes', 'Your library · 18 Nov') + '''</ul>
          <div class="tp-row" style="margin-top: 12px"><button type="button" class="sm-btn" onClick="{{ ask }}">Empty library trash…</button></div>
        </section>
        <section class="step" aria-labelledby="et-a" style="margin-top: 16px"><h2 id="et-a">In agents’ own trash · 2</h2>
          <ul style="list-style: none; margin: 6px 0 0; padding: 0">''' + row('old-notes', 'Claude Code · 28 Nov') + row('notes-ja', 'Codex · 24 Nov') + '''</ul>
          <p class="sm-hint" style="margin: 10px 0 0">Each agent keeps its own trash folder. Emptying the library trash leaves these alone; restore them or delete them from their row.</p>
        </section>'''
    overlay = '''  <sc-if value="{{ asking }}" hint-placeholder-val="{{ true }}">
    <div class="tp-dlg-bg">
      <section class="tp-dlg" role="alertdialog" aria-modal="true" aria-labelledby="et-dlg" aria-describedby="et-d" style="max-width: 480px">
        <h2 id="et-dlg" tabindex="-1">Empty library trash?</h2>
        <p id="et-d" class="tp-p" style="margin-top: 8px">tmp-skill, code-review (an older copy) and draft-pr-notes will be deleted permanently. <strong>This can’t be undone.</strong> The 2 items in agents’ own trash stay.</p>
        <p class="sm-hint" style="margin: 10px 0 0">Want a way back? <a href="TA-24-Backups.dc.html">Download everything</a> first; that backup includes the library trash.</p>
        <div class="tp-row" style="margin-top: 18px; justify-content: flex-end"><button type="button" class="sm-btn" onClick="{{ cancel }}">Keep them</button><button type="button" class="sm-btn" style="background: var(--bad); border-color: var(--bad); color: var(--surface); font-weight: 600" onClick="{{ doIt }}">Delete permanently</button></div>
      </section>
    </div>
  </sc-if>
  <sc-if value="{{ done }}" hint-placeholder-val="{{ false }}"><div role="status" class="sm-undo"><span>Library trash emptied.</span><button type="button" class="sm-undo__x" aria-label="Dismiss" onClick="{{ dismiss }}">''' + ICON_X + '''</button></div></sc-if>'''
    code = '''    v.asking = st === 'confirm'; v.done = st === 'emptied' && !S.gone;
    v.ask = () => go('confirm'); v.cancel = () => go('trash'); v.doIt = () => go('emptied');
    v.dismiss = () => set({ gone: true });'''
    return add(page(file='TA-25-Empty-trash.dc.html', title='Empty trash', h1='Trash &amp; backups',
                    lede='Skills moved to the trash stay here until you restore them or empty the trash.',
                    body=body, code=code, overlay=overlay, states=['confirm', 'trash', 'emptied'], current='Trash &amp; backups', height=1000))


for f in (help_page, backups, empty_trash):
    f()
