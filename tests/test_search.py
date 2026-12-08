import pytest

from leftonread.core.search import (
    SearchError,
    SearchOptions,
    compile_replacement,
    compile_search,
    find_all,
    replace_spans,
    snippet,
)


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


def test_plain_replacement_is_literal():
    options = SearchOptions("tea")
    repl = compile_replacement(options, r"co\1ffee")
    assert replace_spans("tea, Tea", compile_search(options), repl) == (r"co\1ffee, co\1ffee", 2)


def test_regex_replacement_expands_groups():
    options = SearchOptions(r"(\w+)@(?P<host>\w+)", regex=True)
    repl = compile_replacement(options, r"\g<host>:\1")
    assert replace_spans("a@b and c@d", compile_search(options), repl) == ("b:a and d:c", 2)

    bad = compile_replacement(options, r"\3")
    with pytest.raises(SearchError, match="Invalid replacement"):
        replace_spans("a@b", compile_search(options), bad)


def test_replace_spans_skips_and_ignores_empty_matches():
    options = SearchOptions("x*", regex=True)
    pattern = compile_search(options)
    repl = compile_replacement(options, "-")
    assert replace_spans("axxbx", pattern, repl) == ("a-b-", 2)
    assert replace_spans("axxbx", pattern, repl, skip=[(1, 3)]) == ("axxb-", 1)
    assert replace_spans("abc", pattern, repl) == ("abc", 0)
