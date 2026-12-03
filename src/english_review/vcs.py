"""Git file lists and changed-line maps. Git is optional: callers fall back."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from english_review.config import UsageError

_HUNK = re.compile(r"\+(\d+)(?:,(\d+))?")


def unquote_git_path(text: str) -> str:
    """Undo Git's C-style quoting of non-ASCII paths.

    ``"b/\\344\\270\\255.txt"`` becomes ``b/`` plus the UTF-8 path. Unquoted
    paths are returned unchanged.
    """
    raw = text.strip()
    if len(raw) < 2 or raw[0] != '"' or raw[-1] != '"':
        return raw
    body = raw[1:-1]
    data = bytearray()
    index = 0
    while index < len(body):
        char = body[index]
        if char == "\\" and index + 3 < len(body) and body[index + 1 : index + 4].isdigit():
            data.append(int(body[index + 1 : index + 4], 8))
            index += 4
            continue
        if char == "\\" and index + 1 < len(body):
            data.append(ord(body[index + 1]))
            index += 2
            continue
        data.append(ord(char))
        index += 1
    return data.decode("utf-8", "surrogateescape")


def _strip_diff_prefix(name: str) -> str:
    decoded = unquote_git_path(name)
    if decoded.startswith(("b/", "a/")):
        return decoded[2:]
    return decoded


def git_root(start: Path) -> Path | None:
    """Return the repository root that contains ``start``, if git says so."""
    try:
        completed = subprocess.run(
            ["git", "-C", str(start), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if completed.returncode != 0:
        return None
    text = completed.stdout.strip()
    if not text:
        return None
    return Path(text)


def git_list_files(root: Path) -> list[Path] | None:
    """Tracked files plus untracked files that are not gitignored.

    ``None`` means git could not be asked, and the caller should walk the tree.
    """
    try:
        completed = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "ls-files",
                "-z",
                "--cached",
                "--others",
                "--exclude-standard",
            ],
            capture_output=True,
            check=False,
        )
    except OSError:
        return None
    if completed.returncode != 0:
        return None
    files: list[Path] = []
    for raw in completed.stdout.split(b"\0"):
        if not raw:
            continue
        files.append(root / raw.decode("utf-8", "surrogateescape"))
    return files


def changed_lines(root: Path, ref: str) -> dict[Path, set[int] | None]:
    """Map each changed file to new line numbers.

    ``None`` means an untracked file, which is scanned in full. A missing key
    means the file did not change. Deletions are omitted.
    """
    try:
        diff = subprocess.run(
            ["git", "-C", str(root), "diff", "-U0", "--no-color", "--no-ext-diff", ref],
            capture_output=True,
            check=False,
        )
    except OSError as exc:
        raise UsageError(f"git diff failed: {exc}") from exc
    if diff.returncode != 0:
        detail = diff.stderr.decode("utf-8", "replace").strip() or f"git diff {ref} failed"
        raise UsageError(detail)
    mapping: dict[Path, set[int] | None] = {}
    current: Path | None = None
    pending_binary: Path | None = None
    for line in diff.stdout.decode("utf-8", "surrogateescape").splitlines():
        if line.startswith("diff --git "):
            pending_binary = _b_side(root, line)
            current = None
            continue
        if line.startswith("Binary files ") and pending_binary is not None:
            # Git hides hunks for UTF-16 and other encodings it calls binary.
            # Scan the whole file instead of dropping the change.
            mapping[pending_binary] = None
            current = None
            continue
        if line.startswith("+++ "):
            name = _strip_diff_prefix(line[4:].strip())
            if name == "/dev/null":
                current = None
                continue
            try:
                current = (root / name).resolve()
            except OSError:
                current = None
                continue
            mapping.setdefault(current, set())
            pending_binary = None
            continue
        if current is None or not line.startswith("@@"):
            continue
        match = _HUNK.search(line)
        if match is None:
            continue
        start = int(match.group(1))
        count = int(match.group(2) or "1")
        if count <= 0:
            continue
        lines = mapping[current]
        if lines is None:
            continue
        lines.update(range(start, start + count))
    others = git_list_files(root)
    if others is not None:
        tracked = _cached_files(root)
        for path in others:
            try:
                resolved = path.resolve()
            except OSError:
                continue
            if tracked is not None and resolved not in tracked and resolved not in mapping:
                mapping[resolved] = None
    return mapping


def _b_side(root: Path, header: str) -> Path | None:
    """Return the destination path from a ``diff --git`` header."""
    rest = header[len("diff --git ") :]
    paths = _split_git_header_paths(rest)
    if len(paths) != 2:
        return None
    try:
        return (root / _strip_diff_prefix(paths[1])).resolve()
    except OSError:
        return None


def _split_git_header_paths(text: str) -> list[str]:
    paths: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        while index < length and text[index] == " ":
            index += 1
        if index >= length:
            break
        if text[index] == '"':
            end = index + 1
            while end < length:
                if text[end] == "\\" and end + 1 < length:
                    end += 2
                    continue
                if text[end] == '"':
                    end += 1
                    break
                end += 1
            paths.append(text[index:end])
            index = end
            continue
        end = index
        while end < length and text[end] != " ":
            end += 1
        paths.append(text[index:end])
        index = end
    return paths


def _cached_files(root: Path) -> set[Path] | None:
    try:
        completed = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--cached"],
            capture_output=True,
            check=False,
        )
    except OSError:
        return None
    if completed.returncode != 0:
        return None
    found: set[Path] = set()
    for raw in completed.stdout.split(b"\0"):
        if not raw:
            continue
        try:
            found.add((root / raw.decode("utf-8", "surrogateescape")).resolve())
        except OSError:
            continue
    return found
