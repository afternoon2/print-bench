# print-bench

## Git flow

- Never commit to `main` directly. Every fix, feature or other change gets its own branch off `main`
  (`fix/…`, `feat/…`, `docs/…`, `chore/…`).
- Open a pull request into `main` for each branch; changes reach `main` only by merging the PR.
- The PR title is a conventional commit. Squash-merge the PR: its title becomes the commit on `main`,
  and the release workflow reads the next version from it. `fix:`, `perf:` and `revert:` give a patch,
  `feat:` a minor, `!` (`feat!:`) a major; other types release nothing.
- A PR that fixes something is `fix:`, also for the plugin manifest, packaging or validation warnings.
  Never write `chore: fix …`: it releases nothing, and installs do not get the fix.
- A change to the text in `commands/` or `skills/` is `feat:` or `fix:`, never `docs:`: it changes what
  the plugin does, and installs get only released changes.

## Versions

The version is `0.0.0` on `main` in every file that holds it. The release workflow writes the real one
on the `release` branch, which the plugin installs from. Never edit a version number, a `v*` tag or
`release` by hand. `freecad_addon/VERSION` is separate: raise it when the FreeCAD addon changes.

## Tests

`python3 -m unittest discover -s tests -t .`

## Skills and commands

Write the text in `commands/` and `skills/` in Simplified Technical English. Use the `asd-ste100` skill in strict mode.
