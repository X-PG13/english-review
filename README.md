# english-review

[![CI](https://github.com/X-PG13/english-review/actions/workflows/ci.yml/badge.svg)](https://github.com/X-PG13/english-review/actions/workflows/ci.yml)

`english-review` is a static checker that flags Chinese text in a repository so the project can enforce English-only content. It walks files you pass on the command line, prints one hit per offending run, and exits non-zero when it finds any.

Han ideographs are shared with Japanese and Korean. The checker flags those characters; it does not detect language. Hiragana, katakana, and hangul are off unless you opt in. English curly quotes are not flagged.

## Install

Python 3.9 or newer. The only runtime dependency is `tomli` on Python 3.9 and 3.10, used to read `pyproject.toml`. Python 3.11 and newer use the standard-library `tomllib` module.

```bash
pip install english-review
```

From a checkout:

```bash
pip install .
english-review --version
python -m english_review --version
```

## Usage

```bash
english-review
english-review src tests README.md
english-review --mode cjk --format json src
english-review --exclude 'generated/**' .
```

Paths may be files, directories, or globs (`*`, `?`, `[]`, and `**`). Directories are recursive. With no paths, the current directory is scanned. An argument that already exists is scanned as that path, even when the name contains `*`, `?`, or `[` (such as `pages/[id]/note.txt`). Globs expand only when the literal path is absent.

Inside a git repository, a directory is expanded with `git ls-files` (tracked files and untracked files that are not ignored) instead of a full walk. `--no-git` walks the tree. If git is missing or the directory is not a repository, the walk is the fallback.

A hit is printed as `path:line:col: <text>` plus the surrounding line when it is longer than the match:

```text
notes.md:4:7: <offending run>  (<line snippet>)
```

`line` and `col` are 1-based. The column counts Unicode code points, not bytes or UTF-16 units. Lines break on LF, CR, and CRLF only. Next Line (U+0085), line separator (U+2028), and paragraph separator (U+2029) stay in the line so `--mode non-ascii` can flag them. Non-ASCII whitespace (such as the ideographic space) is shown as a `\uXXXX` escape so it stays visible.

JSON output (`--format json`) looks like this. The `\u` escapes below are how this README stays ASCII; a real report contains the characters themselves.

```json
{
  "mode": "chinese",
  "count": 1,
  "findings": [
    {
      "path": "notes.md",
      "line": 4,
      "column": 7,
      "text": "\u4e2d\u6587",
      "snippet": "See the \u4e2d\u6587 notes"
    }
  ],
  "warnings": []
}
```

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | No flagged text, and every text file was scanned. |
| 1 | One or more hits, or a text file that was skipped because it is too large or could not be decoded. |
| 2 | Bad arguments, an unreadable config, or a path that does not exist. |

`--quiet` prints nothing and only uses the exit code. `--verbose` adds a one-line summary on stderr. `--allow-skipped` turns a skipped text file into a warning and keeps exit code 0 when there are no hits. The same switch is `allow_skipped = true` under `[tool.english-review]`.

### Other flags

| Flag | Effect |
| --- | --- |
| `--mode chinese\|cjk\|non-ascii` | Overrides the configured mode. |
| `--format text\|json\|sarif` | Text is the default. `sarif` is SARIF 2.1.0 for GitHub code scanning. |
| `--suggest` | Print `char -> ascii` for fullwidth and Chinese punctuation. |
| `--fix` | Rewrite those marks to ASCII, then report anything left. |
| `--config FILE` | Read this `pyproject.toml` instead of discovering one. |
| `--no-config` | Ignore `pyproject.toml`. |
| `--include GLOB` | Add an include pattern. Repeatable. |
| `--exclude GLOB` | Add an exclude pattern. Repeatable. |
| `--max-bytes N` | Skip files larger than N bytes (default 5242880). |
| `--list-ranges` | Print the Unicode blocks for each mode. |
| `--version` | Print the version. |

`--include` and `--exclude` are appended to the patterns from config. `--mode` and `--max-bytes` replace them.

## What is flagged

The sets follow the Unicode 17.0 block list. Matching is by block, not by a per-character Unihan database, so unassigned code points inside a checked block are flagged too. Run `english-review --list-ranges` for the exact inclusive ranges.

### `chinese` (default)

- Han ideographs: CJK Unified Ideographs and Extensions A-J, compatibility ideographs, radicals, strokes, and ideographic description characters.
- Bopomofo, the Mandarin phonetic script.
- CJK punctuation, including the ideographic comma and full stop, corner brackets, lenticular brackets, and double angle brackets (U+3000-U+303F, vertical forms, CJK compatibility forms).
- Fullwidth ASCII punctuation (U+FF01-U+FF0F, U+FF1A-U+FF20, U+FF3B-U+FF40, U+FF5B-U+FF60) and halfwidth CJK punctuation (U+FF61-U+FF64).

Not flagged in this mode:

- English curly quotes U+2018, U+2019, U+201C, and U+201D. They are normal English typography. Fullwidth quotes and CJK brackets are still flagged.
- Fullwidth letters and digits.
- Hiragana, katakana, and hangul.
- Other non-ASCII letters (accents, emoji, and so on).

### `cjk`

Everything in `chinese`, plus hiragana, katakana, hangul (jamo and syllables), halfwidth kana and hangul, kana extensions, kanbun, enclosed CJK letters, and the CJK Compatibility block.

### `non-ascii`

Every code point at or above U+0080. Use this when English curly quotes, accented Latin, or fullwidth alphanumerics should fail the check too.

## What is skipped

These directory names are not descended into: `.git`, `.hg`, `.svn`, `node_modules`, `bower_components`, `venv`, `.venv`, `env`, `build`, `dist`, `__pycache__`, `site-packages`, `vendor`, `target`, tool caches (`.tox`, `.nox`, `.mypy_cache`, `.pytest_cache`, `.ruff_cache`, and similar), and any directory whose name ends with `.egg-info`. A file you pass explicitly is still scanned. The full set is `SKIP_DIR_NAMES` in `english_review.scan`.

Binary files are skipped quietly. A file is binary when its extension is a known binary type (images, archives, fonts, bytecode, Office documents, and similar) or when it contains NUL bytes and is not UTF-16. SVG and other text formats are scanned.

Text is decoded as UTF-8 (with or without a BOM), UTF-16 with a BOM, UTF-16 without a BOM when one endianness is mostly printable text, and GB18030 (which covers GBK) when the bytes are not UTF-8 but decode as printable Chinese. Anything else that looks like text fails the run. A file larger than `max_bytes` also fails the run. `--allow-skipped` restores warn-only behavior for those two cases.

Chinese in a file's displayed path is reported as line 0. The column is the code point in that path.

Directory symlinks are not followed during a walk. A file symlink whose target is outside the project root is not read. Passing a symlink directory itself on the command line scans that directory.

Files larger than `max_bytes` are skipped with a warning.

## Changed lines and baselines

`--diff` reports only lines that differ from a git revision. The default revision is `HEAD`, so a local edit is checked and unchanged lines are not. Untracked files are scanned in full. The command has to be run inside a repository.

```bash
english-review --diff
english-review --diff origin/main
```

`--baseline path.json` hides findings that are already listed there. New findings still fail the run. Entries that are no longer present are warnings, not failures. `--update-baseline path.json` rewrites that file from the current findings and exits 0. The JSON uses `\\u` escapes, so the baseline file itself stays ASCII.

```bash
english-review --update-baseline .english-review-baseline.json
english-review --baseline .english-review-baseline.json
```

## Ignores and allowlists

### One line

Put the inline marker anywhere on the line. The default is `english-review: ignore`.

```python
brand = "<non-english name>"  # english-review: ignore
```

Only that line is skipped. The marker is a substring, so it can sit in a trailing comment (`#`, `//`, or whatever the language uses).

### A whole file

Put the file marker on a line of its own within the first 30 lines (the comment syntax around it is optional):

```text
# english-review: ignore-file
// english-review: ignore-file
<!-- english-review: ignore-file -->
```

The line may be a shebang's neighbor. A sentence that merely mentions the marker does not skip the file, and neither does a string assignment. Both markers are configurable.

### Config allowlist

`allow_codepoints` drops specific code points from detection. Values are integers or strings (`U+4E00`, `0x4E00`, `19968`), so the config file can name a character without containing it.

`allow_line_patterns` is a list of Python regular expressions. A line is skipped when any pattern matches it (`re.search`). In a TOML basic string, `\u4e2d` is one character, which means a pattern can match non-ASCII text while the `pyproject.toml` bytes stay ASCII:

```toml
allow_line_patterns = ["brand:\\s*\u4e2d"]
```

Prefer the inline comment when a human is going to read the exception.

## Configuration

The nearest `pyproject.toml` at or above the working directory is read. If it has no `[tool.english-review]` table, defaults apply. Unknown keys are an error so typos do not silently do nothing.

```toml
[tool.english-review]
mode = "chinese"                 # chinese | cjk | non-ascii
include = ["**/*.md", "**/*.py"] # empty means "all files not excluded"
exclude = ["generated/**", "vendor/**"]
inline_ignore = "english-review: ignore"
file_ignore = "english-review: ignore-file"
file_ignore_scan_lines = 30
allow_line_patterns = ["^KEEP "]
allow_codepoints = ["U+4E00"]
max_bytes = 5242880

[[tool.english-review.overrides]]
include = ["docs/**"]
mode = "non-ascii"
```

The first matching override selects the mode for that file. Later overrides are not consulted. CLI `--mode` still replaces the default mode and does not remove overrides.

Include and exclude patterns use `/` separators and are relative to the directory that contains the config file.

- `*` and `?` match inside one path segment. `**` matches across segments.
- A pattern with no `/` matches that name in any directory (`*.py`, `build`).
- A pattern with `/` is relative to the project root (`src/*.py` does not match `lib/src/a.py`).
- `name/**` matches that directory and everything under it.

When `include` is non-empty, a file must match at least one include pattern and must not match an exclude pattern.

## GitHub Actions

```yaml
- uses: actions/checkout@v7
- uses: X-PG13/english-review@v0.1.0
  with:
    args: --format sarif .
```

The composite action installs this repository and runs `english-review`. `args` is the command tail. `python-version` defaults to 3.12.

## pre-commit

This repo ships `.pre-commit-hooks.yaml`. In a consumer project:

```yaml
repos:
  - repo: https://github.com/X-PG13/english-review
    rev: v0.1.0
    hooks:
      - id: english-review
        # args: [--mode, cjk]
```

`rev` is the git tag `v0.1.0`, the same number as `english_review.__version__` in [CHANGELOG.md](CHANGELOG.md). The maintainer creates that tag on the release commit. Until the tag exists, you can run the installed console script locally:

```yaml
repos:
  - repo: local
    hooks:
      - id: english-review
        name: english-review
        entry: english-review
        language: system
        types: [text]
```

That local hook expects `english-review` on `PATH` (`pip install english-review`). Extra CLI flags go in `args`.

This repository's CI installs the package and runs `pre-commit run --all-files`, and also runs `english-review .` on Python 3.9 through 3.14, including macOS and Windows. Coverage for `english_review` has to stay at or above 85 percent. Dependabot updates pip and GitHub Actions weekly.

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check .
ruff format --check .
english-review .
pre-commit run --all-files
```

Tests build non-English fixtures at runtime with `chr()`, so the checked-in tree stays English and the checker can run on itself.

## License

MIT. See [LICENSE](LICENSE).
