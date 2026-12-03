"""Decode UTF-8, UTF-16 (with or without a BOM), and GB18030/GBK text.

Binary payloads stay undecoded so the scanner can skip them quietly. A byte
string that looks like text but cannot be decoded is reported as a reason
string; the caller turns that into a failing skip.
"""

from __future__ import annotations

from english_review.ranges import is_flagged


def decode_bytes(data: bytes) -> tuple[str | None, str | None]:
    """Return ``(text, None)`` or ``(None, reason)``.

    ``(None, None)`` means the bytes look binary and should be skipped quietly.
    ``(None, reason)`` means they look like text that could not be decoded.
    """
    if data.startswith(b"\xef\xbb\xbf"):
        return _decode_exact(data, "utf-8-sig")
    if data.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        return _decode_exact(data, "utf-32")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return _decode_exact(data, "utf-16")
    if b"\x00" in data:
        wide = _decode_utf16_without_bom(data)
        if wide is not None:
            return wide, None
        return None, None
    try:
        return data.decode("utf-8"), None
    except UnicodeError:
        legacy = _decode_legacy_chinese(data)
        if legacy is not None:
            return legacy, None
        return None, "not valid UTF-8 or GB18030"


def _decode_exact(data: bytes, encoding: str) -> tuple[str | None, str | None]:
    try:
        return data.decode(encoding), None
    except UnicodeError:
        return None, f"not valid {encoding}"


def _decode_utf16_without_bom(data: bytes) -> str | None:
    """Pick UTF-16 LE or BE when a BOM is absent and the text looks real.

    UTF-32 (NUL pairs) is left alone. A buffer is accepted only when one
    endianness decodes cleanly to mostly printable characters.
    """
    if len(data) < 4 or len(data) % 2 != 0:
        return None
    if data.count(b"\x00\x00") > max(1, len(data) // 8):
        return None
    scored: list[tuple[float, str, str]] = []
    for encoding in ("utf-16-le", "utf-16-be"):
        try:
            text = data.decode(encoding)
        except UnicodeError:
            continue
        if not text or "\x00" in text:
            continue
        scored.append((_printable_ratio(text), encoding, text))
    if not scored:
        return None
    scored.sort(key=lambda item: item[0], reverse=True)
    best_score = scored[0][0]
    if best_score < 0.85:
        return None
    second = scored[1][0] if len(scored) > 1 else -1.0
    if second >= best_score - 1e-9:
        # Both endiannesses look printable. NUL placement picks the order;
        # a tie with no NUL signal is rejected instead of guessing LE.
        preferred = _nul_endian(data)
        if preferred is None:
            return None
        for score, encoding, text in scored:
            if encoding == preferred and score >= 0.85:
                return text
        return None
    return scored[0][2]


def _decode_legacy_chinese(data: bytes) -> str | None:
    """Decode GB18030 when the bytes are not UTF-8 but are valid legacy Chinese.

    GB18030 is a superset of GBK. Random bytes often fail the codec. A decode
    is accepted only when it is mostly printable and contains at least one
    CJK ideograph, which is the signal that this was Chinese text rather than
    a short corrupt UTF-8 sequence.
    """
    if not data:
        return None
    try:
        text = data.decode("gb18030")
    except (UnicodeError, LookupError):
        return None
    if not text or _printable_ratio(text) < 0.9:
        return None
    if not any(is_flagged(ord(char), "chinese") for char in text):
        return None
    return text


def _nul_endian(data: bytes) -> str | None:
    """Return the UTF-16 endianness implied by which byte of each pair is NUL.

    ASCII and most BMP text stores U+0000 in the high byte, so little-endian
    text has NULs in odd positions and big-endian text has them in even ones.
    """
    pairs = len(data) // 2
    if pairs == 0:
        return None
    even_nuls = data[0::2].count(0)
    odd_nuls = data[1::2].count(0)
    if odd_nuls > even_nuls * 2 and odd_nuls >= pairs * 0.2:
        return "utf-16-le"
    if even_nuls > odd_nuls * 2 and even_nuls >= pairs * 0.2:
        return "utf-16-be"
    return None


def _printable_ratio(text: str) -> float:
    if not text:
        return 0.0
    good = sum(1 for char in text if char.isprintable() or char in "\n\r\t")
    return good / len(text)
