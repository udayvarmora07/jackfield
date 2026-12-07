"""Round 11 (2026-12-07): the drawer on a dialog, three variations (the maintainer picked
Direction C in Round 10), then the placements that follow from it.

Research behind the rules (see ui-progress.md, Round 11):
- Vercel Geist / Fluent 2 / Material: a side sheet is for context that sits beside the task;
  a modal is for a blocking decision. Never two overlays at once; keep the sheet to two or three
  steps; explicit Close, Escape closes it, focus returns to the trigger.
- WAI-ARIA APG: a modal dialog contains its Tab sequence. So the drawer lives INSIDE the one
  dialog (one `role="dialog"`, one scrim), not beside it as a second overlay.
- Carbon AI label and Shape of AI action plan: mark AI content, show the plan (what will be sent)
  before it runs, keep it short, let the person keep working. Microsoft HAX: efficient dismissal,
  say what the consequence is.
Copy follows skillsmgr/webui/ai-center.js. Only tokens from base.css are used.
"""
from ctx_common import *
from pages_round10 import FACTS, CHECK, STATES, BACKGROUND, agent_row

PAGES = []

R11_CSS = r"""
/* Round 11 (2026-12-07): one dialog, one drawer. Tokens only. */
.rp{position:relative;display:flex;align-items:stretch;max-width:100%;background:var(--surface);border:1px solid var(--line);border-radius:18px;box-shadow:var(--shadow-panel);max-height:calc(100vh - 96px);overflow:hidden}
.rp__main{box-sizing:border-box;flex:0 1 580px;width:580px;max-width:100%;min-width:0;padding:22px 24px;overflow:auto}
.rp__main h2{margin:0;font-size:20px;font-weight:600;letter-spacing:-.015em}
.rp__drawer{box-sizing:border-box;flex:0 1 420px;width:420px;min-width:0;border-left:1px solid var(--line);display:flex;flex-direction:column;overflow:hidden}
.rp__dh{display:flex;align-items:center;gap:10px;padding:0 14px 0 20px;min-height:64px;border-bottom:1px solid var(--line-subtle)}
.rp__dh h2{margin:0;font-size:18px;line-height:1.25;font-weight:600;letter-spacing:-.01em;color:var(--ink)}
.rp__dh .grow{flex:1 1 auto;min-width:0;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.rp__db{flex:1 1 auto;overflow:auto;padding:16px 20px 20px;display:flex;flex-direction:column;gap:12px}
.rp__db>*{flex-shrink:0}
.rp__db .ai-inline{margin-top:0}
.rp__db .sent{max-height:150px}
.rp__df{padding:10px 20px;border-top:1px solid var(--line-subtle);font-size:12.5px;line-height:1.45;color:var(--mute);display:flex;gap:6px 16px;flex-wrap:wrap;justify-content:space-between}
.rp-facts{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:6px;font-size:13px;color:var(--ink-2)}
.rp-facts li{display:flex;gap:8px;align-items:flex-start}
.rp-res{list-style:none;margin:0;padding:0;display:flex;flex-direction:column}
.rp-res li{display:flex;gap:10px;align-items:flex-start;padding:10px 0;border-top:1px solid var(--line-subtle);font-size:13.5px;line-height:1.5;color:var(--ink-2)}
.rp-res li:first-child{border-top:0;padding-top:2px}
.rp-res strong{display:block;color:var(--ink);font-weight:600}
.rp-res .rp-t{flex:1 1 auto;min-width:0}
.rp-kicker{font:600 11.5px/1 var(--font-sans);letter-spacing:.04em;text-transform:uppercase;color:var(--mute)}
.rp-trigger{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:10px}
.dlg-steps{margin:0}
@media (max-width:900px){.rp{flex-direction:column;overflow:auto}.rp__main{flex:0 0 auto;width:100%}.rp__drawer{flex:0 0 auto;width:100%;border-left:0;border-top:1px solid var(--line)}}

/* C1 · Hierarchy: the drawer is quiet; Add stays the one filled button. */
.rp--c1 .rp__drawer{flex-basis:380px;width:380px;background:var(--raise)}
.rp--c1 .rp__dh{border-bottom:0;min-height:56px}
.rp--c1 .rp__dh h2{font-size:15px}
.rp--c1 .rp__db{padding-top:0;font-size:13px}

/* C2 · Signature: the drawer is a margin note that points at the facts it explains. */
.rp--c2{overflow:visible;max-height:none}
.rp--c2.open{transform:translateX(-224px)}
.rp--c2 .rp__main{overflow:visible}
.rp-anchor{position:relative}
.rp-anchor.on{box-shadow:inset 0 0 0 1px var(--accent);background:var(--accent-soft)}
.rp-note{position:absolute;top:-6px;left:calc(100% + 48px);width:400px;background:var(--surface);border:1px solid var(--line);border-radius:14px;box-shadow:var(--shadow-panel);display:flex;flex-direction:column;z-index:2}
.rp-note::before{content:"";position:absolute;left:-7px;top:26px;width:12px;height:12px;background:var(--accent-soft);border-left:1px solid var(--accent);border-bottom:1px solid var(--accent);transform:rotate(45deg)}
.rp-note .rp__dh{min-height:56px}
@media (max-width:900px){.rp--c2.open{transform:none}.rp-note{position:static;width:auto;margin-top:12px;box-shadow:none}.rp-note::before{display:none}}

/* C3 · Craft: one object. Both headers share a row and a rule; numbers tie facts to suggestions. */
.rp--c3 .rp__main{padding:0;display:flex;flex-direction:column}
.rp--c3 .rp__mh{display:flex;align-items:center;min-height:64px;padding:0 24px;border-bottom:1px solid var(--line-subtle);flex:0 0 auto}
.rp--c3 .rp__mb{padding:16px 24px 22px;overflow:auto;flex:1 1 auto}
.rp--c3 .rp__drawer{background:var(--surface)}
.rp-copy{flex:0 0 auto}
"""
common.EXTRA_CSS += R11_CSS


