"""Shared shell for the Jackfield Advanced tool pages (Round 7).

Every page is built from the approved S10 tool page (ATA-09) styles and header,
plus a grouped tool sidebar (the build's tool shell) and a few new tp-* blocks.
"""
import json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
BASE_CSS = open(os.path.join(HERE, 'base.css')).read() + '\n/* Agent marks added in design system v12 (from ATA-01). */\n' + open(os.path.join(HERE, 'marks.css')).read().replace('\n', '')
LOGO = open(os.path.join(HERE, 'logo.svg')).read()

# ---------------------------------------------------------------- directory
# (id, name, short text, light file)
GROUPS = [
    ('Add skills', 'Bring in skills from outside, or start from a pattern.', [
        ('', [
            ('install', 'Install', 'From the skills.sh registry, a package command or a folder.', 'TA-01-Install.dc.html'),
            ('templates', 'Templates', 'Starting layouts for new skills. Add your own.', 'TA-02-Templates.dc.html'),
            ('profiles', 'Profiles', 'Named sets of skills you can turn on together.', 'TA-03-Profiles.dc.html'),
            ('source-update', 'Update from folder', 'Replace one copy with a newer folder, after a full review.', 'TA-04-Update-from-folder.dc.html'),
            ('instances', 'Skill copies', 'Every copy on disk. Select several and act on them at once.', 'TA-05-Skill-copies.dc.html'),
        ]),
    ]),
    ('Check my setup', 'Find out what’s wrong and why.', [
        ('', [
            ('quality', 'Quality', 'Broken documents, weak descriptions and copies that drifted.', 'TA-06-Quality.dc.html'),
            ('workspaces', 'Where agents look', 'Every folder each agent reads skills from, and which exist.', 'TA-07-Where-agents-look.dc.html'),
            ('doctor', 'Doctor', 'Check the library index and skill folders for problems.', 'TA-08-Doctor.dc.html'),
        ]),
    ]),
    ('AI assist', 'Uses your own AI service. You see what’s sent first, every time.', [
        ('', [
            ('ai-settings', 'Connection', 'Choose an AI service, set spending limits, test it.', 'TA-09-Connection.dc.html'),
        ]),
        ('Write', [
            ('ai-draft', 'Draft a skill', 'Turn a short idea into a skill, checked before you create it.', 'TA-10-Draft.dc.html'),
            ('ai-improve', 'Improve a description', 'Rewrites that are kept only when they measurably help.', 'TA-11-Improve.dc.html'),
            ('ai-profile', 'Suggest a profile', 'A profile for a project, picked from skills you have.', 'TA-12-Suggest-profile.dc.html'),
            ('ai-port', 'Porting notes', 'What changes when another agent reads a skill.', 'TA-13-Porting-notes.dc.html'),
            ('ai-ask', 'Ask your library', 'Which of your skills fits a task, in plain words.', 'TA-14-Ask.dc.html'),
        ]),
        ('Test', [
            ('ai-trigger', 'Trigger test', 'Which skill does your model pick for each request?', 'TA-15-Trigger-test.dc.html'),
            ('ai-evals', 'Does it help?', 'The same requests with and without a skill, compared.', 'TA-16-Does-it-help.dc.html'),
            ('ai-ablate', 'Does it earn its place?', 'Remove a skill or one section and see if results get worse.', 'TA-17-Earn-its-place.dc.html'),
        ]),
        ('Shorten', [
            ('ai-concise', 'Shorten a skill', 'A shorter skill: the main file shrinks, details move to reference files.', 'TA-18-Shorten.dc.html'),
            ('ai-budget', 'Fit the listing budget', 'Get every skill back into Claude Code’s skill list.', 'TA-19-Fit-budget.dc.html'),
        ]),
        ('Find conflicts', [
            ('ai-conflicts', 'Contradiction check', 'Lines in CLAUDE.md and AGENTS.md that disagree.', 'TA-20-Contradictions.dc.html'),
            ('ai-overlap', 'Overlap check', 'Skills that compete for the same requests.', 'TA-21-Overlap.dc.html'),
            ('ai-explain', 'Explain risk findings', 'Risky patterns in a skill, with a second opinion.', 'TA-22-Explain-risk.dc.html'),
        ]),
    ]),
    ('Settings', 'How Jackfield looks and what it shows.', [
        ('', [
            ('settings', 'Settings', 'Theme, text size, number format, index maintenance and the AI service.', 'TA-39-Settings-AI.dc.html'),
            ('tracking', 'What to track', 'Which agents, project folders and tool groups Jackfield shows.', 'ATA-05-What-to-track.dc.html'),
        ]),
    ]),
]
TOOL = {}
for g, gt, subs in GROUPS:
    for sub, items in subs:
        for (tid, name, text, f) in items:
            TOOL[tid] = dict(id=tid, name=name, text=text, file=f, group=g, sub=sub)

