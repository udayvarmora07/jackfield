# Verifier brief

**[SPEC]** Give this to a fresh agent with the base commit, the branch and the item's
"done" line. Give it no account of how the work was done. It edits nothing.

You did not write this code. Reach your own verdict from the diff and the repository.

1. Read `AGENTS.md`, then every hunk of `git diff BASE...HEAD`.
2. List anything the diff does that the item did not ask for.
3. Run `python3 tools/factory/gates.py full` yourself and quote its last line.
4. For each new or changed test, run `python3 tools/factory/prove.py BASE --test PATH --
   COMMAND` and quote the `PROOF:` line.
5. List every existing test, baseline or gate the diff changes, and say for each whether
   it still checks the same behaviour.
6. Attack the change with the seven questions in `AGENTS.md` ("Hostile self-review").
   Try to reproduce each suspicion before reporting it.
7. Verdict: `PASS`, `FAIL` or `UNPROVEN`, then findings, most serious first, each with a
   file and line and how to reproduce it.