def add(p):
    PAGES.append(p)
    return p


FACTS_N = '''<p class="sm-cap" style="margin: 0 0 6px">What changes in Codex</p>
<ol class="rp-facts" role="list">
  <li><span class="tp-num" aria-hidden="true">1</span><span><span class="tp-mono">allowed-tools</span> is ignored, so it won’t limit tools.</span></li>
  <li><span class="tp-num" aria-hidden="true">2</span><span><span class="tp-mono">$ARGUMENTS</span> isn’t filled in; Codex shows it as plain text.</span></li>
  <li><span class="tp-num" aria-hidden="true">3</span><span>It mentions CLAUDE.md; Codex reads AGENTS.md instead.</span></li>
</ol>
<p class="sm-hint" style="margin: 6px 0 0">From each agent’s own documentation. No AI was used.</p>'''

SUGG = [('allowed-tools', 'If the limit matters, say it in the steps: “Only read files; don’t edit.”'),
        ('$ARGUMENTS', 'Replace it with “the file or change the user names”.'),
        ('CLAUDE.md', 'Write “the project’s instructions file (CLAUDE.md or AGENTS.md)”.')]


def result_list(copy=False, numbered=True):
    rows = ''
    for i, (k, t) in enumerate(SUGG, 1):
        chip = f'<span class="tp-num" aria-hidden="true">{i}</span>' if numbered else ''
        btn = f'<button type="button" class="sm-btn sm-btn--sm rp-copy" aria-label="Copy suggestion {i}">Copy</button>' if copy else ''
        rows += f'<li>{chip}<span class="rp-t"><strong>{k}</strong>{t}</span>{btn}</li>'
    return (f'<ol class="rp-res" role="list" aria-label="Suggestions">{rows}</ol>'
            '<p class="sm-hint" style="margin: 2px 0 0">Suggestions only; nothing is edited. You can change the Codex copy after adding it. claude-haiku-5-5.</p>')


KEYS = '<p id="dr-k" class="tp-sr">Opening this moves focus to its heading. Escape closes it and returns focus to Explain with AI; Escape again closes the dialog.</p>'


def drawer_head(title, *, kicker='', cls=''):
    k = f'<span class="rp-kicker">{kicker}</span>' if kicker else ''
    return (f'<div class="rp__dh"><div class="grow">{k}<h2 id="dr-t" tabindex="-1">{title}</h2><span class="ai-src">Your AI service</span></div>'
            f'<button type="button" class="sm-btn sm-btn--icon" aria-label="Close the AI step (Escape)" onClick="{{{{ close }}}}">{ICON_X}</button></div>')


