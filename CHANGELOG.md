# Changelog

Versions follow the version in `english_review.__version__`, which is the only
copy of the package version. The maintainer creates a matching git tag
(`v0.2.0` for this release) after the commit is on `main`. pre-commit pins
that tag.

## 0.2.0 - 2026-12-03

- CI covers Python 3.9 through 3.14, plus macOS and Windows, and keeps coverage of `english_review` at or above 85 percent.
- `--suggest` and `--fix` rewrite fullwidth and Chinese punctuation to ASCII. `--format sarif` emits SARIF 2.1.0.
- `[[tool.english-review.overrides]]` selects a detection mode per path. A composite GitHub Action runs the checker.
- Inside a git repository, directories are listed with `git ls-files`. `--no-git` walks the tree.
- `--diff` reports only changed lines. `--baseline` hides recorded findings, and `--update-baseline` rewrites that file.
- Text files that are too large or cannot be decoded fail the run. `--allow-skipped` warns instead.
- Decode BOM-less UTF-16 when NUL placement picks an endianness, and GB18030/GBK when the bytes are printable Chinese and not valid UTF-8.
- Do not read a file symlink whose target is outside the project.
- Report Chinese characters in a file path as line 0.

## 0.1.0

Initial release.

- Flag Han ideographs (through Unicode 17.0 Extension J), bopomofo, and Chinese / fullwidth punctuation.
- Optional `cjk` and `non-ascii` modes.
- Configuration in `pyproject.toml`, line and file ignores, and JSON output.
- `english-review` console script, `python -m english_review`, and a pre-commit hook.
