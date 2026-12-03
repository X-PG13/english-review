"""File walking, encodings, ignores, and in-memory detection."""

from __future__ import annotations

from pathlib import Path

import pytest

from english_review.config import Config, UsageError
from english_review.scan import findings_in_text, scan
from support import chars

HAN = 0x4E2D
WEN = 0x6587


def _scan(path: Path, config: Config | None = None):
    root = path if path.is_dir() else path.parent
    return scan(
        [path],
        config or Config(),
        project_root=root,
        display_root=root,
    )


def test_contiguous_run_and_separate_runs() -> None:
    text = "x" + chars(HAN, WEN) + " y " + chars(HAN)
    findings = findings_in_text(text, Config())
    assert [(item.column, item.text) for item in findings] == [
        (2, chars(HAN, WEN)),
        (7, chars(HAN)),
    ]
    assert findings[0].line == 1
    assert findings[0].snippet == text


def test_unicode_line_separators_stay_visible() -> None:
    for codepoint in (0x85, 0x2028, 0x2029):
        separator = chars(codepoint)
        text = "a" + separator + "b"
        assert findings_in_text(text, Config()) == []
        findings = findings_in_text(text, Config(mode="non-ascii"))
        assert len(findings) == 1
        assert findings[0].line == 1
        assert separator in findings[0].text
        mixed = "a" + separator + chars(HAN)
        han = findings_in_text(mixed, Config())
        assert len(han) == 1
        assert han[0].text == chars(HAN)
        assert han[0].column == 3


def test_line_numbers_columns_and_crlf() -> None:
    text = "first\r\nsecond" + chars(HAN)
    findings = findings_in_text(text, Config())
    assert len(findings) == 1
    assert findings[0].line == 2
    assert findings[0].column == 7


def test_astral_character_does_not_shift_the_column() -> None:
    text = chars(0x1F600) + chars(HAN)
    findings = findings_in_text(text, Config())
    assert len(findings) == 1
    assert findings[0].column == 2
    assert findings[0].text == chars(HAN)


def test_modes_on_a_mixed_line() -> None:
    text = "ok " + chars(HAN) + " " + chars(0x3042) + " " + chars(0x00E9)
    assert [item.text for item in findings_in_text(text, Config())] == [chars(HAN)]
    assert [item.text for item in findings_in_text(text, Config(mode="cjk"))] == [
        chars(HAN),
        chars(0x3042),
    ]
    assert [item.text for item in findings_in_text(text, Config(mode="non-ascii"))] == [
        chars(HAN),
        chars(0x3042),
        chars(0x00E9),
    ]


def test_english_quotes_and_prose_pass() -> None:
    text = 'It\'s a "quoted" string -- ' + chars(0x201C) + "smart" + chars(0x201D)
    text += " " + chars(0x2018, 0x2019, 0x2014, 0x00E9)
    assert findings_in_text(text, Config()) == []


def test_inline_ignore_skips_only_that_line() -> None:
    text = "\n".join(
        [
            "bad " + chars(HAN),
            "fine " + chars(HAN) + "  # english-review: ignore",
            "also " + chars(WEN),
        ]
    )
    findings = findings_in_text(text, Config())
    assert [item.line for item in findings] == [1, 3]


def test_file_ignore_accepts_common_comment_styles() -> None:
    body = "see " + chars(HAN)
    samples = [
        "# english-review: ignore-file\n" + body,
        "#!/usr/bin/env python\n# english-review: ignore-file\n" + body,
        "// english-review: ignore-file\n" + body,
        "<!-- english-review: ignore-file -->\n" + body,
        "/* english-review: ignore-file */\n" + body,
    ]
    for sample in samples:
        assert findings_in_text(sample, Config()) == [], sample.splitlines()[0]


def test_mentioning_the_file_marker_does_not_skip_the_file() -> None:
    text = 'marker = "english-review: ignore-file"\n' + chars(HAN) + "\n"
    findings = findings_in_text(text, Config())
    assert len(findings) == 1
    assert findings[0].line == 2


