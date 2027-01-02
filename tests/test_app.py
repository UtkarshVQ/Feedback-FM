"""The app around the radio: links, settings, downloads, and its first page."""
import hashlib
import http.server
import re
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import downloads
from app.downloads import Downloads, Trouble
from desktop import desk, settings
from desktop.links import station


def test_only_links_to_stations_get_through():
    good = "https://blue-cat-radio.trycloudflare.com"
    for link in ("feedbackfm://join/blue-cat-radio", "feedbackfm://join/blue-cat-radio/", "FEEDBACKFM://join/Blue-Cat-Radio", good, good + "/", good + "/#app", "  blue-cat-radio.trycloudflare.com ", good + "/?x=1"):
        assert station(link) == good, link
    for link in ("", "https://example.com", "https://example.com/#blue-cat.trycloudflare.com", "https://blue-cat.trycloudflare.com.evil.com", "https://evil.com/blue-cat.trycloudflare.com", "feedbackfm://join/evil.com", "http://127.0.0.1:8000",
                 "javascript:alert(1)", "file:///C:/Windows", "feedbackfm://join/../../x", "https://user@blue-cat.trycloudflare.com", "https://api.trycloudflare.com", "feedbackfm://join/a-b\nhttps://evil.com", "feedbackfm://run/calc", "blue-cat.trycloudflare.com:99", "a-" + "b" * 99):
        assert station(link) is None, link


def test_settings_change_one_line_and_leave_the_rest(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    monkeypatch.setattr(settings, "SETTINGS", env)
    settings.write("GEMINI_API_KEY", "AQ.one_two-3")
    assert settings.read("GEMINI_API_KEY") == "AQ.one_two-3"
    env.write_text("# mine\nRJ=both\nGEMINI_API_KEY=old # my key\n", encoding="utf-8")
    assert settings.read("GEMINI_API_KEY") == "old"
    settings.write("LIVE", "off")
    settings.write("GEMINI_API_KEY", "new")
    assert env.read_text(encoding="utf-8").splitlines() == ["# mine", "RJ=both", "LIVE=off", "GEMINI_API_KEY=new"]
    settings.write("LIVE", "")
    assert settings.read("LIVE") == "" and "RJ=both" in env.read_text(encoding="utf-8")
    for name, value in (("RJ", "x"), ("LIVE", "off\nRJ=luna"), ("GEMINI_API_KEY", "a b")):
        with pytest.raises(ValueError):
            settings.write(name, value)


class Shop(http.server.BaseHTTPRequestHandler):
    thing, cut, asked = bytes(range(256)) * 4000, 0, []

    def do_GET(self):
        at = int((re.findall(r"\d+", self.headers.get("Range", "")) or [0])[0])
        Shop.asked.append(at)
        rest = self.thing[at:]
        self.send_response(206 if at else 200)
        self.send_header("Content-Length", str(len(rest)))
        self.end_headers()
        self.wfile.write(rest[: self.cut or None] if len(Shop.asked) == 1 and self.cut else rest)

    def log_message(self, *a):
        pass


@pytest.fixture
def shop(monkeypatch):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Shop)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(downloads, "PIECE", 1000)
    monkeypatch.setattr(Downloads, "_wait", lambda self, again: None)
    Shop.asked, Shop.cut = [], 0
    yield lambda sha=None: {"path": "models/thing.bin", "url": f"http://127.0.0.1:{server.server_port}/x", "size": len(Shop.thing), "sha256": sha or hashlib.sha256(Shop.thing).hexdigest()}
    server.shutdown()


def test_a_download_goes_on_where_it_stopped(tmp_path, shop):
    Shop.cut = 300_000
    d = Downloads([shop()], tmp_path)
    assert d.missing() and d.progress()["done"] == 0
    d.run()
    assert not d.missing() and (tmp_path / "models/thing.bin").read_bytes() == Shop.thing and not list(tmp_path.rglob("*.part"))
    assert len(Shop.asked) == 2 and Shop.asked[1] == 300_000
    assert d.progress()["done"] == d.total


def test_a_file_that_is_not_the_right_one_is_never_kept(tmp_path, shop):
    with pytest.raises(Trouble, match="isn't the file"):
        Downloads([shop("0" * 64)], tmp_path).run()
    assert not [f for f in tmp_path.rglob("*") if f.is_file()]


