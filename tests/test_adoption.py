"""git ls-files, --diff, and baselines."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from english_review.cli import main
from support import chars

HAN = 0x4E2D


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


def _repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init")
    (tmp_path / "keep.txt").write_text("english\n", encoding="utf-8")
    _git(tmp_path, "add", "keep.txt")
    _git(tmp_path, "commit", "-m", "initial")
    return tmp_path


def test_git_ls_files_skips_ignored_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _repo(tmp_path)
    (repo / ".gitignore").write_text("secret.txt\n", encoding="utf-8")
    (repo / "secret.txt").write_text(chars(HAN) + "\n", encoding="utf-8")
    (repo / "new.txt").write_text(chars(HAN) + "\n", encoding="utf-8")
    monkeypatch.chdir(repo)
    assert main(["--no-config", "."]) == 1
    assert main(["--no-config", "--no-git", "."]) == 1
    (repo / "new.txt").unlink()
    assert main(["--no-config", "."]) == 0
    assert main(["--no-config", "--no-git", "."]) == 1


def test_diff_reports_only_changed_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _repo(tmp_path)
    tracked = repo / "keep.txt"
    tracked.write_text("english\n" + chars(HAN) + "\n", encoding="utf-8")
    monkeypatch.chdir(repo)
    assert main(["--no-config", "--diff", "."]) == 1
    output = capsys.readouterr().out
    assert "keep.txt:2:1:" in output
    assert "keep.txt:1:" not in output


def test_baseline_hides_recorded_findings_and_update_rewrites(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path)
    (repo / "new.txt").write_text(chars(HAN) + "\n", encoding="utf-8")
    baseline = repo / "baseline.json"
    monkeypatch.chdir(repo)
    assert main(["--no-config", "--update-baseline", str(baseline), "."]) == 0
    text = baseline.read_text(encoding="utf-8")
    assert chars(HAN) not in text
    payload = json.loads(text)
    assert payload["findings"]
    assert main(["--no-config", "--baseline", str(baseline), "."]) == 0
    (repo / "extra.txt").write_text(chars(HAN) + "\n", encoding="utf-8")
    assert main(["--no-config", "--baseline", str(baseline), "."]) == 1


def test_diff_decodes_quoted_non_ascii_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path)
    name = chars(HAN) + ".txt"
    tracked = repo / name
    tracked.write_text("english\n", encoding="utf-8")
    _git(repo, "add", "--", name)
    _git(repo, "commit", "-m", "add named file")
    tracked.write_text("english\n" + chars(HAN) + "\n", encoding="utf-8")
    monkeypatch.chdir(repo)
    assert main(["--no-config", "--diff", "."]) == 1


def test_git_scan_skips_builtin_junk_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path)
    nested = repo / "node_modules"
    nested.mkdir()
    generated = nested / "generated.txt"
    generated.write_text(chars(HAN) + "\n", encoding="utf-8")
    _git(repo, "add", "-f", "node_modules/generated.txt")
    _git(repo, "commit", "-m", "vendor file")
    monkeypatch.chdir(repo)
    assert main(["--no-config", "."]) == 0
    assert main(["--no-config", "--no-git", "."]) == 0
    assert main(["--no-config", "node_modules/generated.txt"]) == 1


def test_diff_scans_changed_utf16_files_git_calls_binary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _repo(tmp_path)
    path = repo / "wide.txt"
    path.write_bytes("hello\n".encode("utf-16"))
    _git(repo, "add", "wide.txt")
    _git(repo, "commit", "-m", "wide")
    path.write_bytes(("hello\n" + chars(HAN) + "\n").encode("utf-16"))
    monkeypatch.chdir(repo)
    assert main(["--no-config", "--diff", "."]) == 1


def test_diff_outside_git_is_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.txt").write_text("english\n", encoding="utf-8")
    assert main(["--no-config", "--diff", "."]) == 2
    assert "git repository" in capsys.readouterr().err
