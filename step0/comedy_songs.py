"""Comedy songs with the more vivid prompts, plus a test of why the first Leftovers sounded better.

    ..\\ACE-Step-1.5\\.venv\\Scripts\\python step0\\comedy_songs.py
"""
import sys

from radio_songs import make

OLD_WORDS = ("slow jam R&B comedy song, smooth soulful male vocal, warm electric piano, finger snaps, deep bass, "
             "overly serious and dramatic")
SONGS = [
    ("leftovers_first_words", "r&b", "Who Ate My Leftovers", 120, 113, OLD_WORDS),
    ("leftovers_new_words", "r&b", "Who Ate My Leftovers", 120, 113, None),
    ("leftovers_short", "r&b", "Who Ate My Leftovers", 75, 113, None),
    ("metal_one_screw", "metal", "One Screw Left", 150, 401, None),
    ("rap_unexpected_item", "chill rap", "Unexpected Item", 135, 402, None),
    ("dnb_pigeon", "drum and bass", "The Pigeon Knows", 135, 403, None),
    ("disco_gym", "disco", "Cancel My Membership", 135, 404, None),
    ("afrobeats_mute", "afrobeats", "You're on Mute", 120, 405, None),
    ("rock_reply_all", "rock", "Reply All", 120, 406, None),
]

# Length left to the lyrics, so the singing fills the song
FITTED = [
    ("rap_fitted", "chill rap", "Unexpected Item", None, 402, None),
    ("leftovers_fitted", "r&b", "Who Ate My Leftovers", None, 501, OLD_WORDS),
    ("afrobeats_fitted", "afrobeats", "You're on Mute", None, 405, None),
    ("edm_goose", "edm", "Promoted the Goose", None, 502, None),
    ("country_minutes", "country", "Five More Minutes", None, 503, None),
]

if __name__ == "__main__":
    if "fitted" in sys.argv:
        make("fitted", FITTED)
    else:
        make("comedy", SONGS)
