import io

import pytest

from chessai import game, uci
from chessai.web.app import create_app


@pytest.fixture
def client(tmp_path):
    return create_app(tmp_path / "test.db").test_client()


def test_pages_load(client):
    for url in ("/", "/static/app.js", "/static/style.css"):
        assert client.get(url).status_code == 200


def test_state_and_engine_reply(client):
    s = client.post("/api/state", json={"moves": ["e2e4"]}).get_json()
    assert s["turn"] == "black" and s["san"] == ["e4"] and len(s["legal"]) == 20
    r = client.post("/api/move", json={"moves": ["e2e4"], "level": 1}).get_json()
    assert r["moves"] == ["e2e4", r["played"]] and r["turn"] == "white" and len(r["san"]) == 2


def test_mini_variant(client):
    s = client.post("/api/state", json={"variant": "mini"}).get_json()
    assert s["width"] == 4 and s["legal"]


@pytest.mark.parametrize("url,payload", [
    ("/api/state", {"moves": ["e2e5"]}),
    ("/api/state", {"moves": "e2e4"}),
    ("/api/state", {"moves": [5]}),
    ("/api/state", {"fen": "nonsense"}),
    ("/api/state", {"fen": 12}),
    ("/api/state", {"variant": "bughouse"}),
    ("/api/state", {"variant": ["mini"]}),
    ("/api/state", [1, 2]),
    ("/api/move", {"level": 9}),
    ("/api/move", {"level": "3"}),
    ("/api/move", {"moves": ["f2f3", "e7e5", "g2g4", "d8h4"]}),
    ("/api/review", {"moves": ["e2e4"], "index": 5}),
    ("/api/games", {"human": "nobody"}),
])
def test_bad_input_gives_400(client, url, payload):
    r = client.post(url, json=payload)
    assert r.status_code == 400 and r.get_json()["error"]


def test_oversized_and_non_json_requests(client):
    assert client.post("/api/state", data="x" * 100_000, content_type="application/json").status_code in (400, 413)
    assert client.post("/api/state", data="moves=1").status_code == 400


def test_analyse_and_review(client):
    lines = client.post("/api/analyse", json={}).get_json()["lines"]
    assert len({line["move"] for line in lines}) == 3
    r = client.post("/api/review", json={"moves": ["f2f3", "e7e5", "g2g4", "d8h4"], "index": 3}).get_json()
    assert r["label"] == "best"


def test_save_list_load_delete(client):
    mate = ["f2f3", "e7e5", "g2g4", "d8h4"]
    saved = client.post("/api/games", json={"moves": mate, "human": "black", "level": 2})
    assert saved.status_code == 201 and "Qh4# 0-1" in saved.get_json()["pgn"]
    gid = saved.get_json()["id"]
    listing = client.get("/api/games").get_json()
    assert listing["games"][0]["result"] == "0-1"
    assert listing["stats"] == [{"level": 2, "wins": 1, "losses": 0, "draws": 0}]
    assert client.get(f"/api/games/{gid}").get_json()["moves"] == mate
    assert client.delete(f"/api/games/{gid}").status_code == 204
    assert client.get(f"/api/games/{gid}").status_code == 404
    assert client.get(f"/api/games/{10 ** 30}").status_code == 404


def test_pgn_with_black_to_move_first():
    fen = "4k3/8/8/8/8/8/4P3/4K3 b - - 0 7"
    _, sans = game.load(fen=fen, moves=["e8d7", "e2e4"])
    assert "7... Kd7 8. e4 *" in game.pgn("standard", fen, sans)


def test_uci_session():
    out = io.StringIO()
    uci.main(io.StringIO("uci\nisready\nposition startpos moves e2e4\ngo depth 2\n"
                         "position fen bad\nposition startpos\ngo infinite\nstop\nquit\n"), out)
    text = out.getvalue()
    assert "uciok" in text and "readyok" in text and "info string error" in text
    assert text.count("bestmove") == 2