# ---------------------------------------------------------------- new CSS
EXTRA_CSS = r"""
.tp-replaced{margin:20px 0 0;padding:12px 16px;border:1px solid var(--line);border-left:3px solid var(--warn);background:var(--raise);border-radius:12px;font-size:14px;line-height:1.5;color:var(--ink)}
.tp-replaced strong{font-weight:600}
@media (max-width:640px){.tp-tbl.tp-cards thead{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
.tp-tbl.tp-cards,.tp-tbl.tp-cards tbody{display:block}
.tp-tbl.tp-cards tr{display:grid;grid-template-columns:28px minmax(0,1fr) auto;gap:2px 8px;padding:10px 12px;border-top:1px solid var(--line-subtle)}
.tp-tbl.tp-cards td{display:block;padding:0!important;border:0!important}
.tp-tbl.tp-cards td:first-child{grid-row:1 / span 3}
.tp-tbl.tp-cards td.tp-c-state{grid-column:3;grid-row:1}
.tp-tbl.tp-cards td.tp-c-path{grid-column:2 / span 2;overflow-wrap:anywhere;white-space:normal}
.tp-tbl.tp-cards td:last-child:not(.tp-c-state){grid-column:2 / span 2}
.tp-tbl.tp-cards tr.sel{background:var(--accent-soft)}.tp-tbl.tp-cards tr.sel td{background:none!important}}
.tp-tabs a{position:relative}
.tp-tab-n{position:absolute;top:6px;left:calc(50% + 6px);min-width:16px;height:16px;padding:0 4px;box-sizing:border-box;border-radius:8px;background:var(--ink);color:var(--surface);font:600 10px/16px var(--font-sans);text-align:center}
/* Round 7 (2026-11-30): tool shell with grouped sidebar, and tool page blocks. Tokens only. */
.tp-wrap{display:flex;flex-wrap:wrap;gap:40px;align-items:flex-start;padding-top:28px}
.tp-side{flex:0 0 216px;min-width:0;font-size:13.5px}
.tp-side .all{display:inline-flex;align-items:center;gap:6px;color:var(--ink-2);text-decoration:none;font-weight:500;margin-bottom:14px}
.tp-side h2,.tp-side .tp-side-g{margin:16px 0 4px;font:600 12px/16px var(--font-sans);letter-spacing:.02em;color:var(--mute)}
.tp-side h3,.tp-side .tp-side-s{margin:8px 0 2px 10px;font:500 11.5px/16px var(--font-sans);color:var(--text-faint)}
.tp-side ul{list-style:none;margin:0;padding:0}
.tp-side li a{display:block;padding:5px 10px;border-radius:7px;color:var(--ink-2);text-decoration:none;line-height:1.35}
.tp-side li a:hover{background:var(--raise)}
.tp-side li a[aria-current="page"]{background:var(--surface);color:var(--ink);font-weight:600;box-shadow:inset 0 0 0 1px var(--line)}
.tp-content{flex:999 1 560px;min-width:0;max-width:900px}
@media (max-width:860px){.tp-side{display:none}.tp-wrap{padding-top:8px}}
.tp-head{padding:0 0 22px}
.tp-head h1{margin:0;font-size:30px;line-height:1.12;font-weight:600;letter-spacing:-.02em}
.tp-lede{margin:8px 0 0;font-size:15px;line-height:1.55;color:var(--ink-2);max-width:68ch}
.tp-stack{display:flex;flex-direction:column;gap:16px}
.tp-row{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.tp-p{margin:0;font-size:14px;line-height:1.55;color:var(--ink-2)}
.tp-mono{font-family:var(--font-mono);font-size:12.5px}
.tp-label{display:block;margin:0 0 6px;font:600 13px/18px var(--font-sans);color:var(--ink)}
.tp-input,.tp-area{box-sizing:border-box;width:100%;max-width:560px;height:40px;padding:0 12px;border:1px solid var(--line);border-radius:var(--radius-sm);background:var(--surface);color:var(--ink);font:400 14px/1.4 var(--font-sans)}
.tp-area{height:auto;min-height:96px;padding:10px 12px;resize:vertical;line-height:1.55}
.tp-input:focus-visible,.tp-area:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.tp-seg{display:inline-flex;flex-wrap:wrap;gap:4px;padding:4px;border:1px solid var(--line);border-radius:12px;background:var(--raise)}
.tp-seg button{height:32px;padding:0 14px;border:0;border-radius:8px;background:transparent;color:var(--ink-2);font:500 13.5px/1 var(--font-sans);cursor:pointer}
.tp-seg button[aria-pressed="true"]{background:var(--surface);color:var(--ink);font-weight:600;box-shadow:0 1px 2px rgba(0,0,0,.08),inset 0 0 0 1px var(--line)}
.tp-chip{display:inline-flex;align-items:center;gap:6px;height:30px;padding:0 12px;border:1px solid var(--line);border-radius:999px;background:var(--surface);color:var(--ink-2);font:500 13px/1 var(--font-sans);cursor:pointer}
.tp-chip b{font-weight:600;color:var(--ink)}
.tp-chip[aria-pressed="true"]{border-color:var(--ink);color:var(--ink);box-shadow:inset 0 0 0 1px var(--ink)}
.pill{display:inline-flex;align-items:center;gap:5px;height:22px;padding:0 8px;border-radius:999px;border:1px solid var(--line);background:var(--surface);font:600 12px/1 var(--font-sans);color:var(--ink-2);white-space:nowrap}
.pill::before{content:"";width:12px;height:12px;flex:none;background:currentColor;-webkit-mask:var(--pi) center/contain no-repeat;mask:var(--pi) center/contain no-repeat}
.pill.ok{--pi:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='m5 12.5 4.5 4.5L19 7.5' fill='none' stroke='black' stroke-width='2.6' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E");color:var(--ink)}
.pill.warn{--pi:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cg fill='none' stroke='black' stroke-width='2.4' stroke-linecap='round'%3E%3Cpath d='M12 4 2.5 20h19z'/%3E%3Cpath d='M12 10v4.5M12 17.5h.01'/%3E%3C/g%3E%3C/svg%3E");color:var(--warn)}
.pill.bad{--pi:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cg fill='none' stroke='black' stroke-width='2.4' stroke-linecap='round'%3E%3Ccircle cx='12' cy='12' r='9'/%3E%3Cpath d='M12 7.5v5.5M12 16.5h.01'/%3E%3C/g%3E%3C/svg%3E");color:var(--bad);background:var(--bad-soft);border-color:transparent}
.pill.info{--pi:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cg fill='none' stroke='black' stroke-width='2.4' stroke-linecap='round'%3E%3Ccircle cx='12' cy='12' r='9'/%3E%3Cpath d='M12 11v5.5M12 7.5h.01'/%3E%3C/g%3E%3C/svg%3E");color:var(--accent);background:var(--accent-soft);border-color:transparent}
.pill.unk{--pi:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cg fill='none' stroke='black' stroke-width='2.4' stroke-linecap='round'%3E%3Cpath d='M9.2 9.2a2.9 2.9 0 0 1 5.6 1c0 2-2.8 2.4-2.8 4.3M12 18h.01'/%3E%3C/g%3E%3C/svg%3E");color:var(--mute);border-style:dashed}
.pill.off{--pi:none;color:var(--mute)}
.pill.off::before{width:8px;height:8px;border-radius:50%;border:1.5px solid currentColor;background:none;-webkit-mask:none;mask:none;box-sizing:border-box}
.tp-box{overflow-x:auto;border:1px solid var(--line);border-radius:14px;background:var(--surface)}
.tp-tbl{width:100%;border-collapse:collapse;font-size:13.5px}
.tp-tbl th{text-align:left;font:600 12px/16px var(--font-sans);color:var(--mute);padding:10px 14px;border-bottom:1px solid var(--line);white-space:nowrap;background:var(--surface)}
.tp-tbl td{padding:10px 14px;border-bottom:1px solid var(--line-subtle);vertical-align:top;color:var(--ink-2)}
.tp-tbl tr:last-child td{border-bottom:0}
.tp-tbl td strong{color:var(--ink);font-weight:600}
.tp-tbl tr.sel td{background:var(--accent-soft)}
.tp-tbl input[type="checkbox"],.tp-check input{width:16px;height:16px;accent-color:var(--accent);margin:0}
.tp-meter{height:10px;border-radius:999px;background:var(--raise);border:1px solid var(--line);overflow:hidden;position:relative}
.tp-meter>span{display:block;height:100%;background:var(--ink-2);border-radius:999px}
.tp-meter.over>span{background:var(--bad)}
.tp-meter i{position:absolute;top:-3px;bottom:-3px;width:2px;background:var(--ink)}
.tp-code{margin:0;padding:12px 0;background:var(--raise);border:1px solid var(--line);border-radius:11px;font:400 12.5px/1.65 var(--font-mono);color:var(--ink-2);overflow-x:auto}
.tp-code div{padding:0 14px 0 0;white-space:pre}
.tp-code div span.ln{display:inline-block;width:38px;padding-right:12px;text-align:right;color:var(--mark-faint);user-select:none}
.tp-code div.add{background:var(--accent-soft);color:var(--ink)}
.tp-code div.del{background:var(--bad-soft);color:var(--ink-2);text-decoration:line-through;text-decoration-color:var(--bad)}
.tp-code div.add span.ln::after{content:" +";color:var(--accent)}
.tp-code div.del span.ln::after{content:" −";color:var(--bad)}
.tp-quote{margin:0;padding:8px 12px;border-radius:9px;background:var(--raise);font:400 13px/1.55 var(--font-mono);color:var(--ink)}
.tp-ld{display:grid;grid-template-columns:minmax(0,260px) minmax(0,1fr);gap:16px;align-items:start}
@media (max-width:720px){.tp-ld{grid-template-columns:minmax(0,1fr)}}
.tp-list{display:flex;flex-direction:column;gap:2px;padding:6px;border:1px solid var(--line);border-radius:14px;background:var(--surface)}
.tp-list button{display:flex;flex-direction:column;align-items:flex-start;gap:2px;width:100%;padding:9px 12px;border:0;border-radius:9px;background:transparent;color:var(--ink-2);text-align:left;font:400 13px/1.4 var(--font-sans);cursor:pointer}
.tp-list button strong{color:var(--ink);font-size:14px;font-weight:600}
.tp-list button[aria-pressed="true"]{background:var(--accent-soft)}
.tp-list button[aria-pressed="true"] strong{color:var(--accent)}
.tp-verdict{display:flex;gap:14px;align-items:flex-start;padding:16px 18px;border-radius:14px;border:1px solid var(--line);background:var(--surface)}
.tp-verdict.good{border-color:var(--accent);background:var(--accent-soft)}
.tp-verdict.bad{border-color:transparent;background:var(--bad-soft)}
.tp-verdict h3{margin:0 0 2px;font-size:16px;font-weight:600;letter-spacing:-.01em;color:var(--ink)}
.tp-big{font:600 28px/1 var(--font-sans);letter-spacing:-.02em;color:var(--ink)}
.tp-stat{display:flex;flex-direction:column;gap:6px;padding:14px 16px;border:1px solid var(--line);border-radius:14px;background:var(--surface);min-width:0}
.tp-grid3{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}
.tp-grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px}
.tp-egress{display:flex;gap:24px;flex-wrap:wrap;margin-top:12px;font-size:13px;color:var(--ink-2)}
.tp-err{margin:0;font-size:14px;color:var(--bad);display:flex;align-items:center;gap:8px}
.tp-runs li{display:flex;gap:12px;flex-wrap:wrap;padding:8px 0;border-top:1px solid var(--line-subtle);font-size:13px;color:var(--ink-2)}
.tp-runs ul{list-style:none;margin:6px 0 0;padding:0}
.tp-dlg-bg{position:fixed;inset:0;z-index:8;background:rgba(18,18,17,.42);display:flex;align-items:flex-start;justify-content:center;padding:72px 16px 16px;box-sizing:border-box;overflow:auto}
.tp-dlg{width:100%;max-width:620px;background:var(--surface);border:1px solid var(--line);border-radius:18px;box-shadow:var(--shadow-panel);padding:22px 24px}
.tp-dlg h2{margin:0;font-size:20px;font-weight:600;letter-spacing:-.015em}
.tp-bar{position:sticky;bottom:16px;z-index:4;display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:10px 12px 10px 16px;border-radius:14px;background:var(--toast);color:var(--on-toast);box-shadow:var(--shadow-toast);font-size:14px}
.tp-bar .sm-btn{height:32px;background:transparent;color:var(--on-toast);border-color:rgba(127,127,127,.5)}
.tp-bar .sm-btn--accent{background:var(--accent);color:var(--on-accent);border-color:var(--accent)}
.tp-skip{position:absolute;left:-9999px}
.tp-rule{border:0;border-top:1px solid var(--line-subtle);margin:4px 0}
.sm-btn--primary{background:var(--ink);color:var(--bg);border-color:var(--ink);font-weight:600}
.sm-btn[disabled]{opacity:.5;cursor:not-allowed}
.tp-kv{display:grid;grid-template-columns:minmax(0,180px) minmax(0,1fr);gap:8px 16px;margin:0;font-size:13.5px}
.tp-kv dt{color:var(--mute)}
.tp-kv dd{margin:0;color:var(--ink-2);min-width:0;overflow-wrap:anywhere}
@media (max-width:560px){.tp-kv{grid-template-columns:minmax(0,1fr)}.tp-kv dd{margin-bottom:6px}}
.tp-num{display:inline-grid;place-items:center;min-width:22px;height:22px;padding:0 6px;border-radius:999px;background:var(--raise);border:1px solid var(--line);font:600 12px/1 var(--font-sans);color:var(--ink-2);box-sizing:border-box}
.tp-sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}

/* Fixes after the render check (2026-11-30). */
.sm-root.dark .tp-dlg-bg{background:rgba(0,0,0,.66)}
.sm-root.dark .tp-dlg{border-color:var(--line);box-shadow:0 24px 60px rgba(0,0,0,.6)}
.sm-root a.sm-btn{color:var(--ink);text-decoration:none}
.sm-root a.sm-btn--accent{color:var(--on-accent)}
.sm-root a.sm-btn--primary{color:var(--bg)}
.sm-root a.sm-search{color:var(--mute);text-decoration:none}
.pill::before{content:none}
.pill.ok::before,.pill.warn::before,.pill.bad::before,.pill.info::before,.pill.unk::before,.pill.off::before{content:""}
.tp-find{display:grid;grid-template-columns:minmax(0,140px) minmax(0,1fr) auto;gap:6px 14px;align-items:start;padding:12px 0;border-top:1px solid var(--line-subtle)}
.tp-find.two{grid-template-columns:minmax(0,120px) minmax(0,1fr)}
@media (max-width:560px){.tp-find,.tp-find.two{grid-template-columns:minmax(0,1fr)}}
.tp-tabs{display:none}
@media (max-width:640px){
  .sm-nav nav[aria-label="Main"]{display:none!important}
  .sm-nav{min-height:56px;gap:10px;flex-wrap:nowrap}
  .sm-root a.sm-search{width:auto;flex:0 0 auto}
  .sm-search>span:not(.sm-kbd){position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
  .tp-tabs{display:flex;position:fixed;left:0;right:0;bottom:0;z-index:6;height:64px;border-top:1px solid var(--line);background:var(--surface);padding:0 4px}
  .tp-tabs a{flex:1 1 0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;font:500 11.5px/1 var(--font-sans);color:var(--mute);text-decoration:none;min-height:44px}
  .tp-tabs a[aria-current="page"]{color:var(--ink);font-weight:600}
  .sm-undo,.tp-bar{bottom:80px}
  .tp-head h1{font-size:26px}
}
"""

