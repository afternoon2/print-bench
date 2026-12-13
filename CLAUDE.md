# print-bench

## Git flow

- Never commit to `main` directly. Every fix, feature or other change gets its own branch off `main`
  (`fix/…`, `feat/…`, `docs/…`, `chore/…`).
- Open a pull request into `main` for each branch; changes reach `main` only by merging the PR.

## Tests

`python3 -m unittest discover -s tests -t .`
