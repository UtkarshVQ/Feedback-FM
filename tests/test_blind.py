"""The blind test keeps its secret until the end."""

import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.blind import routes


def test_answers_stay_hidden_until_every_pair_is_done(tmp_path):
    pairs = [{"id": f"p{i}", "kind": "tempo", "genre": "pop", "request": "slower", "asked": x} for i, x in enumerate("ab")]
    (tmp_path / "pairs.json").write_text(json.dumps([*pairs, {**pairs[0], "id": "unfinished"}]))
    for p in pairs:
        for x in "ab":
            (tmp_path / f"{p['id']}_{x}.flac").write_bytes(b"fLaC")
    app = FastAPI()
    app.include_router(routes(tmp_path))
    c = TestClient(app)
    first = c.get("/api/blind")
    assert [p["id"] for p in first.json()["pairs"]] == ["p0", "p1"] and "asked" not in first.text and first.json()["results"] is None
    assert c.get("/api/blind/p0/a").content == b"fLaC" and c.get("/api/blind/../pairs.json").status_code == 404 and c.get("/api/blind/p0/c").status_code == 422
    assert c.post("/api/blind", json={"id": "p0", "choice": "a"}).status_code == 200 and c.get("/api/blind").json()["results"] is None
    assert c.post("/api/blind", json={"id": "nope", "choice": "a"}).status_code == 404
    c.post("/api/blind", json={"id": "p1", "choice": "neither"})
    assert [(r["right"], r["picked"] == "neither") for r in c.get("/api/blind").json()["results"]] == [(True, False), (False, True)]
    c.post("/api/blind/again")
    assert c.get("/api/blind").json()["results"] is None
