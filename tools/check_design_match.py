#!/usr/bin/env python3
"""Check that the Sneck design artifacts, the exported boards and the app stylesheet agree.

A repository check, not a product command; stdlib only. It looks at:

  1. design/tokens.json against the design system's tokens.json (they must be equal);
  2. the design system's components/bundle.css against skillsmgr/webui/system.css, rule by rule;
  3. every board listed as current in designs/current-boards.json (light and dark): no old colour, no old name,
     no icon that is not an agent's own file or an exact Lucide shape, no font but IBM Plex, the Sneck word and faces equal to the kit's;
  4. the app's own icons (stylesheets, templates, PATHS, starter layouts) and its Lucide licence notice;
  5. the design system, the wireframe sources, the canvas index and the manifest for the old name and for gaps.

Where the app has not caught up with the design, the difference is a KNOWN GAP: it is listed by name with its size
on every run and does not fail the check. Each gap must still exist; when the app closes one, the check fails until
the entry is removed from KNOWN_GAPS, so the list can never hide a fixed gap or grow unseen.

Exit status: 0 when nothing but known gaps is left, 1 when anything else differs (or any gap with --strict).
Usage: python3 tools/check_design_match.py [--root DIR] [--strict] [--json]
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

OLD_COLOURS = ("#2D58D0", "#EDF1FC", "#8CAEFF", "#0C1430", "#1C2540", "#DDDDD8")
OLD_NAME = re.compile(r"jackfield|skills[ -]manager", re.IGNORECASE)
ALLOWED_FAMILIES = {"IBM Plex Sans", "IBM Plex Mono", "system-ui", "-apple-system", "Segoe UI", "sans-serif",
                    "ui-monospace", "Menlo", "monospace"}

# What the app still has that the design has dropped or changed. name: (where, selector pattern, why).
# Empty since 2026-12-13: the app draws the agents' own icons, Lucide and the Sneck word as the design does.
KNOWN_GAPS: dict[str, tuple[str, str, str]] = {}


@dataclass
class Report:
    failures: list[str] = field(default_factory=list)
    gaps: dict[str, list[str]] = field(default_factory=dict)
    checked: dict[str, int] = field(default_factory=dict)

    def fail(self, message: str) -> None:
        self.failures.append(message)

    def count(self, what: str, n: int = 1) -> None:
        self.checked[what] = self.checked.get(what, 0) + n


# ---- css ---------------------------------------------------------------------------------------------------
def css_rules(text: str) -> list[tuple[str, str]]:
    """Top-level rules as (prelude, body); an @media block is one rule whose body is everything inside it."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    out, depth, start, open_at = [], 0, 0, 0
    for i, ch in enumerate(text):
        if ch == "{":
            if depth == 0:
                open_at = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                out.append((text[start:open_at].strip(), text[open_at + 1:i].strip()))
                start = i + 1
    return out


def selector_key(prelude: str) -> str:
    """One key per rule: the selectors of a list, theme spellings unified, sorted and joined."""
    if prelude.startswith("@"):
        return prelude
    parts, depth, cur = [], 0, ""
    for ch in prelude:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    parts.append(cur)
    norm = {re.sub(r"\s+", " ", p.strip().replace(':root[data-theme="dark"]', ".sm-root.dark")) for p in parts}
    return ",".join(sorted(norm))


