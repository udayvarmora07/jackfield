# What to send where (prepared 2026-12-13, nothing sent)

Four artifacts on claude.ai are **public**. They still show the name Jackfield. Their new content is ready in this
folder. It has not been sent, because the name Sneck has had no legal trademark check and a public update would show
it to everyone. Never change who can see an artifact. Send nothing until the owner says so.

When the owner says go, each save to a public artifact needs `shared_live: "public"` and the artifact's current
`artifact_title`. If one of them has become private (`read` is `owner`), it can be sent at once.

The files were refreshed again after Grok Build, Gemini CLI and the Antigravity column were drawn (SYNC section 3a): boards, `canvas.json`, `Start-here.dc.html`, the design-system README, previews and `bundle.css`, and the brand kit. The names in the boards are the owner's decision of 2026-12-13, so no further wording change is waiting on anyone.

The Wireframe artifact is private. It was republished on 2026-12-13 (version `1797158812-9865`), so it is not on this list.

## 1. Main canvas (slug `0ce7b823-264b-45fc-9db8-a59f02f5e8d0`)

| Send | From | To (in the artifact) |
|---|---|---|
| 169 boards | `designs/final/light/*`, `designs/final/dark/*`, `designs/final/rounds/*` | `project/<file name>` |
| Start here board and the canvas index | `designs/publish/canvas/project/Start-here.dc.html`, `designs/publish/canvas/project/canvas.json` | `project/Start-here.dc.html`, `project/canvas.json` |
| Design-system tokens for the Theme menu | `designs/publish/canvas/project/ds/sneck/tokens.json` | `project/ds/sneck/tokens.json` |

Then remove `project/ds/skills-manager/tokens.json` (no board uses it). Send `canvas.json` last. `canvas.json` is
built from the live one: do not replace a newer live copy without running `designs/sneck_sync/make_canvas_index.py`
on it first. Do not touch `Main.dc.html` or `support.js`. Check `designs/current-boards.json` for which boards are
current; the Start here board draws that list.

## 2. Design system (slug `08f9a442-902f-4cb4-9de2-ac4a2c8465cf`)

Send the files under `designs/publish/design-system/project/`. Do not send `designs/publish/design-system/index.html`
(it is the type's own page).

1. The 13 logo files `assets/Logos/*.svg` are uploads. Upload each, then add its record to `design-system.json`
   under `assetGroups.Logos.files` with the blob id the upload returns. The index here has the names in `order`
   and an empty `files`, because blob ids only exist after an upload. The old Jackfield logo uploads stay in the
   store; do not delete uploads.
2. Send `tokens.json`, `README.md`, `components/bundle.css`, every `components/*/preview.html` and `README.md`,
   and `assets/Logos/README.md`.
3. Send `design-system.json` **last** (it carries `lastChange`, and the Sneck title).

## 3. Brand kit (slug `593fd2b9-92cb-4a3c-b423-6cc0b1fb6c6b`)

One file: `designs/publish/brand-kit/index.html` → `index.html`. New title: "Sneck Brand Kit". It is a
new page, not an edit: the old one was a Jackfield spec sheet in the old blue. `designs/sneck_sync/make_brand_kit.py`
writes it from `branding/sneck/kit`.

## 4. Name and Logo (slug `4d95eb5e-3f0a-4823-940a-0196fa0a8d1c`)

One file: `designs/publish/name-and-logo/index.html` → `index.html`. It is the same history page with a note on
top that Sneck replaced Jackfield on 12 December 2026. Keep the title.

## Checks before sending

```
python3 designs/sneck_sync/sync_boards.py --check
python3 designs/sneck_sync/sync_design_system.py --check
python3 tools/check_design_match.py
```

Not touched on purpose: the "Business Case" and "Outreach Kit" artifacts, and the private "Sneck logo" artifact.
