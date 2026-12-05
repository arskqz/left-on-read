import pytest

from leftonread.core.search import SearchError, SearchOptions, compile_search, find_all, snippet


def spans(text, haystack, **kw):
    return find_all(compile_search(SearchOptions(text, **kw)), haystack)


def test_plain_is_case_insensitive_substring():
    assert spans("night", "Night, nightly NIGHT") == [(0, 5), (7, 12), (15, 20)]
    assert spans("a.b", "a.b axb") == [(0, 3)]  # not a regex


def test_case_sensitive():
    assert spans("Night", "Night night", case_sensitive=True) == [(0, 5)]


def test_whole_word():
    assert spans("night", "night nightly tonight night.", whole_word=True) == [(0, 5), (22, 27)]
    # Non-word edges still work (\b would fail here).
    assert spans("C++", "C++ and C++11", whole_word=True) == [(0, 3)]


def test_regex_and_errors():
    assert spans(r"t\w+ght", "tonight", regex=True) == [(0, 7)]
    assert spans(r"a*", "bbb", regex=True) == []  # empty matches are skipped
    with pytest.raises(SearchError) as err:
        compile_search(SearchOptions("(", regex=True))
    assert err.value.position == 0 and "Invalid regex" in str(err.value)
    with pytest.raises(SearchError):
        compile_search(SearchOptions(""))


def test_snippet():
    text = "Good morning! The kettle is on."
    assert snippet(text, 18, 24) == ("Good morning! The ", "kettle", " is on.")
    long = "a " * 100 + "HIT" + " b" * 100
    before, hit, after = snippet(long, 200, 203, width=10)
    assert before.startswith("…") and len(before) <= 11 and before.endswith(" ")
    assert hit == "HIT" and after.endswith("…") and after.startswith(" ")
    assert snippet("one\n\ntwo  three", 5, 8) == ("one ", "two", " three")
