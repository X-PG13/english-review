"""Edge cases that keep the coverage floor honest."""

from __future__ import annotations

import pytest

from english_review.baseline import load_baseline, write_baseline
from english_review.config import UsageError
from english_review.decode import (
    _decode_legacy_chinese,
    _nul_endian,
    _printable_ratio,
    decode_bytes,
)
from english_review.punct import apply_replacements, iter_suggestions
from english_review.vcs import unquote_git_path
from support import chars

COMMA = 0xFF0C


def test_punctuation_helpers_rewrite_only_mapped_marks() -> None:
    text = "A" + chars(COMMA) + "B"
    rewritten, count = apply_replacements(text)
    assert rewritten == "A,B"
    assert count == 1
    assert iter_suggestions(text) == [(2, chars(COMMA), ",")]
    assert iter_suggestions("plain") == []


def test_baseline_rejects_bad_files(tmp_path) -> None:
    missing = tmp_path / "missing.json"
    with pytest.raises(UsageError, match="not found"):
        load_baseline(missing)
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    with pytest.raises(UsageError, match="cannot read"):
        load_baseline(broken)
    wrong = tmp_path / "wrong.json"
    wrong.write_text('{"findings": "nope"}\n', encoding="utf-8")
    with pytest.raises(UsageError, match="findings array"):
        load_baseline(wrong)
    rows = tmp_path / "rows.json"
    rows.write_text('{"findings": ["x"]}\n', encoding="utf-8")
    with pytest.raises(UsageError, match="object"):
        load_baseline(rows)
    incomplete = tmp_path / "incomplete.json"
    incomplete.write_text('{"findings": [{}]}\n', encoding="utf-8")
    with pytest.raises(UsageError, match="invalid"):
        load_baseline(incomplete)
    with pytest.raises(UsageError, match="cannot write"):
        write_baseline(tmp_path, [])


def test_decode_rejects_short_or_non_chinese_bytes() -> None:
    assert decode_bytes(b"\xff\xfe\x00\x00A\x00\x00\x00")[0] == "A"
    assert decode_bytes(b"\xff\xfe\xff")[1]
    assert decode_bytes(b"a\x00b") == (None, None)
    assert decode_bytes(b"\x00\x00A\x00") == (None, None)
    assert _decode_legacy_chinese(b"") is None
    assert _printable_ratio("") == 0.0
    assert _nul_endian(b"") is None
    # A valid GB18030 punctuation byte pair is not Chinese text.
    assert decode_bytes(bytes((0xA1, 0xA1)))[1]


def test_unquote_git_path_decodes_octal_utf8() -> None:
    assert unquote_git_path("plain/name.txt") == "plain/name.txt"
    quoted = '"b/\\344\\270\\255.txt"'
    assert unquote_git_path(quoted) == "b/" + chars(0x4E2D) + ".txt"
    assert unquote_git_path('"a\\\\b"') == "a\\b"
