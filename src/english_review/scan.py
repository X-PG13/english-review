"""Walk files and report runs of flagged characters."""

from __future__ import annotations

import functools
import glob
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from english_review.config import Config, UsageError, compile_line_patterns
from english_review.decode import decode_bytes
from english_review.globmatch import GlobMatcher, match_glob
from english_review.ranges import is_flagged
from english_review.vcs import git_list_files, git_root

# Directory names that are never descended into. A file passed explicitly on
# the command line is still scanned, even if it lives under one of these.
SKIP_DIR_NAMES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".tox",
        ".nox",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".pytype",
        ".cache",
        "__pycache__",
        "node_modules",
        "bower_components",
        "venv",
        ".venv",
        "env",
        "build",
        "dist",
        ".eggs",
        "htmlcov",
        ".next",
        ".nuxt",
        ".output",
        "target",
        "vendor",
        "site-packages",
        ".idea",
        ".gradle",
        ".terraform",
        ".serverless",
    }
)

# Extensions treated as binary without reading the payload. SVG and other
# text-based formats are intentionally absent so their contents are checked.
BINARY_EXTENSIONS = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".bmp",
        ".tif",
        ".tiff",
        ".pdf",
        ".zip",
        ".gz",
        ".tgz",
        ".bz2",
        ".xz",
        ".7z",
        ".rar",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".eot",
        ".mp3",
        ".mp4",
        ".mov",
        ".avi",
        ".webm",
        ".wasm",
        ".pyc",
        ".pyo",
        ".so",
        ".dll",
        ".dylib",
        ".exe",
        ".bin",
        ".class",
        ".jar",
        ".war",
        ".whl",
        ".egg",
        ".o",
        ".a",
        ".lib",
        ".obj",
        ".db",
        ".sqlite",
        ".sqlite3",
        ".parquet",
        ".feather",
        ".pickle",
        ".pkl",
        ".docx",
        ".xlsx",
        ".pptx",
        ".odt",
        ".ods",
        ".odp",
    }
)


@dataclass(frozen=True)
class Finding:
    """One contiguous run of flagged characters."""

    path: str
    line: int
    column: int
    text: str
    snippet: str


@dataclass
class ScanOutput:
    """Findings plus non-fatal warnings (unreadable or oversized files)."""

    findings: list[Finding]
    warnings: list[str]
    files_scanned: int = 0
    blocked: list[str] = field(default_factory=list)


# ASCII newlines only. str.splitlines() also breaks on U+0085, U+2028, and
# U+2029 and discards those characters, which would hide them from non-ascii mode.
_ASCII_NEWLINES = re.compile(r"\r\n|\n|\r")


def expand_inputs(raw_paths: list[str]) -> list[Path]:
    """Expand globs and reject paths that do not exist.

    An empty list means the current directory. An argument that already exists
    is that file or directory, even when the name contains ``*``, ``?``, or
    ``[`` (for example ``pages/[id]/note.txt`` passed by pre-commit). Glob
    expansion runs only when the literal path is absent.
    """
    if not raw_paths:
        raw_paths = ["."]
    expanded: list[Path] = []
    for raw in raw_paths:
        path = Path(raw)
        if path.exists():
            expanded.append(path)
            continue
        if any(char in raw for char in "*?["):
            matches = sorted(glob.glob(raw, recursive=True))
            if not matches:
                raise UsageError(f"no matches for glob: {raw}")
            expanded.extend(Path(match) for match in matches)
            continue
        raise UsageError(f"path not found: {raw}")
    return expanded


