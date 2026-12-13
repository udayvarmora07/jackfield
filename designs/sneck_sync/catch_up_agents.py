#!/usr/bin/env python3
"""Draw the agent renames and the Antigravity column on the boards (SYNC-2026-12-13, section 4 row 7). Stdlib only.

  python3 designs/sneck_sync/catch_up_agents.py            edit the boards in place
  python3 designs/sneck_sync/catch_up_agents.py --check    list what would change, edit nothing

Decided by the owner on 2026-12-13 and built in the app (docs/66-grok-build-and-antigravity-2026-12-13.md):
  - Cursor is shown as "Grok Build", with "formerly Cursor" where there is room (a grey chip in What to track, a
    "Formerly" line in its details, a line under the name in the column menu). Scope id and icon key stay `cursor`/`Cursor`.
  - Gemini is shown as "Gemini CLI". Scope id and icon key stay `gemini`/`Gemini`.
  - Antigravity is a new column (scope id `antigravity`, folder ~/.gemini/config/skills, official icon).
Boards that show the full set of agents get the column; the others only get the new names.
Safe to run twice. Run it after sync_boards.py and catch_up_boards.py.
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
FINAL = ROOT / "designs/final"

ANTI_ONLY = "['browser-recipes', 'plan-and-run', 'review-before-merge']"
STALE_COMMENT = re.compile(
    r"^[ \t]*/\* (?:Agent tracking \(2026-11-26\): marks for Cursor and Gemini[^\n]*|"
    r"Round 6 \(2026-11-27\): first-launch scan\. Cursor and Gemini marks copied from the v12 boards\.) \*/\n", re.M)


class Gap(Exception):
    pass


def sub(s, old, new, count=1):
    """Replace `old` by `new`, `count` times; a text already carrying `new` is left alone."""
    if new in s:
        return s
    if old not in s:
        raise Gap(f"missing {old[:70]!r}")
    if s.count(old) != count:
        raise Gap(f"{s.count(old)} x {old[:70]!r}, expected {count}")
    return s.replace(old, new)


def light_name(name):
    """The light twin of a board name, so one rule list serves both themes."""
    return re.sub(r"^D(\d)", r"A\1", name).replace("ATD-", "ATA-").replace("TD-", "TA-")


def skills_table(s):
    s = sub(s, "<p><b>Found Gemini (14 skills).</b>", "<p><b>Found Gemini CLI (14 skills).</b>")
    s = sub(s, "{ id: 'cursor', name: 'Cursor', mark: 'Cursor',", "{ id: 'cursor', name: 'Grok Build', formerly: 'Cursor', mark: 'Cursor',")
    s = sub(s, "{ id: 'gemini', name: 'Gemini', mark: 'Gemini',", "{ id: 'gemini', name: 'Gemini CLI', mark: 'Gemini',")
    if "id: 'antigravity'" not in s:
        m = re.search(r"^  \{ id: 'gemini'.*\},\n", s, re.M)
        entry = ("  { id: 'antigravity', name: 'Antigravity', mark: 'Antigravity', path: '~/.gemini/config/skills', count: 11, "
                 f"reads: 'The Shared folder.', only: {ANTI_ONLY} }},\n")
        s = s[:m.end()] + entry + s[m.end():]
    s = sub(s, "const READERS = ['codex', 'opencode', 'cursor', 'gemini'];", "const READERS = ['codex', 'opencode', 'cursor', 'gemini', 'antigravity'];")
    s = sub(s, "gemini: false, kilo: true };", "gemini: false, antigravity: true, kilo: true };")
    s = sub(s, "gemini: 'on', shared: 'on' }", "gemini: 'on', antigravity: 'on', shared: 'on' }", 2)
    s = sub(s, "codex: 'diff', opencode: 'on', cursor: 'on', shared: 'on' }", "codex: 'diff', opencode: 'on', cursor: 'on', gemini: 'on', antigravity: 'on', shared: 'on' }")
    s = sub(s, "'claude-code': 'on', codex: 'on', cursor: 'on', shared: 'on' }", "'claude-code': 'on', codex: 'on', cursor: 'on', gemini: 'on', antigravity: 'on', shared: 'on' }")
    s = sub(s, "'claude-code': 'set', codex: 'on', opencode: 'on', cursor: 'on', shared: 'on' }", "'claude-code': 'set', codex: 'on', opencode: 'on', cursor: 'on', gemini: 'on', antigravity: 'on', shared: 'on' }")
    if "name: 'browser-recipes'" not in s:
        s = sub(s, "  { name: 'code-review', desc:", "  { name: 'browser-recipes', desc: 'Steps for driving a browser from a prompt.', c: { antigravity: 'on' }, p: {} },\n  { name: 'code-review', desc:")
    s = sub(s, "cursor: true, gemini: true }; s.kiloKnown = false;", "cursor: true, gemini: true, antigravity: true }; s.kiloKnown = false;")
    s = sub(s, "let t = 142;", "let t = 145;")
    s = sub(s, "Preview: a Gemini column would be added.", "Preview: a Gemini CLI column would be added.")
    s = sub(s, "Tracking Gemini. Its column is in the table.", "Tracking Gemini CLI. Its column is in the table.")
    s = sub(s, "We won’t ask about Gemini again.", "We won’t ask about Gemini CLI again.")
    s = sub(s, '<span><b>{{ m.name }}</b><span class="menu__sub">{{ m.sub }}</span></span></div>',
            '<span><b>{{ m.name }}</b><sc-if value="{{ m.formerly }}" hint-placeholder-val="{{ false }}"><span class="menu__sub">formerly {{ m.formerly }}</span></sc-if><span class="menu__sub">{{ m.sub }}</span></span></div>')
    s = sub(s, "m = { isAgent: true, name: a.name, mark: a.mark,", "m = { isAgent: true, name: a.name, formerly: a.formerly || '', mark: a.mark,")
    return s


def what_to_track(s):
    s = sub(s, "{ id: 'cursor', name: 'Cursor', mark: 'Cursor',", "{ id: 'cursor', name: 'Grok Build', formerly: 'Cursor', mark: 'Cursor',")
    s = sub(s, "{ id: 'gemini', name: 'Gemini', mark: 'Gemini',", "{ id: 'gemini', name: 'Gemini CLI', mark: 'Gemini',")
    if "id: 'antigravity'" not in s:
        m = re.search(r"^  \{ id: 'gemini'.*\},\n", s, re.M)
        entry = ("  { id: 'antigravity', name: 'Antigravity', mark: 'Antigravity', count: 11, folder: '~/.gemini/config/skills', "
                 f"proj: '.agents/skills', reads: 'Also reads the Shared folder.', shared: true, names: {ANTI_ONLY} }},\n")
        s = s[:m.end()] + entry + s[m.end():]
    s = sub(s, "gemini: false, commandcode: false, kilo: true };", "gemini: false, antigravity: true, commandcode: false, kilo: true };")
    s = sub(s, '<sc-if value="{{ a.custom }}" hint-placeholder-val="{{ false }}"> <span class="chip quiet">Custom</span></sc-if>',
            '<sc-if value="{{ a.formerly }}" hint-placeholder-val="{{ false }}"> <span class="chip quiet">formerly {{ a.formerly }}</span></sc-if>\n'
            '                <sc-if value="{{ a.custom }}" hint-placeholder-val="{{ false }}"> <span class="chip quiet">Custom</span></sc-if>')
    s = sub(s, '<dt>Folder</dt><dd class="sm-mono">{{ peek.folder }}</dd>',
            '<sc-if value="{{ peek.formerly }}" hint-placeholder-val="{{ false }}"><dt>Formerly</dt><dd>{{ peek.formerly }}</dd></sc-if>\n'
            '                <dt>Folder</dt><dd class="sm-mono">{{ peek.folder }}</dd>', 2)
    s = sub(s, "peek: p ? { on: true, name: p.name, mark: p.mark,", "peek: p ? { on: true, name: p.name, formerly: p.formerly || '', mark: p.mark,")
    s = sub(s, "['code-review', ['claude-code', 'codex', 'opencode', 'cursor', 'shared']],", "['code-review', ['claude-code', 'codex', 'opencode', 'cursor', 'antigravity', 'shared']],")
    return s


def first_launch(s):
    s = sub(s, "{ name: 'Cursor', mono: 'Cursor', path: '~/.cursor/skills', n: -1 }, { name: 'Gemini', mono: 'Gemini', path: '~/.gemini/skills', n: -1 },",
            "{ name: 'Grok Build', mono: 'Cursor', path: '~/.cursor/skills', n: -1 }, { name: 'Gemini CLI', mono: 'Gemini', path: '~/.gemini/skills', n: -1 },\n"
            "  { name: 'Antigravity', mono: 'Antigravity', path: '~/.gemini/config/skills', n: -1 },")
    return s


def add_agent(s):
    s = sub(s, "'~/.cursor/skills': { taken: 'Cursor' },", "'~/.cursor/skills': { taken: 'Grok Build' }, '~/.gemini/config/skills': { taken: 'Antigravity' },")
    s = sub(s, "'OpenCode', 'Cursor', 'Gemini', 'Command Code'];", "'OpenCode', 'Grok Build', 'Gemini CLI', 'Antigravity', 'Command Code'];")
    return s


def skill_copies(s):
    s = sub(s, "Couldn’t change ui-craft in Cursor:", "Couldn’t change ui-craft in Grok Build:")
    s = sub(s, "<strong>ui-craft</strong> · Cursor</td>", "<strong>ui-craft</strong> · Grok Build</td>")
    s = sub(s, '["ui-craft", "Cursor", "~/.cursor/skills/ui-craft"', '["ui-craft", "Grok Build", "~/.cursor/skills/ui-craft"')
    return s


def quality(s):
    s = sub(s, '"team-conventions", "Cursor",', '"team-conventions", "Grok Build",')
    s = sub(s, "Sneck won’t follow it; Cursor will.", "Sneck won’t follow it; Grok Build will.")
    return s


def where_agents_look(s):
    s = sub(s, "The other 19 skills in Cursor’s folder are fine.", "The other 19 skills in Grok Build’s folder are fine.")
    s = sub(s, "<dt>Cursor</dt><dd>Your folder. Project folders: not documented, shown as Unknown.</dd>",
            "<dt>Grok Build</dt><dd>Your folder. Project folders: not documented, shown as Unknown.</dd>\n"
            "            <dt>Antigravity</dt><dd>Your folder and <span class=\"tp-mono\">.agents/skills</span> in the project. Reads one level of folders.</dd>")
    s = sub(s, '["Cursor", "~/.cursor/skills", "Your folder", "partly", "19"],',
            '["Grok Build", "~/.cursor/skills", "Your folder", "partly", "19"], ["Antigravity", "~/.gemini/config/skills", "Your folder", "yes", "11"],')
    s = sub(s, 'data-a="{{ r.agent }}"', 'data-a="{{ r.mark }}"')
    s = sub(s, "v.rows = rows.map(r => ({ agent: r[0],", "v.rows = rows.map(r => ({ agent: r[0], mark: r[0] === 'Grok Build' ? 'Cursor' : r[0],")
    return s


def porting_notes(s):
    return sub(s, "<option>OpenCode</option><option>Cursor</option></select>", "<option>OpenCode</option><option>Grok Build</option></select>")


def add_to_agent(s):
    s = re.sub(r"(<strong[^>]*>)Gemini(</strong>)", r"\1Gemini CLI\2", s)
    return s.replace("v.gm && 'Gemini',", "v.gm && 'Gemini CLI',")


RULES = {
    "ATA-01-Skills.dc.html": skills_table,
    "ATA-05-What-to-track.dc.html": what_to_track,
    "ATA-06-What-to-track-Phone.dc.html": what_to_track,
    "A16-First-Launch.dc.html": first_launch,
    "ATA-07-Add-agent.dc.html": add_agent,
    "TA-05-Skill-copies.dc.html": skill_copies,
    "TA-05P-Skill-copies-Phone.dc.html": skill_copies,
    "TA-06-Quality.dc.html": quality,
    "TA-06P-Quality-Phone.dc.html": quality,
    "TA-07-Where-agents-look.dc.html": where_agents_look,
    "TA-13-Porting-notes.dc.html": porting_notes,
}
for _name in ("TA-26-Add-to-agent", "TA-43-Add-to-agent-AI", "TA-46A-Add-to-agent-In-place", "TA-46B-Add-to-agent-Second-step",
              "TA-46C-Add-to-agent-Drawer", "TA-47A-Add-to-agent-Quiet-drawer", "TA-47B-Add-to-agent-Margin-note",
              "TA-47C-Add-to-agent-One-object"):
    RULES[_name + ".dc.html"] = add_to_agent


def edit(name, s):
    s = STALE_COMMENT.sub("", s)
    rule = RULES.get(light_name(name))
    return rule(s) if rule else s


def main():
    check = "--check" in sys.argv
    changed = 0
    for side in ("light", "dark"):
        for f in sorted((FINAL / side).glob("*.dc.html")):
            old = f.read_text()
            try:
                new = edit(f.name, old)
            except Gap as err:
                sys.exit(f"{side}/{f.name}: {err}")
            if new != old:
                changed += 1
                if not check:
                    f.write_text(new)
    print(("would change " if check else "changed ") + f"{changed} boards")


if __name__ == "__main__":
    main()