def test_files_from_another_copy_are_used_if_they_are_the_same(tmp_path, shop):
    theirs, mine = tmp_path / "theirs", tmp_path / "mine"
    (theirs / "models").mkdir(parents=True)
    (theirs / "models/thing.bin").write_bytes(Shop.thing[:-1] + b"x")
    d = Downloads([shop()], mine)
    assert d.bring(theirs) == 0 and d.missing()
    (theirs / "models/thing.bin").write_bytes(Shop.thing)
    assert d.bring(theirs) == 1 and not d.missing()


def test_every_download_is_pinned():
    for f in downloads.pinned():
        assert f["url"].startswith("https://") and re.fullmatch(r"[0-9a-f]{64}", f["sha256"]) and f["size"] > 0 and ".." not in f["path"], f["path"]


class Window:
    chosen, shown, came = "", "", 0

    def folder(self):
        return self.chosen

    def show(self, address):
        self.shown = address

    def forward(self):
        self.came += 1


@pytest.fixture
def first_page(tmp_path, monkeypatch):
    monkeypatch.setattr(desk, "graphics_card", lambda: ("Test card", 8192))
    monkeypatch.setattr(desk, "HOME", tmp_path)
    monkeypatch.setattr(desk, "DATA", tmp_path / "data")
    monkeypatch.setattr(settings, "SETTINGS", tmp_path / ".env")
    window, setup, radio = Window(), desk.Setup(), desk.Radio()
    setup.files.home = tmp_path
    with TestClient(desk.make_desk(1234, setup, radio, window), base_url="http://127.0.0.1:1234") as client:
        yield client, window, radio, tmp_path


def test_the_first_page_tells_what_is_needed_and_never_the_key(first_page):
    client, *_ = first_page
    settings.write("GEMINI_API_KEY", "a-very-secret-key")
    status = client.get("/api/status")
    assert status.json()["key"] is True and "secret" not in status.text
    assert not status.json()["setup"]["complete"] and status.json()["radio"]["state"] == "off"
    page = client.get("/")
    assert "<!--" not in page.text and "Join a friend" in page.text and "default-src 'self'" in page.headers["content-security-policy"]


def test_the_first_page_opens_over_our_own_stations_and_nobody_elses(first_page):
    client, _, radio, _ = first_page
    ancestors = lambda path: client.get(path).headers["content-security-policy"].split("frame-ancestors ")[1].split(";")[0].split()  # noqa: E731
    assert ancestors("/") == ["'self'"]
    radio.url = "http://127.0.0.1:47611"
    assert ancestors("/?from=mine") == ["'self'", "http://127.0.0.1:47611"]
    assert ancestors(desk.TUNER) == ancestors("/home.js") == ["'none'"]


def test_other_websites_cannot_use_it(first_page):
    client, window, *_ = first_page
    for origin in ("https://blue-cat.trycloudflare.com", "http://127.0.0.1:8000", "null"):
        for path in ("start", "stop", "key", "open", "bring", "look", "setup"):
            assert client.post(f"/api/{path}", json={}, headers={"Origin": origin}).status_code == 403
    assert client.get("/api/status", headers={"Host": "evil.com"}).status_code == 400
    assert not window.came


def test_a_link_from_outside_is_shown_only_if_it_is_a_station(first_page):
    client, window, *_ = first_page
    client.post("/api/open", json={"link": "https://evil.com"})
    assert window.came == 1 and not window.shown
    client.post("/api/open", json={"link": "feedbackfm://join/blue-cat"})
    assert window.shown == "http://127.0.0.1:1234/#join=blue-cat.trycloudflare.com"


def test_bringing_things_over_leaves_what_is_there(first_page):
    client, window, _, home = first_page
    old = home / "old"
    for path, text in (("app/station.py", ""), ("data/saved/song.mp3", "theirs"), ("data/saved/both.mp3", "theirs"), ("data/taste.json", "theirs"), ("data/stations.json", "theirs"), ("data/songs/old.wav", "x"), (".env", "GEMINI_API_KEY=their-key # mine\n")):
        (old / path).parent.mkdir(parents=True, exist_ok=True)
        (old / path).write_text(text)
    window.chosen = str(home / "data")
    assert client.post("/api/bring").status_code == 422
    window.chosen = str(old)
    (home / "data/saved").mkdir(parents=True)
    (home / "data/saved/both.mp3").write_text("mine")
    (home / "data/taste.json").write_text("mine")
    assert client.post("/api/bring").status_code == 200
    read = lambda p: (home / "data" / p).read_text()  # noqa: E731
    assert (read("saved/song.mp3"), read("saved/both.mp3"), read("taste.json"), read("stations.json")) == ("theirs", "mine", "mine", "theirs")
    assert not (home / "data/songs").exists() and settings.read("GEMINI_API_KEY") == "their-key"


