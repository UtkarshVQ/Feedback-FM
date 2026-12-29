"""Where things are. What comes with the radio is next to this code. What belongs to the listener is there too when it runs from
a copy of the project, and in a folder of its own (FEEDBACK_HOME) when it was installed as an app."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = Path(os.getenv("FEEDBACK_HOME", "").strip() or ROOT)
WEB, ASSETS = ROOT / "web", ROOT / "assets"
DATA, MODELS, SETTINGS = HOME / "data", HOME / "models", HOME / ".env"