def hero(variant):
    c1, c2, c3 = variant == 1, variant == 2, variant == 3
    facts_html = FACTS_N if (c2 or c3) else FACTS
    anchor_cls = 'dlg-facts rp-anchor' + ('{{ anchorOn }}' if c2 else '')
    trigger_txt = ('Opens beside this dialog. Add stays here.' if not c2 else 'Opens as a note beside these facts.')
    trigger_cls = 'sm-btn sm-btn--sm'
    trigger = (f'<sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}"><div class="rp-trigger"><button type="button" class="{trigger_cls}" '
               f'aria-expanded="{{{{ pairExpanded }}}}" aria-controls="aa-drawer" onClick="{{{{ open_port }}}}">Explain with AI</button>'
               f'<span class="sm-hint">{trigger_txt}</span></div></sc-if>')
    send = dict(send='Send and explain', busy='Explaining 3 facts…', label='Explain with AI')
    if c1:
        foot = '<button type="button" class="sm-btn" onClick="{{ close }}">Close</button>'
    elif c2:
        foot = '<button type="button" class="sm-btn" onClick="{{ close }}">Close</button>'
    else:
        foot = '<button type="button" class="sm-btn sm-btn--sm" onClick="{{ close }}">Copy all</button><button type="button" class="sm-btn" onClick="{{ close }}">Close</button>'
    res = result_list(copy=c3, numbered=(c2 or c3))
    ai = inline_ai('port', '', CHECK, res, foot, **send)
    if c1:
        ai = ai.replace('sm-btn sm-btn--accent', 'sm-btn')   # one filled button on the screen: Add
    steps = ('<ol class="dlg-steps" aria-label="Progress"><li aria-current="{{ stOne }}">What will be sent</li><li aria-current="{{ stTwo }}">Result</li></ol>' if c3 else '')
    dfoot = ('<div class="rp__df"><span>claude-haiku-5-5 · 41,200 of 2,000,000 tokens today</span><span>Esc closes this step; Esc again closes the dialog</span></div>' if c3 else '')
    ttl = 'Explain the changes'
    drawer_inner = (drawer_head(ttl) + KEYS +
                    f'<div class="rp__db">{steps}{ai}</div>{dfoot}')
    drawer_tag = 'aside'
    if c2:
        drawer = f'<sc-if value="{{{{ is_port }}}}" hint-placeholder-val="{{{{ false }}}}"><aside id="aa-drawer" class="rp-note" role="region" aria-labelledby="dr-t" aria-describedby="dr-k">{drawer_inner}</aside></sc-if>'
    else:
        drawer = f'<sc-if value="{{{{ is_port }}}}" hint-placeholder-val="{{{{ false }}}}"><aside id="aa-drawer" class="rp__drawer" role="region" aria-labelledby="dr-t" aria-describedby="dr-k">{drawer_inner}</aside></sc-if>'
    primary = 'Add to Codex' if c1 else 'Add'
    hint = '<span class="sm-hint" style="margin-right: auto">Add doesn’t wait for the explanation.</span>' if c1 else ''
    acts = (f'<div class="tp-row" style="margin-top: 20px; justify-content: flex-end">{hint}<a class="sm-btn" href="TA-34-Skill-page-AI.dc.html">Cancel</a>'
            f'<button type="button" class="sm-btn sm-btn--primary">{primary}</button></div>')
    group = (f'<div role="group" aria-label="Agents to add it to">{agent_row("Codex", "~/.codex/skills", True)}'
             f'<div class="{anchor_cls}">{facts_html}{"" if c2 else trigger}{trigger if c2 else ""}</div>'
             f'{agent_row("Gemini", "~/.gemini/skills", False)}</div>')
    intro = '<p id="aa-d" class="tp-p" style="margin-top: 8px">Choose where to copy it. The copy comes from Claude Code. Whether it is on or off, and its supporting files, are copied too.</p>'
    if c2:
        # the margin note sits inside the facts box so it stays level with them
        group = (f'<div role="group" aria-label="Agents to add it to">{agent_row("Codex", "~/.codex/skills", True)}'
                 f'<div class="{anchor_cls}">{facts_html}{trigger}{drawer}</div>'
                 f'{agent_row("Gemini", "~/.gemini/skills", False)}</div>')
        drawer = ''
    if c3:
        main = (f'<div class="rp__main"><div class="rp__mh"><h2 id="aa-t" tabindex="-1">Add “code-review” to another agent</h2></div>'
                f'<div class="rp__mb">{intro}{group}{acts}</div></div>')
    else:
        main = f'<div class="rp__main"><h2 id="aa-t" tabindex="-1">Add “code-review” to another agent</h2>{intro}{group}{acts}</div>'
    frame = (f'<div class="tp-dlg-bg"><div class="rp rp--c{variant}{{{{ pairOpen }}}}" role="dialog" aria-modal="true" aria-labelledby="aa-t" aria-describedby="aa-d">'
             f'{main}{drawer}</div></div>')
    extra = ("    v.is_port = which === 'port'; v.pairOpen = v.is_port ? ' open' : ''; v.pairExpanded = v.is_port ? 'true' : 'false'; v.anchorOn = v.is_port ? ' on' : '';\n"
             "    v.stOne = v.pCheck ? 'step' : null; v.stTwo = (v.pBusy || v.pRes) ? 'step' : null;\n")
    names = {1: ('TA-47A-Add-to-agent-Quiet-drawer.dc.html', 'Round 11 · A · Quiet drawer (hierarchy)'),
             2: ('TA-47B-Add-to-agent-Margin-note.dc.html', 'Round 11 · B · Margin note (signature)'),
             3: ('TA-47C-Add-to-agent-One-object.dc.html', 'Round 11 · C · One object (craft)')}[variant]
    return add(page(file=names[0], title=names[1], h1='code-review', lede='Review a diff for bugs, risky patterns and missing tests before you commit.',
                    body=BACKGROUND, code=ctx_code([], extra, inline=['port']), overlay=frame, states=STATES,
                    default='port · result', current='Skills', height=1100))



