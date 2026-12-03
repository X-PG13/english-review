"""pyproject.toml parsing and command-line merges."""

from pathlib import Path

import pytest

from english_review.config import (
    Config,
    UsageError,
    config_from_mapping,
    load_config,
    parse_codepoint,
    parse_pyproject,
)


def test_missing_table_uses_defaults(tmp_path: Path) -> None:
    path = tmp_path / "pyproject.toml"
    path.write_text("[project]\nname = 'demo'\n", encoding="utf-8")
    config = parse_pyproject(path)
    assert config == Config()


def test_full_table_and_toml_unicode_escape(tmp_path: Path) -> None:
    path = tmp_path / "pyproject.toml"
    path.write_text(
        "\n".join(
            [
                "[tool.english-review]",
                'mode = "CJK"',
                'include = ["**/*.md"]',
                'exclude = ["generated/**"]',
                'inline_ignore = "OK-LINE"',
                'file_ignore = "OK-FILE"',
                'allow_line_patterns = ["\\u4e2d"]',
                'allow_codepoints = ["U+4E00", "0x3001", 12290]',
                "max_bytes = 100",
                "file_ignore_scan_lines = 5",
                "",
            ]
        ),
        encoding="utf-8",
    )
    config = parse_pyproject(path)
    assert config.mode == "cjk"
    assert config.include == ("**/*.md",)
    assert config.exclude == ("generated/**",)
    assert config.inline_ignore == "OK-LINE"
    assert config.file_ignore == "OK-FILE"
    assert config.allow_line_patterns == (chars_from_escape(),)
    assert config.allow_codepoints == (0x4E00, 0x3001, 12290)
    assert config.max_bytes == 100
    assert config.file_ignore_scan_lines == 5


def chars_from_escape() -> str:
    # The TOML file stores a unicode escape, which parses as one code point.
    return chr(0x4E2D)


def test_unknown_key_bad_mode_and_bad_regex(tmp_path: Path) -> None:
    path = tmp_path / "pyproject.toml"
    path.write_text("[tool.english-review]\nexclue = ['x']\n", encoding="utf-8")
    with pytest.raises(UsageError, match="unknown"):
        parse_pyproject(path)
    path.write_text("[tool.english-review]\nmode = 'latin'\n", encoding="utf-8")
    with pytest.raises(UsageError, match="mode"):
        parse_pyproject(path)
    path.write_text(
        '[tool.english-review]\nallow_line_patterns = ["["]\n',
        encoding="utf-8",
    )
    with pytest.raises(UsageError, match="regex"):
        parse_pyproject(path)


def test_invalid_toml_and_bad_types(tmp_path: Path) -> None:
    path = tmp_path / "pyproject.toml"
    path.write_text("[tool.english-review\n", encoding="utf-8")
    with pytest.raises(UsageError, match="cannot parse"):
        parse_pyproject(path)
    with pytest.raises(UsageError, match="include"):
        config_from_mapping({"include": "src"}, source="test")
    with pytest.raises(UsageError, match="allow_codepoints"):
        config_from_mapping({"allow_codepoints": ["nope"]}, source="test")
    with pytest.raises(UsageError, match="max_bytes"):
        config_from_mapping({"max_bytes": 0}, source="test")


def test_parse_codepoint_forms() -> None:
    assert parse_codepoint("U+4E00") == 0x4E00
    assert parse_codepoint("u+4e00") == 0x4E00
    assert parse_codepoint("0x3001") == 0x3001
    assert parse_codepoint("42") == 42
    assert parse_codepoint(42) == 42
    with pytest.raises(ValueError):
        parse_codepoint(True)
    with pytest.raises(ValueError):
        parse_codepoint("U+110000")


def test_discovery_walks_to_the_nearest_pyproject(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.english-review]\nmode = "cjk"\n',
        encoding="utf-8",
    )
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)
    (nested / "pyproject.toml").write_text("[project]\nname = 'inner'\n", encoding="utf-8")
    loaded = load_config(nested / "file.txt")
    assert loaded.config_path == (nested / "pyproject.toml").resolve()
    assert loaded.config.mode == "chinese"
    assert loaded.project_root == nested.resolve()


def test_explicit_config_and_disabled_config(tmp_path: Path) -> None:
    path = tmp_path / "custom.toml"
    path.write_text('[tool.english-review]\nexclude = ["skip/**"]\n', encoding="utf-8")
    loaded = load_config(tmp_path, explicit=path)
    assert loaded.config.exclude == ("skip/**",)
    assert loaded.project_root == tmp_path.resolve()
    disabled = load_config(tmp_path, use_config=False)
    assert disabled.config_path is None
    assert disabled.config == Config()
    with pytest.raises(UsageError, match="not found"):
        load_config(tmp_path, explicit=tmp_path / "missing.toml")


def test_cli_patterns_are_appended_and_mode_overrides() -> None:
    base = Config(mode="chinese", exclude=("generated/**",), include=("**/*.md",))
    merged = base.merged(
        mode="non-ascii", include=("**/*.txt",), exclude=("extra/**",), max_bytes=10
    )
    assert merged.mode == "non-ascii"
    assert merged.include == ("**/*.md", "**/*.txt")
    assert merged.exclude == ("generated/**", "extra/**")
    assert merged.max_bytes == 10
