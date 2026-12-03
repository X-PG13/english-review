"""Command-line interface for english-review."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from english_review import __version__
from english_review.baseline import fingerprint, load_baseline, stale_entries, write_baseline
from english_review.config import UsageError, load_config
from english_review.punct import REPLACEMENTS
from english_review.ranges import MODES, format_ranges
from english_review.scan import Finding, ScanOutput, expand_inputs, scan
from english_review.vcs import changed_lines, git_root


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="english-review",
        description=(
            "Scan files for Chinese text so a project can enforce English-only content. "
            "Exits 0 when nothing is flagged, 1 when Chinese text is found or a text file "
            "was skipped, and 2 on usage errors."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  english-review\n"
            "  english-review src tests README.md\n"
            "  english-review --mode cjk --format json src\n"
            "  english-review --exclude 'generated/**' .\n"
            "\n"
            "Ignore a single line by writing the comment 'english-review: ignore' on it.\n"
            "Ignore a whole file by writing 'english-review: ignore-file' in its first lines.\n"
            "Configure defaults in pyproject.toml under [tool.english-review]."
        ),
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help="files, directories, or globs to scan (default: the current directory)",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json", "sarif"),
        default="text",
        help="output format (default: text)",
    )
    parser.add_argument(
        "--mode",
        choices=MODES,
        default=None,
        help="chinese (default), cjk (also kana and hangul), or non-ascii",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="pyproject.toml to read (default: discover upward from the working directory)",
    )
    parser.add_argument(
        "--no-config",
        action="store_true",
        help="do not read pyproject.toml",
    )
    parser.add_argument(
        "--include",
        action="append",
        default=[],
        metavar="GLOB",
        help="additional include glob, relative to the project root (repeatable)",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="GLOB",
        help="additional exclude glob, relative to the project root (repeatable)",
    )
    parser.add_argument(
        "--max-bytes",
        type=int,
        default=None,
        help="skip files larger than this many bytes (default: 5242880)",
    )
    parser.add_argument(
        "--allow-skipped",
        action="store_true",
        default=None,
        help="warn instead of failing when a text file is too large or cannot be decoded",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="print nothing; only the exit status is meaningful",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="print a one-line summary on stderr",
    )
    parser.add_argument(
        "--list-ranges",
        action="store_true",
        help="print the Unicode ranges for each mode and exit",
    )
    parser.add_argument(
        "--suggest",
        action="store_true",
        help="print ASCII replacements for fullwidth and Chinese punctuation",
    )
    parser.add_argument(
        "--fix",
        action="store_true",
        help="rewrite those punctuation marks to ASCII and report what remains",
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="print the version and exit",
    )
    parser.add_argument(
        "--no-git",
        action="store_true",
        help="walk directories instead of asking git ls-files",
    )
    parser.add_argument(
        "--diff",
        nargs="?",
        const="HEAD",
        default=None,
        metavar="REF",
        help="only report lines changed versus REF (default HEAD)",
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        default=None,
        help="ignore findings that are already recorded in this JSON file",
    )
    parser.add_argument(
        "--update-baseline",
        type=Path,
        default=None,
        help="write the current findings to this JSON file and exit 0",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the checker. Returns 0, 1, or 2."""
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.version:
        _write_stdout(f"english-review {__version__}\n")
        return 0
    if args.list_ranges:
        _write_stdout(format_ranges())
        return 0
    if args.max_bytes is not None and args.max_bytes < 1:
        _write_stderr("english-review: --max-bytes must be >= 1\n")
        return 2
    if args.fix and args.suggest:
        _write_stderr("english-review: pass only one of --fix and --suggest\n")
        return 2
    try:
        loaded = load_config(
            Path.cwd(),
            explicit=args.config,
            use_config=not args.no_config,
        )
        config = loaded.config.merged(
            mode=args.mode,
            include=tuple(args.include),
            exclude=tuple(args.exclude),
            max_bytes=args.max_bytes,
            allow_skipped=True if args.allow_skipped else None,
        )
        for pattern in (*args.include, *args.exclude):
            if pattern.strip() == "":
                raise UsageError("include and exclude patterns must be non-empty")
        if args.baseline is not None and args.update_baseline is not None:
            raise UsageError("pass only one of --baseline and --update-baseline")
        paths = expand_inputs(list(args.paths))
        only_lines = None
        if args.diff is not None:
            root = git_root(Path.cwd())
            if root is None:
                raise UsageError("--diff requires a git repository")
            only_lines = changed_lines(root, args.diff)
        result = scan(
            paths,
            config,
            project_root=loaded.project_root,
            display_root=Path.cwd(),
            use_git=not args.no_git,
            only_lines=only_lines,
        )
        if args.fix:
            _apply_fixes(result)
            result = scan(
                paths,
                config,
                project_root=loaded.project_root,
                display_root=Path.cwd(),
                use_git=not args.no_git,
                only_lines=only_lines,
            )
        if args.update_baseline is not None:
            write_baseline(args.update_baseline, result.findings)
        elif args.baseline is not None:
            known = load_baseline(args.baseline)
            for path, line, column, _text in stale_entries(known, result.findings):
                result.warnings.append(f"stale baseline entry: {path}:{line}:{column}")
            result.findings = [item for item in result.findings if fingerprint(item) not in known]
    except UsageError as exc:
        _write_stderr(f"english-review: {exc}\n")
        return 2
    status = _emit(
        result,
        mode=config.mode,
        fmt=args.format,
        quiet=args.quiet,
        verbose=args.verbose,
        suggest=args.suggest,
    )
    if args.update_baseline is not None and not result.blocked:
        return 0
    return status


