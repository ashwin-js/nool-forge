"""Tests for Tamil morphological word-wrap rejoining and text normalization."""

from collections import Counter

from noolforge.tamil_text import (
    join_wrapped_lines,
    normalize_tamil_text,
    should_join_without_space,
)


def test_should_join_combining_and_impossible_pulli():
    vocab = Counter({"வந்தார்": 3, "தங்கம்": 2, "வீடு": 4, "வாசல்": 4})

    # Rule 2: combining sign on right
    join, _, _ = should_join_without_space("வ", "ாழ்க்கை", vocab)
    assert join is True

    # Rule 3: impossible word-final pulli (ந்)
    join, _, _ = should_join_without_space("வந்", "தார்", vocab)
    assert join is True

    # Rule 3 fix: ங் followed by க
    join, _, _ = should_join_without_space("தங்", "கம்", vocab)
    assert join is True

    # English -ing transliteration before non-க word stays separate
    join, _, _ = should_join_without_space("ஷூட்டிங்", "நடந்தது", vocab)
    assert join is False

    # Independent corpus words never join
    join, _, _ = should_join_without_space("வீடு", "வாசல்", vocab)
    assert join is False

    # Punctuation prevents merge
    join, _, _ = should_join_without_space("சொன்னார்.", "நான்", vocab)
    assert join is False


def test_join_wrapped_lines_and_hyphen_rules():
    vocab = Counter({"குறிப்பிட்டிருந்தார்": 2, "தமிழ்": 5, "நூல்": 5})
    audit: list[tuple[str, str, str]] = []
    merged = join_wrapped_lines(
        ["அவர் குறிப்", "பிட்டிருந்தார். தமிழ்", "நூல் நன்று."],
        vocab,
        audit,
    )
    assert merged == "அவர் குறிப்பிட்டிருந்தார். தமிழ் நூல் நன்று."
    assert audit == [("குறிப்", "பிட்டிருந்தார்.", "குறிப்பிட்டிருந்தார்.")]

    # Hyphenated Tamil line wrap strips hyphen; keep pair preserves hyphen
    audit2: list[tuple[str, str, str]] = []
    kept = join_wrapped_lines(
        ["வேல்ஸி-", "ராயல் திரையரங்கு"],
        vocab,
        audit2,
        hyphen_keep_pairs={("வேல்ஸி-", "ராயல்")},
    )
    assert kept == "வேல்ஸி-ராயல் திரையரங்கு"


def test_normalize_tamil_text():
    # Decomposed NFD-like / zero-width + punctuation spacing + Latin-Tamil verb
    raw = "வணக்கம்\u200b ,தமிழ்.. ‘‘நன்று’’ installபண்ணவும் ☐"
    cleaned = normalize_tamil_text(raw)
    assert cleaned == "வணக்கம், தமிழ்... “நன்று” install பண்ணவும்"
