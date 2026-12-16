# Versioning and Releases Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every releasable merge to `main` gets a version, a tag and a GitHub Release, and reaches installs through a stamped `release` branch.

**Architecture:** semantic-release runs in GitHub Actions on `main`. Its `prepare` step calls a small Python script that commits a stamped copy of `HEAD` to `release` with git plumbing (no checkout), then semantic-release tags `main`. All release tooling lives in `.github/`, which the `release` branch leaves out.

**Tech Stack:** Python 3.11 stdlib, `unittest`, GitHub Actions, semantic-release 25.

**Spec:** `docs/superpowers/specs/2026-12-16-versioning-design.md`

## Global Constraints

- The plugin stays stdlib-only; Node runs only in CI.
- Version on `main`: `0.0.0` in `.claude-plugin/plugin.json`, `printbench/__init__.py`, `mcp/freecad_mcp/__init__.py`. `freecad_addon/VERSION` is not touched.
- npm pins: `semantic-release` 25.0.9, `@semantic-release/exec` 7.1.0, `conventional-changelog-conventionalcommits` 9.3.1; lockfile resolved with `--before=2026-12-01`; always `npm ci --ignore-scripts`.
- Action pins: `actions/checkout` `3d3c42e5aac5ba805825da76410c181273ba90b1` (v7.0.1), `actions/setup-node` `8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce` (v7.2.0), `actions/setup-python` `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0` (v7.1.0).
- Tag format `vX.Y.Z`. Text in `commands/` and `skills/` is not changed.
- Tests: `python3 -m unittest discover -s tests -t .`

## Review Focus

- A re-run after a failed tag push: stamping the same version again adds no commit and exits 0 (Task 2).
- `release` moved on the remote since the last fetch: the new commit is a child of the remote tip, never a force push (Task 2).
- A version field that is missing or appears twice: the script fails and pushes nothing (Task 2).
- A PR title with shell characters (`$(…)`, quotes): checked as plain text (Task 3).
- A title that looks right but releases nothing (`Feat: x`, `feat:x`, `Revert "feat: x"`): rejected (Task 3).

---

### Task 1: Version placeholder and marketplace source