def _emit(
    result: ScanOutput, *, mode: str, fmt: str, quiet: bool, verbose: bool, suggest: bool = False
) -> int:
    status = 1 if result.findings or result.blocked else 0
    if quiet:
        return status
    for warning in result.warnings:
        _write_stderr(f"english-review: {warning}\n")
    if fmt == "json":
        _write_stdout(format_json(result, mode))
    elif fmt == "sarif":
        _write_stdout(format_sarif(result, mode))
    else:
        if suggest:
            _write_stdout(_format_suggestions(result.findings))
        kept = _findings_without_pure_punctuation(result.findings) if suggest else result.findings
        text = format_text(kept)
        if text:
            _write_stdout(text)
    if verbose:
        noun = "finding" if len(result.findings) == 1 else "findings"
        _write_stderr(
            f"english-review: {len(result.findings)} {noun} in {result.files_scanned} file(s)\n"
        )
    return status


def format_text(findings: list[Finding]) -> str:
    """Render findings as ``path:line:col: <text>  (<snippet>)`` lines."""
    lines: list[str] = []
    for finding in findings:
        shown = visible(finding.text)
        snippet = visible(finding.snippet)
        if snippet == shown:
            lines.append(f"{finding.path}:{finding.line}:{finding.column}: {shown}")
        else:
            lines.append(f"{finding.path}:{finding.line}:{finding.column}: {shown}  ({snippet})")
    if not lines:
        return ""
    return "\n".join(lines) + "\n"


