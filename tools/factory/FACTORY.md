# Software factory

**[SPEC]** How agents build Jackfield: a queue, separate builders, mechanical gates, an
independent verifier and one integrator. `AGENTS.md` still governs; this file only says
who does what and in which order.

## The loop

1. **Queue.** `task.md` is the only queue. Each item says what "done" looks like before
   anyone builds it. A design board, a contract test or a reproduced bug counts.
2. **Build.** One builder per item, each in its own git worktree, with a named set of
   files it owns. Builders never share a file at the same time.
3. **Gate.** `python3 tools/factory/gates.py fast` while building,
   `gates.py full` before hand-off, `gates.py deep` before a push. CI covers more (package build,
   HTTP contracts, security checks, Windows and macOS), so a green gate is not a green CI.
4. **Verify.** A separate agent follows `VERIFIER.md`. It did not write the code, reads
   the diff cold, runs the gates itself and proves each new test with `prove.py`.
5. **Integrate.** One integrator merges one branch at a time and gates again after each.
6. **Ship.** Push to `main`, then read CI. A job that never started is not a pass.

## Rules

- The writer never grades the work.
- No agent weakens, skips or deletes a test, a baseline or a gate to get to green. A
  change to an existing test is listed in the hand-off with the reason.
- The integrator keeps some acceptance checks that builders never see.
- Results are quoted from the `FACTORY_GATES:` and `PROOF:` lines, not retold.

## Golden set

**[SPEC]** `golden/cases.json` freezes real past fixes from this repository's history.
Each case names the fix commit, its parent, the hidden test files and the tests that fail
without the fix (`fail_to_pass`) or pass on both sides (`pass_to_pass`). Before changing
the model, a prompt or a rule in this file, run the agent on the dev split:
`golden.py prepare --case ID --out DIR` gives it the broken tree and `ISSUE.md`, and
`golden.py score --case ID --tree DIR` prints `GOLDEN: ... status=RESOLVED` or
`UNRESOLVED`. Every fifth case is held out (`golden.py list --split held-out`). Run it only
to confirm a change, and never adjust anything because of a held-out result.
`golden.py verify` re-proves every case. `golden.py mine COMMIT ...` proposes new cases for
a person to review. The issue text is the fix's own commit message, so it can say more
about the cause than a bug report would.

## Load-bearing paths

A change here gets a person's eyes and is never bundled into an unrelated change:
`AGENTS.md`, `tools/factory/`, `.github/workflows/`, `check_*.py`,
`complexity-baseline.json`, the SQLite schema and `SCHEMA_VERSION`.

## What stays with the maintainer

Releases and publishing, names and brand, licence or legal calls, paid model runs, new
CLI commands or Store methods, deleting user data, and repository settings.

**[NOTE]** Modelled on `addyosmani/factory` (MIT). Its scheduled cloud routines and
GitHub issue labels are deliberately not installed: nothing here runs by itself.