ICON_BACK = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m15 6-6 6 6 6"/></svg>'
ICON_ERR = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v6M12 16.5h.01"/></svg>'
ICON_X = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>'


def esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def header(current='Advanced'):
    def link(href, label, extra=''):
        cur = ' aria-current="page"' if label == current else ''
        return f'<a class="sm-nav__link" href="{href}"{cur}>{label}{extra}</a>'
    return f'''  <header class="sm-nav">
    <a href="ATA-01-Skills.dc.html" style="display: flex; align-items: center; gap: 10px; text-decoration: none; color: var(--ink); font-weight: 600; font-size: 15px; letter-spacing: -0.01em">
      {LOGO.strip()}
    </a>
    <nav aria-label="Main" style="display: flex; gap: 26px; flex-wrap: wrap">
      {link("ATA-01-Skills.dc.html", "Skills")}
      {link("A08-Needs-Attention.dc.html", "Needs attention", '<span class="sm-nav__count">3</span>')}
      {link("A09-Trash-Backups.dc.html", "Trash &amp; backups")}
      {link("TA-40-Advanced-no-AI.dc.html", "Advanced")}
    </nav>
    <div style="flex: 1 1 auto"></div>
    <a class="sm-search" href="A13-Search.dc.html" style="text-decoration: none"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg><span style="flex: 1; text-align: left">Search skills and actions</span><span class="sm-kbd">/</span></a>
    <button type="button" class="sm-btn sm-btn--icon" aria-label="Switch theme" onClick="{{{{ toggleTheme }}}}"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg></button>
    <a class="sm-btn sm-btn--icon" href="TA-23-Help.dc.html" aria-label="Help and keyboard shortcuts"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M9.6 9.4a2.5 2.5 0 0 1 4.8.9c0 1.7-2.4 2.1-2.4 3.6"/><path d="M12 17.3h.01"/></svg></a>
  </header>
'''.replace('{TABS}', '') + TABS_HTML(current)


