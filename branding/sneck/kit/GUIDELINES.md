# Sneck logo guide

Chosen by the maintainer on 2026-12-12: the name, the drawing (1A, "the n is the face") and Cottage blue.

## The idea

A sneck is a door latch in the north of England and Scotland. The word also means a nose. The n is a door
with a face, and the gap you would walk through is its nose. It is awake when something is on and asleep
when it is off.

## Which file to use

| Where | File |
|---|---|
| White or pale page | `svg/sneck-wordmark.svg` |
| Dark page | `svg/sneck-wordmark-dark.svg` |
| On Cottage blue | `svg/sneck-wordmark-on-blue.svg` |
| README, follows the reader's theme | `svg/sneck-wordmark-adaptive.svg` |
| App icon, avatar | `svg/sneck-icon.svg`, `png/sneck-avatar-512.png` |
| Anything under 40 px | the `-small` files, or `web/favicon.svg` |
| Off, empty, nothing to do | the `-asleep` files |
| One-colour print | `-black` or `-white` |
| GitHub social preview | `png/sneck-social-1280x640.png` |
| Browser and phone icons | everything in `web/` |

## Size and space

- Keep clear space on every side: half the height of the letter s.
- Word: at least 80 px wide. Below that, use the icon.
- Icon: at least 16 px. Below 40 px use the small drawing, whose edges sit on whole pixels at 16 and 32 px.

## Colour

| Name | Hex | Use |
|---|---|---|
| Cottage blue | `#7BA7C9` | Icon tile, large fields. 2.6 to 1 on white, so never text or thin lines |
| Ink | `#191917` | The logo and text. 6.9 to 1 on Cottage blue |
| White | `#FFFFFF` | The eyes when the logo sits on blue |
| Asleep grey | `#C9C9C6` | The tile when it is off |

In the app, On marks, links and buttons use a deeper shade of the same blue: `#205684` on light pages and
`#98C3EC` on dark ones. All values are in `colours.json`. Cottage blue was sampled from a photo of the door of
Blue Door Cottage, Lower Lelant, Cornwall (Mutney, Wikimedia Commons, CC BY-SA 4.0).

## Please don't

- Change the face. It has two states, awake and asleep.
- Recolour the letters. They are ink, off-white, black or white.
- Put the face on the status squares in the app. Every status needs its word.
- Add shadows, gradients, outlines or a tilt.
- Retype the word in a font. Use the files.

## Type

The s, e, c and k are Bricolage Grotesque ExtraBold (SIL Open Font License 1.1), turned into outlines. The n
is drawn. The app keeps IBM Plex Sans and IBM Plex Mono.

## Rebuild and check

```
python3 branding/sneck/build.py
python3 branding/sneck/check.py
```

PNG and ICO files need `resvg-py` and `pillow`. The product does not depend on either.

## Not done

The name and the drawing have had a basic search, not a legal trademark check.