def scan(
    paths: list[Path],
    config: Config,
    *,
    project_root: Path,
    display_root: Path | None = None,
    use_git: bool = True,
    only_lines: dict[Path, set[int] | None] | None = None,
) -> ScanOutput:
    """Scan ``paths`` (files or directories) under ``config``.

    Include and exclude patterns match paths relative to ``project_root``.
    Finding paths are displayed relative to ``display_root`` (the working
    directory by default). Inside a git repository, directories are listed
    with ``git ls-files`` unless ``use_git`` is false. ``only_lines`` limits
    content findings to those resolved paths (``None`` scans every line).
    """
    shown_from = display_root or project_root
    prepared = _Prepared.from_config(config)
    output = ScanOutput(findings=[], warnings=[])
    seen: set[Path] = set()
    for path in paths:
        if path.is_dir():
            _walk_directory(
                path,
                prepared,
                project_root,
                shown_from,
                seen,
                output,
                use_git=use_git,
                only_lines=only_lines,
            )
        elif path.is_file():
            _consider_file(
                path,
                prepared,
                project_root,
                shown_from,
                seen,
                output,
                honor_exclude=True,
                only_lines=only_lines,
            )
        else:
            output.warnings.append(f"skipped (not a regular file): {_display(path, shown_from)}")
    output.findings.sort(key=lambda finding: (finding.path, finding.line, finding.column))
    return output


def findings_in_text(text: str, config: Config, *, path: str = "<memory>") -> list[Finding]:
    """Return findings for an in-memory string. Ignores and allowlists apply."""
    prepared = _Prepared.from_config(config)
    return _scan_text(text, path, prepared)


class _Prepared:
    def __init__(
        self,
        config: Config,
        include: GlobMatcher,
        exclude: GlobMatcher,
        allow_line: tuple[re.Pattern[str], ...],
    ) -> None:
        self.config = config
        self.include = include
        self.exclude = exclude
        self.allow_line = allow_line
        allowed = set(config.allow_codepoints)

        def predicate(codepoint: int) -> bool:
            return codepoint not in allowed and is_flagged(codepoint, config.mode)

        self.predicate = predicate

    def predicate_for(self, relative: str):
        """Return the predicate for ``relative``, honoring per-path overrides."""
        mode = self.config.mode
        for override in self.config.overrides:
            if any(match_glob(relative, pattern) for pattern in override.include):
                mode = override.mode
                break
        allowed = set(self.config.allow_codepoints)

        def predicate(codepoint: int) -> bool:
            return codepoint not in allowed and is_flagged(codepoint, mode)

        return predicate

    @classmethod
    def from_config(cls, config: Config) -> _Prepared:
        allow_line = compile_line_patterns(config.allow_line_patterns)
        return cls(
            config,
            GlobMatcher(config.include),
            GlobMatcher(config.exclude),
            allow_line,
        )


def _walk_directory(
    directory: Path,
    prepared: _Prepared,
    project_root: Path,
    display_root: Path,
    seen: set[Path],
    output: ScanOutput,
    *,
    use_git: bool,
    only_lines: dict[Path, set[int] | None] | None,
) -> None:
    if use_git and _walk_git(
        directory, prepared, project_root, display_root, seen, output, only_lines
    ):
        return

    def onerror(error: OSError) -> None:
        output.warnings.append(
            f"skipped (unreadable): {error.filename or directory}: {error.strerror}"
        )

    for dirpath, dirnames, filenames in os.walk(directory, followlinks=False, onerror=onerror):
        kept: list[str] = []
        for name in sorted(dirnames):
            if _skip_dirname(name):
                continue
            child = Path(dirpath) / name
            relative = _relative(child, project_root)
            if prepared.exclude.matches(relative) or _ancestor_excluded(relative, prepared):
                continue
            kept.append(name)
        dirnames[:] = kept
        for name in sorted(filenames):
            _consider_file(
                Path(dirpath) / name,
                prepared,
                project_root,
                display_root,
                seen,
                output,
                honor_exclude=True,
                only_lines=only_lines,
            )


