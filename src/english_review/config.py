"""Configuration loaded from ``pyproject.toml`` and the command line."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path

from english_review.ranges import MODES

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.9 and 3.10
    import tomli as tomllib  # type: ignore[no-redef]

DEFAULT_INLINE_IGNORE = "english-review: ignore"
DEFAULT_FILE_IGNORE = "english-review: ignore-file"
DEFAULT_MAX_BYTES = 5 * 1024 * 1024
DEFAULT_FILE_IGNORE_SCAN_LINES = 30

_KNOWN_KEYS = frozenset(
    {
        "mode",
        "include",
        "exclude",
        "inline_ignore",
        "file_ignore",
        "allow_line_patterns",
        "allow_codepoints",
        "max_bytes",
        "file_ignore_scan_lines",
        "allow_skipped",
        "overrides",
    }
)


@dataclass(frozen=True)
class ModeOverride:
    """Use a different detection mode for paths that match ``include``."""

    include: tuple[str, ...]
    mode: str


class UsageError(Exception):
    """A user-facing problem. The CLI exits with status 2."""


@dataclass(frozen=True)
class Config:
    """Effective checker settings."""

    mode: str = "chinese"
    include: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    inline_ignore: str = DEFAULT_INLINE_IGNORE
    file_ignore: str = DEFAULT_FILE_IGNORE
    allow_line_patterns: tuple[str, ...] = ()
    allow_codepoints: tuple[int, ...] = ()
    max_bytes: int = DEFAULT_MAX_BYTES
    file_ignore_scan_lines: int = DEFAULT_FILE_IGNORE_SCAN_LINES
    allow_skipped: bool = False
    overrides: tuple[ModeOverride, ...] = ()

    def merged(
        self,
        *,
        mode: str | None = None,
        include: tuple[str, ...] = (),
        exclude: tuple[str, ...] = (),
        max_bytes: int | None = None,
        allow_skipped: bool | None = None,
    ) -> Config:
        """Return config with command-line overrides applied.

        ``--include`` and ``--exclude`` are appended to the configured
        patterns. ``--mode``, ``--max-bytes``, and ``--allow-skipped`` replace
        the configured values.
        """
        return replace(
            self,
            mode=self.mode if mode is None else mode,
            include=self.include + include,
            exclude=self.exclude + exclude,
            max_bytes=self.max_bytes if max_bytes is None else max_bytes,
            allow_skipped=self.allow_skipped if allow_skipped is None else allow_skipped,
        )


@dataclass(frozen=True)
class LoadedConfig:
    """A :class:`Config` plus the project root it was resolved against."""

    config: Config
    project_root: Path
    config_path: Path | None


def discover_pyproject(start: Path) -> Path | None:
    """Return the nearest ``pyproject.toml`` at or above ``start``."""
    current = start.resolve()
    if current.is_file():
        current = current.parent
    for directory in [current, *current.parents]:
        candidate = directory / "pyproject.toml"
        if candidate.is_file():
            return candidate
    return None


def load_config(
    start: Path | None = None,
    *,
    explicit: Path | None = None,
    use_config: bool = True,
) -> LoadedConfig:
    """Load ``[tool.english-review]`` and choose the project root.

    The project root is the directory that contains the config file, or
    ``start`` (usually the working directory) when no config is used.
    """
    base = Path.cwd() if start is None else start
    if not use_config:
        root = base if base.is_dir() else base.parent
        return LoadedConfig(Config(), root.resolve(), None)
    if explicit is not None:
        path = explicit
        if not path.is_file():
            raise UsageError(f"config file not found: {path}")
        return LoadedConfig(parse_pyproject(path), path.parent.resolve(), path.resolve())
    discovered = discover_pyproject(base)
    if discovered is None:
        root = base if base.is_dir() else base.parent
        return LoadedConfig(Config(), root.resolve(), None)
    return LoadedConfig(
        parse_pyproject(discovered),
        discovered.parent.resolve(),
        discovered.resolve(),
    )


def parse_pyproject(path: Path) -> Config:
    """Parse ``[tool.english-review]`` from ``path``. Missing table means defaults."""
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeError as exc:
        raise UsageError(f"cannot read {path}: {exc}") from exc
    except OSError as exc:
        raise UsageError(f"cannot read {path}: {exc}") from exc
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise UsageError(f"cannot parse {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise UsageError(f"cannot parse {path}: top-level value must be a table")
    tool = data.get("tool", {})
    if tool is None:
        tool = {}
    if not isinstance(tool, dict):
        raise UsageError(f"{path}: [tool] must be a table")
    section = tool.get("english-review", {})
    if section is None:
        section = {}
    if not isinstance(section, dict):
        raise UsageError(f"{path}: [tool.english-review] must be a table")
    return config_from_mapping(section, source=str(path))


def config_from_mapping(section: dict[str, object], *, source: str) -> Config:
    """Build a :class:`Config` from a TOML table. Unknown keys are errors."""
    unknown = sorted(set(section) - _KNOWN_KEYS)
    if unknown:
        names = ", ".join(unknown)
        raise UsageError(f"{source}: unknown [tool.english-review] key(s): {names}")

    mode = _as_mode(section.get("mode", "chinese"), source)
    include = _as_strings(section.get("include", []), "include", source)
    exclude = _as_strings(section.get("exclude", []), "exclude", source)
    inline_ignore = _as_string(
        section.get("inline_ignore", DEFAULT_INLINE_IGNORE), "inline_ignore", source
    )
    file_ignore = _as_string(section.get("file_ignore", DEFAULT_FILE_IGNORE), "file_ignore", source)
    allow_line_patterns = _as_strings(
        section.get("allow_line_patterns", []),
        "allow_line_patterns",
        source,
    )
    allow_codepoints = _as_codepoints(section.get("allow_codepoints", []), source)
    max_bytes = _as_int(section.get("max_bytes", DEFAULT_MAX_BYTES), "max_bytes", source, minimum=1)
    allow_skipped = _as_bool(section.get("allow_skipped", False), "allow_skipped", source)
    overrides = _as_overrides(section.get("overrides", []), source)
    scan_lines = _as_int(
        section.get("file_ignore_scan_lines", DEFAULT_FILE_IGNORE_SCAN_LINES),
        "file_ignore_scan_lines",
        source,
        minimum=0,
    )
    _compile_patterns(allow_line_patterns, source)
    return Config(
        mode=mode,
        include=tuple(include),
        exclude=tuple(exclude),
        inline_ignore=inline_ignore,
        file_ignore=file_ignore,
        allow_line_patterns=tuple(allow_line_patterns),
        allow_codepoints=tuple(allow_codepoints),
        max_bytes=max_bytes,
        file_ignore_scan_lines=scan_lines,
        allow_skipped=allow_skipped,
        overrides=tuple(overrides),
    )


def compile_line_patterns(
    patterns: tuple[str, ...], *, source: str = "config"
) -> tuple[re.Pattern[str], ...]:
    """Compile allow-line regular expressions, or raise :class:`UsageError`."""
    compiled: list[re.Pattern[str]] = []
    for pattern in patterns:
        try:
            compiled.append(re.compile(pattern))
        except re.error as exc:
            raise UsageError(
                f"{source}: invalid allow_line_patterns regex {pattern!r}: {exc}"
            ) from exc
    return tuple(compiled)


def _compile_patterns(patterns: list[str], source: str) -> None:
    compile_line_patterns(tuple(patterns), source=source)


def _as_mode(value: object, source: str) -> str:
    if not isinstance(value, str):
        raise UsageError(f"{source}: mode must be a string")
    mode = value.strip().lower()
    if mode not in MODES:
        choices = ", ".join(MODES)
        raise UsageError(f"{source}: mode must be one of: {choices} (got {value!r})")
    return mode


def _as_string(value: object, key: str, source: str) -> str:
    if not isinstance(value, str):
        raise UsageError(f"{source}: {key} must be a string")
    return value


def _as_overrides(value: object, source: str) -> list[ModeOverride]:
    if not isinstance(value, list):
        raise UsageError(f"{source}: overrides must be an array of tables")
    found: list[ModeOverride] = []
    for item in value:
        if not isinstance(item, dict):
            raise UsageError(f"{source}: each override must be a table")
        unknown = sorted(set(item) - {"include", "mode"})
        if unknown:
            names = ", ".join(unknown)
            raise UsageError(f"{source}: unknown override key(s): {names}")
        include = _as_strings(item.get("include", []), "overrides.include", source)
        if not include:
            raise UsageError(f"{source}: overrides.include must be a non-empty array")
        mode = _as_mode(item.get("mode", "chinese"), source)
        found.append(ModeOverride(include=tuple(include), mode=mode))
    return found


def _as_strings(value: object, key: str, source: str) -> list[str]:
    if not isinstance(value, list):
        raise UsageError(f"{source}: {key} must be an array of strings")
    items: list[str] = []
    for item in value:
        if not isinstance(item, str) or item.strip() == "":
            raise UsageError(f"{source}: {key} must be an array of non-empty strings")
        items.append(item)
    return items


def _as_bool(value: object, key: str, source: str) -> bool:
    if not isinstance(value, bool):
        raise UsageError(f"{source}: {key} must be a boolean")
    return value


def _as_int(value: object, key: str, source: str, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise UsageError(f"{source}: {key} must be an integer")
    if value < minimum:
        raise UsageError(f"{source}: {key} must be >= {minimum}")
    return value


def _as_codepoints(value: object, source: str) -> list[int]:
    if not isinstance(value, list):
        raise UsageError(f"{source}: allow_codepoints must be an array")
    points: list[int] = []
    for item in value:
        try:
            points.append(parse_codepoint(item))
        except ValueError as exc:
            raise UsageError(f"{source}: invalid allow_codepoints entry {item!r}") from exc
    return points


def parse_codepoint(value: object) -> int:
    """Parse ``U+4E00``, ``0x4E00``, a decimal integer, or a TOML integer."""
    if isinstance(value, bool) or value is None:
        raise ValueError("not a code point")
    if isinstance(value, int):
        codepoint = value
    elif isinstance(value, str):
        text = value.strip()
        lowered = text.lower()
        if lowered.startswith("u+"):
            codepoint = int(text[2:], 16)
        elif lowered.startswith("0x"):
            codepoint = int(text, 16)
        else:
            codepoint = int(text, 10)
    else:
        raise ValueError("not a code point")
    if not 0 <= codepoint <= 0x10FFFF:
        raise ValueError("code point out of range")
    return codepoint
