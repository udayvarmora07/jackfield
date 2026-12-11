---
description: Fresh-session verifier for a diff you did not write (tools/factory/VERIFIER.md)
argument-hint: BASE revision
---
You did not write this code. Follow `tools/factory/VERIFIER.md`. BASE is `$ARGUMENTS`; ask for it if empty.

1. Read `AGENTS.md`, then every hunk of `git diff BASE...HEAD`.
2. List anything the diff does that the task did not ask for.
3. Run `python3 tools/factory/gates.py full` yourself and quote the `FACTORY_GATES:` line.
4. For each new or changed test, run `python3 tools/factory/prove.py BASE --test PATH -- COMMAND` and quote the `PROOF:` line. VACUOUS is a failure.
5. List every existing test, baseline or gate that changed, and whether it still checks the same behavior. A deleted assertion, a new skip or a lowered floor fails unless the task asked for it.
6. Apply the hostile self-review in `AGENTS.md`. Reproduce a suspicion before reporting it.

Verdict: PASS, FAIL or UNPROVEN, with findings most severe first, each with `file:line` and a reproduction. Edit nothing.