def _walk_git(
    directory: Path,
    prepared: _Prepared,
    project_root: Path,
    display_root: Path,
    seen: set[Path],
    output: ScanOutput,
    only_lines: dict[Path, set[int] | None] | None,
) -> bool:
    """Scan git-listed files under ``directory``. Return false to fall back."""
    root = git_root(directory)
    if root is None:
        return False
    listed = git_list_files(root)
    if listed is None:
        return False
    prefix = directory.resolve()
    for candidate in listed:
        try:
            resolved = candidate.resolve()
            resolved.relative_to(prefix)
        except (OSError, ValueError):
            continue
        relative = _relative(candidate, root)
        if any(_skip_dirname(part) for part in relative.split("/")[:-1]):
            continue
        if only_lines is not None and resolved not in only_lines:
            continue
        _consider_file(
            candidate,
            prepared,
            project_root,
            display_root,
            seen,
            output,
            honor_exclude=True,
            only_lines=only_lines,
        )
    return True


def _consider_file(
    path: Path,
    prepared: _Prepared,
    project_root: Path,
    display_root: Path,
    seen: set[Path],
    output: ScanOutput,
    *,
    honor_exclude: bool,
    only_lines: dict[Path, set[int] | None] | None = None,
) -> None:
    try:
        resolved = path.resolve()
    except OSError as exc:
        output.warnings.append(f"skipped (unreadable): {_display(path, display_root)}: {exc}")
        return
    if resolved in seen:
        return
    seen.add(resolved)
    if not path.is_file():
        return
    relative = _relative(path, project_root)
    if honor_exclude and (
        prepared.exclude.matches(relative) or _ancestor_excluded(relative, prepared)
    ):
        return
    if prepared.include.patterns and not prepared.include.matches(relative):
        return
    shown = _display(path, display_root)
    predicate = prepared.predicate_for(relative)
    output.findings.extend(_runs_in_line(shown, 0, shown, predicate))
    if path.is_symlink() and _symlink_leaves_project(path, project_root):
        output.warnings.append(f"skipped (symlink leaves the project): {shown}")
        return
    if only_lines is not None and resolved not in only_lines:
        return
    line_filter = None if only_lines is None else only_lines[resolved]
    text = _read_text(path, prepared, display_root, output)
    if text is None:
        return
    output.files_scanned += 1
    output.findings.extend(
        _scan_text(text, shown, prepared, only_lines=line_filter, predicate=predicate)
    )


def _read_text(
    path: Path,
    prepared: _Prepared,
    display_root: Path,
    output: ScanOutput,
) -> str | None:
    shown = _display(path, display_root)
    if path.suffix.lower() in BINARY_EXTENSIONS:
        return None
    try:
        size = path.stat().st_size
    except OSError as exc:
        _note_blocked(output, prepared, f"skipped (unreadable): {shown}: {exc}")
        return None
    if size > prepared.config.max_bytes:
        _note_blocked(
            output,
            prepared,
            f"skipped (larger than {prepared.config.max_bytes} bytes): {shown}",
        )
        return None
    try:
        data = path.read_bytes()
    except OSError as exc:
        _note_blocked(output, prepared, f"skipped (unreadable): {shown}: {exc}")
        return None
    text, reason = decode_bytes(data)
    if reason is not None:
        _note_blocked(output, prepared, f"skipped ({reason}): {shown}")
        return None
    return text


def _note_blocked(output: ScanOutput, prepared: _Prepared, message: str) -> None:
    """Record a text file that was not scanned.

    The message is always a warning. Unless ``allow_skipped`` is set, it also
    fails the run.
    """
    output.warnings.append(message)
    if not prepared.config.allow_skipped:
        output.blocked.append(message)


def _symlink_leaves_project(path: Path, root: Path) -> bool:
    try:
        target = path.resolve()
        target.relative_to(root.resolve())
    except (OSError, ValueError):
        return True
    return False


