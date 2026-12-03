"""The repository must satisfy its own checker."""

from pathlib import Path

from english_review.config import DEFAULT_FILE_IGNORE_SCAN_LINES, load_config
from english_review.scan import SKIP_DIR_NAMES, _line_is_file_ignore, _skip_dirname, scan

ROOT = Path(__file__).resolve().parents[1]


def test_repository_has_no_chinese() -> None:
    loaded = load_config(ROOT)
    result = scan(
        [ROOT],
        loaded.config,
        project_root=loaded.project_root,
        display_root=ROOT,
    )
    assert result.warnings == []
    assert result.findings == [], "\n".join(
        f"{item.path}:{item.line}:{item.column}: {item.text!r}" for item in result.findings
    )
    assert result.files_scanned > 0


def test_repo_config_is_the_project_default() -> None:
    loaded = load_config(ROOT)
    assert loaded.config_path == (ROOT / "pyproject.toml").resolve()
    assert loaded.config.mode == "chinese"


def test_headers_do_not_disable_the_checker() -> None:
    """A file-ignore directive in the first lines would hide that file."""
    loaded = load_config(ROOT)
    offenders: list[str] = []
    for path in _tracked_files(ROOT):
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeError:
            continue
        header = text.splitlines()[: loaded.config.file_ignore_scan_lines]
        if any(_line_is_file_ignore(line, loaded.config.file_ignore) for line in header):
            offenders.append(path.relative_to(ROOT).as_posix())
    assert offenders == []
    assert loaded.config.file_ignore_scan_lines == DEFAULT_FILE_IGNORE_SCAN_LINES


def test_hook_manifest_and_packaging_metadata() -> None:
    hook = (ROOT / ".pre-commit-hooks.yaml").read_text(encoding="utf-8")
    assert "id: english-review" in hook
    assert "entry: english-review" in hook
    assert "language: python" in hook
    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'name = "english-review"' in project
    assert 'requires-python = ">=3.9"' in project
    assert 'english-review = "english_review.cli:main"' in project
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "pip install" in readme
    assert "english-review: ignore" in readme
    assert "[tool.english-review]" in readme
    assert ".pre-commit-hooks.yaml" in readme or "pre-commit" in readme


def _tracked_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if any(
            part in SKIP_DIR_NAMES or _skip_dirname(part) for part in path.relative_to(root).parts
        ):
            continue
        files.append(path)
    return files
