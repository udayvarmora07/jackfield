"""Fixes from the 2026-11-30 canvas review to the hand-written main screens.

Each edit is applied to the light board and to its dark twin (links mapped with mkdark).
Every `old` string must match exactly once (or `n` times), or the script stops.
"""
import os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from mkdark import dark_name, to_dark

ROOT = sys.argv[1]  # designs/final
LIGHT, DARK = os.path.join(ROOT, 'light'), os.path.join(ROOT, 'dark')

NOTE = ('<div role="note" style="margin: 20px 0 0; padding: 12px 16px; border: 1px solid var(--line); border-left: 3px solid var(--warn); '
        'background: var(--raise); border-radius: 12px; font-size: 14px; line-height: 1.5; color: var(--ink)"><strong>{lead}</strong> {text}</div>')


def note(lead, text):
    return NOTE.format(lead=lead, text=text)


def map_dark(s):
    return re.sub(r'\b((?:ATA|TA)-[\w.-]+?\.dc\.html|A\d\d-[\w.-]+?\.dc\.html)', lambda m: dark_name(m.group(1)), s)


EDITS = {}  # file -> list of (old, new, n) or ('after_main', html)


def E(f, old, new, n=1):
    EDITS.setdefault(f, []).append((old, new, n))


def BANNER(f, html):
    EDITS.setdefault(f, []).append(('__after_main__', html, 1))


# ------------------------------------------------------------- A01 / ATA-01 / A15: app label
E('A01-Skills.dc.html', "primary: 'Open the settings file'", "primary: 'Show the settings file'")
E('A15-Side-Panel-States.dc.html', "primary: 'Open the settings file'", "primary: 'Show the settings file'")
E('ATA-01-Skills.dc.html', "primary: 'Open the settings file'", "primary: 'Show the settings file'")
BANNER('A01-Skills.dc.html', note('Current table:', 'row checkboxes with the “Make these match” bar, column menus, Refresh files and Manage agents are drawn on <a href="ATA-01-Skills.dc.html">ATA-01</a>. AI in the filter: <a href="TA-37-Skills-ask-AI.dc.html">TA-37</a>.'))

# ATA-01: the attention banner names only places that are tracked; headers wrap instead of clipping
E('ATA-01-Skills.dc.html',
  '<div style="font-size: 14px; line-height: 1.5; color: var(--ink2); margin-top: 3px">Codex and OpenCode each have a different copy of one skill, and Codex can’t read its copy of security-review.</div>',
  '<div style="font-size: 14px; line-height: 1.5; color: var(--ink2); margin-top: 3px">{{ attnLine }}</div>')
E('ATA-01-Skills.dc.html', "      onlyPressed: s.only ? 'true' : 'false',",
  "      attnLine: (s.tr.codex && s.tr.opencode) ? 'Codex and OpenCode each have a different copy of one skill, and Codex can’t read its copy of security-review.' : s.tr.codex ? 'Codex has a different copy of one skill and can’t read its copy of security-review.' : 'One skill’s copy in Claude Code needs a look.',\n      onlyPressed: s.only ? 'true' : 'false',")
E('ATA-01-Skills.dc.html', '</style>', '.hd__name,.hd__path{white-space:normal!important;overflow-wrap:anywhere}\n</style>')

# ------------------------------------------------------------- phones: names and real links
for f in ('A02-Skills-Phone.dc.html', 'ATA-02-Skills-Phone.dc.html'):
    sk = 'A01-Skills.dc.html' if f.startswith('A02') else 'ATA-01-Skills.dc.html'
    E(f, '<a class="tab" href="#" aria-current="page">', f'<a class="tab" href="{sk}" aria-current="page">')
    E(f, '<a class="tab" href="#"><span style="position: relative">', '<a class="tab" href="A08-Needs-Attention.dc.html"><span style="position: relative">')
    E(f, '>Attention<', '>Needs attention<')
    E(f, '>Trash</a>', '>Trash &amp; backups</a>')
    E(f, '<a class="tab" href="#">', '<a class="tab" href="A09-Trash-Backups.dc.html">')  # the first remaining one is Trash
    E(f, '<a class="tab" href="#">', '<a class="tab" href="TA-40-Advanced-no-AI.dc.html">')
    E(f, '<a href="#" style="color: var(--ink); font-size: 14px; font-weight: 600; min-height: 44px; display: flex; align-items: center">Review</a>',
      '<a href="A08-Needs-Attention.dc.html" style="color: var(--ink); font-size: 14px; font-weight: 600; min-height: 44px; display: flex; align-items: center">Review</a>')
    E(f, '<a href="#" style="color: var(--acc); min-height: 44px; display: flex; align-items: center">Why isn’t it running?</a>',
      '<a href="A07-Why-Not-Running.dc.html" style="color: var(--acc); min-height: 44px; display: flex; align-items: center">Why isn’t it running?</a>')