def _split_lines(text: str) -> list[str]:
    """Split on LF, CR, and CRLF. Every other character stays in a line."""
    if text == "":
        return []
    lines = _ASCII_NEWLINES.split(text)
    if lines[-1] == "" and text.endswith(("\n", "\r")):
        lines.pop()
    return lines


def _scan_text(
    text: str,
    path: str,
    prepared: _Prepared,
    *,
    only_lines: set[int] | None = None,
    predicate=None,
) -> list[Finding]:
    active = prepared.predicate if predicate is None else predicate
    lines = _split_lines(text)
    header = lines[: prepared.config.file_ignore_scan_lines]
    marker = prepared.config.file_ignore
    if marker and any(_line_is_file_ignore(line, marker) for line in header):
        return []
    findings: list[Finding] = []
    inline = prepared.config.inline_ignore
    for line_number, line in enumerate(lines, start=1):
        if only_lines is not None and line_number not in only_lines:
            continue
        if _has_inline_ignore(line, inline, prepared.config.file_ignore):
            continue
        if any(pattern.search(line) for pattern in prepared.allow_line):
            continue
        findings.extend(_runs_in_line(line, line_number, path, active))
    return findings


@functools.lru_cache(maxsize=16)
def _file_ignore_pattern(marker: str) -> re.Pattern[str]:
    """Match a line that is only the file-ignore marker, plus comment syntax.

    ``# english-review: ignore-file`` matches. A sentence that merely mentions
    the marker, or a string assignment, does not.
    """
    prefix = r"(?:#|//|;|%|--|/\*|<!--)?"
    suffix = r"(?:-->|\*/)?"
    return re.compile(rf"^\s*{prefix}\s*{re.escape(marker)}\s*{suffix}\s*$")


def _line_is_file_ignore(line: str, marker: str) -> bool:
    if not marker:
        return False
    return _file_ignore_pattern(marker).fullmatch(line) is not None


def _has_inline_ignore(line: str, inline: str, file_ignore: str) -> bool:
    """Return whether ``line`` carries the inline ignore marker.

    The default file marker begins with the inline marker (``ignore`` versus
    ``ignore-file``). A file-level marker on its own does not count as an
    inline ignore; the line is skipped only when the inline marker still
    appears after the file marker is removed.
    """
    if not inline or inline not in line:
        return False
    if file_ignore and inline != file_ignore and file_ignore.startswith(inline):
        return inline in line.replace(file_ignore, "")
    return True


def _runs_in_line(
    line: str,
    line_number: int,
    path: str,
    predicate,
) -> list[Finding]:
    findings: list[Finding] = []
    index = 0
    length = len(line)
    while index < length:
        if predicate(ord(line[index])):
            end = index + 1
            while end < length and predicate(ord(line[end])):
                end += 1
            matched = line[index:end]
            findings.append(
                Finding(
                    path=path,
                    line=line_number,
                    column=index + 1,
                    text=matched,
                    snippet=_snippet(line, index, end),
                )
            )
            index = end
        else:
            index += 1
    return findings


def _snippet(line: str, start: int, end: int, width: int = 80) -> str:
    if len(line) <= width:
        return line
    pad = max(0, (width - (end - start)) // 2)
    left = max(0, start - pad)
    right = min(len(line), left + width)
    left = max(0, right - width)
    prefix = "..." if left > 0 else ""
    suffix = "..." if right < len(line) else ""
    return prefix + line[left:right] + suffix


def _skip_dirname(name: str) -> bool:
    return name in SKIP_DIR_NAMES or name.endswith(".egg-info")


def _ancestor_excluded(relative: str, prepared: _Prepared) -> bool:
    parts = [part for part in relative.split("/") if part]
    for index in range(1, len(parts)):
        ancestor = "/".join(parts[:index])
        if prepared.exclude.matches(ancestor):
            return True
    return False


def _relative(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except (OSError, ValueError):
        return path.as_posix().lstrip("/")


def _display(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except (OSError, ValueError):
        return path.as_posix()
