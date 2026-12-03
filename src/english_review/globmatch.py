"""Small ``**`` glob matcher for include and exclude patterns.

Patterns use ``/`` separators.

- ``*`` and ``?`` match inside a single path segment.
- ``**`` matches zero or more segments.
- A pattern that contains no ``/`` matches a file or directory of that name
  in any directory (it is tested against the basename as well as the full
  relative path).
- A pattern that contains ``/`` is relative to the project root.
- ``name/**`` matches that directory and everything under it.
"""

from __future__ import annotations

import functools
import re


def _normalize(pattern: str) -> str:
    text = pattern.replace("\\", "/").strip()
    if text.startswith("./"):
        text = text[2:]
    return text.strip("/")


@functools.lru_cache(maxsize=512)
def _segment_pattern(pattern: str) -> re.Pattern[str]:
    parts: list[str] = ["^"]
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if char == "*":
            parts.append(".*")
            index += 1
            continue
        if char == "?":
            parts.append(".")
            index += 1
            continue
        if char == "[":
            end = index + 1
            if end < len(pattern) and pattern[end] in "!^":
                end += 1
            if end < len(pattern) and pattern[end] == "]":
                end += 1
            while end < len(pattern) and pattern[end] != "]":
                end += 1
            if end >= len(pattern):
                parts.append(re.escape(char))
                index += 1
                continue
            body = pattern[index : end + 1]
            if body.startswith("[!"):
                body = "[^" + body[2:]
            parts.append(body)
            index = end + 1
            continue
        parts.append(re.escape(char))
        index += 1
    parts.append("$")
    return re.compile("".join(parts))


def _segment_match(segment: str, pattern: str) -> bool:
    if pattern == "**":
        return True
    return _segment_pattern(pattern).fullmatch(segment) is not None


def match_glob(path: str, pattern: str) -> bool:
    """Return whether posix ``path`` matches ``pattern``."""
    relative = path.replace("\\", "/").strip("/")
    normalized = _normalize(pattern)
    if normalized == "":
        return False
    path_segments = [segment for segment in relative.split("/") if segment] if relative else []
    pattern_segments = [segment for segment in normalized.split("/") if segment]
    if _match_segments(tuple(path_segments), tuple(pattern_segments)):
        return True
    if "/" not in normalized and path_segments:
        return _match_segments((path_segments[-1],), tuple(pattern_segments))
    return False


def _match_segments(path: tuple[str, ...], pattern: tuple[str, ...]) -> bool:
    memo: dict[tuple[int, int], bool] = {}

    def rec(path_index: int, pattern_index: int) -> bool:
        key = (path_index, pattern_index)
        cached = memo.get(key)
        if cached is not None:
            return cached
        if pattern_index == len(pattern):
            result = path_index == len(path)
        elif pattern[pattern_index] == "**":
            if rec(path_index, pattern_index + 1):
                result = True
            elif path_index < len(path) and rec(path_index + 1, pattern_index):
                result = True
            else:
                result = False
        elif path_index == len(path):
            result = False
        elif _segment_match(path[path_index], pattern[pattern_index]):
            result = rec(path_index + 1, pattern_index + 1)
        else:
            result = False
        memo[key] = result
        return result

    return rec(0, 0)


class GlobMatcher:
    """Match a relative posix path against any of a list of patterns."""

    def __init__(self, patterns: tuple[str, ...]) -> None:
        self.patterns = patterns

    def matches(self, relative_posix: str) -> bool:
        return any(match_glob(relative_posix, pattern) for pattern in self.patterns)