# ATA-06: phone gets the bottom tab bar, not the wrapping desktop nav; no desktop-only hints
TABBAR = ('<nav aria-label="Main" class="ph-tabs" style="position: fixed; left: 0; right: 0; bottom: 0; z-index: 6; display: flex; height: 64px; border-top: 1px solid var(--line); background: var(--surface); padding: 0 4px">'
          + ''.join(f'<a href="{h}"{c} style="flex: 1 1 0; display: flex; align-items: center; justify-content: center; font: 500 11.5px/1.2 var(--font-sans); color: var(--{col}); text-decoration: none; text-align: center; min-height: 44px">{t}</a>'
                    for h, t, c, col in [('ATA-01-Skills.dc.html', 'Skills', '', 'mute'), ('A08-Needs-Attention.dc.html', 'Needs attention', '', 'mute'),
                                         ('A09-Trash-Backups.dc.html', 'Trash &amp; backups', '', 'mute'), ('TA-40-Advanced-no-AI.dc.html', 'Advanced', ' aria-current="page"', 'ink')])
          + '</nav>')
E('ATA-06-What-to-track-Phone.dc.html', '</style>', '@media (max-width:640px){.sm-nav nav[aria-label="Main"]{display:none}}\n</style>')
E('ATA-06-What-to-track-Phone.dc.html', '  </main>', '  </main>\n  ' + TABBAR)
E('ATA-06-What-to-track-Phone.dc.html', ' · point at an agent to see its column</span>', '</span>')
E('ATA-06-What-to-track-Phone.dc.html', '<span class="st"><span class="sm-kbd">Space</span> ticks the focused agent</span>', '')

# ------------------------------------------------------------- A04 skill page
E('A04-Skill-Page.dc.html', '<p style="margin: 0; font-size: 13.5px; line-height: 1.5; color: var(--ink-2)">Uses about 2% of Claude’s skill list space.</p>',
  '<p style="margin: 0; font-size: 13.5px; line-height: 1.5; color: var(--ink-2)">About 2% of the estimated skill list space.</p><p class="sm-hint" style="margin: 4px 0 0">This estimate covers personal skills in Claude Code.</p>')
E('A04-Skill-Page.dc.html', '<a href="A07-Why-Not-Running.dc.html" style="font-size: 14px; font-weight: 500">Why isn’t it running?</a>',
  '<label style="display: inline-flex; align-items: center; gap: 8px; font-size: 13px; color: var(--mute)">Read copy <select class="sm-select" style="height: 32px"><option>Claude Code</option><option>Codex</option><option>OpenCode</option></select></label>\n'
  '      <a href="A07-Why-Not-Running.dc.html" style="font-size: 14px; font-weight: 500">Why isn’t it running?</a>\n'
  '      <a href="TA-31-Edit-with-AI.dc.html" class="sm-btn" style="height: 38px">Edit with AI</a>')
E('A04-Skill-Page.dc.html', '<p class="{{ verdictCls }}" style="margin: 6px 0 0; font-size: 13px; font-weight: 500">{{ verdict }}</p>',
  '<p class="{{ verdictCls }}" style="margin: 6px 0 0; font-size: 13px; font-weight: 500">{{ verdict }}</p>\n'
  '    <p style="margin: 8px 0 0; font-size: 13px; color: var(--ink-2)"><strong>Copies differ.</strong> OpenCode has its own version. <a href="TA-45-Skill-copies-AI.dc.html">Compare the copies</a></p>')
