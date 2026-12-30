"""Everything between installing the app and the first song: the models, and in the full version ACE-Step with the Python it runs in."""

import threading

from app.downloads import Downloads, Stopped, Trouble
from app.places import HOME, ROOT

try:
    from .ace_step import AceStep as Last  # only the full version has it
except ImportError:
    Last = None


class Setup:
    def __init__(self):
        self.files = Downloads()
        self.last = Last(self.files.stop, self._say) if Last else None  # what's left to do after the downloads
        if self.last:
            self.files.files[:0] = Last.FILES
        self.state, self.trouble, self.words = "idle", "", ""  # idle or working

    def _say(self, words: str) -> None:
        self.words = words

    def _all_done(self) -> bool:
        return not self.last or self.last.done()

    def public(self) -> dict:
        p, here = self.files.progress(), not self.files.missing()
        return {"state": self.state, "trouble": self.trouble, "words": self.words, "complete": self.state == "idle" and here and self._all_done(), "last": here and not self._all_done(), **p}

    def start(self) -> None:
        if self.state == "idle":
            self.state, self.trouble = "working", ""
            threading.Thread(target=self._work, daemon=True).start()

    def pause(self) -> None:
        self.files.stop.set()
        if self.last:
            self.last.halt()

    def _work(self) -> None:
        try:
            self.words = "Downloading"
            if HOME != ROOT:
                self.files.bring(ROOT)  # some of them come with the app
            self.files.run()
            if not self._all_done():
                self.last.install()
        except Stopped:
            pass
        except Trouble as e:
            self.trouble = str(e) if str(e).endswith("?") else f"{e}."
        except Exception as e:
            self.trouble = f"Setting up stopped: {type(e).__name__}: {e}"
        finally:
            self.state, self.words = "idle", ""