# ---------------------------------------------------------------- supporting boards
def ai_row(label, fn, hint):
    return (f'<sc-if value="{{{{ aiOn }}}}" hint-placeholder-val="{{{{ true }}}}"><div class="rp-trigger"><button type="button" class="sm-btn sm-btn--sm" onClick="{{{{ {fn} }}}}">{label}</button>'
            f'<span class="sm-hint">{hint}</span></div></sc-if>')


DFOOT = '<span>claude-haiku-5-5 · 41,200 of 2,000,000 tokens today</span><span>Esc closes this step; Esc again closes the dialog</span>'


def drawer_aside(which, title, inner):
    steps = '<ol class="dlg-steps" aria-label="Progress"><li aria-current="{{ stOne }}">What will be sent</li><li aria-current="{{ stTwo }}">Result</li></ol>'
    return (f'<sc-if value="{{{{ is_{which} }}}}" hint-placeholder-val="{{{{ false }}}}"><aside id="aa-drawer" class="rp__drawer" role="region" aria-labelledby="dr-t" aria-describedby="dr-k">'
            f'{drawer_head(title)}{KEYS}<div class="rp__db">{steps}{inner}</div><div class="rp__df">{DFOOT}</div></aside></sc-if>')


# TA-48 . Why didn't this skill run? . the same drawer, two optional steps
def why_dialog():
    DESC = 'Review a diff for bugs, risky patterns and missing tests before you commit.'
    chk_sim = mini_egress(esc('Which skill would you pick for this request? Answer with one name.\n\nRequest: add a failing test for the slug bug, then fix it\nSkills: names and descriptions of the 23 skills on in Claude Code'),
                          'About 2,500 tokens in, 80 out · 3 trials', 'Your request and the names and descriptions of the 23 skills on in Claude Code. No skill text.')
    res_sim = ('<ul class="rp-res" role="list"><li><span class="rp-t"><strong>bug-triage · 2 of 3</strong>Its description mentions failing tests and bugs.</span></li>'
               '<li><span class="rp-t"><strong>code-review · 1 of 3</strong>Your skill, picked once.</span></li></ul>'
               '<p class="sm-hint" style="margin: 0">Simulated with claude-haiku-5-5. This scope supplied 23 skill descriptions.</p>')
    foot_sim = '<a class="sm-btn sm-btn--sm" href="TA-31-Edit-with-AI.dc.html">Edit skill using this request</a><button type="button" class="sm-btn" onClick="{{ close }}">Close</button>'
    chk_desc = mini_egress(esc('For each request, which skill would you pick? One name each.\n\n1. review this diff before I commit\n2. is this PR safe to merge?\n… 4 more saved requests, 3 trials each\nSkills: names and descriptions of the 23 skills on in Claude Code'),
                           '6 requests × 3 trials · about 15,000 tokens', 'code-review’s 6 saved requests and the names and descriptions of the 23 skills on in Claude Code.')
    rows = [('review this diff before I commit', 'code-review', 'ok', 'Picked 3 of 3'), ('is this PR safe to merge?', 'code-review', 'ok', 'Picked 3 of 3'),
            ('look over my changes for missing tests', 'code-review', 'ok', 'Picked 3 of 3'), ('check this patch for risky patterns', 'code-review', 'ok', 'Picked 2 of 3'),
            ('find bugs in the last commit', 'code-review', 'ok', 'Picked 3 of 3'), ('add a failing test for the slug bug, then fix it', 'bug-triage', 'bad', 'Missed 0 of 3')]
    li = ''.join(f'<li><span class="rp-t"><strong>{r}</strong>{("Went to " + w) if k == "bad" else ""}</span><span class="pill {k}">{t}</span></li>' for r, w, k, t in rows)
    res_desc = (f'<p class="tp-row" style="gap: 10px; margin: 0"><span class="pill warn">Picked 5 of 6</span>Saved requests, with this description</p><ol class="rp-res" role="list" aria-label="Saved requests">{li}</ol>'
                '<p class="sm-hint" style="margin: 0">Each request ran 3 times. Description from the saved file. claude-haiku-5-5.</p>')
    foot_desc = '<a class="sm-btn sm-btn--sm" href="TA-35-Editor-AI.dc.html">Improve the description</a><button type="button" class="sm-btn" onClick="{{ close }}">Close</button>'
    dsim = drawer_aside('sim', 'Simulate a request', inline_ai('sim', '', chk_sim, res_sim, foot_sim, send='Send and simulate', busy='Simulating 3 times…', label='Simulate a request'))
    ddesc = drawer_aside('desc', 'Test this description', inline_ai('desc', '', chk_desc, res_desc, foot_desc, send='Send and test', busy='Testing 6 requests…', label='Test this description'))
    sec = 'style="margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--line-subtle)"'
    main = ('<div class="rp__main"><div class="rp__mh"><h2 id="wd-t" tabindex="-1">Why didn’t this skill run?</h2></div><div class="rp__mb">'
            '<p class="tp-p" style="margin: 0"><strong class="tp-mono" style="color: var(--ink)">code-review</strong> in Claude Code</p>'
            f'<section {sec}><h3 class="tp-label" style="margin: 0 0 6px">Discovery on disk</h3>'
            '<p class="tp-p" style="margin: 0">Found in <span class="tp-mono">~/.claude/skills/code-review</span> and turned on. No other copy comes before it in this project. <span class="sm-hint">No AI was used.</span></p></section>'
            f'<section {sec}><h3 class="tp-label" style="margin: 0 0 6px">Its description</h3><p class="tp-quote">{DESC}</p>'
            '<p class="sm-hint" style="margin: 6px 0 0">An agent picks a skill by reading this line and nothing else.</p>'
            + ai_row('Test this description', 'open_desc', 'Runs this skill’s 6 saved requests. Opens beside this dialog.') + '</section>'
            f'<section {sec}><h3 class="tp-label" style="margin: 0 0 6px">Simulate a request</h3>'
            '<label class="tp-p" style="margin: 0; display: block">Request<textarea class="tp-input" rows="2" style="display: block; width: 100%; margin-top: 4px; box-sizing: border-box">add a failing test for the slug bug, then fix it</textarea></label>'
            + ai_row('Simulate with AI', 'open_sim', 'Sends this request and the skill names. Opens beside this dialog.') + '</section>'
            '<div class="tp-row" style="margin-top: 18px; justify-content: flex-end"><a class="sm-btn" href="TA-34-Skill-page-AI.dc.html">Close</a></div></div></div>')
    frame = f'<div class="tp-dlg-bg"><div class="rp rp--c3{{{{ pairOpen }}}}" role="dialog" aria-modal="true" aria-labelledby="wd-t">{main}{dsim}{ddesc}</div></div>'
    extra = ("    v.is_sim = which === 'sim'; v.is_desc = which === 'desc'; v.pairOpen = (v.is_sim || v.is_desc) ? ' open' : '';\n"
             "    v.stOne = v.pCheck ? 'step' : null; v.stTwo = (v.pBusy || v.pRes) ? 'step' : null;\n")
    states = ['page', 'desc · check', 'desc · sending', 'desc · result', 'desc · error', 'desc · over limit', 'sim · check', 'sim · result', 'AI off']
    return add(page(file='TA-48-Why-didnt-it-run-drawer.dc.html', title='Why didn’t this skill run? · drawer', h1='code-review', lede=DESC,
                    body=BACKGROUND, code=ctx_code([], extra, inline=['sim', 'desc']), overlay=frame, states=states, default='desc · result', current='Skills', height=1100))