E('A04-Skill-Page.dc.html', '>Move to Trash</button>\n          </div>',
  '>Move to Trash</button>\n'
  '            <div style="display: flex; flex-direction: column; gap: 6px; margin-top: 8px; font-size: 13.5px"><a href="TA-26-Add-to-agent.dc.html">Add to agent</a><a href="TA-27-Move-to-trash.dc.html">Move to Trash (choose places)</a><a href="TA-32-Why-didnt-it-run.dc.html">Why didn’t this skill run?</a><a href="TA-24-Backups.dc.html">Open history and snapshots</a></div>\n'
  '            <details style="margin-top: 12px"><summary style="font-size: 13.5px">Permanent removal</summary><p class="sm-hint" style="margin: 6px 0 8px">Deletes selected copies without trash or Undo.</p><a href="TA-28-Delete-permanently.dc.html" class="sm-btn" style="height: 32px; background: var(--bad); border-color: var(--bad); color: var(--surface)">Delete permanently</a></details>\n'
  '          </div>')
BANNER('A04-Skill-Page.dc.html', note('Round 9:', 'the AI actions on this page (Improve, Shorten beside Size, a Testing section, Similar skills) are drawn on <a href="TA-34-Skill-page-AI.dc.html">TA-34</a>.'))

# ------------------------------------------------------------- A05 editor
E('A05-Editor.dc.html', '<p class="sm-hint" id="a-desc-size" style="margin: 8px 0 0">Uses about 2% of Claude’s skill list space.</p>',
  '<p class="sm-hint" id="a-desc-size" style="margin: 8px 0 0">{{ descCount }}</p>')
E('A05-Editor.dc.html', '      desc: this.state.desc, body: this.state.body,', "      descCount: this.state.desc.length + ' / 1024', desc: this.state.desc, body: this.state.body,")
E('A05-Editor.dc.html', "{ note: 'Has its own version, so it is left out. Tick to replace it.', noteCls: 'is-different' }",
  "{ note: 'Has its own version. Selecting it replaces its description, instructions and editable metadata.', noteCls: 'is-different' }")
E('A05-Editor.dc.html', '{{ summary }} <a href="#">Compare OpenCode’s version</a>', '{{ summary }} <a href="TA-45-Skill-copies-AI.dc.html">Compare OpenCode’s version</a>')
BANNER('A05-Editor.dc.html', note('Round 9:', '“Edit with AI” in the toolbar and “Improve with AI” under Description are drawn on <a href="TA-35-Editor-AI.dc.html">TA-35</a>.'))

# ------------------------------------------------------------- A06 new skill (app defaults and rules)
E('A06-New-Skill.dc.html', 'ticks: [true, true, false, false, false], tpl: \'steps\'', 'ticks: [true, false, false, false, false], tpl: \'blank\'')
E('A06-New-Skill.dc.html', """  { id: 'steps', name: 'Step by step', desc: 'When, steps, don’ts', body: '\\n## When to use it\\n\\n- \\n\\n## Steps\\n\\n1. \\n\\n## Don’t\\n\\n- \\n' },
  { id: 'check', name: 'Checklist', desc: 'Things to check', body: '\\n## Check\\n\\n- [ ] \\n- [ ] \\n' }""",
  """  { id: 'steps', name: 'Step by step', desc: 'A Steps list', body: '\\n## Steps\\n\\n1. \\n' }""")
E('A06-New-Skill.dc.html', """  return { valid: !empty && chars && len && shape && unique, rules: [
    r(chars, 'Small letters, numbers and dashes only'),
    r(len, 'Up to 64 characters (' + name.length + ' used)'),
    r(shape, 'Starts and ends with a letter or number, no double dashes'),
    r(unique, unique ? 'No other skill has this name' : 'A skill called ' + name + ' already exists')
  ] };""",
  """  return { valid: !empty && chars && len && shape, rules: [
    r(chars, 'Lowercase letters, numbers and hyphens'),
    r(shape, 'Single hyphens between words'),
    r(len, '64 characters or fewer')
  ] };""")
BANNER('A06-New-Skill.dc.html', note('Round 9:', '“Describe it, and AI drafts it” as an equal first choice is drawn on <a href="TA-36-New-skill-AI.dc.html">TA-36</a>. A place that already has the name is flagged beside that place.'))

