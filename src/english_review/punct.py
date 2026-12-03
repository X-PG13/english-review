"""ASCII stand-ins for Chinese and fullwidth punctuation.

Han ideographs are not rewritten. Only marks with an obvious ASCII
counterpart are.
"""

from __future__ import annotations

# Code point to the ASCII text that should replace it.
REPLACEMENTS: dict[int, str] = {
    0x3000: " ",
    0x3001: ",",
    0x3002: ".",
    0x3008: "<",
    0x3009: ">",
    0x300A: "<",
    0x300B: ">",
    0x300C: '"',
    0x300D: '"',
    0x300E: '"',
    0x300F: '"',
    0x3010: "[",
    0x3011: "]",
    0xFF01: "!",
    0xFF08: "(",
    0xFF09: ")",
    0xFF0C: ",",
    0xFF0E: ".",
    0xFF1A: ":",
    0xFF1B: ";",
    0xFF1F: "?",
    0xFF3B: "[",
    0xFF3D: "]",
    0xFF5B: "{",
    0xFF5D: "}",
}


def apply_replacements(text: str) -> tuple[str, int]:
    """Return the rewritten text and how many characters changed."""
    count = 0
    parts: list[str] = []
    for char in text:
        replacement = REPLACEMENTS.get(ord(char))
        if replacement is None:
            parts.append(char)
        else:
            parts.append(replacement)
            count += 1
    return "".join(parts), count


def iter_suggestions(text: str) -> list[tuple[int, str, str]]:
    """Return ``(column, original, replacement)`` for each replaceable character."""
    found: list[tuple[int, str, str]] = []
    for index, char in enumerate(text, start=1):
        replacement = REPLACEMENTS.get(ord(char))
        if replacement is not None:
            found.append((index, char, replacement))
    return found
