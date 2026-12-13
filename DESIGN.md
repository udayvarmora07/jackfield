# Sneck design system

Sneck uses the approved Paper design. Its canonical values live in
[design/tokens.json](design/tokens.json). Regenerate the shipped sheet with
`python3 tools/gen_tokens.py`. The web UI loads that sheet, the approved v13
component bundle, and the layout stylesheet, then the existing page styles.
Use the wire-up and screen decisions in the
[redesign spec](docs/61-redesign-build-spec-2026-11-27.md).

## Where the design truth lives

Build from these and nothing older. If the app and a board disagree, the board
wins until the board is changed.

- **Which boards are current:** [designs/current-boards.json](designs/current-boards.json)
  (the exported boards are in `designs/final`; the live canvas has a "Start here" board).
- **Values:** [design/tokens.json](design/tokens.json). **Components:** the design system's
  `components/bundle.css`, which `skillsmgr/webui/system.css` follows.
- **Name, logo, icons:** `branding/sneck/kit` and `branding/sneck/icons` (each agent's own icon; Lucide for the rest).
- **What the app still lacks:** [designs/SYNC-2026-12-13.md](designs/SYNC-2026-12-13.md).
- **Check:** `python3 tools/check_design_match.py` fails when a board, the design system or the
  tokens drift apart, and lists the known app gaps by name.

## Voice and status

- Use plain verbs and say which agent or folder an action affects.
- Use the one accent for On, focus and primary actions. Use warning and error
  colors alongside a word or shape. The faint shape token is for marks only.
- Distinguish Off, Off in settings, Not here, Different, Can't read and
  Unknown. Report what the file and known settings establish.
- For changes to another copy, show the effect before the change and use the
  Undo bar when undo is available.

## Components and type

- Use the `sm-*` components described in the
  [component spec](docs/redesign-build/03-components.md).
- Use local IBM Plex Sans for interface text and IBM Plex Mono for paths,
  keycaps and exact file contents. Keep focus visible and check both themes.
- Agent icons are each maker's own, whole and in their own colours, 20px or larger, with no tile or tint. Other
  icons are Lucide, copied exactly. Both are decorative: put the agent name beside its icon.
- Use canonical tokens for page styles.
