"""Load and write a baseline of accepted findings.

The file is JSON with ``ensure_ascii`` so a baseline that records non-ASCII
text stays ASCII on disk and can live in an English-only repository.
"""

from __future__ import annotations

import json
from pathlib import Path

from english_review.config import UsageError
from english_review.scan import Finding

Fingerprint = tuple[str, int, int, str]


def fingerprint(finding: Finding) -> Fingerprint:
    return (finding.path, finding.line, finding.column, finding.text)


def load_baseline(path: Path) -> set[Fingerprint]:
    if not path.is_file():
        raise UsageError(f"baseline not found: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise UsageError(f"cannot read baseline {path}: {exc}") from exc
    rows = payload.get("findings") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise UsageError(f"{path}: baseline must be an object with a findings array")
    found: set[Fingerprint] = set()
    for row in rows:
        if not isinstance(row, dict):
            raise UsageError(f"{path}: each baseline finding must be an object")
        try:
            found.add((str(row["path"]), int(row["line"]), int(row["column"]), str(row["text"])))
        except (KeyError, TypeError, ValueError) as exc:
            raise UsageError(f"{path}: invalid baseline finding: {exc}") from exc
    return found


def write_baseline(path: Path, findings: list[Finding]) -> None:
    rows = [
        {"path": item.path, "line": item.line, "column": item.column, "text": item.text}
        for item in sorted(findings, key=fingerprint)
    ]
    text = json.dumps({"findings": rows}, ensure_ascii=True, indent=2) + "\n"
    try:
        path.write_text(text, encoding="utf-8")
    except OSError as exc:
        raise UsageError(f"cannot write baseline {path}: {exc}") from exc


def stale_entries(known: set[Fingerprint], findings: list[Finding]) -> list[Fingerprint]:
    current = {fingerprint(item) for item in findings}
    return sorted(known - current)
