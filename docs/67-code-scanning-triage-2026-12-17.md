# Code scanning triage — 2026-12-17

**Version 1.0.0**

**AI manifest**: What each of the 131 open code scanning alerts on `main` at `ddbfa595` turned out to be, what was fixed, and what was not checked. Read it before triaging the same alerts again. The threat model is @skills-manager-threat-model.md.

## Method

**[NOTE]** 127 alerts came from CodeQL and 4 from OpenSSF Scorecard; none had been triaged. The path alerts were grouped by the guard they share, and each group was attacked through the running web API or the module itself, in temporary folders: `../`, absolute paths, encoded slashes, NUL, backslashes, links, non-text values and very long values. The three serious findings (the linked skill, the linked document and the key in an error) were then reproduced a second time, separately, on `main`. No alert has been dismissed on GitHub; that is the maintainer's decision.

## Fixed

**[SPEC]** Found while checking the alerts. Most are next to an alert, not the line it points at.

| Problem | Alerts nearby | Now |
|---|---|---|
| A Library entry that is a link to another Library skill: edit, disable, remove and purge acted on the other skill, and purge deleted it for good | 98, 99 | Every change through such a link is refused and names the real skill |
| A `SKILL.md` that links out of its skill folder was read, listed, indexed and copied into Library snapshots | 27–32, 61, 62 | Not read; the skill stays listed and says why |
| `evals/evals.json` and its input files had the same gap | 38 and the other `evals.py` alerts | Treated as missing |
| An API key or registry token with a line break was repeated in full in the error text | 128, 129 | Refused before a request is built; the message names the variable, not the key |
| A URL part longer than a file name may be answered HTTP 500 | 122–124 | HTTP 404 |

## Path injection: 117 alerts

**[SPEC]** Every `py/path-injection` alert is in exactly one row.

| Alerts | Where | Verdict |
|---|---|---|
| 8–26 | `atomic_io.py` write, lock and move helpers | Guarded by the callers, which pass checked paths |
| 27–32, 61, 62 | `documents.py`, `loader.py` | Real for a linked document; fixed |
| 98, 99 | `store.py` name to path | No escape; real for a link inside the Library; fixed |
| 73–76, 79–84, 137 | `scopes.py` | Guarded: the name is checked and the named entry is used, not its target |
| 37–60 | `evals.py` | Writes guarded; reads through links fixed |
| 87–97 | `source_update.py` | Guarded: the target must be a skill the app already sees |
| 69, 70, 136 | `registry.py`, `registry_provenance.py` | Guarded: the whole snapshot is checked before the first write |
| 72, 86, 101–104 | `risk.py`, `source_lock.py`, `tree_hash.py` | Guarded: links are refused before a file is opened |
| 34 | `external_scan.py` | Guarded by the callers; the scanner did not follow a planted link |
| 33, 35, 36 | `file_reads.py` | This is the guard |
| 63–68 | `path_safety.py` | This is the guard |
| 105–111 | `validator.py` | Guarded: containment is checked before existence |
| 100 | `templates.py` | Guarded by the request handler |
| 77, 78 | `snapshots.py` | Guarded: scope, name and id patterns |
| 112–117, 134 | `tracking.py` | By design: the user names a folder, which must be in the home or startup folder |
| 119–121 | `web_upload.py` | Guarded: the whole upload is checked first, then each file |
| 122–124 | `webapp.py` static files | Guarded: containment is checked before the read |

## Other alerts: 14

**[SPEC]**

| Alert | Rule | Verdict |
|---|---|---|
| 131 | Command line injection, `install.py` | Not reachable: an allowlist, a fixed set of runners, a list instead of a shell. Options, separators, quotes, `%VAR%`, `..` and absolute paths were all refused |
| 132 | Response splitting, `webapp.py` | Not reachable: the redirect keeps the query undecoded, and a raw CR is a 400 |
| 130 | Secret in a log, `desktop_launcher.py` | False: it prints the browser name and the local URL |
| 128, 129 | Secret in a log, `diagnostics.py` | It prints exception text; the one way found to put a key there is fixed above |
| 125 | Weak hash, `ai_study.py` | False: a digest of a random API key, kept in memory to compare, not a stored password |
| 126, 127 | Secret stored in a test | False: made-up values |
| 6, 135 | Format string, design wireframe | Harmless: a board name in a developer console; not shipped |
| 1, 3, 4, 5 | Scorecard: branch protection, fuzzing, review, badge | Repository settings and practice, for the maintainer. Fuzzing is partly covered by the nightly property tests, which Scorecard does not count |

## Left as they are

**[NOTE]** Skill counts in What to track include linked folders, because linked skills are normal. `target_path` in a source update gives a different message for a missing folder and for an unknown one, which tells a program that already runs as the user whether a folder exists. `Store.add` follows links in a folder the user chose (threat model T-8).

## Not checked

**[?]** Nothing was run on Windows beyond the normal test suite: drive letters, junctions and link races were only read in the code. No test swaps a file between the check and the use.