def TABS_HTML(current):
    cur = ' aria-current="page"'
    return TABS.format(c1=cur if current == 'Skills' else '', c2='', c3=cur if current.startswith('Trash') else '', c4=cur if current == 'Advanced' else '')


TABS = '''  <nav class="tp-tabs" aria-label="Main">
    <a href="ATA-01-Skills.dc.html"{c1}><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>Skills</a>
    <a href="A08-Needs-Attention.dc.html"{c2} style="text-align: center"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M12 3 2 20h20L12 3z"/><path d="M12 10v4M12 17h.01"/></svg><span class="tp-tab-n" aria-hidden="true">3</span>Needs attention<span class="tp-sr">, 3 items</span></a>
    <a href="A09-Trash-Backups.dc.html"{c3}><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/></svg>Trash &amp; backups</a>
    <a href="TA-40-Advanced-no-AI.dc.html"{c4}><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h10"/></svg>Advanced</a>
  </nav>
'''


SIDE_FILES = {}


def sidebar(current_id):
    # Round 9: Advanced has no AI group; AI actions live next to the feature they help.
    out = ['      <nav class="tp-side" aria-label="Tools">',
           f'        <a class="all" href="TA-40-Advanced-no-AI.dc.html">{ICON_BACK}All tools</a>']
    for g, gt, subs in GROUPS:
        if g == 'AI assist':
            continue
        out.append(f'        <p class="tp-side-g">{esc(g)}</p>')
        for sub, items in subs:
            if sub:
                out.append(f'        <p class="tp-side-s">{esc(sub)}</p>')
            out.append('        <ul>')
            for (tid, name, text, f) in items:
                cur = ' aria-current="page"' if tid == current_id else ''
                out.append(f'          <li><a href="{SIDE_FILES.get(tid, f)}"{cur}>{esc(name)}</a></li>')
            out.append('        </ul>')
    out.append('      </nav>')
    return '\n'.join(out)