def test_file_ignore_must_be_near_the_top() -> None:
    padding = "\n".join(f"line {index}" for index in range(30))
    text = padding + "\n# english-review: ignore-file\n" + chars(HAN) + "\n"
    findings = findings_in_text(text, Config())
    assert len(findings) == 1
    assert findings[0].text == chars(HAN)


def test_custom_markers_and_allow_line_patterns() -> None:
    config = Config(
        inline_ignore="OK-LINE",
        file_ignore="OK-FILE",
        allow_line_patterns=("^KEEP ",),
    )
    ignored = "# OK-FILE\n" + chars(HAN)
    assert findings_in_text(ignored, config) == []
    mixed = "\n".join(
        [
            "KEEP " + chars(HAN),
            "show " + chars(HAN) + " OK-LINE",
            "drop " + chars(WEN),
        ]
    )
    findings = findings_in_text(mixed, config)
    assert [(item.line, item.text) for item in findings] == [(3, chars(WEN))]


def test_allow_codepoint_splits_a_run() -> None:
    config = Config(allow_codepoints=(HAN,))
    findings = findings_in_text(chars(HAN, WEN), config)
    assert len(findings) == 1
    assert findings[0].text == chars(WEN)
    assert findings[0].column == 2


def test_invalid_allow_pattern_is_a_usage_error() -> None:
    with pytest.raises(UsageError):
        findings_in_text("hello", Config(allow_line_patterns=("[",)))


def test_directory_recursion_and_junk_dirs(tmp_path: Path) -> None:
    nested = tmp_path / "pkg" / "sub"
    nested.mkdir(parents=True)
    (nested / "note.txt").write_text("see " + chars(HAN) + "\n", encoding="utf-8")
    (tmp_path / "readme.txt").write_text("English only.\n", encoding="utf-8")
    for name in (".git", "node_modules", "venv", ".venv", "build", "__pycache__", "tool.egg-info"):
        junk = tmp_path / name
        junk.mkdir()
        (junk / "hidden.txt").write_text(chars(HAN), encoding="utf-8")
    result = _scan(tmp_path)
    assert [item.path for item in result.findings] == ["pkg/sub/note.txt"]
    assert result.files_scanned == 2


def test_binary_extension_nul_and_invalid_utf8(tmp_path: Path) -> None:
    image = tmp_path / "pic.png"
    image.write_bytes(chars(HAN).encode())
    nul = tmp_path / "data.txt"
    nul.write_bytes(b"abc\x00" + chars(HAN).encode())
    broken = tmp_path / "broken.txt"
    broken.write_bytes(b"\x80\x81\x82")
    result = _scan(tmp_path)
    assert result.findings == []
    assert result.files_scanned == 0
    assert any("not valid UTF-8" in warning for warning in result.warnings)
    assert result.blocked
    assert not any("pic.png" in warning or "data.txt" in warning for warning in result.warnings)


def test_utf8_bom_and_utf16_are_scanned(tmp_path: Path) -> None:
    bom = tmp_path / "bom.txt"
    bom.write_bytes(b"\xef\xbb\xbf" + ("see " + chars(HAN)).encode())
    wide = tmp_path / "wide.txt"
    wide.write_bytes(("see " + chars(WEN)).encode("utf-16"))
    result = _scan(tmp_path)
    assert sorted((item.path, item.text) for item in result.findings) == [
        ("bom.txt", chars(HAN)),
        ("wide.txt", chars(WEN)),
    ]


def test_oversized_file_is_skipped_with_a_warning(tmp_path: Path) -> None:
    path = tmp_path / "big.txt"
    path.write_text("hello " + chars(HAN) + "\n", encoding="utf-8")
    result = _scan(path, Config(max_bytes=4))
    assert result.findings == []
    assert result.files_scanned == 0
    assert result.warnings and "larger than 4 bytes" in result.warnings[0]
    assert result.blocked == result.warnings


def test_exclude_matches_a_directory_name_anywhere(tmp_path: Path) -> None:
    legacy = tmp_path / "pkg" / "legacy"
    legacy.mkdir(parents=True)
    (legacy / "out.txt").write_text(chars(HAN), encoding="utf-8")
    (tmp_path / "keep.txt").write_text("english\n", encoding="utf-8")
    result = _scan(tmp_path, Config(exclude=("legacy",)))
    assert result.findings == []
    assert result.files_scanned == 1