def format_json(result: ScanOutput, mode: str) -> str:
    """Serialize ``result`` as JSON, including the detection ``mode``."""
    payload = {
        "mode": mode,
        "count": len(result.findings),
        "findings": [
            {
                "path": finding.path,
                "line": finding.line,
                "column": finding.column,
                "text": finding.text,
                "snippet": finding.snippet,
            }
            for finding in result.findings
        ],
        "warnings": list(result.warnings),
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def format_sarif(result: ScanOutput, mode: str) -> str:
    """Serialize findings as a SARIF 2.1.0 document."""
    payload = {
        "version": "2.1.0",
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "english-review",
                        "version": __version__,
                        "informationUri": "https://github.com/X-PG13/english-review",
                        "rules": [
                            {
                                "id": "chinese-text",
                                "shortDescription": {
                                    "text": "Chinese or other disallowed text for the selected mode"
                                },
                            }
                        ],
                    }
                },
                "results": [
                    {
                        "ruleId": "chinese-text",
                        "level": "error",
                        "message": {"text": f"{mode}: {finding.text}"},
                        "locations": [
                            {
                                "physicalLocation": {
                                    "artifactLocation": {"uri": finding.path},
                                    "region": {
                                        "startLine": max(finding.line, 1),
                                        "startColumn": finding.column,
                                    },
                                }
                            }
                        ],
                    }
                    for finding in result.findings
                ],
            }
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def _format_suggestions(findings: list[Finding]) -> str:
    lines: list[str] = []
    for finding in findings:
        column = finding.column
        for char in finding.text:
            replacement = REPLACEMENTS.get(ord(char))
            if replacement is not None:
                lines.append(
                    f"{finding.path}:{finding.line}:{column}: {visible(char)} -> {replacement}"
                )
            column += 1
    if not lines:
        return ""
    return "\n".join(lines) + "\n"


def _findings_without_pure_punctuation(findings: list[Finding]) -> list[Finding]:
    return [
        finding
        for finding in findings
        if not finding.text or any(ord(char) not in REPLACEMENTS for char in finding.text)
    ]


def _apply_fixes(result: ScanOutput) -> None:
    positions: dict[str, set[tuple[int, int]]] = {}
    for finding in result.findings:
        if finding.line <= 0:
            continue
        column = finding.column
        for char in finding.text:
            if ord(char) in REPLACEMENTS:
                positions.setdefault(finding.path, set()).add((finding.line, column))
            column += 1
    for raw, spots in positions.items():
        path = Path(raw)
        try:
            original, encoding = _read_fix_text(path)
        except (OSError, UnicodeError) as exc:
            _write_stderr(f"english-review: cannot fix {raw}: {exc}\n")
            continue
        updated, count = _replace_at(original, spots)
        if count == 0:
            continue
        try:
            _write_fix_text(path, updated, encoding)
        except OSError as exc:
            _write_stderr(f"english-review: cannot fix {raw}: {exc}\n")
            continue
        _write_stderr(f"english-review: fixed {count} punctuation mark(s) in {raw}\n")


def _read_fix_text(path: Path) -> tuple[str, str]:
    """Read text without translating newlines, keeping a BOM encoding."""
    data = path.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16"), "utf-16"
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig"), "utf-8-sig"
    return data.decode("utf-8"), "utf-8"


def _write_fix_text(path: Path, text: str, encoding: str) -> None:
    path.write_bytes(text.encode(encoding))


def _replace_at(text: str, spots: set[tuple[int, int]]) -> tuple[str, int]:
    """Replace characters at 1-based line/column positions. Newlines stay put."""
    lines = text.splitlines(keepends=True)
    count = 0
    for line_number, column in spots:
        if line_number < 1 or line_number > len(lines):
            continue
        line = lines[line_number - 1]
        index = column - 1
        if index < 0 or index >= len(line):
            continue
        replacement = REPLACEMENTS.get(ord(line[index]))
        if replacement is None:
            continue
        lines[line_number - 1] = line[:index] + replacement + line[index + 1 :]
        count += 1
    return "".join(lines), count


def visible(text: str) -> str:
    """Make a match readable. Non-ASCII whitespace and controls are escaped."""
    parts: list[str] = []
    for char in text:
        if char == "\t":
            parts.append("\\t")
        elif char == "\r":
            parts.append("\\r")
        elif char.isspace() and not char.isascii():
            parts.append(f"\\u{ord(char):04x}")
        elif char.isprintable():
            parts.append(char)
        else:
            parts.append(f"\\u{ord(char):04x}")
    return "".join(parts)


def _configure_stdio() -> None:
    """Ask the console for UTF-8 so reports survive non-UTF-8 locales."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            continue


def _write_stdout(text: str) -> None:
    sys.stdout.write(text)
    sys.stdout.flush()


def _write_stderr(text: str) -> None:
    sys.stderr.write(text)
    sys.stderr.flush()