# ------------------------------------------------------------- A07
E('A07-Why-Not-Running.dc.html', 'We checked each place step by step, top to bottom. Where a step fails, the steps after it don’t matter yet, so fix that one first.',
  'We check each place step by step, from top to bottom. Fix the first failed step, then check again.')
E('A07-Why-Not-Running.dc.html', '<button type="button" class="sm-btn sm-btn--accent">Open the settings file</button>', '<button type="button" class="sm-btn sm-btn--accent">Copy settings path</button>')
E('A07-Why-Not-Running.dc.html', 'Agents don’t tell other programs which skills they loaded, so we can’t check this from here and won’t guess. To be sure, ask the agent itself, for example: “Which skills can you use right now?”',
  'Agents don’t tell other programs which skills they loaded. Ask the agent itself, for example, “Which skills can you use right now?”')

# ------------------------------------------------------------- A08 needs attention
BANNER('A08-Needs-Attention.dc.html', note('Round 9:', 'overlap and listing-budget items, each with an AI next step, are drawn on <a href="TA-38-Needs-attention-AI.dc.html">TA-38</a>.'))

# ------------------------------------------------------------- A09 trash and backups (the app’s scope)
E('A09-Trash-Backups.dc.html', 'Nothing Jackfield removes is gone for good until you empty the trash.', 'Restore skill folders from Trash or back up your library.')
E('A09-Trash-Backups.dc.html', 'Empty trash…</button>', 'Empty library trash…</button>')
E('A09-Trash-Backups.dc.html', 'Trash is empty. Skills you remove, and copies replaced by a fix, land here.', 'Trash is empty. Removed skills and copies replaced by a fix appear here.')
E('A09-Trash-Backups.dc.html', 'Restore puts the file back where it came from. If a skill with that name is there now, we’ll ask before replacing it.',
  'Restore uses the original folder when Jackfield recorded it. Older copies return to the place’s usual skill folder.')
E('A09-Trash-Backups.dc.html', '            <button type="button" class="sm-btn" style="height: 32px" onClick="{{ r.undo }}" disabled="{{ r.undone }}">{{ r.label }}</button>\n', '')
E('A09-Trash-Backups.dc.html', 'A backup is one file holding all 142 skills from every place. Keep it before big changes, or to move to another computer.',
  'A backup holds skills in your library. Skills stored in agent folders need a separate backup.')
E('A09-Trash-Backups.dc.html', '<p class="sm-hint" style="margin: 4px 0 12px">About 1.2 MB. Last one: 20 Nov.</p>',
  '<p class="sm-hint" style="margin: 4px 0 12px">Last download: 20 Nov. The full archive also includes library trash, templates, and catalog metadata.</p>')
E('A09-Trash-Backups.dc.html', 'Download backup</button>\n          </div>', 'Download backup</button>\n            <button type="button" class="sm-btn" style="margin-left: 8px">Download full archive</button>\n          </div>')
E('A09-Trash-Backups.dc.html', 'You’ll see what would change in each place before anything is written.', 'You’ll see what changes in the library before anything is written.')
E('A09-Trash-Backups.dc.html', '''        <sc-if value="{{ noTrash }}" hint-placeholder-val="{{ false }}">''',
  '''        <sc-if value="{{ hasRestored }}" hint-placeholder-val="{{ false }}">
          <p role="status" style="margin: 0; padding: 12px 22px; border-top: 1px solid var(--line); font-size: 14px; color: var(--ink)">{{ restoredText }} <a href="A04-Skill-Page.dc.html">Show restored copy</a></p>
        </sc-if>
        <sc-if value="{{ noTrash }}" hint-placeholder-val="{{ false }}">''')
E('A09-Trash-Backups.dc.html', "restore: () => this.setState({ gone: Object.assign({}, this.state.gone, { [t.id]: true }), undo: { id: t.id, text: 'Restored ' + t.skill + ' to ' + t.agent + '.' } }) })),",
  "restore: () => this.setState({ gone: Object.assign({}, this.state.gone, { [t.id]: true }), restored: 'Restored ' + t.skill + ' to ' + t.agent + '.' }) })),\n      hasRestored: !!this.state.restored, restoredText: this.state.restored || '',")