# TA-49 . Profiles . Suggest from a project (the dock, as built)
def profiles_page():
    chk = ('<div class="tp-stack" style="gap: 10px"><div><label class="tp-label" for="pf-p">Project folder</label><input id="pf-p" class="tp-input tp-mono" value="~/code/shop" style="max-width: none"></div>'
           '<div><label class="tp-label" for="pf-s">Skills from</label><select id="pf-s" class="sm-select" style="min-width: 0; width: 100%"><option>Claude Code · 58 skills</option></select></div></div>'
           + mini_egress(esc('Suggest a profile for a project with these signals. Use only the skills listed.\n\nFile extensions: .ts (212), .tsx (96), .json (31)\nManifests: package.json, tsconfig.json\nTop-level folders: src, tests, docs\n\nSkills: 58 names and descriptions from Claude Code'),
                         'About 6,200 tokens in, up to 600 out', 'Signal names and counts from a local scan, and skill names and descriptions. No file contents or full paths.'))
    skills = ['test-driven-development', 'code-review', 'systematic-debugging', 'frontend-patterns']
    chk_li = ''.join(f'<label class="tp-check tp-row" style="gap: 8px; font-size: 13.5px"><input type="checkbox" checked><span class="tp-mono">{k}</span></label>' for k in skills)
    res = (f'<p class="sm-hint" style="margin: 0">3,418 entries scanned. Extensions .ts (212), .tsx (96), .json (31). Manifests package.json, tsconfig.json. Folders src, tests, docs.</p>'
           '<p class="sm-hint" style="margin: 0">1 unknown skill name was dropped. Only existing skill names are included below.</p>'
           '<div><label class="tp-label" for="pf-n">Profile name</label><input id="pf-n" class="tp-input tp-mono" value="web-shop" style="max-width: none"></div>'
           '<div><label class="tp-label" for="pf-d">Description</label><textarea id="pf-d" class="tp-area" style="max-width: none; min-height: 64px">Skills for a TypeScript web shop: tests first, careful review, steady debugging.</textarea><p class="sm-hint" style="margin: 4px 0 0">79 / 500 characters</p></div>'
           f'<fieldset style="border: 0; padding: 0; margin: 0"><legend class="tp-label">Verified existing skills <span class="tp-num">4 selected</span></legend><div class="tp-stack" style="gap: 6px; margin-top: 6px">{chk_li}</div></fieldset>'
           '<p class="sm-hint" style="margin: 0">Suggestions only. Nothing is saved until you press Save profile.</p>')
    foot = '<button type="button" class="sm-btn sm-btn--accent">Save profile…</button><span class="sm-hint">Saving asks you to confirm.</span>'
    body = (f'        <div class="tp-stack"><section class="step" aria-labelledby="pf-h"><div class="tp-row" style="justify-content: space-between"><h2 id="pf-h" style="margin: 0">Your profiles</h2>{ai_btn("Suggest from a project", "open_profile")}</div>'
            f'          <div class="tp-box" style="margin-top: 10px"><table class="tp-tbl"><caption class="tp-sr">Profiles</caption><thead><tr><th scope="col">Profile</th><th scope="col">Skills</th><th scope="col">Where</th></tr></thead><tbody>'
            f'            <tr><td><strong>docs</strong></td><td>5 skills</td><td>{agm("Claude Code")} Claude Code</td></tr><tr><td><strong>release</strong></td><td>3 skills</td><td>{agm("Claude Code")} Claude Code</td></tr></tbody></table></div>'
            '          <p class="sm-hint" style="margin: 10px 0 0">A profile is a named set of skills you can turn on together. Making one by hand needs no AI.</p></section></div>')
    overlay = panel('profile', 'Suggest a profile', 'From a project folder you choose.', chk, res, foot, send='Send and suggest profile', busy='Looking at the project’s signals…')
    return add(page(file='TA-49-Profiles-suggest-AI.dc.html', title='Profiles · suggest from a project', tool='profiles', h1='Profiles',
                    lede='Named sets of skills you can turn on together.', body=body, code=ctx_code(['profile']), overlay=overlay,
                    states=['page', 'profile · not connected', 'profile · check', 'profile · sending', 'profile · result', 'profile · error', 'profile · over limit', 'AI off'],
                    default='profile · result', height=1100))


