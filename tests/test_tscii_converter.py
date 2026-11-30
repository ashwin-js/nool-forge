"""Tests for standard TSCII 1.7 and hybrid PDF-TSCII detection and Unicode conversion."""

from noolforge.tscii_converter import (
    convert_hybrid_pdf_tscii,
    convert_standard_tscii,
    detect_tscii_kind,
    is_hybrid_pdf_tscii,
    is_standard_tscii,
)


def test_standard_tscii_17_detection_and_conversion():
    # Standard TSCII 1.7 text: "திருக்குறள் கொ கோ கௌ"
    raw = "\xbe\xa2\xd5\xec\xcc\xc8\xfb \xa6\xb8\xa1 \xa7\xb8\xa1 \xa6\xb8\xaa"
    assert is_standard_tscii(raw) is True
    assert detect_tscii_kind(raw) == "standard_tscii"
    assert convert_standard_tscii(raw) == "திருக்குறள் கொ கோ கௌ"

    # Also handles cp1252-decoded Grantha (0x83 -> 'ƒ' = ஜ)
    grantha = "\xa6\x83\xc2\xb8\xa1\xbe\xf3\xbe\xfd"
    assert convert_standard_tscii(grantha).startswith("ஜெ")


def test_hybrid_pdf_tscii_detection_and_conversion_preserves_english():
    sample = (
        "(in tamil script, TSCII format) ெஜயகாUதனிV ச\x96\x84கைதக] - ெதாeW{ - 2\n"
        "Project Madurai is an open initiative.\n"
        "அUத அOjMfடTத\x95\\ \x8ep கRnMெகாSp\n"
        "o enMக 'நாbடா' பSண"
    )
    assert is_hybrid_pdf_tscii(sample) is True
    assert detect_tscii_kind(sample) == "hybrid_pdf_tscii"

    converted = convert_hybrid_pdf_tscii(sample)
    assert "(in tamil script, TSCII format) ஜெயகாந்தனின் சிறுகதைகள் - தொகுப்பு - 2" in converted
    assert "Project Madurai is an open initiative." in converted
    assert "அந்த அச்சுக்கூடத்தில் வீடு கட்டிக்கொண்டு" in converted
    assert "டீ குடிக்க 'நாஸ்டா' பண்ண" in converted
    assert not any(0x7F <= ord(c) <= 0x9F for c in converted)

    # Standalone \x95 bullet stays bullet (never becomes combining 'ி'), and ெவௗி -> வெளி
    edge = "அத்தியாயம்\n\x95\nெவ\u0BD7ிய\x95\\ ெந\u0BD7ிUதt ெச\u0BD7பாMக\x95யவத\x95"
    edge_conv = convert_hybrid_pdf_tscii(edge)
    assert "\n•\n" in edge_conv
    assert "வெளியில்" in edge_conv
    assert "நெளிந்தது" in edge_conv
    assert "சௌபாக்கியவதி" in edge_conv


def test_plain_unicode_and_english_are_not_flagged_as_tscii():
    assert detect_tscii_kind("தமிழ் இலக்கியம் மிக அழகாக உள்ளது.") is None
    assert detect_tscii_kind("All rights reserved by Project Madurai 2003.") is None