def crumb(tool):
    t = TOOL[tool]
    parts = [f'<a href="TA-40-Advanced-no-AI.dc.html" style="color: var(--mute)">Advanced</a>',
             '<span aria-hidden="true">/</span>', f'<span>{esc(t["group"])}</span>']
    if t['sub']:
        parts += ['<span aria-hidden="true">/</span>', f'<span>{esc(t["sub"])}</span>']
    return ('<nav aria-label="Breadcrumb" style="display: flex; flex-wrap: wrap; gap: 8px; font-size: 13px; color: var(--mute); margin-bottom: 6px">'
            + ''.join(parts) + '</nav>')


def replaced(text):
    """In-board note on a board that a later round replaces (so the file says it, not only the canvas)."""
    return f'    <div role="note" class="tp-replaced"><strong>Replaced.</strong> {text}</div>\n'


def step(n, title, body, sid, extra_style=''):
    st = f' style="{extra_style}"' if extra_style else ''
    num = f'<span class="n" aria-hidden="true">{n}</span>' if n else ''
    return f'''<section class="step" aria-labelledby="{sid}"{st}>
  <h2 id="{sid}">{num}{title}</h2>
{body}
</section>'''


def undo(cond, text, fn='undo', dismiss='dismiss'):
    return f'''  <sc-if value="{{{{ {cond} }}}}" hint-placeholder-val="{{{{ false }}}}">
    <div role="status" class="sm-undo"><span>{text}</span><button type="button" onClick="{{{{ {fn} }}}}">Undo</button><button type="button" class="sm-undo__x" aria-label="Dismiss" onClick="{{{{ {dismiss} }}}}">{ICON_X}</button></div>
  </sc-if>'''


