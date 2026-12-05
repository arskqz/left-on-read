import pytest

from leftonread.core.tags import TagFilterError, parse_tag_filter, quote_tag


@pytest.mark.parametrize(
    "expr, tags, expected",
    [
        ("night", {"night"}, True),
        ("night", {"Night"}, True),  # case-insensitive
        ("NIGHT", {"night"}, True),
        ("night", {"day"}, False),
        ("night AND NOT fix-later", {"night"}, True),
        ("night AND NOT fix-later", {"night", "fix-later"}, False),
        ("night not fix-later", {"night"}, True),  # bare space = AND, keywords any case
        ("night fix-later", {"night"}, False),
        ("night OR day", {"day"}, True),
        ("night OR day", set(), False),
        ("NOT night", set(), True),
        ("NOT NOT night", {"night"}, True),
        ("a OR b AND c", {"a"}, True),  # AND binds tighter than OR
        ("(a OR b) AND c", {"a"}, False),
        ("(a OR b) AND c", {"b", "c"}, True),
        ('"calendar gag"', {"calendar gag"}, True),
        ('"and"', {"and"}, True),
        ("fix-later", {"fix-later"}, True),
    ],
)
def test_matches(expr, tags, expected):
    assert parse_tag_filter(expr).matches(tags) is expected


def test_names_are_collected():
    f = parse_tag_filter('Night AND NOT ("fix later" OR x)')
    assert f.names == {"night", "fix later", "x"}
    assert f.expression == 'Night AND NOT ("fix later" OR x)'


@pytest.mark.parametrize(
    "expr, position",
    [
        ("", 0),
        ("   ", 0),
        ("night AND", 9),
        ("(night", 6),
        ("night)", 5),
        ('"night', 0),
        ('""', 0),
        ("OR night", 0),
        ("NOT", 3),
    ],
)
def test_errors(expr, position):
    with pytest.raises(TagFilterError) as info:
        parse_tag_filter(expr)
    assert info.value.position == position


def test_quote_tag_round_trips():
    for name in ["night", "calendar gag", "and", "a(b"]:
        assert parse_tag_filter(quote_tag(name)).matches({name})
    assert quote_tag("night") == "night"
    assert quote_tag("calendar gag") == '"calendar gag"'
