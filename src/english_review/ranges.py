"""Unicode ranges checked by english-review.

The sets below are aligned with the Unicode 17.0 block list. Detection is by
block, not by a per-character Unihan database, so the tool stays free of
Unicode data files. Unassigned code points inside a checked block are flagged
if they occur.

Default mode (``chinese``)
    Han ideographs, including CJK Unified Ideographs and Extensions A-J,
    compatibility ideographs, radicals, strokes, and ideographic description
    characters. Bopomofo is included because it is a Mandarin phonetic script.
    Punctuation is the CJK Symbols and Punctuation block, vertical and
    compatibility forms, and fullwidth ASCII punctuation (not fullwidth
    letters or digits).

    English typographic quotes are not part of this set:

    - U+2018 / U+2019  ' '
    - U+201C / U+201D  " "

    Those marks are standard English punctuation. Fullwidth quotes (U+FF02 and
    the CJK corner brackets in U+3000-U+303F) are flagged. Use ``--mode
    non-ascii`` to flag curly quotes along with every other non-ASCII mark.

``cjk``
    Everything in ``chinese``, plus hiragana, katakana, hangul, halfwidth
    kana and hangul, kana extensions, kanbun, enclosed CJK letters, and the
    CJK Compatibility block.

``non-ascii``
    Every code point at or above U+0080.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass


@dataclass(frozen=True)
class Block:
    """An inclusive Unicode block checked by one or more modes."""

    start: int
    end: int
    name: str

    def format(self) -> str:
        return f"U+{self.start:04X}..U+{self.end:04X}  {self.name}"


# Han ideographs, radicals, bopomofo, and Chinese / fullwidth punctuation.
CHINESE_BLOCKS: tuple[Block, ...] = (
    Block(0x2E80, 0x2EFF, "CJK Radicals Supplement"),
    Block(0x2F00, 0x2FDF, "Kangxi Radicals"),
    Block(0x2FF0, 0x2FFF, "Ideographic Description Characters"),
    Block(0x3000, 0x303F, "CJK Symbols and Punctuation"),
    Block(0x3100, 0x312F, "Bopomofo"),
    Block(0x31A0, 0x31BF, "Bopomofo Extended"),
    Block(0x31C0, 0x31EF, "CJK Strokes"),
    Block(0x3400, 0x4DBF, "CJK Unified Ideographs Extension A"),
    Block(0x4E00, 0x9FFF, "CJK Unified Ideographs"),
    Block(0xF900, 0xFAFF, "CJK Compatibility Ideographs"),
    Block(0xFE10, 0xFE1F, "Vertical Forms"),
    Block(0xFE30, 0xFE4F, "CJK Compatibility Forms"),
    Block(0xFF01, 0xFF0F, "Fullwidth punctuation (U+FF01-U+FF0F)"),
    Block(0xFF1A, 0xFF20, "Fullwidth punctuation (U+FF1A-U+FF20)"),
    Block(0xFF3B, 0xFF40, "Fullwidth punctuation (U+FF3B-U+FF40)"),
    Block(0xFF5B, 0xFF60, "Fullwidth punctuation (U+FF5B-U+FF60)"),
    Block(0xFF61, 0xFF64, "Halfwidth CJK punctuation"),
    Block(0x20000, 0x2A6DF, "CJK Unified Ideographs Extension B"),
    Block(0x2A700, 0x2B73F, "CJK Unified Ideographs Extension C"),
    Block(0x2B740, 0x2B81F, "CJK Unified Ideographs Extension D"),
    Block(0x2B820, 0x2CEAF, "CJK Unified Ideographs Extension E"),
    Block(0x2CEB0, 0x2EBEF, "CJK Unified Ideographs Extension F"),
    Block(0x2EBF0, 0x2EE5F, "CJK Unified Ideographs Extension I"),
    Block(0x2F800, 0x2FA1F, "CJK Compatibility Ideographs Supplement"),
    Block(0x30000, 0x3134F, "CJK Unified Ideographs Extension G"),
    Block(0x31350, 0x323AF, "CJK Unified Ideographs Extension H"),
    Block(0x323B0, 0x3347F, "CJK Unified Ideographs Extension J"),
)

# Additional scripts flagged only in ``cjk`` mode (and by ``non-ascii``).
CJK_EXTRA_BLOCKS: tuple[Block, ...] = (
    Block(0x1100, 0x11FF, "Hangul Jamo"),
    Block(0x3040, 0x309F, "Hiragana"),
    Block(0x30A0, 0x30FF, "Katakana"),
    Block(0x3130, 0x318F, "Hangul Compatibility Jamo"),
    Block(0x3190, 0x319F, "Kanbun"),
    Block(0x31F0, 0x31FF, "Katakana Phonetic Extensions"),
    Block(0x3200, 0x32FF, "Enclosed CJK Letters and Months"),
    Block(0x3300, 0x33FF, "CJK Compatibility"),
    Block(0xA960, 0xA97F, "Hangul Jamo Extended-A"),
    Block(0xAC00, 0xD7AF, "Hangul Syllables"),
    Block(0xD7B0, 0xD7FF, "Hangul Jamo Extended-B"),
    Block(0x1AFF0, 0x1AFFF, "Kana Extended-B"),
    Block(0x1B000, 0x1B0FF, "Kana Supplement"),
    Block(0x1B100, 0x1B12F, "Kana Extended-A"),
    Block(0x1B130, 0x1B16F, "Small Kana Extension"),
    Block(0xFF65, 0xFF9F, "Halfwidth Katakana"),
    Block(0xFFA0, 0xFFDC, "Halfwidth Hangul"),
)

MODES: tuple[str, ...] = ("chinese", "cjk", "non-ascii")


class RangeSet:
    """Inclusive code-point ranges with a binary-search membership test."""

    def __init__(self, blocks: tuple[Block, ...]) -> None:
        items = sorted((block.start, block.end) for block in blocks)
        merged: list[tuple[int, int]] = []
        for start, end in items:
            if start > end:
                raise ValueError(f"inverted range U+{start:04X}..U+{end:04X}")
            if merged and start <= merged[-1][1] + 1:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        self._starts = [start for start, _end in merged]
        self._ends = [end for _start, end in merged]

    def contains(self, codepoint: int) -> bool:
        if not self._starts or codepoint < self._starts[0] or codepoint > self._ends[-1]:
            return False
        index = bisect.bisect_right(self._starts, codepoint) - 1
        return index >= 0 and codepoint <= self._ends[index]


_CHINESE = RangeSet(CHINESE_BLOCKS)
_CJK = RangeSet(CHINESE_BLOCKS + CJK_EXTRA_BLOCKS)


def is_flagged(codepoint: int, mode: str) -> bool:
    """Return whether ``codepoint`` is reported in ``mode``."""
    if mode == "non-ascii":
        return codepoint >= 0x80
    if mode == "chinese":
        return _CHINESE.contains(codepoint)
    if mode == "cjk":
        return _CJK.contains(codepoint)
    raise ValueError(f"unknown mode: {mode}")


def format_ranges() -> str:
    """Return the human-readable range list used by ``--list-ranges``."""
    lines = [
        "chinese (default): Han, bopomofo, CJK punctuation, fullwidth punctuation",
    ]
    lines.extend(f"  {block.format()}" for block in CHINESE_BLOCKS)
    lines.append("")
    lines.append("cjk adds: hiragana, katakana, hangul, and related blocks")
    lines.extend(f"  {block.format()}" for block in CJK_EXTRA_BLOCKS)
    lines.append("")
    lines.append("non-ascii: U+0080..U+10FFFF  any non-ASCII code point")
    lines.append("")
    lines.append("Not flagged in chinese or cjk mode: U+2018, U+2019, U+201C, U+201D")
    lines.append("(English curly quotes). Fullwidth alphanumeric characters are")
    lines.append("not flagged in chinese mode; non-ascii mode covers both.")
    return "\n".join(lines) + "\n"
