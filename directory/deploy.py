"""Put the list of public stations online, on Cloudflare's free plan. Needs Node, and a free Cloudflare account.

    python directory/deploy.py            # sign in first, if asked: npx wrangler login
    python directory/deploy.py --local    # only on this computer, to try it: http://127.0.0.1:8787
"""
import re
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WEB, SITE, KEY = HERE.parent / "web", HERE / "site", HERE / "owner.key"
PAGE = ("tuner.js", "listen.js", "aside.js", "flow.js", "motion.js", "hall.js", "guest.js", "entrance.js", "tuner.css", "listen.css", "style.css", "player.js", "echo.js", "colours.js", "words.js", "wave.js", "volume.js", "media.js", "fonts/anybody.woff2")
WRANGLER = ["npx", "--yes", "wrangler@4"]


def site() -> None:
    """The website is the app's own page for it, with the owner's page next to it."""
    shutil.rmtree(SITE, ignore_errors=True)
    shutil.copytree(HERE / "pages", SITE)
    shutil.copy2(WEB / "tuner.html", SITE / "index.html")
    for name in PAGE:
        (SITE / name).parent.mkdir(exist_ok=True)
        shutil.copy2(WEB / name, SITE / name)


def wrangler(*args: str, say: str | None = None) -> str:
    done = subprocess.run([*WRANGLER, *args], cwd=HERE, input=say or "", stdout=subprocess.PIPE, text=True, encoding="utf-8", shell=sys.platform == "win32")
    print(done.stdout)
    if done.returncode:
        sys.exit("That didn't work. What went wrong is above.")
    return done.stdout


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    site()
    if not KEY.exists():
        KEY.write_text(secrets.token_urlsafe(32), encoding="ascii")  # never in the project: see .gitignore
    if "--local" in sys.argv:
        subprocess.run([*WRANGLER, "dev", "--port", "8787", "--ip", "127.0.0.1", "--var", f"OWNER_KEY:{KEY.read_text(encoding='ascii')}"], cwd=HERE, shell=sys.platform == "win32")
        sys.exit()
    found = re.search(r"https://[a-z0-9.-]+\.workers\.dev", wrangler("deploy"))
    wrangler("secret", "put", "OWNER_KEY", say=KEY.read_text(encoding="ascii"))
    if found:
        (HERE / "address.json").write_text(f'{{"address": "{found[0]}"}}\n', encoding="utf-8")
        print(f"The list is at {found[0]}\nIts owner's page is {found[0]}/owner, and the key for that is in {KEY}\nCommit and push address.json: the apps find the list through it.")