def egress(sent, to='Anthropic (Claude) · claude-haiku-5-5', size='About 120 tokens in, 40 out',
           note='Only this text leaves your computer. Nothing else from the skill is sent.',
           send_label='sendLabel', send_fn='send', err_cond='isError', today='Today: 41,200 of your 2,000,000-token daily limit used'):
    return f'''  <p class="sm-hint" style="margin: 0 0 12px">{note}</p>
  <pre class="sent">{sent}</pre>
  <div class="tp-egress">
    <span><span class="sm-cap" style="margin-right: 6px">To</span>{to}</span>
    <span><span class="sm-cap" style="margin-right: 6px">Size</span>{size}</span>
    <span><span class="sm-cap" style="margin-right: 6px">Limit</span>{today}</span>
  </div>
  <div class="tp-row" style="margin-top: 16px">
    <button type="button" class="sm-btn sm-btn--accent" onClick="{{{{ {send_fn} }}}}">{{{{ {send_label} }}}}</button>
    <sc-if value="{{{{ {err_cond} }}}}" hint-placeholder-val="{{{{ false }}}}">
      <p role="alert" class="tp-err">{ICON_ERR}<span>Couldn’t reach your AI service. Check it in <a href="TA-39-Settings-AI.dc.html">Settings → AI service</a>, then try again. Nothing was changed.</span></p>
    </sc-if>
  </div>'''


