"""How much does each search technique save?  Counts nodes at a fixed depth.

    python benchmarks/ablation.py [depth]
"""
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from chessai.board import Board  # noqa: E402
from chessai.search import Searcher  # noqa: E402

POSITIONS = [
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    "r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/3P1N2/PPP2PPP/RNBQK2R w KQkq - 1 5",
    "r1bq1rk1/pp2bppp/2n1pn2/2pp4/3P4/2PBPN2/PP1N1PPP/R1BQ1RK1 w - - 0 8",
    "2r3k1/5pp1/p3p2p/1p6/3P4/P4N1P/1P3PP1/2R3K1 w - - 0 25",
    "8/5pk1/6p1/3R4/7P/5KP1/r7/8 w - - 0 40",
]


class NoStore(dict):
    def __setitem__(self, key, value):
        pass


def variant(tt=True, ordering=True, null=True, lmr=True):
    class Configured(Searcher):
        use_lmr = lmr

    searcher = Configured()
    if not tt:
        searcher.tt = NoStore()
    if not ordering:
        searcher._order = lambda board, moves, tt_move, ply: moves
    if not null:
        searcher._has_pieces = lambda board: False
    return searcher


CONFIGS = [
    ("all techniques", {}),
    ("without transposition table", {"tt": False}),
    ("without move ordering", {"ordering": False}),
    ("without null-move pruning", {"null": False}),
    ("without late move reductions", {"lmr": False}),
]


def main():
    depth = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    print(f"Total nodes over {len(POSITIONS)} positions at depth {depth}")
    baseline = None
    for name, options in CONFIGS:
        nodes, started = 0, time.perf_counter()
        for fen in POSITIONS:
            nodes += variant(**options).search(Board(fen), max_depth=depth).nodes
        baseline = baseline or nodes
        print(f"{name:32} {nodes:>10,}  {nodes / baseline:5.2f}x  {time.perf_counter() - started:6.1f}s")


if __name__ == "__main__":
    main()