def test_include_and_exclude_patterns(tmp_path: Path) -> None:
    (tmp_path / "keep.md").write_text(chars(HAN), encoding="utf-8")
    (tmp_path / "skip.py").write_text(chars(HAN), encoding="utf-8")
    secret = tmp_path / "secret"
    secret.mkdir()
    (secret / "note.md").write_text(chars(HAN), encoding="utf-8")
    config = Config(include=("**/*.md",), exclude=("secret/**",))
    result = _scan(tmp_path, config)
    assert [item.path for item in result.findings] == ["keep.md"]


def test_explicit_file_inside_a_junk_directory_is_scanned(tmp_path: Path) -> None:
    vendor = tmp_path / "node_modules"
    vendor.mkdir()
    target = vendor / "lib.js"
    target.write_text(chars(HAN), encoding="utf-8")
    walked = _scan(tmp_path)
    assert walked.findings == []
    direct = scan([target], Config(), project_root=tmp_path, display_root=tmp_path)
    assert len(direct.findings) == 1


def test_directory_symlinks_are_not_followed_unless_named(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "bad.txt").write_text(chars(HAN), encoding="utf-8")
    project = tmp_path / "proj"
    project.mkdir()
    (project / "ok.txt").write_text("english\n", encoding="utf-8")
    try:
        (project / "link").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks are not available")
    walked = scan([project], Config(), project_root=project, display_root=project)
    assert walked.findings == []
    named = scan([project / "link"], Config(), project_root=project, display_root=project)
    assert len(named.findings) == 1


def test_utf16_be_without_bom_is_not_byte_swapped(tmp_path: Path) -> None:
    path = tmp_path / "be.txt"
    path.write_bytes("hello".encode("utf-16-be"))
    result = _scan(path)
    assert result.findings == []
    assert result.files_scanned == 1


def test_gb18030_and_utf16_without_bom(tmp_path: Path) -> None:
    legacy = tmp_path / "legacy.txt"
    legacy.write_bytes(("hello " + chars(HAN)).encode("gb18030"))
    wide = tmp_path / "wide-le.txt"
    wide.write_bytes(("see " + chars(WEN)).encode("utf-16-le"))
    result = _scan(tmp_path)
    assert sorted(item.text for item in result.findings) == [chars(HAN), chars(WEN)]
    assert result.blocked == []


def test_chinese_file_name_is_flagged(tmp_path: Path) -> None:
    path = tmp_path / (chars(HAN) + ".txt")
    path.write_text("english\n", encoding="utf-8")
    result = _scan(path)
    assert len(result.findings) == 1
    assert result.findings[0].line == 0
    assert result.findings[0].text == chars(HAN)
    assert result.files_scanned == 1


def test_file_symlink_outside_the_project_is_not_read(tmp_path: Path) -> None:
    outside = tmp_path / "outside.txt"
    outside.write_text(chars(HAN) + "\n", encoding="utf-8")
    project = tmp_path / "proj"
    project.mkdir()
    link = project / "link.txt"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("symlinks are not available")
    result = scan([project], Config(), project_root=project, display_root=project)
    assert result.findings == []
    assert any("symlink leaves the project" in warning for warning in result.warnings)


def test_allow_skipped_keeps_an_undecodable_file_from_failing(tmp_path: Path) -> None:
    path = tmp_path / "broken.txt"
    path.write_bytes(b"\x80\x81\x82")
    blocked = _scan(path)
    assert blocked.blocked
    allowed = _scan(path, Config(allow_skipped=True))
    assert allowed.blocked == []
    assert allowed.warnings


def test_duplicate_paths_are_reported_once(tmp_path: Path) -> None:
    path = tmp_path / "a.txt"
    path.write_text(chars(HAN), encoding="utf-8")
    result = scan([path, path], Config(), project_root=tmp_path, display_root=tmp_path)
    assert len(result.findings) == 1
