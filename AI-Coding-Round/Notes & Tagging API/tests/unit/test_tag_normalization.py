from app.domain.validation import validate_tags


def test_case_and_whitespace_variants_resolve_to_one_tag() -> None:
    """T3.4"""
    variants = ["Hello World", "  hello   world ", "HELLO\t\nWORLD"]

    assert validate_tags(variants) == (["hello world"], [])


def test_tag_is_limited_to_30_characters() -> None:
    """T3.5"""
    assert validate_tags(["a" * 30]) == (["a" * 30], [])

    _, errors = validate_tags(["a" * 31])
    assert [error.field for error in errors] == ["tags[0]"]


def test_zero_to_100_tags_are_accepted_and_101_rejected() -> None:
    """T3.6"""
    tags = [f"tag {number}" for number in range(101)]

    assert validate_tags([]) == ([], [])
    assert validate_tags(tags[:100]) == (tags[:100], [])

    _, errors = validate_tags(tags)
    assert [error.field for error in errors] == ["tags"]