# ------------------------------------------------------------- replaced boards
BANNER('A10-Advanced.dc.html', note('Replaced.', 'The current Advanced page is <a href="TA-40-Advanced-no-AI.dc.html">TA-40</a>: tool search, Update from folder, Skill copies and What to track, and no AI group. The AI tools now sit next to the features they help.'))
BANNER('A11-Tool-Page.dc.html', note('Replaced.', 'Shorten now sits beside the size figure on the skill page (<a href="TA-34-Skill-page-AI.dc.html">TA-34</a>), and it shortens the whole skill through the file-by-file review. The tool page layout is drawn on the Round 7 boards, for example <a href="TA-06-Quality.dc.html">TA-06</a>.'))
BANNER('ATA-09-Tool-off.dc.html', note('Replaced.', 'With Round 9 there is no AI tool page to land on. Turning AI assist off hides every AI action on every page (<a href="TA-34-Skill-page-AI.dc.html">TA-34</a>, state “AI off”).'))
E('ATA-09-Tool-off.dc.html', 'Turning it on also brings back the other AI assist tools and the AI connection in Settings. Nothing is sent until you ask.',
  'Turning it on brings back every AI action on every page. Nothing is sent until you ask.')
BANNER('A12-Settings.dc.html', note('Replaced.', 'The current Settings page is <a href="TA-39-Settings-AI.dc.html">TA-39</a>: What to track, Appearance (System, Light or Dark; Standard or Large; Regional format), Security scanner, Index maintenance and the AI service.'))
BANNER('ATA-04-Settings.dc.html', note('Replaced.', 'The current Settings page, with the full AI service section (provider, endpoint, key, caps per run and per day, test, past runs), is <a href="TA-39-Settings-AI.dc.html">TA-39</a>.'))

# ATA-03: tool groups default to on (tracking.py)
E('ATA-03-Advanced.dc.html', '"options":["AI assist off","all off","all on"],"default":"AI assist off"', '"options":["all on","AI assist off","all off"],"default":"all on"')
BANNER('ATA-03-Advanced.dc.html', note('Round 9:', 'Advanced has no AI group any more (<a href="TA-40-Advanced-no-AI.dc.html">TA-40</a>). This board still shows how a switched-off tool group disappears.'))

# ------------------------------------------------------------- ATA-05 what to track
E('ATA-05-What-to-track.dc.html', "count: 48, folder: '~/.claude/skills'", "count: 58, folder: '~/.claude/skills'")
E('ATA-05-What-to-track.dc.html', "count: 31, folder: '~/.codex/skills'", "count: 41, folder: '~/.codex/skills'")
E('ATA-05-What-to-track.dc.html', "count: 22, folder: '~/.config/opencode/skills'", "count: 43, folder: '~/.config/opencode/skills'")
E('ATA-05-What-to-track.dc.html', 'Off hides a group from Advanced, search and Settings', 'Off hides a group’s tools in Advanced and search. AI assist off hides every AI action on every page.')
E('ATA-05-What-to-track.dc.html', "desc: 'Write, test, shorten and check skills with your AI service.'", "desc: 'AI actions on skill pages, in the editor, New skill, Needs attention and reviews.'")
E('ATA-05-What-to-track.dc.html', '</style>', '.mini .rn{white-space:normal!important;overflow-wrap:anywhere;height:auto!important;min-height:32px;line-height:1.3!important;padding-top:6px!important;padding-bottom:6px!important}\n</style>')
for f in ('ATA-06-What-to-track-Phone.dc.html',):
    E(f, "count: 48, folder: '~/.claude/skills'", "count: 58, folder: '~/.claude/skills'")
    E(f, "count: 31, folder: '~/.codex/skills'", "count: 41, folder: '~/.codex/skills'")
    E(f, "count: 22, folder: '~/.config/opencode/skills'", "count: 43, folder: '~/.config/opencode/skills'")
    E(f, 'Off hides a group from Advanced, search and Settings', 'Off hides a group’s tools in Advanced and search. AI assist off hides every AI action on every page.')
    E(f, "desc: 'Write, test, shorten and check skills with your AI service.'", "desc: 'AI actions on skill pages, in the editor, New skill, Needs attention and reviews.'")

