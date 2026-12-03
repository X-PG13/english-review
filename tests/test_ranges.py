"""Detection ranges for the chinese, cjk, and non-ascii modes."""

from english_review.ranges import (
    CHINESE_BLOCKS,
    CJK_EXTRA_BLOCKS,
    RangeSet,
    format_ranges,
    is_flagged,
)

# Punctuation called out by the checker contract, plus corner brackets and
# fullwidth / vertical forms that belong in the default set.
PUNCTUATION = (
    0x3001,  # ideographic comma
    0x3002,  # ideographic full stop
    0x300A,  # left double angle bracket
    0x300B,  # right double angle bracket
    0x300C,  # left corner bracket
    0x300D,  # right corner bracket
    0x3010,  # left lenticular bracket
    0x3011,  # right lenticular bracket
    0xFF01,  # fullwidth exclamation
    0xFF08,  # fullwidth left parenthesis
    0xFF09,  # fullwidth right parenthesis
    0xFF0C,  # fullwidth comma
    0xFF1A,  # fullwidth colon
    0xFF1B,  # fullwidth semicolon
    0xFF1F,  # fullwidth question mark
    0xFE10,  # vertical form
    0xFE30,  # compatibility form
    0x3000,  # ideographic space
)

# English typography and other scripts that the default mode must leave alone.
NOT_CHINESE = (
    0x2018,
    0x2019,
    0x201C,
    0x201D,
    0x2014,
    0x00E9,
    0xFF10,  # fullwidth digit
    0xFF21,  # fullwidth latin letter
    0x3042,  # hiragana
    0x30A2,  # katakana
    0xAC00,  # hangul syllable
    0x1100,  # hangul jamo
    0xFF66,  # halfwidth katakana
    0x1F600,  # emoji
    0x4DC0,  # yijing hexagram, between Extension A and the main block
)


def test_ascii_letters_and_digits_are_not_chinese() -> None:
    for codepoint in range(0x20, 0x7F):
        assert not is_flagged(codepoint, "chinese")
        assert not is_flagged(codepoint, "cjk")
        assert not is_flagged(codepoint, "non-ascii")


def test_punctuation_and_han_samples_are_chinese() -> None:
    samples = PUNCTUATION + (
        0x4E00,  # basic Han
        0x9FFF,  # end of the basic block
        0x3400,  # Extension A
        0x20000,  # Extension B
        0x2A700,  # Extension C
        0x2B740,  # Extension D
        0x2B820,  # Extension E
        0x2CEB0,  # Extension F
        0x2EBF0,  # Extension I
        0x30000,  # Extension G
        0x31350,  # Extension H
        0x323B0,  # Extension J
        0xF900,  # compatibility ideograph
        0x2F800,  # compatibility supplement
        0x2E80,  # radical
        0x2F00,  # kangxi radical
        0x31C0,  # stroke
        0x3105,  # bopomofo
    )
    for codepoint in samples:
        assert is_flagged(codepoint, "chinese"), hex(codepoint)
        assert is_flagged(codepoint, "cjk"), hex(codepoint)
        assert is_flagged(codepoint, "non-ascii"), hex(codepoint)


def test_default_mode_skips_english_quotes_kana_hangul_and_emoji() -> None:
    for codepoint in NOT_CHINESE:
        assert not is_flagged(codepoint, "chinese"), hex(codepoint)


def test_cjk_mode_adds_kana_and_hangul_only() -> None:
    for codepoint in (0x3042, 0x30A2, 0x31F0, 0xAC00, 0x1100, 0xFF66, 0xFFA1):
        assert is_flagged(codepoint, "cjk"), hex(codepoint)
        assert not is_flagged(codepoint, "chinese"), hex(codepoint)
    for codepoint in (0x201C, 0x2018, 0x00E9, 0x1F600, 0xFF10, 0x4DC0):
        assert not is_flagged(codepoint, "cjk"), hex(codepoint)


def test_non_ascii_mode_flags_every_non_ascii_character() -> None:
    for codepoint in NOT_CHINESE + PUNCTUATION + (0x80, 0xA0, 0x1F600):
        assert is_flagged(codepoint, "non-ascii")
    assert not is_flagged(0x7F, "non-ascii")


def test_block_endpoints_are_inclusive_and_gaps_are_not() -> None:
    covered = RangeSet(CHINESE_BLOCKS)
    for block in CHINESE_BLOCKS:
        assert is_flagged(block.start, "chinese")
        assert is_flagged(block.end, "chinese")
        if block.start > 0 and not covered.contains(block.start - 1):
            assert not is_flagged(block.start - 1, "chinese")
        if block.end < 0x10FFFF and not covered.contains(block.end + 1):
            assert not is_flagged(block.end + 1, "chinese")


def test_cjk_extra_blocks_are_outside_the_default_set() -> None:
    for block in CJK_EXTRA_BLOCKS:
        assert is_flagged(block.start, "cjk")
        assert is_flagged(block.end, "cjk")
        assert not is_flagged(block.start, "chinese")
        assert not is_flagged(block.end, "chinese")


def test_list_ranges_mentions_extension_j_and_curly_quotes() -> None:
    text = format_ranges()
    assert "Extension J" in text
    assert "U+323B0..U+3347F" in text
    assert "U+2018" in text
    assert "non-ascii" in text
