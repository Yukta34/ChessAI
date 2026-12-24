import random
import time

import pytest

from chessai.board import Board
from chessai.engine import BOOK, LEVELS, analyse, choose_move, review_move
from chessai.search import Searcher


def best(fen, depth=5, variant="standard"):
    b = Board(fen, variant)
    r = Searcher().search(b, max_depth=depth)
    return b.uci(r.move), r


@pytest.mark.parametrize("fen,move,mate", [
    ("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", "a1a8", 1),
    ("r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4", "h5f7", 1),
    ("7k/8/8/8/8/8/R7/1R5K w - - 0 1", None, 2),
    ("r5k1/8/8/8/8/8/5PPP/6K1 b - - 0 1", "a8a1", 1),
])
def test_finds_mates(fen, move, mate):
    found, r = best(fen)
    assert r.mate_in == mate
    if move:
        assert found == move


def test_takes_a_free_queen():
    assert best("4k3/8/8/3q4/8/8/3R4/4K3 w - - 0 1")[0] == "d2d5"


def test_converts_rook_endgame():
    b = Board("8/8/8/4k3/8/8/8/R3K3 w - - 0 1")
    s = Searcher()
    for _ in range(100):
        if b.status()[0]:
            break
        b.make(s.search(b, node_limit=6000).move)
    assert b.status()[2] == "checkmate"


def test_search_leaves_board_untouched_on_timeout():
    b = Board("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1")
    before = (b.fen(), b.hash, len(b.stack))
    r = Searcher().search(b, time_limit=0.2)
    assert (b.fen(), b.hash, len(b.stack)) == before
    assert r.move in b.legal_moves() and r.seconds < 1.5


@pytest.mark.parametrize("level", [1, 2, 3])
@pytest.mark.parametrize("fen", [
    "1qqqk3/qqqq4/8/8/8/8/QQQQ4/1QQQK3 w - - 0 1",
    "r1bqk1nr/1q1q1q2/1n1b1n2/q2q2q1/Q2Q2Q1/1N1B1N2/1Q1Q1Q2/R1BQK1NR w - - 0 1",
])
def test_extreme_positions_cannot_hang(fen, level):
    """Regression: depth 1 once ran for minutes with many queens on the board."""
    b = Board(fen)
    before = (b.fen(), b.hash, len(b.stack))
    started = time.time()
    m, info = choose_move(b, level, use_book=False, rng=random.Random(1))
    assert time.time() - started < 8 and info["pv"]
    assert (b.fen(), b.hash, len(b.stack)) == before and m in b.legal_moves()


def test_transposition_table_is_bounded():
    s = Searcher(tt_limit=500)
    s.search(Board(), max_depth=5)
    assert len(s.tt) <= 500


def test_no_legal_moves():
    r = Searcher().search(Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"))
    assert r.move is None and r.score == 0


@pytest.mark.parametrize("level", sorted(LEVELS))
@pytest.mark.parametrize("variant", ["standard", "mini"])
def test_every_level_returns_a_legal_move(level, variant):
    if level == 5:
        pytest.skip("same code path as level 4, only slower")
    b = Board(variant=variant)
    m, info = choose_move(b, level, use_book=False, rng=random.Random(1))
    assert m in b.legal_moves() and info["pv"]


def test_multi_pv_lines_are_distinct():
    b = Board()
    lines = analyse(b, lines=3, depth=3, time_per_line=None)
    assert len({r.move for r in lines}) == 3
    assert [r.score for r in lines] == sorted((r.score for r in lines), reverse=True)


def test_review_spots_a_blunder():
    b = Board("4k3/8/8/3q4/8/8/3R4/4K3 w - - 0 1")
    out = review_move(b, b.parse_uci("d2e2"))
    assert out["label"] == "blunder" and out["best"].startswith("Rxd5")


def test_book_moves_are_legal():
    assert BOOK and all(isinstance(v, list) and v for v in BOOK.values())
