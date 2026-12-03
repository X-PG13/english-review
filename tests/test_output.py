"""Suggestions, SARIF, and per-path modes."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from english_review.cli import main
from english_review.config import Config, parse_pyproject
from english_review.scan import scan
from support import chars

HAN = 0x4E2D
COMMA = 0xFF0C


def test_suggest_and_fix_punctuation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "note.txt"
    path.write_text("hello" + chars(COMMA) + "\n", encoding="utf-8")
    assert main(["--no-config", "--suggest", "note.txt"]) == 1
    suggestion = capsys.readouterr().out
    assert "->" in suggestion
    assert "," in suggestion
    assert main(["--no-config", "--fix", "note.txt"]) == 0
    captured = capsys.readouterr()
    assert "fixed 1" in captured.err
    assert path.read_text(encoding="utf-8") == "hello,\n"


def test_fix_keeps_ignored_lines_and_crlf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "note.txt"
    ignored = "keep" + chars(COMMA) + "  # english-review: ignore\r\n"
    flagged = "show" + chars(COMMA) + "\r\n"
    path.write_bytes((ignored + flagged).encode("utf-8"))
    assert main(["--no-config", "--fix", "note.txt"]) == 0
    data = path.read_bytes()
    assert b"\r\n" in data
    text = data.decode("utf-8")
    assert "keep" + chars(COMMA) in text
    assert "show," in text


def test_fix_utf16_bom(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "wide.txt"
    path.write_bytes(("hello" + chars(COMMA) + "\n").encode("utf-16"))
    assert main(["--no-config", "--fix", "wide.txt"]) == 0
    data = path.read_bytes()
    assert data.startswith((b"\xff\xfe", b"\xfe\xff"))
    assert data.decode("utf-16") == "hello,\n"


def _git(repo: Path, *args: str) -> None:
    env = os.environ.copy()
    env.update(
        {
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.com",
        }
    )
    subprocess.run(["git", "-C", str(repo), *args], check=True, env=env, capture_output=True)


def test_fix_with_diff_leaves_unchanged_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _git(tmp_path, "init")
    tracked = tmp_path / "keep.txt"
    tracked.write_text("old" + chars(COMMA) + "\nplain\n", encoding="utf-8")
    _git(tmp_path, "add", "keep.txt")
    _git(tmp_path, "commit", "-m", "initial")
    tracked.write_text("old" + chars(COMMA) + "\nnew" + chars(COMMA) + "\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert main(["--no-config", "--diff", "--fix", "."]) == 0
    text = tracked.read_text(encoding="utf-8")
    assert text.startswith("old" + chars(COMMA))
    assert text.endswith("new,\n")


def test_fix_leaves_han(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "note.txt"
    path.write_text(chars(HAN) + chars(COMMA) + "\n", encoding="utf-8")
    assert main(["--no-config", "--fix", "note.txt"]) == 1
    assert path.read_text(encoding="utf-8").startswith(chars(HAN))
    assert "fixed 1" in capsys.readouterr().err


def test_sarif_document(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "note.txt").write_text(chars(HAN) + "\n", encoding="utf-8")
    assert main(["--no-config", "--format", "sarif", "note.txt"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["version"] == "2.1.0"
    result = payload["runs"][0]["results"][0]
    assert result["ruleId"] == "chinese-text"
    region = result["locations"][0]["physicalLocation"]["region"]
    assert region["startLine"] == 1
    assert region["startColumn"] == 1


def test_override_changes_mode_for_matching_paths(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.txt").write_text(chars(0x3042) + "\n", encoding="utf-8")
    (tmp_path / "src.txt").write_text(chars(0x3042) + "\n", encoding="utf-8")
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(
        "\n".join(
            [
                "[tool.english-review]",
                'mode = "chinese"',
                "[[tool.english-review.overrides]]",
                'include = ["docs/**"]',
                'mode = "cjk"',
                "",
            ]
        ),
        encoding="utf-8",
    )
    config = parse_pyproject(pyproject)
    result = scan([tmp_path], config, project_root=tmp_path, display_root=tmp_path)
    assert [item.path for item in result.findings] == ["docs/a.txt"]
    assert result.findings[0].text == chars(0x3042)
    assert isinstance(config, Config)