**Files:**
- Modify: `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `printbench/__init__.py`, `mcp/freecad_mcp/__init__.py`
- Test: `tests/test_plugin_files.py`, `tests/test_launcher.py`, `tests/test_install.py`

**Interfaces:** Produces the exact strings `"version": "0.0.0"` and `__version__ = "0.0.0"`, once per file.

- [ ] **Step 1: Failing tests** in `PluginFileTests`:
  - `test_versions_agree`: the manifest's `version`, `printbench.__version__` and the `__version__` read from `mcp/freecad_mcp/__init__.py` are equal.
  - `test_marketplace_installs_the_release_branch`: `plugins[0]["source"] == {"source": "github", "repo": "afternoon2/print-bench", "ref": "release"}` and the entry has no `version`.
- [ ] **Step 2:** Run `python3 -m unittest tests.test_plugin_files`; the marketplace test fails.
- [ ] **Step 3:** Set the values. In `test_launcher.py` and `test_install.py` replace the literal `"0.1.0"` with `printbench.__version__`.
- [ ] **Step 4:** Run the full suite: OK. `claude plugin validate .` passes.
- [ ] **Step 5:** Commit `feat: install the plugin from the release branch`.

### Task 2: Stamp script

**Files:**
- Create: `.github/release/stamp.py`
- Test: `tests/test_release.py` (loads the script by path; skipped when `.github/` is absent, as on `release`)

**Interfaces:** Produces `stamp.py X.Y.Z`, run in the repo root. Exit 0 on success; else exit 1 with one line on stderr.

Behaviour: read the remote tip with `ls-remote` and fetch it. Build the tree from `HEAD` in a temporary index: drop `.github`, replace `0.0.0` in the three files. If the tree equals the tip's tree, stop. Else `commit-tree` (parent: the tip, if any; message `release: X.Y.Z` and the source commit) and push to `refs/heads/release` without force. The working tree, index and current branch do not change.

- [ ] **Step 1: Failing tests** against a temporary repo with a bare `origin`:
  - `test_stamps_all_version_fields`, `test_leaves_out_github_folder`, `test_keeps_file_modes` (`bin/printbench` stays `100755`)
  - `test_first_release_creates_the_branch`, `test_next_release_is_a_child_of_the_remote_tip` (the tip was pushed from another clone)
  - `test_same_version_twice_changes_nothing`
  - `test_main_and_working_tree_do_not_change`
  - `test_missing_or_repeated_version_field_pushes_nothing`
  - `test_refuses_a_bad_version`: `v1.0.0`, `1.0`, `1.0.0-beta.1`, `01.0.0`, empty
  - `test_failed_push_exits_1`
- [ ] **Step 2:** Run `python3 -m unittest tests.test_release`; fails, no script.
- [ ] **Step 3:** Write the script. **Step 4:** Tests pass.
- [ ] **Step 5:** Commit `feat: stamp released versions on the release branch`.

### Task 3: PR title check

**Files:**
- Create: `.github/release/check_title.py`, `.github/workflows/pr-title.yml`
- Test: `tests/test_release.py`

**Interfaces:** Produces `check_title.py`, which reads the title from the `PR_TITLE` environment variable; exit 0 or 1.

- [ ] **Step 1: Failing tests**
  - accepted: `feat: a`, `fix(setup): a`, `feat!: a`, `feat(cli)!: a`, `docs: a`, `revert: feat: a`
  - rejected: `Add a logo`, `Feat: a`, `feat:a`, `feat: `, `feature: a`, `Revert "feat: a"`, empty, unset
  - `fix: $(exit 3) "x"` is accepted and nothing in it runs
- [ ] **Step 2:** Tests fail. **Step 3:** Write the script. Types: `feat fix perf revert docs style refactor test build ci chore`.
- [ ] **Step 4:** Write the workflow: `pull_request` types `opened, edited, reopened, synchronize`; `permissions: contents: read`; the title goes through `env`, never into the `run` text. Tests pass.
- [ ] **Step 5:** Commit `ci: check that pull request titles are conventional commits`.

### Task 4: Test and release workflows

**Files:**
- Create: `.github/workflows/tests.yml`, `.github/workflows/release.yml`, `.github/release/package.json`, `.github/release/package-lock.json`, `.releaserc.json`
- Modify: `.gitignore` (`node_modules/`)
- Test: `tests/test_release.py`

**Interfaces:** Consumes `stamp.py X.Y.Z`.

- [ ] **Step 1: Failing tests**
  - `test_actions_are_pinned_by_sha`: every `uses:` in `.github/workflows/` is a local path or ends in 40 hex characters
  - `test_release_packages_are_exact`: direct dependencies in `package.json` have no range characters and match the lockfile
- [ ] **Step 2:** `tests.yml` runs the suite on Python 3.11 for `pull_request` and `workflow_call`, so a Linux failure shows before the merge.
- [ ] **Step 3:** `release.yml`: `push` to `main`; jobs `tests` (calls `tests.yml`), then `release` with `contents: write`, full history, concurrency group `release` that never cancels a running job.
- [ ] **Step 4:** `.releaserc.json`: branch `main`; plugins commit-analyzer and release-notes-generator (`conventionalcommits`), exec (`prepareCmd` runs `stamp.py ${nextRelease.version}`), github (no comments, no labels).
- [ ] **Step 5: Prove it** in a scratch clone with a local bare `origin`, tag `v0.1.0` and `release` at `c87f064`, and the github plugin left out: `docs:` gives no release; `feat:` gives `0.2.0` on the tag and in all three files on `release`; then `fix:` gives `0.2.1`; then `feat!:` gives `1.0.0`.
- [ ] **Step 6:** Commit `ci: release with semantic-release`.

### Task 5: Docs

**Files:** Modify `CLAUDE.md`, `README.md`

- [ ] **Step 1:** `CLAUDE.md`: PR titles are conventional commits and decide the release; squash merge only; a change to `commands/` or `skills/` is `feat:` or `fix:`; never edit a version number or the `release` branch by hand.
- [ ] **Step 2:** `README.md`: how to update the plugin, a short "Releases" section, and `git clone -b release` for other agent tools.
- [ ] **Step 3:** Full suite passes. Commit `docs: how releases work`.

### Task 6: Go live (each push needs the owner's approval)

- [ ] Open the PR with the title `feat: automatic versions and releases`; CI is green.
- [ ] Owner changes the GitHub merge settings.
- [ ] Tag `c87f064` as `v0.1.0`, create `release` from it, push both.
- [ ] Owner merges; check tag `v0.2.0`, the GitHub Release, `plugin.json` on `release`, and `claude plugin update`.
