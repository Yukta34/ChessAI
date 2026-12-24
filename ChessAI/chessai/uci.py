"""UCI protocol, so the engine plugs into chess GUIs such as Arena or CuteChess."""
import sys
import threading

from .board import Board
from .search import Searcher


def _go_limits(words, side):
    args = {}
    for i, w in enumerate(words[:-1]):
        if words[i + 1].lstrip("-").isdigit():
            args[w] = int(words[i + 1])
    limits = {"max_depth": args.get("depth", 64), "node_limit": args.get("nodes")}
    clock = args.get("wtime" if side == 1 else "btime")
    if "movetime" in args:
        limits["time_limit"] = max(0.01, args["movetime"] / 1000 - 0.03)
    elif clock is not None:
        inc = args.get("winc" if side == 1 else "binc", 0)
        budget = clock / max(args.get("movestogo", 30), 2) + inc * 0.7
        limits["time_limit"] = max(0.01, min(budget, clock * 0.5) / 1000)
    elif "depth" not in args and "nodes" not in args and "infinite" not in words:
        limits["time_limit"] = 2.0
    return limits


def main(stdin=None, out=None):
    stdin, out = stdin or sys.stdin, out or sys.stdout
    board, searcher, worker = Board(), Searcher(), None

    def say(text):
        print(text, file=out, flush=True)

    def think(b, limits):
        def info(r):
            score = f"mate {r.mate_in}" if r.mate_in is not None else f"cp {r.score}"
            pv = " ".join(b.uci(m) for m in r.pv)
            say(f"info depth {r.depth} score {score} nodes {r.nodes} nps {r.nps} "
                f"time {int(r.seconds * 1000)} pv {pv}")

        result = searcher.search(b, on_info=info, **limits)
        say(f"bestmove {b.uci(result.move) if result.move is not None else '0000'}")

    def finish():
        if worker:
            while worker.is_alive():  # repeat: search() resets the flag as it starts
                searcher.stop()
                worker.join(0.05)

    for line in stdin:
        words = line.split()
        if not words:
            continue
        cmd = words[0]
        try:
            if cmd == "uci":
                say("id name ChessAI\nid author ChessAI project\nuciok")
            elif cmd == "isready":
                say("readyok")
            elif cmd == "ucinewgame":
                finish()
                searcher = Searcher()
            elif cmd == "position":
                finish()
                at = words.index("moves") if "moves" in words else len(words)
                new = Board() if words[1] == "startpos" else Board(" ".join(words[2:at]))
                for text in words[at + 1:]:
                    new.make(new.parse_uci(text))
                board = new
            elif cmd == "go":
                finish()
                worker = threading.Thread(target=think, args=(board, _go_limits(words, board.side)),
                                          daemon=True)
                worker.start()
            elif cmd == "stop":
                finish()
            elif cmd == "quit":
                finish()
                return
        except (ValueError, IndexError) as error:
            say(f"info string error: {error}")
    if worker:
        worker.join()
