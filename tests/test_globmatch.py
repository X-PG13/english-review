"""Include / exclude glob patterns."""

import pytest

from english_review.globmatch import match_glob


@pytest.mark.parametrize(
    ("path", "pattern"),
    [
        ("a.py", "*.py"),
        ("src/a.py", "*.py"),
        ("src/pkg/a.py", "*.py"),
        ("src/a.py", "src/*.py"),
        ("src/a.py", "src/**"),
        ("src/pkg/a.py", "src/**"),
        ("src/pkg/a.py", "src/**/*.py"),
        ("README.md", "**/*.md"),
        ("docs/guide.md", "**/*.md"),
        ("tests/test_a.py", "**/test_*.py"),
        ("test_a.py", "**/test_*.py"),
        ("vendor/pkg/mod.py", "vendor/**"),
        ("vendor", "vendor/**"),
        ("pkg/build", "build"),
        ("build", "build"),
        ("a.py", "*"),
    ],
)
def test_matches(path: str, pattern: str) -> None:
    assert match_glob(path, pattern)


@pytest.mark.parametrize(
    ("path", "pattern"),
    [
        ("a.py.txt", "*.py"),
        ("src/pkg/a.py", "src/*.py"),
        ("lib/src/a.py", "src/*.py"),
        ("src/a.py", "tests/**"),
        ("docs/guide.md", "*.py"),
        ("src/a.py", "src/*.md"),
        ("readme.md", "README.md"),
    ],
)
def test_does_not_match(path: str, pattern: str) -> None:
    assert not match_glob(path, pattern)


def test_character_class_and_question_mark() -> None:
    assert match_glob("src/a.py", "src/[ab].py")
    assert not match_glob("src/c.py", "src/[ab].py")
    assert match_glob("src/a.py", "src/?.py")
    assert not match_glob("src/ab.py", "src/?.py")
