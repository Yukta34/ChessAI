import random

import pytest

from chessai.board import Board

# Published perft counts (chessprogramming wiki "Perft Results").
PERFT = [
    ("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", 4, 197281),
    ("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", 3, 97862),
    ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", 4, 43238),
    ("r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", 3, 9467),
    ("rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", 3, 62379),
]


@pytest.mark.parametrize("fen,depth,nodes", PERFT)
def test_perft(fen, depth, nodes):
    assert Board(fen).perft(depth) == nodes


@pytest.mark.parametrize("variant", ["standard", "mini"])
def test_random_games_keep_state_consistent(variant):
    rng = random.Random(7)
    for _ in range(40):
        b = Board(variant=variant)
        start = (b.fen(), b.hash)
        for _ in range(120):
            if b.status()[0]:
                break
            b.make(rng.choice(b.legal_moves()))
            assert b.hash == b.compute_hash()
            assert Board(b.fen(), variant).hash == b.hash
        while b.stack:
            b.unmake()
        assert (b.fen(), b.hash) == start


@pytest.mark.parametrize("bad", [
    "", "8/8/8/8/8/8/8/8 w - - 0 1", "rubbish w", "4k3/8/8/8/8/8/8/4KK2 w - - 0 1",
    "4k3/8/8/8/8/8/8/4R1K1 w - - 0 1",  # black in check with white to move
    "P3k3/8/8/8/8/8/8/4K3 w - - 0 1",
])
def test_bad_fen_rejected(bad):
    with pytest.raises(ValueError):
        Board(bad or "x")


def test_san_and_status():
    b = Board()
    for uci, san in [("f2f3", "f3"), ("e7e5", "e5"), ("g2g4", "g4"), ("d8h4", "Qh4#")]:
        m = b.parse_uci(uci)
        assert b.san(m) == san
        b.make(m)
    assert b.status() == (True, "0-1", "checkmate")


def test_san_disambiguation_and_castling():
    b = Board("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
    assert b.san(b.parse_uci("e1g1")) == "O-O"
    assert b.san(b.parse_uci("e1c1")) == "O-O-O"
    b = Board("4k3/8/8/8/8/8/4K3/R6R w - - 0 1")
    assert b.san(b.parse_uci("a1d1")) == "Rad1"


def test_draw_rules():
    b = Board()
    for uci in ["g1f3", "g8f6", "f3g1", "f6g8"] * 2:
        b.make(b.parse_uci(uci))
    assert b.status()[2] == "threefold repetition"
    assert Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1").status()[2] == "stalemate"
    assert Board("4k3/8/8/8/8/8/8/2B1K3 w - - 0 1").status()[2] == "insufficient material"
    assert Board("4k3/8/8/8/8/8/8/R3K3 w - - 100 90").status()[2] == "fifty-move rule"
