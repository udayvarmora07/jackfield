# What to send where

**Sent on 2026-12-23**, at the owner's request: the main canvas, the design system, the brand kit and the Name and
Logo page now carry the Sneck name. The name still has had no legal trademark check. The steps below are kept for the
next refresh. Never change who can see an artifact. Each save to a public artifact needs `shared_live: "public"` and
the artifact's current `artifact_title`.

## 1. Main canvas (slug `0ce7b823-264b-45fc-9db8-a59f02f5e8d0`)

| Send | From | To (in the artifact) |
|---|---|---|
| 169 boards | `designs/final/light/*`, `designs/final/dark/*`, `designs/final/rounds/*` | `project/<file name>` |
| Start here board and the canvas index | `designs/publish/canvas/project/Start-here.dc.html`, `designs/publish/canvas/project/canvas.json` | `project/Start-here.dc.html`, `project/canvas.json` |
| Design-system tokens for the Theme menu | `designs/publish/canvas/project/ds/sneck/tokens.json` | `project/ds/sneck/tokens.json` |

Then remove the older design system folder's `tokens.json` under `project/ds/` (no board uses it). Send `canvas.json` last. `canvas.json` is
built from the live one: do not replace a newer live copy without running `designs/sneck_sync/make_canvas_index.py`
on it first. Do not touch `Main.dc.html` or `support.js`. Check `designs/current-boards.json` for which boards are
current; the Start here board draws that list.

## 2. Design system (slug `08f9a442-902f-4cb4-9de2-ac4a2c8465cf`)

Send the files under `designs/publish/design-system/project/`. Do not send `designs/publish/design-system/index.html`
(it is the type's own page).

1. The 13 logo files `assets/Logos/*.svg` are uploads. Upload each, then add its record to `design-system.json`
   under `assetGroups.Logos.files` with the blob id the upload returns. The index here has the names in `order`
   and an empty `files`, because blob ids only exist after an upload. The old logo uploads stay in the
   store; do not delete uploads.
2. Send `tokens.json`, `README.md`, `components/bundle.css`, every `components/*/preview.html` and `README.md`,
   and `assets/Logos/README.md`.
3. Send `design-system.json` **last** (it carries `lastChange`, and the Sneck title).

## 3. Brand kit (slug `593fd2b9-92cb-4a3c-b423-6cc0b1fb6c6b`)

One file: `designs/publish/brand-kit/index.html` → `index.html`. New title: "Sneck Brand Kit". It is a
new page, not an edit: the old one was a spec sheet under the earlier name in the old blue. `designs/sneck_sync/make_brand_kit.py`
writes it from `branding/sneck/kit`.

## Checks before sending

```
python3 designs/sneck_sync/sync_boards.py --check
python3 designs/sneck_sync/sync_design_system.py --check
python3 tools/check_design_match.py
```

Not touched on purpose: the "Business Case" and "Outreach Kit" artifacts, and the private "Sneck logo" artifact.
