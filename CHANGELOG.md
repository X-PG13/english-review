# Changelog

Versions follow the version in `english_review.__version__`, which is the only
copy of the package version. The maintainer creates a matching git tag
(`v0.1.0` for this release) after the commit is on `main`. pre-commit pins
that tag.

## 0.1.0

Initial release.

- Flag Han ideographs (through Unicode 17.0 Extension J), bopomofo, and Chinese / fullwidth punctuation.
- Optional `cjk` and `non-ascii` modes.
- Configuration in `pyproject.toml`, line and file ignores, and JSON output.
- `english-review` console script, `python -m english_review`, and a pre-commit hook.
