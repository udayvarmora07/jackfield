# Icons

**Rule from the maintainer, 2026-12-13:** the agents show their makers' own official, current icons; everything else
uses real icons from one professional library. Never draw, trace, recolour or edit an icon.

## Agents

Taken from each maker on 2026-12-13.

| Agent | File | Where it came from |
|---|---|---|
| Claude Code | `agents/claude-code.svg` | Anthropic press kit, "Claude icon, rounded" (https://www.anthropic.com/press-kit) |
| Codex | `agents/codex.png` | OpenAI's own "Codex" listing on the Visual Studio Marketplace, version 26.51209. The purple cloud still found on logo sites is the old icon |
| OpenCode | `agents/opencode-light.svg`, `opencode-dark.svg` | https://opencode.ai/brand |
| Grok Build (formerly Cursor) | `agents/cursor.png`, `cursor-light.png` | Cursor brand pack, "App icon 2D" (https://cursor.com/brand). Cursor became Grok Build on 2026-11-30; its site still shows this cube |
| Gemini CLI | `agents/gemini-cli.png` | https://geminicli.com. Google is replacing Gemini CLI with Antigravity |
| Command Code | `agents/command-code.svg` | https://commandcode.ai/brand |
| Antigravity | `agents/antigravity.svg` | https://antigravity.google/press. The app has an Antigravity column since 2026-12-13; it shows the custom-agent mark until these icons are wired in |

The PNG files were only made smaller. SVG files are byte for byte the originals.

How to show them:

- Whole, in their own colours, at 20 px or larger. No tint, no mask, no tile or border around them, no shadow.
  OpenCode asks for at least 16 × 20 px.
- The light file on light pages and the dark file on dark ones, where there are two.
- Codex and Cursor ship as full squares for the platform to round, so those two get rounded corners.
- Always beside the agent's name, never larger than the Sneck logo, never in our own logo, a favicon or marketing art.
- The Help page and the README say: "Agent names and logos belong to their owners. Sneck is not made or endorsed by them."

### Permission: still open

This is what the rules say, not legal advice. Ask before the public release.

| Maker | What its rules say | Contact |
|---|---|---|
| Anthropic | Only as specifically permitted and in materials approved beforehand; no changes | marketing@anthropic.com |
| OpenAI | Only when it relates to OpenAI services, exactly as provided, with acknowledgement; not without permission | partnercomms@openai.com |
| OpenCode | Offers the files for working with the brand; lists what not to change | see the brand page |
| Cursor | Offers the files "to represent Cursor"; the page gives no written permission terms | see the brand page |
| Google | Product icons come under Google's brand permission rules | https://about.google/brand-resource-center/ |
| Command Code | "Use these resources when referencing Command Code"; colours are fixed | see the brand page |

## Everything else: Lucide

Lucide 1.91.0 (ISC), from `lucide-static`, copied exactly. Eight libraries were compared on the 34 icons this app needs.
"Soft" is the share of blurred pixels at 18 px; lower is sharper.

| Library | Soft | Note |
|---|---|---|
| Octicons | 0.46 | sharpest, but heavy beside IBM Plex and no real map icon |
| **Lucide** | 0.52 | **chosen**: large clear shapes, even weight, updated 2026-12-12 |
| Tabler | 0.52 | as sharp, but small details inside circles |
| Remix | 0.53 | mixed shapes |
| Phosphor | 0.64 | thin; last release March 2024 |
| Heroicons | 0.67 | thin |
| Material Symbols | 0.67 | reads as Google's own apps |
| Fluent | 0.73 | thin at this size |

- The app draws them with a 1.5 px line, in the text colour. `icons.json` says which icon goes where.
- Shared folder, This project and Custom agent are places, not products, so they use Lucide icons in the small tile.
- The status marks in the Skills table and the Sneck logo are not icons and stay as they are.

## Files

`build.py` checks every file against `SHA256SUMS` and writes `agent-marks.css` and `app-icons.json`.
Ship `lucide/LICENSE` with any copy.
