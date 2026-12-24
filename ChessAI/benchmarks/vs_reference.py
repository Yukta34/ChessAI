"""Play ChessAI against a third-party bot on the 4x8 mini board.

The opponent is any class with get_best_move() that expects the interface used
by the course project which inspired this one (8x4 list of "wP"/"--" strings).
Its code is not included here; pass the path to your own copy:

    python benchmarks/vs_reference.py path/to/B23CM1044.py --games 40

This runs the given file as Python code, so only use a file you have read.
"""
import argparse
import importlib.util
import pathlib
import random
import sys
import time
import types
from dataclasses import dataclass, field
from multiprocessing import Pool

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from chessai.board import SYMBOLS, WHITE, Board  # noqa: E402
from chessai.search import Searcher  # noqa: E402


@dataclass(frozen=True)
class AdapterMove:
    start_row: int
    start_col: int
    end_row: int
    end_col: int
    code: int = field(compare=False)


class Adapter:
    """Presents our Board through the opponent's expected interface."""

    def __init__(self, board):
        self._board = board
        self._sync()

    def _sync(self):
        rows = []
        for rank in range(7, -1, -1):
            rows.append(["--" if not p else ("w" if p > 0 else "b") + SYMBOLS[abs(p)]
                         for p in self._board.sq[rank * 4:rank * 4 + 4]])
        self.board = rows

    @property
    def white_to_move(self):
        return self._board.side == WHITE

    @white_to_move.setter
    def white_to_move(self, value):  # the opponent flips this to make a "null move"
        if value == self.white_to_move:
            return
        if self._board.stack and self._board.stack[-1][0] is None:
            self._board.unmake_null()
        else:
            self._board.make_null()

    @property
    def move_log(self):
        return self._board.stack

    def get_legal_moves(self):
        moves = {}
        for m in self._board.legal_moves():
            s, t = m & 63, (m >> 6) & 63
            moves.setdefault((s, t), AdapterMove(7 - s // 4, s % 4, 7 - t // 4, t % 4, m))
        return list(moves.values())

    def make_move(self, move):
        self._board.make(move.code)
        self._sync()

    def undo_move(self):
        self._board.unmake()
        self._sync()

    def is_in_check(self):
        return self._board.in_check()


def load_bot(path):
    stub = types.ModuleType("board")
    stub.Move = AdapterMove
    sys.modules["board"] = stub
    sys.modules["config"] = types.ModuleType("config")
    spec = importlib.util.spec_from_file_location("opponent_bot", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for value in vars(module).values():
        if isinstance(value, type) and hasattr(value, "get_best_move"):
            return value
    raise SystemExit("no class with get_best_move() found")


def opening(seed, plies=4):
    rng = random.Random(seed)
    while True:
        board, moves = Board(variant="mini"), []
        for _ in range(plies):
            move = rng.choice(board.legal_moves())
            board.make(move)
            moves.append(move)
            if board.status()[0]:
                break
        else:
            return moves


def play_game(job):
    path, index, seconds = job
    board = Board(variant="mini")
    for move in opening(index // 2):  # each opening is played with both colours
        board.make(move)
    ours = WHITE if index % 2 == 0 else -WHITE
    adapter = Adapter(board)
    bot = load_bot(path)(adapter, time_limit=seconds)
    searcher = Searcher()
    used = {"us": [0.0, 0], "them": [0.0, 0]}
    while not board.status()[0] and len(board.stack) < 200:
        started = time.perf_counter()
        if board.side == ours:
            who, move = "us", searcher.search(board, time_limit=seconds).move
        else:
            adapter._sync()
            bot.time_limit = seconds
            who, move = "them", bot.get_best_move().code
        used[who][0] += time.perf_counter() - started
        used[who][1] += 1
        board.make(move)
    over, result, reason = board.status()
    if result in ("1-0", "0-1"):
        outcome = "win" if (result == "1-0") == (ours == WHITE) else "loss"
    else:
        outcome, reason = "draw", reason or "200-ply limit"
    return outcome, reason, used


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("bot")
    parser.add_argument("--games", type=int, default=20)
    parser.add_argument("--seconds", type=float, default=0.3, help="time limit per move")
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    jobs = [(args.bot, i, args.seconds) for i in range(args.games)]
    tally = {"win": 0, "draw": 0, "loss": 0}
    reasons, clock = {}, {"us": [0.0, 0], "them": [0.0, 0]}
    with Pool(args.workers) as pool:
        for number, (outcome, reason, used) in enumerate(pool.imap_unordered(play_game, jobs), 1):
            tally[outcome] += 1
            key = f"{outcome} by {reason}"
            reasons[key] = reasons.get(key, 0) + 1
            for who in clock:
                clock[who][0] += used[who][0]
                clock[who][1] += used[who][1]
            print(f"game {number}/{args.games}: {outcome} ({reason})", flush=True)
    score = (tally["win"] + tally["draw"] / 2) / args.games
    print(f"\nChessAI: {tally['win']} wins, {tally['draw']} draws, {tally['loss']} losses, score {score:.0%}")
    print("by ending:", reasons)
    for who, name in (("us", "ChessAI"), ("them", "opponent")):
        print(f"average time per move, {name}: {clock[who][0] / max(1, clock[who][1]):.3f}s")


if __name__ == "__main__":
    main()
