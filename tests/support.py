"""Shared helpers. Kept free of non-ASCII literals."""


def chars(*codepoints: int) -> str:
    """Build a string from code points so test sources stay ASCII."""
    return "".join(chr(codepoint) for codepoint in codepoints)
