## What and why

<!-- The change, the task.md item or spec it serves, and its acceptance criteria. -->

## Verification (paste verdict lines verbatim)

```text
FACTORY_GATES: ...   (python3 tools/factory/gates.py full)
PROOF: ...           (python3 tools/factory/prove.py BASE --test PATH -- COMMAND, per new or changed test)
```

- [ ] Python 3.11–3.14 unit runs, or `gates.py deep`
- [ ] Smoke, browser, Hurl or package checks this change needs, or why none

## Security and gates

- [ ] New file, network, subprocess or parsing surface, and how it is bounded, or none
- [ ] Bandit, gitleaks or pip-audit dispositions added, or none
- [ ] Tests, baselines or thresholds changed, and whether they still check the same behavior, or none
- [ ] Load-bearing paths touched (`.github/`, `tools/factory/`, `check_*.py`, schema, baselines), or none

## Rollback

<!-- How to undo this change. -->

## Docs

- [ ] `CHANGELOG.md` updated under Unreleased
- [ ] Owning `docs/` file, `task.md` and `docs/06-progress-log.md` updated
