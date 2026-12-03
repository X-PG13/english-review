"""The published version has one source."""

from pathlib import Path

from english_review import __version__

ROOT = Path(__file__).resolve().parents[1]


def test_version_is_single_sourced() -> None:
    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'dynamic = ["version"]' in project
    assert 'version = { attr = "english_review.__version__" }' in project
    assert 'version = "0.' not in project
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"## {__version__}" in changelog
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"rev: v{__version__}" in readme
    assert __version__ == "0.2.0"
    assert "## 0.2.0 - 2026-12-03" in changelog
    assert "english-review@v0.2.0" in readme
