"""CLI exit codes, output formats, and config discovery."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from english_review import __version__
from english_review.cli import format_text, main
from english_review.config import Config
from english_review.scan import findings_in_text
from support import chars

ROOT = Path(__file__).resolve().parents[1]
HAN = 0x4E2D


def test_text_format_shows_path_line_column_and_snippet() -> None:
    text = "hello " + chars(HAN)
    findings = findings_in_text(text, Config(), path="note.txt")
    rendered = format_text(findings)
    assert rendered == f"note.txt:1:7: {chars(HAN)}  (hello {chars(HAN)})\n"


def test_ideographic_space_is_visible_in_text_mode() -> None:
    findings = findings_in_text("a" + chars(0x3000) + "b", Config(), path="space.txt")
    rendered = format_text(findings)
    assert r"\u3000" in rendered
    assert rendered.startswith("space.txt:1:2: ")


def test_english_file_exits_zero(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "ok.txt"
    path.write_text("Hello, world.\nIt's fine.\n", encoding="utf-8")
    assert main(["--no-config", str(path)]) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_chinese_file_exits_one_and_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "note.txt"
    path.write_text("hello " + chars(HAN) + "\n", encoding="utf-8")
    assert main(["--no-config", "--format", "json", str(path)]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["mode"] == "chinese"
    assert payload["count"] == 1
    assert payload["warnings"] == []
    finding = payload["findings"][0]
    assert finding["line"] == 1
    assert finding["column"] == 7
    assert finding["text"] == chars(HAN)
    assert finding["path"].endswith("note.txt")


def test_quiet_suppresses_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "note.txt"
    path.write_text(chars(HAN), encoding="utf-8")
    assert main(["--no-config", "--quiet", str(path)]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_verbose_summary(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "note.txt"
    path.write_text("english\n", encoding="utf-8")
    assert main(["--no-config", "--verbose", str(path)]) == 0
    captured = capsys.readouterr()
    assert "0 findings in 1 file(s)" in captured.err


def test_missing_path_and_empty_glob(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--no-config", str(tmp_path / "missing.txt")]) == 2
    err = capsys.readouterr().err
    assert "path not found" in err
    assert main(["--no-config", str(tmp_path / "*.missing")]) == 2
    assert "no matches for glob" in capsys.readouterr().err


def test_existing_bracket_path_is_not_expanded(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    literal = tmp_path / "pages" / "[id]"
    literal.mkdir(parents=True)
    (literal / "note.txt").write_text(chars(HAN) + "\n", encoding="utf-8")
    decoy = tmp_path / "pages" / "i"
    decoy.mkdir()
    (decoy / "note.txt").write_text("english\n", encoding="utf-8")
    assert main(["--no-config", "pages/[id]/note.txt"]) == 1
    output = capsys.readouterr().out
    assert "pages/[id]/note.txt:1:1:" in output
    assert "pages/i/note.txt" not in output


def test_bracket_glob_expands_only_when_the_literal_is_absent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pages" / "i").mkdir(parents=True)
    (tmp_path / "pages" / "i" / "note.txt").write_text(chars(HAN), encoding="utf-8")
    assert main(["--no-config", "pages/[id]/note.txt"]) == 1
    assert "pages/i/note.txt:1:1:" in capsys.readouterr().out


def test_non_ascii_mode_flags_a_unicode_line_separator(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "sep.txt").write_text("a" + chars(0x2028) + "b\n", encoding="utf-8")
    assert main(["--no-config", "--mode", "non-ascii", "--format", "json", "sep.txt"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert chars(0x2028) in payload["findings"][0]["text"]
    assert main(["--no-config", "sep.txt"]) == 0


def test_glob_scans_matches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.txt").write_text(chars(HAN), encoding="utf-8")
    (tmp_path / "b.txt").write_text("english\n", encoding="utf-8")
    (tmp_path / "c.py").write_text(chars(HAN), encoding="utf-8")
    assert main(["--no-config", "*.txt"]) == 1
    output = capsys.readouterr().out
    assert "a.txt:1:1: " in output
    assert "c.py" not in output


def test_discovers_parent_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.english-review]\nmode = "cjk"\nexclude = ["secret/**"]\n',
        encoding="utf-8",
    )
    secret = tmp_path / "secret"
    secret.mkdir()
    (secret / "hidden.txt").write_text(chars(HAN), encoding="utf-8")
    (tmp_path / "kana.txt").write_text(chars(0x3042), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    # Hiragana is flagged because the discovered config selects cjk mode.
    assert main(["."]) == 1
    # The excluded directory is not reported. Replacing the file makes the tree clean.
    (tmp_path / "kana.txt").write_text("english\n", encoding="utf-8")
    assert main(["."]) == 0


def test_cli_mode_overrides_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.english-review]\nmode = "chinese"\n',
        encoding="utf-8",
    )
    (tmp_path / "kana.txt").write_text(chars(0x3042), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert main(["."]) == 0
    assert main(["--mode", "cjk", "."]) == 1


def test_cli_exclude_is_added_to_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.english-review]\nexclude = ["generated/**"]\n',
        encoding="utf-8",
    )
    generated = tmp_path / "generated"
    generated.mkdir()
    (generated / "a.txt").write_text(chars(HAN), encoding="utf-8")
    (tmp_path / "extra.txt").write_text(chars(HAN), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert main(["--exclude", "extra.txt", "."]) == 0


def test_bad_config_exits_two(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "pyproject.toml").write_text(
        "[tool.english-review]\nmode = 'nope'\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    assert main(["."]) == 2
    assert "mode" in capsys.readouterr().err


def test_version_and_list_ranges(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == f"english-review {__version__}"
    assert main(["--list-ranges"]) == 0
    listed = capsys.readouterr().out
    assert "Extension J" in listed
    assert "U+4E00..U+9FFF" in listed


def test_max_bytes_flag(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "big.txt"
    path.write_text("hello " + chars(HAN), encoding="utf-8")
    assert main(["--no-config", "--max-bytes", "0", str(path)]) == 2
    assert main(["--no-config", "--max-bytes", "4", str(path)]) == 1
    assert "larger than 4 bytes" in capsys.readouterr().err
    assert main(["--no-config", "--allow-skipped", "--max-bytes", "4", str(path)]) == 0


def test_python_module_entry(tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_text("hello " + chars(HAN) + "\n", encoding="utf-8")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    completed = subprocess.run(
        [sys.executable, "-m", "english_review", "--no-config", str(path)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert completed.returncode == 1
    assert f"note.txt:1:7: {chars(HAN)}" in completed.stdout

    clean = tmp_path / "clean.txt"
    clean.write_text("English only.\n", encoding="utf-8")
    completed = subprocess.run(
        [sys.executable, "-m", "english_review", "--no-config", str(clean)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert completed.returncode == 0
    assert completed.stdout == ""


def test_console_script_when_installed() -> None:
    import shutil

    executable = shutil.which("english-review")
    if executable is None:
        # sys.executable may be a symlink into the base install. The console
        # script lives next to the interpreter path pytest was launched with.
        candidate = Path(sys.executable).parent / "english-review"
        if candidate.is_file():
            executable = str(candidate)
    if executable is None:
        pytest.skip("english-review is not installed")
    completed = subprocess.run(
        [executable, "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0
    assert completed.stdout.strip() == f"english-review {__version__}"