def test_nothing_with_a_licence_we_cannot_ship_is_needed():
    lock = (Path(__file__).resolve().parent.parent / "uv.lock").read_text(encoding="utf-8")
    assert not re.search(r'name = "(pedalboard|phonemizer|espeakng-loader|kokoro-onnx)"', lock)


def test_only_our_own_radio_gets_the_microphone():
    from desktop.app import may_use
    assert may_use("http://127.0.0.1:47611/", "Microphone")
    for other in ("https://some-station-name.trycloudflare.com/", "http://127.0.0.1.evil.example/", "http://localhost:47611/", "https://127.0.0.1@evil.example/"):
        assert not may_use(other, "Microphone")
    assert not may_use("http://127.0.0.1:47611/", "Camera")


def test_the_instrument_listener_is_where_the_app_put_it(monkeypatch, tmp_path):
    """Next to the program it would be downloaded a second time."""
    from app import product
    if product.MUSIC == "engine":
        return
    seen = {}
    monkeypatch.setattr(product, "HOME", tmp_path)
    monkeypatch.setattr(product, "DATA", tmp_path)
    monkeypatch.setattr(product, "music_python", lambda: tmp_path)
    monkeypatch.setattr(product.subprocess, "Popen", lambda *a, **kw: seen.update(kw["env"]))
    product.start_music(1)
    assert seen["LISTENER_HOME"] == str(tmp_path / "models" / "listener")


def test_the_listeners_page_can_fetch_everything_it_asks_for():
    import re

    from app.broadcast import FILES
    from app.places import WEB
    page = (WEB / "listen.html").read_text(encoding="utf-8")
    asked = set(re.findall(r'(?:src|href)="([\w./-]+\.(?:js|css))"', page))
    for script in [WEB / n for n in FILES if n.endswith(".js")]:
        asked |= set(re.findall(r'(?:from|import) "\./([\w-]+\.js)"', script.read_text(encoding="utf-8")))
    assert "entrance.js" in asked and asked <= set(FILES)


TOKEN = "M" * 24 + ".abcdef." + "x" * 38


class Answer:
    status_code = 200


@pytest.fixture
def discord_says(monkeypatch):
    import desktop.bot as bot
    answer, asked = Answer(), []
    monkeypatch.setattr(bot.httpx, "get", lambda url, **kw: asked.append((url, kw["headers"])) or answer)
    monkeypatch.setattr(bot.DiscordBot, "start", lambda self, desk: asked.append("start"))
    return answer, asked


def test_only_a_token_that_works_is_kept_and_it_is_never_shown(first_page, discord_says):
    client, _, _, home = first_page
    answer, asked = discord_says
    for wrong in ("", "hello", "a.b.c", TOKEN + "\nX", TOKEN + " x"):
        assert client.post("/api/discord/token", json={"token": wrong}).status_code == 422
    assert not asked
    answer.status_code = 401
    assert "doesn't accept" in client.post("/api/discord/token", json={"token": TOKEN}).json()["detail"]
    assert not client.get("/api/discord").json()["token"] and "start" not in asked
    answer.status_code = 200
    assert client.post("/api/discord/token", json={"token": f" {TOKEN}\n"}).status_code == 200
    assert asked[-2:] == [("https://discord.com/api/v10/users/@me", {"Authorization": f"Bot {TOKEN}"}), "start"]
    shown = client.get("/api/discord")
    assert shown.json()["token"] is True and TOKEN not in shown.text and TOKEN not in client.get("/api/status").text
    assert (home / "data/discord.token").read_text() == TOKEN
    client.post("/api/discord/forget")
    assert not (home / "data/discord.token").exists()


