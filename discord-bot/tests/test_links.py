import pytest

from bot.links import station


@pytest.mark.parametrize("link", ["https://blue-cat-sings.trycloudflare.com", " https://Blue-Cat-Sings.trycloudflare.com/ ", "<https://blue-cat-sings.trycloudflare.com/#app>", "feedbackfm://join/blue-cat-sings", "blue-cat-sings.trycloudflare.com"])
def test_a_stations_link(link):
    assert station(link) == "https://blue-cat-sings.trycloudflare.com"


@pytest.mark.parametrize("link", ["http://127.0.0.1:8000", "http://localhost", "https://example.com", "https://blue-cat.trycloudflare.com.evil.example", "https://evil.example/blue-cat.trycloudflare.com", "https://blue-cat.trycloudflare.com:8080",
                                  "https://me@blue-cat.trycloudflare.com", "https://blue-cat.trycloudflare.com/../x", "https://api.trycloudflare.com", "http://192.168.1.1", "file:///c:/x", "", "x" * 400])
def test_nothing_else(link, monkeypatch):
    monkeypatch.delenv("STATION_FOR_TESTS", raising=False)
    assert station(link) is None
