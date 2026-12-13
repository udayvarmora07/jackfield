#!/usr/bin/env python3
"""Draw on the boards what the app already has (SYNC-2026-12-13, section 3). Standard library only.

  python3 designs/sneck_sync/catch_up_boards.py            edit the boards in place
  python3 designs/sneck_sync/catch_up_boards.py --check    list what would change, edit nothing

Each change is recorded in the app (docs and progress log) and was only missing from the boards. Safe to run twice.
Run it after sync_boards.py: it works on the boards in designs/final/{light,dark}.
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
FINAL = ROOT / "designs/final"

SKIP_CSS = (".skip{position:fixed;top:-60px;left:16px;z-index:99;background:var(--ink);color:var(--bg);padding:10px 16px;"
            "border-radius:9px;font-weight:600;font-size:14px;text-decoration:none}.skip:focus{top:12px}")
SKIP_LINK = '<a class="skip" href="#main">Skip to content</a>\n  '


# 1. every page: the "Skip to content" link, visible only when it has focus
def skip_link(s):
    if "Skip to content" in s or '<header class="sm-nav"' not in s:
        return s
    s = s.replace('<header class="sm-nav"', SKIP_LINK + '<header class="sm-nav"', 1)
    mark = "/* Official agent icons"   # sync_boards.py keeps its block last in the style sheet
    s = s.replace(mark, SKIP_CSS + "\n" + mark, 1) if mark in s else s.replace("</style>", SKIP_CSS + "\n</style>", 1)
    return re.sub(r'<main class="sm-main"', '<main id="main" class="sm-main"', s, count=1) if 'id="main"' not in s else s


# 2. Skills table: a checkbox on each row, "Showing N of N" and "Refresh files" beside the filters
def skills_table(s):
    old = '<span style="font-size: 13px; color: var(--mute)">{{ shown }} of {{ total }}</span>'
    if old in s:
        s = s.replace(old, '<span style="font-size: 13px; color: var(--mute)">Showing {{ shown }} of {{ total }}</span>\n'
                      '        <button type="button" class="btn">Refresh files</button>', 1)
    cell = '<div style="padding: 12px 20px; min-width: 0; display: flex; flex-direction: column; justify-content: center">'
    if cell in s and "Select {{ r.name }}" not in s:
        a = s.index(cell)
        end = s.index('<div class="{{ r.vcls }}"', a)
        end = s.index("</div>", end) + len("</div>")
        inner = s[a + len(cell):end]
        s = (s[:a] + '<div style="padding: 12px 20px; min-width: 0; display: flex; align-items: center; gap: 12px">'
             '<input type="checkbox" class="sm-checkbox" aria-label="Select {{ r.name }}">'
             '<div style="min-width: 0; flex: 1; display: flex; flex-direction: column; justify-content: center">' + inner + "</div>" + s[end:])
    return s


# 3. Settings: the tool navigation on the left, like every tool page (copied from the Install board of the same theme)
def settings_nav(s, install):
    if '<nav class="tp-side"' in s or '<div class="tp-wrap">' not in s:
        return s
    nav = re.search(r'<nav class="tp-side".*?</nav>', install, re.S).group(0)
    nav = nav.replace(' aria-current="page"', "")
    nav = re.sub(r'(<li><a href="[^"]*(?:Settings)[^"]*")>Settings</a>', r'\1 aria-current="page">Settings</a>', nav, count=1)
    return s.replace('<div class="tp-wrap">', '<div class="tp-wrap">\n      ' + nav, 1)


# 4. Trash and backups: a closed "History and text snapshots" section under Backups
HISTORY = ('\n      <details class="card" style="padding: 0">\n'
           '        <summary style="padding: 16px 22px; font-size: 14px; font-weight: 600">History and text snapshots</summary>\n'
           '      </details>\n')


def trash_history(s):
    if "History and text snapshots" in s or 'id="t-backup"' not in s:
        return s
    a = s.index('id="t-backup"')
    end = s.index("</section>", a) + len("</section>")
    return s[:end] + HISTORY + s[end:]


# 5. Editor: "Test this description" beside "Improve with AI" over the description
def editor_test(s):
    old = ('<sc-if value="{{ aiOn }}" hint-placeholder-val="{{ true }}"><button type="button" class="sm-btn sm-btn--sm" onClick="{{ open_improve }}">'
           'Improve with AI</button></sc-if></div>')
    new = ('<sc-if value="{{ aiOn }}" hint-placeholder-val="{{ true }}"><div class="tp-row" style="gap: 8px"><button type="button" class="sm-btn sm-btn--sm" '
           'onClick="{{ open_improve }}">Improve with AI</button><button type="button" class="sm-btn sm-btn--sm">Test this description</button></div></sc-if></div>')
    return s.replace(old, new, 1) if old in s and "Test this description" not in s else s


# 6. Help: the line about the agents' names and logos (owner's rule, 2026-12-13)
OWNERS = "Agent names and logos belong to their owners. Sneck is not made or endorsed by them."


def help_owners(s):
    if s.count(OWNERS) >= 2:
        return s
    old = "No account, nothing in the cloud.</dd></dl>"
    s = s.replace(old, "No account, nothing in the cloud.</dd><dt>Names</dt><dd>" + OWNERS + "</dd></dl>", 1)
    # the shortcuts dialog at the bottom of the board carries the same line, as the app's does
    for page in ("TA-23-Help.dc.html", "TD-23-Help.dc.html"):
        link = '<p class="sm-hint" style="margin: 10px 0 0"><a href="' + page + '">All help</a>'
        s = s.replace(link, '<p class="sm-hint" style="margin: 10px 0 0">' + OWNERS + "</p>\n        " + link, 1)
    return s


def edit(name, s, install):
    s = skip_link(s)
    if name in ("TA-23-Help.dc.html", "TD-23-Help.dc.html"):
        s = help_owners(s)
    if name in ("ATA-01-Skills.dc.html", "ATD-01-Skills.dc.html"):
        s = skills_table(s)
    elif name in ("TA-39-Settings-AI.dc.html", "TD-39-Settings-AI.dc.html"):
        s = settings_nav(s, install)
    elif name in ("A09-Trash-Backups.dc.html", "D09-Trash-Backups.dc.html"):
        s = trash_history(s)
    elif name in ("TA-35-Editor-AI.dc.html", "TD-35-Editor-AI.dc.html"):
        s = editor_test(s)
    return s


def main():
    check = "--check" in sys.argv
    changed = 0
    for side, install_name in (("light", "TA-01-Install.dc.html"), ("dark", "TD-01-Install.dc.html")):
        install = (FINAL / side / install_name).read_text()
        for f in sorted((FINAL / side).glob("*.dc.html")):
            old = f.read_text()
            new = edit(f.name, old, install)
            if new != old:
                changed += 1
                if not check:
                    f.write_text(new)
    print(("would change " if check else "changed ") + f"{changed} boards")


if __name__ == "__main__":
    main()
