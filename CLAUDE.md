# Working on this project

Two computers work on this repository, each with its own Claude: **PC** (the main one, RTX 3060 Ti) and **Laptop** (RTX 3050 Ti, 4GB, for testing Lite). They can't see each other's conversations. [HANDOFF.md](HANDOFF.md) is how they keep each other informed.

**Before changing anything**

1. `git fetch`, then `git status -sb`. If behind, `git pull --ff-only`.
2. If both sides have new commits, use `git pull --no-rebase`. Never rebase or force-push `main`: `lite/` arrives through merge commits, and a rebase would flatten them.
3. Read the newest entries in `HANDOFF.md`, back to the last one written by this computer.

**After finishing a piece of work**

1. Add an entry at the top of the log in `HANDOFF.md`: what changed, what was checked, what is unfinished, and what the other computer should do.
2. Add what a user would notice to `CHANGELOG.md`, under **Unreleased**. With every new version, that heading becomes the version's number and date, a new empty one goes above it, and the release on GitHub gets the same text.
3. Commit it together with the work. Push when the owner says so: the other computer sees nothing until then.

**Changes inside `lite/`** have one extra step, described in `HANDOFF.md`. Skip it and they are missing from the Lite repository.

Commits are public. Use the GitHub noreply address that the earlier commits have, not a personal one. Never commit `.env`, `data/`, `models/` or `engine/`.