def past_runs(rows):
    lis = ''.join(f'<li><span style="min-width: 120px">{a}</span><span style="flex: 1 1 200px">{b}</span><span class="sm-hint">{c}</span></li>' for a, b, c in rows)
    return f'''<details style="border-top: 1px solid var(--line-subtle); padding-top: 8px">
  <summary>Past runs on this computer</summary>
  <div class="tp-runs"><ul>{lis}</ul></div>
  <p class="sm-hint" style="margin: 6px 0 0">Saved in ~/.local/share/jackfield/ai/runs. A run cut off part-way says so.</p>
</details>'''


JS_TEMPLATE = r"""class Component extends DCLogic {
  constructor(props) { super(props); this.state = Object.assign({ dark: null, st: null, stFor: null }, %(init)s); }
  componentDidMount() {
    this._key = (e) => { if (e.key === 'Escape' && this._close) { e.preventDefault(); this._close(); } };
    if (typeof document !== 'undefined') document.addEventListener('keydown', this._key);
  }
  componentWillUnmount() { if (typeof document !== 'undefined') document.removeEventListener('keydown', this._key); }
  componentDidUpdate() {
    if (typeof document === 'undefined') return;
    const h = document.querySelector('.ai-panel h2[tabindex]');
    if (h && !this._open) { this._opener = document.activeElement; h.focus(); }
    if (!h && this._open && this._opener && this._opener.isConnected) this._opener.focus();
    this._open = !!h;
  }
  renderVals() {
    const S = this.state, P = this.props;
    const dark = S.dark === null ? !!(P.dark ?? %(dark)s) : S.dark;
    const st = (S.st && S.stFor === (P.state ?? null)) ? S.st : (P.state || '%(default)s');
    const go = (x, more) => this.setState(Object.assign({ st: x, stFor: P.state ?? null }, more || {}));
    const set = (o) => this.setState(o);
    const v = {};
%(code)s
    v.theme = (dark ? 'dark' : 'light') + (v.panelOpen ? ' has-panel' : '');
    this._close = v.panelOpen ? v.close : null;
    v.toggleTheme = () => this.setState({ dark: !dark });
    return v;
  }
}"""


