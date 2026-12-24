"""Each test here reproduces a bug that was found and fixed."""
import socket
import time

from chessai.__main__ import free_port
from chessai.board import Board
from chessai.engine import choose_move
from chessai.evaluate import evaluate
from chessai.game import load, pgn
from chessai.web.app import create_app

KIWIPETE = "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"


def mirror(fen):
    place, side, castle, ep, half, full = fen.split()
    place = "/".join(row.swapcase() for row in reversed(place.split("/")))
    castle = "".join(sorted(castle.swapcase(), key="KQkq-".index))
    if ep != "-":
        ep = ep[0] + str(9 - int(ep[1]))
    return f"{place} {'b' if side == 'w' else 'w'} {castle} {ep} {half} {full}"


def test_weak_levels_are_fast_in_busy_positions():
    for level in (1, 2):
        started = time.time()
        choose_move(Board(KIWIPETE), level, use_book=False)
        assert time.time() - started < 6  # used to take 12 to 20 seconds


def test_evaluation_is_colour_symmetric():
    import random
    rng = random.Random(5)
    for variant in ("standard", "mini"):
        for _ in range(30):
            board = Board(variant=variant)
            for _ in range(rng.randrange(4, 80)):
                if board.status()[0]:
                    break
                board.make(rng.choice(board.legal_moves()))
            assert evaluate(board) == evaluate(Board(mirror(board.fen()), variant)), board.fen()


def test_impossible_en_passant_square_is_dropped():
    assert Board("4k3/8/8/8/8/8/4p3/K7 w - e3 0 1").ep == -1  # wrong rank for White to move
    assert Board("4k3/8/8/8/4P3/8/8/4K3 b - e3 0 1").ep == -1  # nothing can capture
    assert Board("4k3/8/8/8/3pP3/8/8/4K3 b - e3 0 1").ep >= 0


def test_pgn_wraps_and_omits_default_fen():
    moves = ["g1f3", "g8f6", "f3g1", "f6g8"] * 20
    _, sans = load(moves=moves)
    text = pgn("standard", Board().fen(), sans)
    assert "SetUp" not in text and max(map(len, text.splitlines())) <= 80


def test_analysis_saves_do_not_count_in_stats(tmp_path):
    client = create_app(tmp_path / "a.db").test_client()
    mate = ["f2f3", "e7e5", "g2g4", "d8h4"]
    assert client.post("/api/games", json={"moves": mate, "human": "both"}).status_code == 201
    assert client.get("/api/games").get_json()["stats"] == []
    assert client.post("/api/games", json={}).status_code == 400


def test_deeply_nested_json_is_a_400(tmp_path):
    client = create_app(tmp_path / "b.db").test_client()
    reply = client.post("/api/state", data="[" * 60000, content_type="application/json")
    assert reply.status_code == 400


def test_busy_port_is_skipped():
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        assert free_port("127.0.0.1", port) != port


def test_database_from_the_first_build_is_upgraded(tmp_path):
    import sqlite3
    from chessai.db import SCHEMA, GameStore
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as old:
        old.executescript(SCHEMA.replace(", 'both'", ""))
        old.execute("INSERT INTO games (variant, level, human, result, reason, start_fen, moves, pgn) "
                    "VALUES ('standard', 3, 'white', '1-0', 'checkmate', 'f', '[]', 'p')")
    old.close()
    store = GameStore(path)
    store.save("standard", 3, "both", "*", "unfinished", "f", [], "p")
    assert len(store.recent()) == 2 and store.stats()[0]["wins"] == 1
