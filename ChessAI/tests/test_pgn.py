import random

import pytest

from chessai.board import Board
from chessai.game import from_pgn, load, pgn
from chessai.web.app import create_app


@pytest.mark.parametrize("variant", ["standard", "mini"])
def test_random_games_survive_export_and_import(variant):
    rng = random.Random(9)
    for _ in range(25):
        board, moves = Board(variant=variant), []
        while len(moves) < 150 and not board.status()[0]:
            move = rng.choice(board.legal_moves())
            moves.append(board.uci(move))
            board.make(move)
        _, sans = load(variant, moves=moves)
        assert from_pgn(pgn(variant, None, sans))["moves"] == moves


def test_reads_comments_variations_and_annotations():
    text = """[Event "x"]
[Site "y"]

1.e4! {best} e5 ; rest of line
2. Nf3 (2. f4 exf4 (2... d5)) Nc6 $1 3. Bc4 Bc5?! 4. 0-0 Nf6 1-0"""
    assert from_pgn(text)["moves"] == ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "f8c5", "e1g1", "g8f6"]


def test_custom_start_and_promotion_without_equals():
    found = from_pgn('[SetUp "1"]\n[FEN "7k/P7/8/8/8/8/8/K7 w - - 0 1"]\n\n1. a8Q+ *')
    assert found["moves"] == ["a7a8q"]


@pytest.mark.parametrize("text", ["", None, 5, "hello world", "1. e5", "x" * 30000,
                                  '[Variant "Chess960"]\n1. e4', "(" * 19000])
def test_bad_pgn_is_a_400(tmp_path, text):
    client = create_app(tmp_path / "p.db").test_client()
    reply = client.post("/api/import", json={"pgn": text})
    assert reply.status_code == 400 and reply.get_json()["error"]


def test_multi_game_file_uses_first_game_and_its_headers():
    text = ('\ufeff[Event "The \\"Big\\" one"]\r\n[Result "1-0"]\r\n\r\n1. e4 {[%clk 0:03:00]} 1... e5 1-0\r\n\r\n'
            '[SetUp "1"]\r\n[FEN "7k/P7/8/8/8/8/8/K7 w - - 0 1"]\r\n\r\n1. a8=Q+ 0-1\r\n')
    assert from_pgn(text) == {"variant": "standard", "fen": None, "moves": ["e2e4", "e7e5"]}