def page(*, file, title, tool=None, h1, lede, body, code='', states=None, default=None,
         init='{}', height=1200, current='Advanced', extra_props=None, wide=False, overlay='', pre=''):
    """Build one light artboard. Returns (filename, html, props)."""
    states = states or ['default']
    default = default or states[0]
    props = {'dark': {'editor': 'boolean', 'default': False}}
    if len(states) > 1:
        props['state'] = {'editor': 'enum', 'options': states, 'default': default}
    if extra_props:
        props.update(extra_props)
    props['$preview'] = {'width': 1440, 'height': height}
    side = sidebar(tool) if tool else ''
    crumbs = crumb(tool) if tool else ''
    maxw = 'max-width: 1240px' if not wide else 'max-width: 1360px'
    content = f'''    <div class="tp-wrap">
{side}
      <div class="tp-content"{' style="max-width: 1080px"' if wide else ''}>
        <div class="tp-head">
          {crumbs}
          <h1>{h1}</h1>
          <p class="tp-lede">{lede}</p>
        </div>
{body}
      </div>
    </div>'''
    js = JS_TEMPLATE % dict(init=init, dark='false', default=default, code=code)
    html = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<script src="./support.js"></script>
</head>
<body>
<x-dc>
<helmet>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&amp;family=IBM+Plex+Mono:wght@400;500;600&amp;display=swap" rel="stylesheet">
<style>{BASE_CSS}{EXTRA_CSS}</style>
</helmet>
<div class="sm-root {{{{ theme }}}}">
{header(current)}
  <main class="sm-main" style="{maxw}">
{pre}{content}
  </main>
{overlay}
</div>
</x-dc>
<script type="text/x-dc" data-dc-script data-props='{json.dumps(props, ensure_ascii=False).replace("&", "&amp;").replace("'", "&#39;")}'>
{js}
</script>
</body>
</html>
'''
    return file, html, props


def dark_file(n):
    if n.startswith('ATA-'):
        return 'ATD-' + n[4:]
    if n.startswith('TA-'):
        return 'TD-' + n[3:]
    if re.match(r'A\d\d-', n):
        return 'D' + n[1:]
    return n


def to_dark(name, html):
    """Dark copy: every board reference (in markup and in data) points at the dark twin; dark default."""
    dname = dark_file(name)
    h = re.sub(r'\b((?:ATA|TA)-[\w.-]+?\.dc\.html|A\d\d-[\w.-]+?\.dc\.html)', lambda m: dark_file(m.group(1)), html)
    h = h.replace('"dark": {"editor": "boolean", "default": false}', '"dark": {"editor": "boolean", "default": true}')
    h = h.replace('!!(P.dark ?? false)', '!!(P.dark ?? true)')
    h = re.sub(r'<title>(.*?)</title>', r'<title>\1 · dark</title>', h, count=1)
    return dname, h