def rule_map(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for prelude, body in css_rules(text):
        key = selector_key(prelude)
        out[key] = out[key] + ";" + re.sub(r"\s+", " ", body) if key in out else re.sub(r"\s+", " ", body)
    return out


def compare_css(design: dict[str, str], app: dict[str, str]) -> dict[str, list[str]]:
    """Differences as {'design-only': [...], 'app-only': [...], 'differs': [...]} (selector keys)."""
    return {
        "design-only": sorted(k for k in design if k not in app),
        "app-only": sorted(k for k in app if k not in design),
        "differs": sorted(k for k in design if k in app and design[k] != app[k]),
    }


def _match_gap(kind: str, key: str, spec: tuple[str, str, str]) -> bool:
    where, pattern, _ = spec
    if where != "both" and where != kind:
        return False
    return bool(re.search(pattern, key)) or any(re.search(pattern, part) for part in key.split(","))


def classify_css(diff: dict[str, list[str]], report: Report) -> None:
    used = {name: [] for name in KNOWN_GAPS}
    for kind, keys in diff.items():
        for key in keys:
            for name, spec in KNOWN_GAPS.items():
                if _match_gap(kind, key, spec):
                    used[name].append(f"{kind}: {key[:90]}")
                    break
            else:
                report.fail(f"bundle.css and system.css differ ({kind}): {key[:120]}")
    for name, hits in used.items():
        if hits:
            report.gaps[name] = hits
        else:
            report.fail(f"known gap '{name}' no longer exists: remove it from KNOWN_GAPS in tools/check_design_match.py")


# ---- boards ------------------------------------------------------------------------------------------------
def path_data(svg_text: str) -> list[str]:
    return re.findall(r'\bd="([^"]+)"', svg_text)


def kit_paths(root: Path, name: str) -> list[str]:
    return path_data((root / "branding/sneck/kit/svg" / name).read_text(encoding="utf-8"))


def squeeze(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


@dataclass
class Icons:
    """What an icon in a board or in the design system may be: a Lucide file, or one of the agents' own files."""
    lucide: set[str]          # the shapes inside each Lucide file, whitespace squeezed
    lucide_paths: set[str]    # every path d of those files (for icons a script switches)
    agents: set[bytes]        # the bytes of each file in branding/sneck/icons/agents
    places: set[str]          # the --agi values agent-marks.css gives the three places


def load_icons(root: Path) -> Icons:
    base = root / "branding/sneck/icons"
    inner = set()
    for f in (base / "lucide").glob("*.svg"):
        text = re.sub(r"<!--.*?-->", "", f.read_text(encoding="utf-8"), flags=re.S)
        inner.add(squeeze(re.sub(r"\s*\n\s*", "", re.search(r"<svg[^>]*>(.*)</svg>", text, re.S).group(1)).replace(" />", "/>")))
    css = (base / "agent-marks.css").read_text(encoding="utf-8")
    return Icons(
        lucide={i.replace('"', "'") for i in inner} | inner,
        lucide_paths={d for i in inner for d in re.findall(r'\bd="([^"]+)"', i)},
        agents={f.read_bytes() for f in (base / "agents").iterdir()},
        places=set(re.findall(r"--agi:(url\(.*?\))\}", css)),
    )


MASK_URL = re.compile(r'url\("data:image/svg\+xml,([^"]*)"\)')
AGENT_URL = re.compile(r'--agp:url\("data:image/(?:svg\+xml|png);base64,([^"]*)"\)')
SCRIPT_ICONS = re.compile(r"const OK = '([^']*)', NO = '([^']*)', NO2 = '([^']*)', WAIT = '([^']*)';")


def check_icons(text: str, rel: str, icons: Icons, report: Report) -> None:
    """An agent icon must be one of the maker files; every other icon must be an exact Lucide file."""
    report.count("icon files checked")
    for payload in AGENT_URL.findall(text):
        if base64.b64decode(payload) not in icons.agents:
            report.fail(f"{rel}: an agent icon that is not one of the files in branding/sneck/icons/agents")
            break
    for url in re.findall(r"--agi:(url\(.*?\))\}", text):
        if url not in icons.places:
            report.fail(f"{rel}: a place icon (shared folder, this project, custom agent) that is not the Lucide icon in agent-marks.css")
            break
    for enc in MASK_URL.findall(text):
        svg = urllib.parse.unquote(enc)
        body = re.search(r"<svg[^>]*>(.*)</svg>", svg, re.S)
        if not body or squeeze(body.group(1)) not in icons.lucide:
            report.fail(f"{rel}: a drawn mask that is not an exact Lucide shape: {squeeze(svg)[:70]}")
    for m in re.finditer(r"<svg\b([^>]*)>(.*?)</svg>", text, re.S):
        attrs, inner = m.group(1), squeeze(m.group(2))
        if ("sk-" in attrs or "brand-" in attrs or "jf-face" in attrs or not inner or "{{" in inner or "class=" in inner
                or inner.startswith(("<use", "<symbol", "<defs", "<g "))):
            continue
        if inner not in icons.lucide:
            report.fail(f"{rel}: an inline icon that is not an exact Lucide shape: {inner[:70]}")
    for found in SCRIPT_ICONS.findall(text):
        for d in found:
            if d not in icons.lucide_paths:
                report.fail(f"{rel}: a path a script switches that is not an exact Lucide path: {d[:40]}")


# Names decided on 2026-12-13 (docs/66-grok-build-and-antigravity-2026-12-13.md). The icon keys `Cursor` and `Gemini`
# stay, so only the names a person reads are checked here.
AGENT_NAME_PATTERNS = [
    (r"\bname: 'Cursor'", "an agent is named Cursor; the app says Grok Build"),
    (r"\bname: 'Gemini'", "an agent is named Gemini; the app says Gemini CLI"),
    (r"<strong[^>]*>Gemini</strong>", "an agent is named Gemini; the app says Gemini CLI"),
    (r"\bFound Gemini\b(?! CLI)", "'Found Gemini' should say Gemini CLI"),
]


def check_board(path: Path, root: Path, icons: Icons, word: list[str], faces: list[list[str]], report: Report) -> None:
    text = path.read_text(encoding="utf-8")
    rel = path.relative_to(root).as_posix() if path.is_relative_to(root) else path.name
    report.count("boards")
    for colour in OLD_COLOURS:
        if re.search(re.escape(colour), text, re.IGNORECASE):
            report.fail(f"{rel}: old colour {colour}")
    if OLD_NAME.search(text):
        report.fail(f"{rel}: old name ({OLD_NAME.search(text).group(0)})")
    check_icons(text, rel, icons, report)
    for fam in re.findall(r"font-family\s*:\s*([^;}\"]+)", text):
        if fam.strip().startswith("var("):
            continue
        for name in (n.strip().strip("'\"") for n in fam.split(",")):
            if name and name not in ALLOWED_FAMILIES:
                report.fail(f"{rel}: font {name!r} is not IBM Plex")
    for fam in re.findall(r"family=([^&\"]+)", text):
        if not fam.startswith(("IBM+Plex+Sans", "IBM+Plex+Mono")):
            report.fail(f"{rel}: font link {fam!r} is not IBM Plex")
    for svg in re.findall(r'<svg class="sk-logo".*?</svg>', text, re.S):
        if path_data(svg) != word:
            report.fail(f"{rel}: the Sneck word differs from branding/sneck/kit/svg/sneck-wordmark.svg")
    for svg in re.findall(r'<svg class="sk-face".*?</svg>', text, re.S):
        if path_data(svg) not in faces:
            report.fail(f"{rel}: a face that is neither kit icon (awake or asleep)")
    if "jf-logo" in text:
        report.fail(f"{rel}: the drawn Jackfield lockup (jf-logo) is still there")
    for pattern, said in AGENT_NAME_PATTERNS:
        if re.search(pattern, text):
            report.fail(f"{rel}: {said}")
    if re.search(r"\bid: 'gemini'", text) and not re.search(r"\bid: 'antigravity'", text):
        report.fail(f"{rel}: lists the Gemini CLI column but not the Antigravity column")


def check_boards(root: Path, report: Report) -> None:
    manifest_path = root / "designs/current-boards.json"
    if not manifest_path.is_file():
        report.fail("designs/current-boards.json is missing")
        return
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    icons, word = load_icons(root), kit_paths(root, "sneck-wordmark.svg")
    faces = [kit_paths(root, n) for n in ("sneck-icon.svg", "sneck-icon-asleep.svg", "sneck-icon-small.svg", "sneck-icon-asleep-small.svg")]
    final = root / "designs/final"
    listed: set[str] = set()
    for group in ("current", "superseded", "past"):
        for entry in manifest.get(group, []):
            for side in ("light", "dark"):
                listed.add(f"{side}/{entry[side]}")
                f = final / side / entry[side]
                if not f.is_file():
                    report.fail(f"designs/current-boards.json lists {side}/{entry[side]}, which is not in designs/final")
                elif group == "current":
                    check_board(f, root, icons, word, faces, report)
    for side in ("light", "dark"):
        for f in sorted((final / side).glob("*.dc.html")):
            if f"{side}/{f.name}" not in listed:
                report.fail(f"designs/final/{side}/{f.name} is in no group of designs/current-boards.json")
    replaced = {e["replacedBy"] for e in manifest.get("superseded", [])}
    known = {e["id"] for g in ("current", "superseded", "past") for e in manifest.get(g, [])}
    for target in sorted(replaced - known):
        report.fail(f"designs/current-boards.json: a board is replaced by {target}, which is not listed")


# ---- the rest ----------------------------------------------------------------------------------------------
def check_tokens(root: Path, report: Report) -> None:
    ds = root / "designs/publish/design-system/project/tokens.json"
    app = root / "design/tokens.json"
    if not ds.is_file() or not app.is_file():
        report.fail("design/tokens.json or the design system's tokens.json is missing")
        return
    report.count("token files", 2)
    if json.loads(ds.read_text(encoding="utf-8")) != json.loads(app.read_text(encoding="utf-8")):
        report.fail("the design system's tokens.json differs from design/tokens.json")


def check_css(root: Path, report: Report) -> None:
    bundle = root / "designs/publish/design-system/project/components/bundle.css"
    system = root / "skillsmgr/webui/system.css"
    if not bundle.is_file() or not system.is_file():
        report.fail("bundle.css or system.css is missing")
        return
    d, a = rule_map(bundle.read_text(encoding="utf-8")), rule_map(system.read_text(encoding="utf-8"))
    report.count("css rules compared", len(d))
    classify_css(compare_css(d, a), report)


PATHS_BLOCK = re.compile(r"const PATHS = \{(.*?)\n\};", re.S)
LAYOUT_ICON = re.compile(r'icon: "((?:[^"\\]|\\.)*)"')


def check_app_icons(root: Path, report: Report) -> None:
    """The app's own icons: the stylesheets, the templates, PATHS in ui-core.js and the starter-layout icons."""
    icons = load_icons(root)
    webui = root / "skillsmgr/webui"
    for f in sorted(webui.glob("*.css")) + sorted(webui.glob("*.js")) + [webui / "index.html"]:
        text = f.read_text(encoding="utf-8")
        rel = f.relative_to(root).as_posix()
        check_icons(text, rel, icons, report)
        block = PATHS_BLOCK.search(text) if f.name == "ui-core.js" else None
        if block:
            values = re.findall(r"^\s+\w+: '([^']*)',$", block.group(1), re.M)
            report.count("app icons in PATHS", len(values))
            for value in values:
                if squeeze(value) not in icons.lucide:
                    report.fail(f"{rel}: a PATHS icon that is not an exact Lucide shape: {value[:70]}")
        if f.name == "screen-new.js":
            for raw in LAYOUT_ICON.findall(text):
                value = json.loads('"' + raw + '"')
                if squeeze(value) not in icons.lucide:
                    report.fail(f"{rel}: a starter-layout icon that is not an exact Lucide shape: {value[:70]}")
    notice = webui / "static/vendor/lucide-LICENSE.txt"
    kit = root / "branding/sneck/icons/lucide/LICENSE"
    if not notice.is_file() or (kit.is_file() and notice.read_bytes() != kit.read_bytes()):
        report.fail("skillsmgr/webui/static/vendor/lucide-LICENSE.txt is missing or is not the licence in branding/sneck/icons/lucide")


def check_texts(root: Path, report: Report) -> None:
    ds = root / "designs/publish/design-system/project"
    icons = load_icons(root)
    index = ds / "design-system.json"
    if index.is_file():
        if json.loads(index.read_text(encoding="utf-8")).get("title") != "Sneck design system":
            report.fail("design-system.json: the title is not 'Sneck design system'")
    for f in sorted(p for p in ds.rglob("*") if p.is_file() and p.suffix in {".md", ".html", ".css", ".json"}):
        text = f.read_text(encoding="utf-8")
        rel = f.relative_to(root).as_posix()
        report.count("design system files")
        if f.suffix in {".css", ".html"}:
            check_icons(text, rel, icons, report)
        for colour in OLD_COLOURS:
            if colour.lower() in text.lower():
                report.fail(f"{rel}: old colour {colour}")
        for line in text.splitlines():
            if OLD_NAME.search(line) and not re.search(r"earlier name|replaced|replaces|renamed|Field J|Jackfield, Skills Manager|v14", line):
                report.fail(f"{rel}: old name outside a sentence about the old name: {line.strip()[:80]}")
                break
    wire = root / "designs/wireframe"
    for f in sorted(wire.glob("**/*")):
        if f.is_file() and f.suffix in {".js", ".cjs", ".mjs", ".css", ".md"} or f.name == "shell.html":
            if OLD_NAME.search(f.read_text(encoding="utf-8")):
                report.fail(f"{f.relative_to(root).as_posix()}: old name")
    canvas = root / "designs/publish/canvas/project/canvas.json"
    if canvas.is_file():
        c = json.loads(canvas.read_text(encoding="utf-8"))
        if c.get("title") != "Sneck":
            report.fail("canvas.json: the title is not 'Sneck'")
        if "Start-here.dc.html" not in c.get("boards", {}):
            report.fail("canvas.json: the Start here board is missing")
        for side in ("light", "dark"):
            for f in (root / "designs/final" / side).glob("*.dc.html"):
                if f.name not in c.get("boards", {}):
                    report.fail(f"canvas.json: {f.name} is not a board")
    else:
        report.fail("designs/publish/canvas/project/canvas.json is missing")


def check(root: Path = ROOT) -> Report:
    report = Report()
    check_tokens(root, report)
    check_css(root, report)
    check_boards(root, report)
    check_app_icons(root, report)
    check_texts(root, report)
    return report


def render(report: Report) -> str:
    lines = []
    if report.gaps:
        lines.append("KNOWN GAPS (the app has not caught up; the design is right):")
        for name, hits in report.gaps.items():
            lines.append(f"  {name}: {KNOWN_GAPS[name][2]} ({len(hits)} rules)")
    if report.failures:
        lines.append("DIFFERENCES:")
        lines.extend(f"  {m}" for m in report.failures)
    checked = ", ".join(f"{n} {k}" for k, n in report.checked.items())
    lines.append(("FAILED" if report.failures else "OK") + f" ({checked}; {len(report.gaps)} known gaps)")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--strict", action="store_true", help="known gaps fail too")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    report = check(args.root)
    if args.json:
        print(json.dumps({"failures": report.failures, "gaps": {k: len(v) for k, v in report.gaps.items()}, "checked": report.checked}, indent=1))
    else:
        print(render(report))
    return 1 if report.failures or (args.strict and report.gaps) else 0


if __name__ == "__main__":
    sys.exit(main())
