"""High-level features built on the search: difficulty levels, opening book,
multi-line analysis and move-quality review."""
import random

from .board import Board
from .evaluate import breakdown
from .search import MATE_BOUND, Searcher

LEVELS = {
    1: {"name": "Beginner", "depth": 1, "time": 0.3, "margin": 180},
    2: {"name": "Casual", "depth": 2, "time": 0.6, "margin": 60},
    3: {"name": "Intermediate", "depth": 4, "time": 1.0, "margin": 0},
    4: {"name": "Advanced", "depth": 64, "time": 2.5, "margin": 0},
    5: {"name": "Maximum", "depth": 64, "time": 6.0, "margin": 0},
}

_BOOK_LINES = [
    "e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5a4 g8f6 e1g1",
    "e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 c2c3 g8f6 d2d3",
    "e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3",
    "e2e4 c7c5 g1f3 b8c6 d2d4 c5d4 f3d4",
    "e2e4 e7e6 d2d4 d7d5 b1c3 g8f6",
    "e2e4 c7c6 d2d4 d7d5 b1c3 d5e4 c3e4",
    "d2d4 d7d5 c2c4 e7e6 b1c3 g8f6 c1g5 f8e7",
    "d2d4 g8f6 c2c4 g7g6 b1c3 f8g7 e2e4 d7d6",
    "d2d4 g8f6 c2c4 e7e6 g1f3 d7d5",
    "c2c4 e7e5 b1c3 g8f6 g1f3 b8c6",
    "g1f3 d7d5 g2g3 g8f6 f1g2",
]


def _position_key(board):
    return " ".join(board.fen().split()[:4])


def _build_book():
    book = {}
    for line in _BOOK_LINES:
        b = Board()
        for uci in line.split():
            replies = book.setdefault(_position_key(b), [])
            if uci not in replies:
                replies.append(uci)
            b.make(b.parse_uci(uci))
    return book


BOOK = _build_book()


def book_move(board, rng=random):
    if board.variant != "standard":
        return None
    replies = BOOK.get(_position_key(board))
    return board.parse_uci(rng.choice(replies)) if replies else None


def is_book_move(board, move):
    return board.variant == "standard" and board.uci(move) in BOOK.get(_position_key(board), ())


def choose_move(board, level=3, searcher=None, use_book=True, rng=random):
    """Pick a move at a difficulty level. Returns (move, info dict)."""
    if level not in LEVELS:
        raise ValueError("level must be 1-5")
    cfg = LEVELS[level]
    searcher = searcher or Searcher()
    if use_book and level >= 3:
        m = book_move(board, rng)
        if m is not None:
            return m, {"book": True, "depth": 0, "nodes": 0, "nps": 0, "seconds": 0, "score": None,
                       "mate": None, "pv": [board.san(m)]}
    if cfg["margin"]:
        # Weaker levels: score every move shallowly, then pick among the near-best.
        lines = searcher.score_moves(board, cfg["depth"], cfg["margin"], time_limit=2.0)
        best = lines[0].score
        if best >= MATE_BOUND:
            result = lines[0]
        else:
            result = rng.choice([r for r in lines if r.score >= best - cfg["margin"]])
    else:
        result = searcher.search(board, max_depth=cfg["depth"], time_limit=cfg["time"])
    return result.move, describe(board, result)


def analyse(board, lines=3, depth=64, time_per_line=0.6, searcher=None):
    """Best `lines` moves, strongest first (multi-PV)."""
    searcher = searcher or Searcher()
    found = []
    while len(found) < lines:
        result = searcher.search(board, max_depth=depth, time_limit=time_per_line,
                                 exclude=[r.move for r in found])
        if result.move is None:
            break
        found.append(result)
    return sorted(found, key=lambda r: r.score, reverse=True)


def san_line(board, moves):
    out = []
    for m in moves:
        out.append(board.san(m))
        board.make(m)
    for _ in moves:
        board.unmake()
    return out


def describe(board, result):
    """Search result as JSON-friendly data; score is from White's point of view."""
    mate = result.mate_in
    return {
        "book": False,
        "score": result.score * board.side,
        "mate": None if mate is None else mate * board.side,
        "depth": result.depth,
        "nodes": result.nodes,
        "nps": result.nps,
        "seconds": round(result.seconds, 2),
        "pv": san_line(board, result.pv),
        "terms": breakdown(board),
    }


def classify(loss):
    """Label a move by how many centipawns it gave away."""
    if loss <= 15:
        return "best"
    if loss <= 50:
        return "good"
    if loss <= 120:
        return "inaccuracy"
    if loss <= 280:
        return "mistake"
    return "blunder"


def review_move(board, move, time_limit=0.4, searcher=None):
    """Compare a played move with the engine's choice at equal search depth."""
    searcher = searcher or Searcher()
    best = searcher.search(board, time_limit=time_limit)
    best_san = board.san(best.move)
    if move == best.move:
        loss, played = 0, best.score
    else:
        board.make(move)
        finished, result, _ = board.status()
        if finished:
            played = MATE_BOUND + 999 if result != "1/2-1/2" else 0
        else:
            played = -searcher.search(board, max_depth=max(1, best.depth - 1),
                                      time_limit=time_limit * 3).score
        board.unmake()
        # Cap so that "mate in 3 instead of mate in 2" is not reported as a huge blunder.
        clamp = lambda v: max(-1500, min(1500, v))
        loss = max(0, clamp(best.score) - clamp(played))
    return {"label": classify(loss), "loss": loss, "best": best_san,
            "score": max(-1500, min(1500, played)) * board.side}
