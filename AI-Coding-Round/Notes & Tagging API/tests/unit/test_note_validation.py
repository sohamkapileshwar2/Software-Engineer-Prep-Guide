import pytest

from app.domain.validation import validate_id, validate_note, validate_tags


def test_note_is_trimmed_and_limited_to_500_characters() -> None:
    """T3.1"""
    trimmed, errors = validate_note("  " + "a" * 500 + " \n")
    assert (trimmed, errors) == ("a" * 500, [])

    _, errors = validate_note("a" * 501)
    assert [error.field for error in errors] == ["note"]


def test_whitespace_only_note_or_tag_is_rejected() -> None:
    """T3.2"""
    _, note_errors = validate_note(" \n\t ")
    _, tag_errors = validate_tags(["ok", " \t "])

    assert [error.field for error in note_errors] == ["note"]
    assert [error.field for error in tag_errors] == ["tags[1]"]


def test_control_characters_are_rejected_except_newline_and_tab() -> None:
    """T3.3"""
    for text in ["a\x00b", "a\x07b", "a\rb", "a\x7fb"]:
        _, errors = validate_note(text)
        assert [error.field for error in errors] == ["note"], repr(text)

    assert validate_note("a\nb\tc") == ("a\nb\tc", [])


def test_empty_non_digit_and_out_of_range_ids_are_rejected() -> None:
    """T3.7"""
    largest = "9223372036854775807"

    for value in ["", "abc", "-1", "1.5", " 1", "²", "9223372036854775808"]:
        errors = validate_id("customer_id", value)
        assert [error.field for error in errors] == ["customer_id"], repr(value)

    assert validate_id("customer_id", largest) == []
