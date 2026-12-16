# Versioning and releases (issue #7) — design

Status: approved 2026-12-16.

## Why
The version has been `0.1.0` since the start. Claude Code replaces an installed plugin only when its
version changes, so merged work (#8, #9) does not reach installs. Releases must number themselves from
the conventional commits on `main`, with no release PRs.

## Approaches
1. **Tag on `main`, number stamped on a `release` branch** (picked): no bot commits on `main`, and
   installs get released versions only. Costs a second branch and a small script.
2. Bot commit on `main` (`@semantic-release/git`): simplest, but breaks "changes reach `main` only by
   merging the PR".
3. release-please: rejected, it opens a separate PR for each release.
4. No `version` in `plugin.json`: every merge is an update, and the version is a commit SHA.

## How a release happens
1. A PR is squash-merged. Its title becomes the whole commit message.
2. A GitHub Actions workflow on `main` runs the tests, then semantic-release.
3. semantic-release reads the commits since the last tag. `fix:` and `perf:` give a patch, `feat:` a
   minor, `!` (as in `feat!:`) a major. Other types give no release, and the job ends there.
4. A script commits the stamped copy of that `main` commit to `release` and pushes it.
5. semantic-release tags the `main` commit `vX.Y.Z` and creates the GitHub Release with notes.

The stamp comes before the tag, so a failed push leaves no tag and the job can run again. Stamping the
same version twice changes nothing.

## The parts
- **Version fields:** `plugin.json`, `printbench/__init__.py` and `mcp/freecad_mcp/__init__.py` hold
  `0.0.0` on `main` and the real number on `release`. Nobody edits them by hand. Tests stop
  hard-coding `0.1.0`.
- **`release` branch:** one commit per release, each a child of the previous one. It leaves out
  `.github/`, because the workflow's token may not push workflow files. Only the workflow writes to it.
- **Marketplace entry:** its source becomes `afternoon2/print-bench` at `ref: release`. The install
  commands do not change.
- **Stamp script:** Python, standard library only, with unit tests that use temporary git repos.
- **semantic-release:** runs only in CI. Packages are vetted first, pinned with a lockfile kept under
  `.github/`, and installed without install scripts. It uses the `conventionalcommits` preset, because
  the default one does not recognise `!`. Actions are pinned by commit SHA.
- **PR title check:** a workflow fails when the title is not a conventional commit. It is a plain
  script, not a third-party action. It cannot block a merge while the repo is private on the free plan.
- **Docs:** `CLAUDE.md` gets the PR title rule, including that a change to `commands/` or `skills/`
  text is `feat:` or `fix:`, never `docs:`, because it changes the plugin. `README.md` explains
  releases and tells other agent tools to clone `release`.

## Starting point
The first release is `1.0.0`: semantic-release starts there when the repo has no version tag, so nobody
makes a tag by hand. The first run also creates the `release` branch. Installs and updates fail from the
merge until that run is done (a few minutes); copies that are already installed keep working.
Its notes list the conventional commits of the whole history; #8, #9 and #10 ship in it but are left
out of the notes, because their titles have no type.

## GitHub settings (by the repo owner, before the merge)
- Squash merge, default message: "Pull request title".
- Merge commits and rebase merging: off.

## Non-goals
- The bridge addon's `VERSION`, which only tells setup when to reinstall the bridge.
- The versions of print projects (`/print-bench:save-version`).
- A `CHANGELOG.md`, prereleases, and publishing to npm or PyPI.