def test_other_websites_cannot_touch_the_bot(first_page, discord_says):
    client, *_ = first_page
    for path in ("token", "forget", "start", "stop"):
        assert client.post(f"/api/discord/{path}", json={"token": TOKEN}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert not discord_says[1]


def test_the_bot_finds_the_station_only_while_it_is_live(first_page, monkeypatch):
    client, _, radio, _ = first_page
    assert client.get("/api/discord/station").json() == {"link": ""}
    radio.state = "on"
    monkeypatch.setattr(radio, "ask", lambda *a: {"broadcast": {"state": "live", "remote": "https://a-b.trycloudflare.com/#remote=xyz"}})
    assert client.get("/api/discord/station").json()["link"].endswith("#remote=xyz") and client.get("/api/discord").json()["live"] is True
    radio.state = "off"


def test_an_invitation_only_goes_to_discord(tmp_path):
    from desktop.bot import DiscordBot
    bot = DiscordBot(tmp_path)
    bot.state = "on"
    for link, good in (("https://discord.com/oauth2/authorize?client_id=1", True), ("https://evil.example/", False), ("file:///C:/Windows/System32/calc.exe", False)):
        (tmp_path / "discord.status").write_text(f'{{"link": "{link}"}}')
        assert bool(bot.invitation) is good


def test_the_bot_runs_as_a_program_of_its_own(tmp_path):
    """With a token Discord can't know. It says so, or that there is no internet, and ends."""
    import time

    from desktop.bot import DiscordBot
    bot = DiscordBot(tmp_path)
    (tmp_path / "discord.token").write_text(TOKEN)
    bot.start("http://127.0.0.1:1")
    assert bot.state == "starting"
    for _ in range(300):
        if bot.state == "off":
            break
        time.sleep(.1)
    assert bot.state == "off" and "Discord" in bot.trouble


def test_the_tuner_page_is_the_only_one_that_talks_to_stations(first_page):
    page = first_page[0] if isinstance(first_page, tuple) else first_page
    assert "trycloudflare" in page.get("/shared/tuner.html").headers["content-security-policy"]
    assert "trycloudflare" not in page.get("/").headers["content-security-policy"]


def test_the_list_of_stations_in_the_app(first_page, monkeypatch):
    from app import directory
    page, asked = first_page[0] if isinstance(first_page, tuple) else first_page, []
    good = {"id": "a" * 32, "name": "Night Bus", "address": "https://blue-cat.trycloudflare.com", "genres": ["jazz"]}

    async def ask(path, say=None, limit_s=15):
        asked.append((path, say))
        return {"stations": [good, {**good, "address": "https://evil.example"}, {**good, "address": "http://127.0.0.1:47611"}, "x"]}
    monkeypatch.setattr(directory, "_ask", ask)
    monkeypatch.setattr(settings, "read", lambda name: "")
    assert page.get("/api/explore").json() == {"stations": [good], "ai": False}
    assert page.post("/api/explore/find", json={"wish": "rainy"}).status_code == 409  # no key: the page looks by itself
    monkeypatch.setattr(settings, "read", lambda name: "key" * 9)
    from app.providers.gemini import Gemini

    async def answer(self, system, message, *a, **kw):
        assert "rainy" in message and "trycloudflare" not in message
        return {"numbers": [0, 7, 0, -1, True]}
    monkeypatch.setattr(Gemini, "_ask", answer)
    assert page.post("/api/explore/find", json={"wish": "rainy"}).json() == {"ids": ["a" * 32]}
    assert page.post("/api/explore/report", json={"id": "../x"}).status_code == 422
    assert page.post("/api/explore/report", json={"id": "a" * 32}).json() == {"ok": True} and asked[-1] == ("/api/report", {"id": "a" * 32})

    async def none(path, say=None, limit_s=15):
        raise directory.NoList(directory.AWAY)
    monkeypatch.setattr(directory, "_ask", none)
    assert page.get("/api/explore").status_code == 503


def test_the_website_has_everything_the_tuner_asks_for():
    """directory/deploy.py puts it together from a list, and a page with a missing part stays empty."""
    root = Path(__file__).resolve().parent.parent
    if not (root / "directory").exists():
        pytest.skip("the list is in the full radio's project")
    files = set(re.findall(r'"([\w./]+\.(?:js|css|woff2))"', (root / "directory" / "deploy.py").read_text(encoding="utf-8")))
    want, seen = ["tuner.html"], set()
    while want:
        name = want.pop()
        if name in seen:
            continue
        seen.add(name)
        text = (root / "web" / name).read_text(encoding="utf-8")
        want += re.findall(r'(?:from |import )"\./([\w.]+)"', text) + re.findall(r'(?:src|href)="([\w.]+\.(?:js|css))"', text)
    assert seen - {"tuner.html"} <= files and "fonts/anybody.woff2" in files
