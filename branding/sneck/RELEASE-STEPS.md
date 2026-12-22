# Releasing as Sneck

Written 2026-12-13, updated 2026-12-22. No name, account or publishing step has been done yet. Steps marked
**you** need your accounts or your decision.

## Before this code is pushed

- **The links and the one-command installers only work after the repository is renamed.** The code and README
  now point to `github.com/udayvarmora07/sneck` and its raw files. The repository is still called `jackfield`.
  GitHub redirects old names to new ones, not new ones to old, so rename it first.
- **Publish `sneck` before `main` gets this code.** The installers on `main` install `sneck` from PyPI. While
  that name is unclaimed, anyone could publish a package under it and `curl … | sh` would install theirs. Push
  the release tag (which publishes) before merging to `main`, or do both within minutes.

## Facts checked that day

- `sneck` is free on PyPI, TestPyPI and npm, and `github.com/udayvarmora07/sneck` is free.
- The published package is `skill-control-plane` 1.0.2, with about 156 downloads in the last month.
  Version 1.1.0 is not out yet, so the new name can arrive with it.
- **A name cannot be reserved.** PyPI treats an empty package as name squatting (PEP 541), and a "pending
  publisher" on PyPI does not hold the name. npm forbids placeholder packages too. Only a real release takes it.
- npm is not needed: this is a Python project.
- GitHub redirects links, clones and pushes after a repository is renamed. Never create a new repository
  with the old name, because that breaks the redirects.

## Order

1. **You: trademark check.** Ask a trademark lawyer about "Sneck" for software, classes 9 and 42. The search so
   far found one dead US record for neck cushions. That is a first look, not clearance. Do this first, because
   the next steps make the name public.
2. **You: ask to use the agents' logos.** You chose the official icons on 2026-12-13. Anthropic and OpenAI say their
   logos need permission first (`branding/sneck/icons/README.md` has the rules and the contacts).
3. **You: rename the GitHub repository** to `sneck` (Settings, then General). Do it before the branch with this
   code is pushed, and before step 5, because PyPI's publisher setting names the repository.
4. **Package name switched in the code (2026-12-22):** `pyproject.toml` (name and links), `install.sh`,
   `install.ps1` (they replace an old `skill-control-plane` install), `check_package_data.py`, `tools/sbom.py`,
   `tools/verify_published.py`, `tools/verify_upgrade.py`, `.github/workflows/release.yml`, README, the tests,
   and the Python package folder (`skillsmgr` became `sneck`). Open a pull request and wait for green checks.
5. **You: add the publishers.** On PyPI and TestPyPI, add a pending publisher for project `sneck`: owner
   `udayvarmora07`, repository `sneck`, workflow `release.yml`, environment `release` (PyPI) or `testpypi`
   (TestPyPI).
6. **Before the tag:** remove the README's "from the next release" marks and its 1.0.2-only text (it is also
   the PyPI page).
7. **You: approve the release.** Pushing the tag `v1.1.0` publishes to TestPyPI, then PyPI, then checks the
   downloads and makes the GitHub release. This is the moment the name becomes yours on PyPI. Then merge to
   `main`.
8. **Point old users to the new name.** Publish one last `skill-control-plane` release that only depends on
   `sneck` and says so on its page. It must ship **no commands and no Python package of its own**: two packages
   providing `skills-mgr` overwrite each other, and removing one deletes the other's command. Its PyPI publisher
   is a separate project setting. Keep the old project: deleting it would let someone else take the name.

Steps 3 to 7 should happen on the same day. Until step 7 finishes, anyone could take `sneck` on PyPI.

## If `sneck` is taken before step 7

The package name, installers and README would have to go back to `skill-control-plane` before anything is
pushed. The app, the command and the logo can still be Sneck.

## Sources

- https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/
- https://peps.python.org/pep-0541/
- https://docs.npmjs.com/policies/disputes
- https://docs.github.com/en/repositories/creating-and-managing-repositories/renaming-a-repository
