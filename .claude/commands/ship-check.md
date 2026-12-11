---
description: Collect the pre-PR evidence block with verbatim verdict lines
---
Produce the evidence block for the PR body. Use verbatim lines only:

- The `FACTORY_GATES:` line from `python3 tools/factory/gates.py full`, which you ran.
- One `PROOF:` line from `tools/factory/prove.py` per new or changed test.
- The security-fast result (Bandit, gitleaks, pip-audit), or "not run" and why.
- Package, browser and Hurl results where the change needs them, or "not run" and why.
- Any test, baseline or threshold change: why, and whether it still checks the same behavior.
- Load-bearing paths touched, and the rollback.

Never paraphrase a verdict. A check that could not run is MISCONFIGURED, not passing.