# TA-50 . Add project . two optional AI steps in the dock
def project_page():
    chk_s = mini_egress(esc('Suggest which skills this project needs. Use only the skills listed.\n\nFile extensions: .py (88), .toml (3)\nManifests: pyproject.toml\nTop-level folders: app, tests\n\nSkills: 58 names and descriptions from Claude Code'),
                        'About 6,100 tokens in, up to 500 out', 'Signal names and counts from a local scan, and skill names and descriptions. No file contents or full paths.')
    li = ''.join(f'<li><span class="rp-t"><strong class="tp-mono">{k}</strong>{t}</span></li>' for k, t in [('test-driven-development', 'The project has a tests folder and pytest in pyproject.toml.'), ('systematic-debugging', 'A Python service with background workers.'), ('code-review', 'Pull-request based, by its folder layout.')])
    res_s = f'<p class="sm-hint" style="margin: 0">3 skills suggested from 91 entries. 0 unknown names dropped.</p><ul class="rp-res" role="list">{li}</ul><p class="sm-hint" style="margin: 0">Suggestions only. Nothing is turned on. claude-haiku-5-5.</p>'
    foot_s = '<a class="sm-btn sm-btn--accent" href="TA-49-Profiles-suggest-AI.dc.html">Make a profile from these</a><button type="button" class="sm-btn" onClick="{{ close }}">Close</button>'
    chk_c = mini_egress(esc('Do these two instructions conflict? Answer conflict, compatible or unclear, with one sentence.\n\nA (CLAUDE.md line 14): Use tabs for indentation.\nB (AGENTS.md line 22): Indent with 2 spaces.\n… 1 more pair, 2 votes each'),
                        '2 pairs × 2 votes · about 600 tokens', 'Only the two quoted lines of each pair. Never whole files.')
    res_c = ('<ul class="rp-res" role="list"><li><span class="rp-t"><span class="pill bad">Conflict</span><strong style="margin-top: 6px">CLAUDE.md line 14 and AGENTS.md line 22</strong>They ask for different indentation in the same files.</span></li>'
             '<li><span class="rp-t"><span class="pill ok">Compatible</span><strong style="margin-top: 6px">AGENTS.md line 40 and CLAUDE.md line 31</strong>Both say to keep commits small.</span></li></ul>'
             '<p class="sm-hint" style="margin: 0">1 conflict, 1 compatible, 2 of 2 votes each. The AI can be wrong, so read each pair yourself.</p>')
    foot_c = '<button type="button" class="sm-btn" onClick="{{ close }}">Close</button>'
    body = ('        <div class="tp-stack"><section class="step" aria-labelledby="ap-h"><h2 id="ap-h">Project folder</h2>'
            '          <label class="tp-label" for="ap-p">The top folder of the repository. It must be inside your home folder.</label><input id="ap-p" class="tp-input tp-mono" value="~/code/api" style="max-width: none">'
            '          <div class="tp-row" style="margin-top: 12px"><button type="button" class="sm-btn sm-btn--accent">Add</button><a class="sm-btn" href="ATA-05-What-to-track.dc.html">Cancel</a><span class="sm-hint">Adding a project only changes this list. Its files are never touched.</span></div></section>'
            '          <sc-if value="{{ aiOn }}" hint-placeholder-val="{{ true }}"><section class="step" aria-labelledby="ap-a"><div class="tp-row" style="justify-content: space-between"><h2 id="ap-a" style="margin: 0">Before you add it, optional</h2><span class="ai-src">Your AI service</span></div>'
            '          <p class="tp-p" style="margin: 6px 0 10px">Both read the folder on your computer first. Neither changes anything in it.</p>'
            '          <div class="tp-row"><button type="button" class="sm-btn" onClick="{{ open_suggest }}">Suggest which skills this project needs</button><button type="button" class="sm-btn" onClick="{{ open_contra }}">Check for contradictions</button></div></section></sc-if></div>')
    overlay = (panel('suggest', 'Which skills does it need?', 'From the folder’s file types and layout.', chk_s, res_s, foot_s, send='Send and suggest', busy='Looking at the project’s signals…') +
               panel('contra', 'Do its instructions conflict?', '2 pairs found in ~/code/api.', chk_c, res_c, foot_c, send='Send and judge', busy='Judging 2 pairs…'))
    states = ['page', 'suggest · check', 'suggest · result', 'contra · check', 'contra · result', 'contra · error', 'AI off']
    return add(page(file='TA-50-Add-project-AI.dc.html', title='Add project · two optional AI steps', tool='tracking', h1='Add project folder',
                    lede='A repository whose own skills you want to see. The Skills table shows one project at a time.', body=body,
                    code=ctx_code(['suggest', 'contra']), overlay=overlay, states=states, default='suggest · result', height=1100))