# ------------------------------------------------------------- A13 search
E('A13-Search.dc.html', 'role="combobox" aria-expanded="true" aria-controls="pal-list"', 'role="combobox" aria-expanded="true" aria-controls="pal-list" aria-activedescendant="{{ activeId }}"')
E('A13-Search.dc.html', '<button type="button" role="option" class="res"', '<button type="button" role="option" id="{{ r.id }}" class="res"')
E('A13-Search.dc.html', "  ['New skill', 'Create a skill in one or more places'], ['Fix problems one by one', '3 skills need your attention'], ['Show only skills with problems', 'Filter the Skills table'], ['Download a backup', 'All 142 skills in one file'], ['Switch theme', 'Light, dark or match my computer']",
  "  ['New skill', 'Create a skill in one or more places'], ['Fix problems one by one', '3 skills need your attention'], ['Show only skills with problems', 'Filter the Skills table'], ['Download a backup', 'Skills in your library, in one file'], ['Switch theme', 'System, light or dark'],\n"
  "  ['Shorten a skill with AI', 'Pick a skill; its page opens with the panel'], ['Improve a description with AI', 'Pick a skill; the editor opens with the panel'], ['Ask AI which skill fits', 'Opens the Skills filter with your words'], ['Draft a skill with AI', 'Opens New skill on “Describe it”']")
E('A13-Search.dc.html', "['Advanced', 'Install, Quality, AI assist and more'], ['Settings', 'Theme, text size, AI connection']",
  "['Advanced', 'Install, Quality, Doctor and more'], ['Settings', 'Theme, text size, maintenance and the AI service']")
E('A13-Search.dc.html', "const mk = (list, icon, limit) => list.filter(hit).slice(0, limit).map(a => { const k = n++; return { title: a[0], sub: a[1], icon, sel: k === sel ? 'true' : 'false', pick: () => this.setState({ sel: k }) }; });",
  "const mk = (list, icon, limit) => list.filter(a => a.always || hit(a)).slice(0, limit).map(a => { const k = n++; return { id: 'pal-opt-' + k, title: a[0], sub: a[1], icon, sel: k === sel ? 'true' : 'false', pick: () => this.setState({ sel: k }) }; });\n"
  "    const nSk = SKILLS.filter(hit).length; const ALL = q ? [Object.assign(['Show all ' + nSk + ' matches in Skills', 'Filter the Skills table by these words'], { always: true })] : [];")
E('A13-Search.dc.html', "{ title: 'Skills', items: mk(SKILLS, SKILL, 5) }, { title: 'Actions', items: mk(ACTIONS, ACT, 3) }",
  "{ title: 'Skills', items: mk(SKILLS.map(s => [s[0], s[1] + ' · Claude Code, Codex, OpenCode']), SKILL, 5) }, { title: 'Actions', items: mk(ALL.concat(ACTIONS), ACT, 4) }")
E('A13-Search.dc.html', "      q: this.state.q, onQ:", "      activeId: 'pal-opt-' + sel, q: this.state.q, onQ:")

# ------------------------------------------------------------- A14: both not-found variants
E('A14-Not-Found.dc.html', '<h1 style="margin: 0 0 12px; font-size: 30px; line-height: 1.15; font-weight: 600; letter-spacing: -.02em">There’s no skill called test-drivn-development</h1>',
  '<h1 style="margin: 0 0 12px; font-size: 30px; line-height: 1.15; font-weight: 600; letter-spacing: -.02em">{{ title }}</h1>')
E('A14-Not-Found.dc.html', '<p style="margin: 0 0 6px; font-size: 15px; line-height: 1.6; color: var(--ink-2)">It may have been renamed, removed, or the link has a typo. We looked in all 5 places.</p>',
  '<p style="margin: 0 0 6px; font-size: 15px; line-height: 1.6; color: var(--ink-2)">{{ line }}</p>')
