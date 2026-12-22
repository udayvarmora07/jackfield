# Contributing to Sneck

Thanks for considering a contribution. This project is intentionally small and dependency-free — please read this before opening a PR.

## Ways to contribute

- Bug reports with reproduction steps (data-dir layout, command, expected vs actual).
- Skill-scope support for new agents (new entry in `skillsmgr/scopes.py` + docs).
- Validation rules aligned with the [Agent Skills spec](https://agentskills.io/specification).
- Frontend polish in `skillsmgr/webui/` (no new runtime deps; rebuild the compiled page as described below).
- Tests: `tests/` uses stdlib `unittest` only (no third-party deps, no network); smoke scripts stay as the E2E layer.

## Locked constraints (non-negotiable without maintainer approval)

1. Filesystem stays the source of truth; SQLite is a rebuildable index only.
2. SQLite schema / `SCHEMA_VERSION` unchanged.
3. CLI stays stdlib-only.
4. Web UI: stdlib backend, no build step for users, no new runtime deps, Vue vendored, binds `127.0.0.1`.
   After editing `skillsmgr/webui/`, run `npm ci --ignore-scripts --prefix tools/webui_build` once and
   `node tools/webui_build/build.mjs`; CI fails when `webui/compiled/` is out of date.
5. **No new CLI commands or Store methods without approval** — propose the change in an issue or draft PR and wait for maintainer approval before implementing it.

## Development setup

```bash
git clone https://github.com/udayvarmora07/jackfield
cd jackfield
python3 -m unittest discover -s tests   # no extra deps needed
```

Isolated throwaway runs (never touch your real skills):

```bash
export SNECK_DATA=$(mktemp -d)
python3 -m skillsmgr init
python3 -m skillsmgr create demo -d "Demo skill"
python3 -m skillsmgr webui --no-browser
```

The manager validates environment-selected roots before use. Keep
`SNECK_DATA`/`XDG_DATA_HOME` on a private, user-owned directory (the
`mktemp -d` example is appropriate); shared or group/world-writable roots are
rejected.

Static shell completion is documented in [the CLI surface](docs/03-cli-surface.md#shell-completion). Do not hand-edit the two completion scripts: when parser commands or options change, run `python3 tools/gen_completions.py`, which regenerates `skillsmgr/completions/skills-mgr.bash` and `skillsmgr/completions/_skills-mgr` from `build_parser()` (scope ids, runners and token windows come from the modules that own them), and `python3 tools/gen_completions.py --check` exits 1 when a checked-in script is stale. `tests/test_shell_completion.py` runs the same staleness check as a test.

## Checks (all must pass)

```bash
python3 -m py_compile skillsmgr/*.py smoke_*.py tests/*.py check_complexity.py check_docs.py
python3 check_complexity.py
python3 check_docs.py
python3 check_package_data.py   # verifies the vendored Vue hash, then reports UNAVAILABLE when build tooling is absent
python3 check_package_data.py --dist-dir dist   # build-once check on CI-built artifacts
python3 -m unittest discover -s tests
python3 smoke_store.py
python3 smoke_web.py
for f in skillsmgr/webui/*.js; do node --check "$f"; done   # if node is available
```

CI's `coverage` job runs the unit suite under Coverage.py and fails below the
`fail_under` floor in `.coveragerc` (88% of `skillsmgr` statements; 90%
measured on 2026-12-11). Raise the floor only, in its own reviewed change.
Code that tests run in a child process (`python3 -m skillsmgr ...`) is not
recorded, so CLI entry points read lower than they are. To reproduce:

```bash
python3 -m venv /tmp/sm-coverage
/tmp/sm-coverage/bin/python -m pip install --require-hashes -r requirements-coverage.txt
/tmp/sm-coverage/bin/python -m coverage run -m unittest discover -s tests
/tmp/sm-coverage/bin/python -m coverage report
```

Property tests in `property_tests/` use Hypothesis to generate inputs for the
parsers that read untrusted text: frontmatter (dump then parse round-trip, and
no exception other than `FrontmatterError`), archive member names, path
containment and skill paths, and search ranking. They live outside `tests/` so
the regular suite stays stdlib-only. CI's `property` job runs them with a fixed
seed on every push and pull request; `property-nightly.yml` runs them daily with
random seeds and more examples. When one fails, add the shrunk input as an
`@example` and a stdlib regression test in `tests/`, then fix the bug.

```bash
python3 -m venv /tmp/sm-property
/tmp/sm-property/bin/python -m pip install --require-hashes -r requirements-property.txt
HYPOTHESIS_PROFILE=ci /tmp/sm-property/bin/python -m unittest discover -s property_tests
```

For faster local feedback, run `python3 tools/parallel_tests.py --shards 4`.
Pass `--python` more than once to check several interpreters. The runner
compares collected test IDs with discovery and reports time and skips for
each shard. Shard totals include the setup tests repeated in each process.
Use ordinary unittest discovery for the final checks.

The Windows Python 3.14 job prints the 20 slowest unittest entries. To
benchmark Windows sharding, run the CI workflow manually and enable
`benchmark_windows_shards`. Both Windows jobs run the normal discovery and
installer checks first, then report the two-shard run. Compare the time of
that step with the full discovery step in the same job.

Disposable static-analysis environment:

```bash
python3 -m venv /tmp/skillsmgr-analysis
/tmp/skillsmgr-analysis/bin/python -m pip install --require-hashes -r requirements-security.txt
/tmp/skillsmgr-analysis/bin/python -m pip install ruff==0.16.8
/tmp/skillsmgr-analysis/bin/ruff check
/tmp/skillsmgr-analysis/bin/bandit -r skillsmgr -q
/tmp/skillsmgr-analysis/bin/pip-audit --strict --require-hashes --disable-pip -r requirements-build.txt
gitleaks git --redact --no-banner .   # gitleaks 8.30.1; reads .gitleaks.toml and .gitleaksignore
```

CI runs Bandit, pip-audit and a full-history gitleaks scan in the
`security-fast` job. Add a gitleaks allowlist entry only for a reviewed fake
value, with a comment naming the test that uses it. Pin any other reviewed
false positive by its exact fingerprint in `.gitleaksignore`. Rotate a real
secret instead of allowlisting it.

Optional local hooks run the fast gates and a staged gitleaks scan before
each commit: `uvx pre-commit install`. They call the same repository scripts
as CI.

Ruff and Bandit are disposable developer/CI tools, not runtime dependencies.
Ruff checks the whole repository (scope and rules in `pyproject.toml`) and is
limited to the pyflakes (`F`) family. Bandit findings
must be fixed or recorded with a named line-local suppression and a test
anchor in `docs/STATIC-ANALYSIS.md`; a clean Bandit scan is advisory evidence,
not a security proof. Package metadata uses SPDX `MIT` plus
`license-files = ["LICENSE"]`, and `check_package_data.py` verifies those
headers and exact license bytes in both artifacts.

Build from a clean source tree with the pinned, hash-verified toolchain
(SEC-8). Setuptools can reuse a previous `build/` directory and package files
that were removed or moved in the source tree.

```bash
python3 -m venv /tmp/sm-build
/tmp/sm-build/bin/python -m pip install --require-hashes -r requirements-build.txt
/tmp/sm-build/bin/python -m build --no-isolation --wheel --sdist --outdir dist
python3 check_package_data.py --dist-dir dist
```

The vendored `webui/static/vendor/vue.global.prod.js` is pinned by sha256 in
`check_package_data.py`; a Vue bump updates `VUE_VERSION`, `VUE_UPSTREAM_URL`,
`VUE_SHA256` and `VUE_SIZE` in one commit, or the gate fails.

The dev-only `browser_harness.py` and optional `desktop_launcher.py` use the
shared trusted executable resolver. It skips unsafe PATH matches, keeps the
Chrome sandbox enabled, and confines the harness's ephemeral CDP endpoint to
loopback. When testing launcher discovery, use hermetic executable fixtures;
do not weaken the trust checks to accommodate a local PATH layout.

Mutation testing runs weekly in `mutation.yml`, never on pull requests. Each
job mutates one module (`path_safety`, `web_security`, `scopes`, `store`) with
mutmut from the hash-locked `requirements-mutation.txt` and lists the mutants
no test noticed in the job summary. `tools/mutation.py` runs in a scratch copy
with a private temporary directory, so the checkout gains no `setup.cfg` or
`mutants/`. For each survivor, add a test or record why the change is
harmless. To run one module locally:

```bash
python3 -m venv /tmp/sm-mutation
/tmp/sm-mutation/bin/python -m pip install --require-hashes -r requirements-mutation.txt
/tmp/sm-mutation/bin/python tools/mutation.py path_safety --out /tmp/sm-mutation-report
```

## Style

- Surgical changes: touch only what the task needs; no drive-by refactors.
- Errors surface as clean messages (`StoreError`/`SkillNotFound`), never raw tracebacks to users.
- Frontend: never render raw HTML from skill bodies (XSS) — escape first.
- Update the owning doc under `docs/` when behavior changes, plus `task.md` and `docs/06-progress-log.md` for larger work.

## PR process

1. For anything beyond a trivial fix, discuss the scope in an [issue](https://github.com/udayvarmora07/jackfield/issues) first. If you cannot create an issue, open a draft PR with the proposal; wait for maintainer approval before changing a locked constraint.
2. Keep PRs focused; include the verification output (compile + unittest + smokes).
3. Update `CHANGELOG.md` under `Unreleased`.


When package-data files are removed, build from a clean checkout or clean source
snapshot. Ignored incremental build output can retain removed assets; the exact
package-data gate must reject those artifacts. See
[the size study](docs/50-rust-size-and-performance-assessment-2026-11-17.md).