# TA-51 . Install review . Explain with AI and a second opinion per finding
def install_review():
    chk_b = mini_egress(esc('Summarise this skill for someone deciding whether to install it. Every claim must quote the file it names.\n\n[SKILL.md]\n[scripts/post.sh]\n[risk findings: 1]'),
                        'About 3,600 tokens in, up to 900 out', 'The skill’s files and the risk findings. Nothing is installed or run.')
    res_b = ('<p class="tp-p" style="margin: 0">It reviews a pull request and posts the findings as a comment. <span class="sm-hint">Summary not checked.</span></p>'
             '<p class="sm-cap" style="margin: 12px 0 4px">What it can do</p><p class="tp-p" style="margin: 0"><strong style="color: var(--ink)">network</strong>: posts to GitHub. <span class="tp-mono">scripts/post.sh</span> <q class="tp-mono">gh pr comment</q></p>'
             '<p class="sm-hint" style="margin: 10px 0 0">1 claim dropped because its quote is not in the files. claude-haiku-5-5.</p>')
    chk_r = mini_egress(esc('Is this finding a real risk for this skill, or expected? Quote the file.\n\nFinding: scripts/post.sh runs gh pr comment\n[scripts/post.sh]'),
                        'About 700 tokens in, up to 300 out', 'The finding and the one file it names.')
    res_r = ('<p class="tp-row" style="gap: 10px; margin: 0"><span class="pill info">Likely expected</span>Second opinion, not a verdict</p>'
             '<p class="tp-p" style="margin: 8px 0 0">The skill is meant to comment on pull requests, so this call is part of its job. <span class="tp-mono">scripts/post.sh</span> <q class="tp-mono">gh pr comment --body-file</q></p>'
             '<p class="sm-hint" style="margin: 8px 0 0">The AI can be wrong. Read the file before you install. claude-haiku-5-5.</p>')
    body = (f'        <div class="tp-stack"><section class="step" aria-labelledby="ir-s"><div class="tp-row" style="justify-content: space-between"><h2 id="ir-s" style="margin: 0">What you are about to install</h2>{ai_btn("Explain with AI", "open_brief")}</div>'
            '          <p class="tp-p" style="margin: 8px 0 0"><strong class="tp-mono" style="color: var(--ink)">pr-commenter</strong> from <span class="tp-mono">github.com/acme/skills</span> · 2 files · SKILL.md, scripts/post.sh</p>'
            '          <p class="tp-row" style="gap: 8px; margin: 10px 0 0"><span class="pill ok">Valid</span><span class="pill warn">1 finding</span></p></section>'
            '          <section class="step" aria-labelledby="ir-f"><h2 id="ir-f">Risk findings</h2>'
            '            <div class="ai-item" style="margin-top: 8px"><div><h3>Runs a command that can reach the network</h3><p class="tp-p" style="margin: 0"><span class="tp-mono">scripts/post.sh</span> line 4 <q class="tp-mono">gh pr comment</q>. Found by a text match. No AI was used.</p>'
            f'              <div style="margin-top: 8px">{ai_btn("Second opinion", "open_risk")}</div></div></div></section>'
            '          <div class="tp-row"><button type="button" class="sm-btn sm-btn--accent">Install</button><button type="button" class="sm-btn">Cancel</button><span class="sm-hint">Installing copies the files. Nothing in them is run.</span></div></div>')
    close = '<button type="button" class="sm-btn" onClick="{{ close }}">Close</button>'
    overlay = (panel('brief', 'Explain this skill', 'A plain-words summary of what installing it does.', chk_b, res_b, close, send='Send and explain', busy='Explaining the skill…') +
               panel('risk', 'Second opinion on a finding', 'Runs a command that can reach the network.', chk_r, res_r, close, send='Send and ask', busy='Reading the file…'))
    states = ['page', 'brief · check', 'brief · result', 'risk · check', 'risk · result', 'risk · error', 'AI off']
    return add(page(file='TA-51-Install-review-AI.dc.html', title='Install review · explain and second opinion', tool='install', h1='Review before installing',
                    lede='The files, the checks Jackfield ran, and two optional AI steps. Nothing is installed until you press Install.', body=body,
                    code=ctx_code(['brief', 'risk']), overlay=overlay, states=states, default='risk · result', height=1100))


for n in (1, 2, 3):
    hero(n)
for f in (why_dialog, profiles_page, project_page, install_review):
    f()
