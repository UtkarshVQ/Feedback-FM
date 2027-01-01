"""The app itself. Started again with --radio, the same program is the station, without a window."""

import json
import os
import re
import sys
import threading
import webbrowser
from pathlib import Path


def main() -> None:
    if getattr(sys, "frozen", False):
        import multiprocessing
        multiprocessing.freeze_support()
    from desktop import SLUG
    os.environ.setdefault("FEEDBACK_HOME", str(Path(os.environ["LOCALAPPDATA"]) / SLUG))
    from app.places import DATA  # only now: it looks at that
    DATA.mkdir(parents=True, exist_ok=True)
    radio, bot = "--radio" in sys.argv, "--bot" in sys.argv
    if sys.stdout is None or getattr(sys, "frozen", False):  # a windowed program has nowhere to print to
        sys.stdout = sys.stderr = open(DATA / ("radio.log" if radio else "discord.log" if bot else "app.log"), "w", encoding="utf-8", buffering=1)
    if radio:
        _radio(sys.argv[sys.argv.index("--radio") + 1:])
    elif bot:
        from desktop.bot import run
        run(sys.argv[sys.argv.index("--bot") + 1:])
    else:
        try:
            _window(next((a for a in sys.argv[1:] if not a.startswith("--")), ""))
        except Exception:
            import ctypes
            import traceback
            traceback.print_exc()
            ctypes.windll.user32.MessageBoxW(None, f"The app couldn't open.\n\nThe reason is in {DATA / 'app.log'}. If Microsoft's WebView2 is missing, get it from https://go.microsoft.com/fwlink/p/?LinkId=2124703", "Feedback FM", 0x10)
            raise


def _radio(args: list[str]) -> None:
    from app import launch
    from desktop.windows import when_told
    stop = threading.Event()
    when_told(args[2], int(args[3]), stop)
    launch.run(int(args[0]), int(args[1]), mock="--mock" in args, stop=stop)


class Window:
    def __init__(self):
        self.window = None

    def forward(self) -> None:
        self.window.restore()
        self.window.on_top = True
        self.window.on_top = False

    def show(self, address: str) -> None:
        self.window.load_url(address)

    def folder(self) -> str:
        import webview
        chosen = self.window.create_file_dialog(webview.FileDialog.FOLDER)
        return chosen[0] if chosen else ""


def _only_the_web(opens):
    """A page in the window can ask for a new one, which goes to the browser. Windows would open anything that looks like an address."""
    return lambda address, *a, **kw: str(address).startswith(("https://", "http://")) and opens(address, *a, **kw)


def may_use(address: str, what: str) -> bool:
    """Whether a page may have the microphone and such. Only our own: a friend's station is shown in this window too, and anybody can send a link."""
    return bool(re.match(r"http://127\.0\.0\.1(:\d+)?/", address)) and what == "Microphone" or what == "Autoplay"


def _ask_us_first() -> None:
    """Have the window ask may_use() instead of leaving it to the browser inside."""
    from webview.platforms.edgechromium import EdgeChrome
    theirs = EdgeChrome.on_webview_ready

    def ready(self, sender, args):
        if args.IsSuccess:
            from Microsoft.Web.WebView2.Core import CoreWebView2PermissionState as Answer

            def asked(_, request):
                request.State = Answer.Allow if may_use(str(request.Uri), str(request.PermissionKind)) else Answer.Deny
            sender.CoreWebView2.PermissionRequested += asked
        theirs(self, sender, args)
    EdgeChrome.on_webview_ready = ready


def _window(link: str) -> None:
    import httpx
    import uvicorn

    from app import product
    from app.places import HOME
    from desktop import SLUG, settings, windows
    from desktop.bot import DiscordBot
    from desktop.desk import Radio, free_port, make_desk
    from desktop.links import station
    from desktop.setup import Setup
    running = HOME / "running.json"
    if not windows.only_copy(SLUG):
        try:
            windows.let_come_forward()
            port = json.loads(running.read_text(encoding="utf-8"))["port"]
            httpx.post(f"http://127.0.0.1:{port}/api/open", json={"link": link[:300]}, timeout=10)
        except (OSError, ValueError, KeyError, httpx.HTTPError) as e:
            print(f"The other copy doesn't answer: {e}")
        return

    if getattr(sys, "frozen", False):
        windows.answer_links(sys.executable)
    import webview
    port, ours, setup, radio, bot = free_port(product.APP_PORTS["desk"]), Window(), Setup(), Radio(), DiscordBot()
    server = uvicorn.Server(uvicorn.Config(make_desk(port, setup, radio, ours, bot), host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    running.write_text(json.dumps({"port": port}), encoding="utf-8")

    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = "--autoplay-policy=no-user-gesture-required"
    webbrowser.open = _only_the_web(webbrowser.open)
    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["ALLOW_FILE_URLS"] = False
    if debug := os.getenv("FEEDBACK_DEBUG_PORT"):  # for tests, which look at the window through it
        webview.settings["REMOTE_DEBUGGING_PORT"] = int(debug)
    _ask_us_first()
    was, address = settings.window(), station(link)
    screens = webview.screens
    if was and not any(s.x - 50 <= was["x"] <= s.x + s.width - 200 and s.y - 50 <= was["y"] <= s.y + s.height - 100 for s in screens):
        was = {"width": was["width"], "height": was["height"]}  # that screen isn't there any more
    size = {"width": min(1440, screens[0].width - 40), "height": min(900, screens[0].height - 80), **was}
    window = ours.window = webview.create_window(product.NAME, f"http://127.0.0.1:{port}/" + (f"#join={address.removeprefix('https://')}" if address else ""),
                                                 min_size=(420, 640), background_color="#0b0913", text_select=True, **size)

    def closing():
        if people := radio.audience():
            listeners = "1 person is" if people == 1 else f"{people} people are"
            if not window.create_confirmation_dialog(product.NAME, f"{listeners} listening along. Closing the app takes you off the air."):
                return False
        settings.keep_window(x=window.x, y=window.y, width=window.width, height=window.height)
        window.hide()
        return True
    window.events.closing += closing
    webview.start(private_mode=False, storage_path=str(HOME / "browser"), icon=str(Path(__file__).resolve().parent / "icon.ico"))
    setup.pause()
    bot.stop()
    radio.stop()
    server.should_exit = True
    running.unlink(missing_ok=True)