E('A14-Not-Found.dc.html', '<p class="sm-mono" style="margin: 0 0 26px">/skills/test-drivn-development</p>', '<p class="sm-mono" style="margin: 0 0 26px">{{ addr }}</p>')
E('A14-Not-Found.dc.html', '    <p class="sm-hint" style="margin: 0 0 10px">Page not found</p>\n', '    <sc-if value="{{ isSkill }}" hint-placeholder-val="{{ true }}"><p class="sm-hint" style="margin: 0 0 10px">Page not found</p></sc-if>\n')
E('A14-Not-Found.dc.html', '    <div style="padding: 16px 18px; background: var(--surface); border: 1px solid var(--line); border-radius: 14px; margin-bottom: 24px">',
  '    <sc-if value="{{ isSkill }}" hint-placeholder-val="{{ true }}"><div style="padding: 16px 18px; background: var(--surface); border: 1px solid var(--line); border-radius: 14px; margin-bottom: 24px">')
E('A14-Not-Found.dc.html', '<p class="sm-hint" style="margin: 4px 0 0">Write the failing test first.</p>\n    </div>', '<p class="sm-hint" style="margin: 4px 0 0">Write the failing test first.</p>\n    </div></sc-if>')
E('A14-Not-Found.dc.html', ',"$preview":{"width":1440,"height":760}', ',"kind":{"editor":"enum","options":["skill name","any page"],"default":"skill name"},"$preview":{"width":1440,"height":760}')
E('A14-Not-Found.dc.html', "    return { theme: dark ? 'dark' : 'light', toggleTheme: () => this.setState({ dark: !dark }) };",
  "    const sk = (this.props.kind ?? 'skill name') === 'skill name';\n"
  "    return { theme: dark ? 'dark' : 'light', toggleTheme: () => this.setState({ dark: !dark }), isSkill: sk,\n"
  "      title: sk ? 'There’s no skill called test-drivn-development' : 'Page not found',\n"
  "      line: sk ? 'It may have been renamed, removed, or the link has a typo. We looked in 5 places.' : 'The link may have changed or the address may have a typo.',\n"
  "      addr: sk ? 'skills/test-drivn-development' : 'advanced/ai-shorten' };")

# ------------------------------------------------------------- A15: version labels stay on one line
E('A15-Side-Panel-States.dc.html', 'gap: 8px; font-size: 14px; font-weight: 600"><span class="mk" aria-hidden="true"></span>Version {{ v.n }}</span>',
  'gap: 8px; font-size: 14px; font-weight: 600; white-space: nowrap"><span class="mk" aria-hidden="true"></span>Version {{ v.n }}</span>', n=2)

# ------------------------------------------------------------- A16: card above the skeleton; numbers match A01
E('A16-First-Launch.dc.html', '<div style="grid-area: 1 / 1; display: flex; justify-content: center; padding: 40px 16px">',
  '<div style="grid-area: 1 / 1; position: relative; z-index: 1; display: flex; justify-content: center; padding: 40px 16px">')
E('A16-First-Launch.dc.html', "{ name: 'Shared folder', mono: 'SH', path: '~/.agents/skills', n: 0 }", "{ name: 'Shared folder', mono: 'SH', path: '~/.agents/skills', n: 21 }")
E('A16-First-Launch.dc.html', "sub: done ? 'They’re all tracked. Cursor and Gemini aren’t on this computer, so they’re left out.' :", "sub: done ? 'They’re all tracked.' :")
E('A16-First-Launch.dc.html', "countLine: done ? skills + ' skills in 3 agents' : 'Reading skill folders…'", "countLine: done ? skills + ' skills in 4 places' : 'Reading skill folders…'")


def apply(path, edits, dark):
    s = open(path).read()
    for old, new, n in edits:
        if old == '__after_main__':
            new = map_dark(new) if dark else new
            m = re.search(r'<main\b[^>]*>\n', s)
            assert m, path
            s = s[:m.end()] + '    ' + new + '\n' + s[m.end():]
            continue
        o, w = (map_dark(old), map_dark(new)) if dark else (old, new)
        c = s.count(o)
        if c < n:
            raise SystemExit(f'{os.path.basename(path)}: expected {n}, found {c}: {o[:90]!r}')
        s = s.replace(o, w, n)
    open(path, 'w').write(s)


ONLY = sys.argv[2:]
for f, edits in EDITS.items():
    if ONLY and f not in ONLY:
        continue
    apply(os.path.join(LIGHT, f), edits, False)
    apply(os.path.join(DARK, dark_name(f)), edits, True)
    print('fixed', f, 'and', dark_name(f))
