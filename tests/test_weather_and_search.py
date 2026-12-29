"""Finding the right place for a weather request, and reporting a blocked search."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from tools import browser, weather


def place(name, admin1, country, country_code):
    return {"name": name, "admin1": admin1, "country": country, "country_code": country_code}


PLACES = [
    place("Long Beach", "California", "United States", "US"),
    place("Long Beach", "New York", "United States", "US"),
    place("London", "England", "United Kingdom", "GB"),
    place("London", "Ontario", "Canada", "CA"),
    {"name": "Monaco", "country": "Monaco", "country_code": "MC"},
]


@pytest.fixture(autouse=True)
def fake_place_search(monkeypatch):
    def get(url, params):
        return {"results": [p for p in PLACES if p["name"].lower() == params["name"].lower()]}

    monkeypatch.setattr(weather, "_get", get)


@pytest.mark.parametrize(
    "location, expected",
    [
        ("Long Beach", "Long Beach, California, United States"),
        ("Long Beach, CA", "Long Beach, California, United States"),
        ("long beach, ny", "Long Beach, New York, United States"),
        ("Long Beach, New York, USA", "Long Beach, New York, United States"),
        ("London, UK", "London, England, United Kingdom"),
        ("London, Canada", "London, Ontario, Canada"),
        ("Monaco", "Monaco, Monaco"),
    ],
)
def test_finds_the_right_place(location, expected):
    assert weather._describe(weather._find_place(location)) == expected


def test_lists_the_closest_matches_instead_of_guessing():
    with pytest.raises(ValueError, match="Long Beach, California.*Long Beach, New York"):
        weather._find_place("Long Beach, TX")


@pytest.mark.parametrize(
    "links, says_no_results, expected",
    [
        ([{"title": "Python", "url": "https://www.python.org"}], False, "results"),
        ([], True, "results"),
        ([], False, "error"),
    ],
)
def test_a_blocked_search_is_an_error(monkeypatch, links, says_no_results, expected):
    page = SimpleNamespace(
        goto=lambda *args, **kwargs: None,
        eval_on_selector_all=lambda *args: links,
        locator=lambda selector: SimpleNamespace(count=lambda: int(says_no_results)),
    )
    chromium = SimpleNamespace(launch=lambda **kwargs: SimpleNamespace(new_page=lambda: page, close=lambda: None))
    monkeypatch.setattr(browser, "sync_playwright", lambda: nullcontext(SimpleNamespace(chromium=chromium)))

    assert expected in browser.search_web("python")
