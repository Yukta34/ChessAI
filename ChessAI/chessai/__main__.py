"""Command line entry point:  python -m chessai [web|play|uci|perft|bench]"""
import argparse
import socket
import threading
import webbrowser

from .board import WHITE, Board
from .search import Searcher


def free_port(host, preferred, attempts=20):
    """First usable port at or after `preferred`, so a busy port is not fatal."""
    for port in range(preferred, preferred + attempts):
        with socket.socket() as probe:
            probe.settimeout(0.3)
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                continue  # something is already listening
        with socket.socket() as server:
            try:
                server.bind((host, port))
            except OSError:
                continue
        return port
    raise SystemExit(f"No free port between {preferred} and {preferred + attempts - 1}")


def play(variant, level, human):
    from .engine import choose_move
    board = Board(variant=variant)
    colour = WHITE if human == "white" else -WHITE
    print("Enter moves like e2e4. Type 'undo' or 'quit'.")
    while True:
        rows = board.fen().split()[0].split("/")
        for i, row in enumerate(rows):
            cells = "".join("." * int(c) if c.isdigit() else c for c in row)
            print(8 - i, " ".join(cells))
        print("  " + " ".join("abcdefgh"[:board.width]))
        over, result, reason = board.status()
        if over:
            print(f"Game over: {result} ({reason})")
            return
        if board.side == colour:
            text = input("Your move: ").strip().lower()
            if text == "quit":
                return
            if text == "undo":
                for _ in range(min(2, len(board.stack))):
                    board.unmake()
                continue
            try:
                board.make(board.parse_uci(text))
            except ValueError as error:
                print(error, "| legal:", " ".join(board.uci(m) for m in board.legal_moves()))
        else:
            move, _ = choose_move(board, level)
            print("Engine plays", board.san(move))
            board.make(move)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="chessai", description="ChessAI engine")
    sub = parser.add_subparsers(dest="command")
    web = sub.add_parser("web", help="start the browser app (default)")
    web.add_argument("--host", default="127.0.0.1")
    web.add_argument("--port", type=int, default=5000)
    web.add_argument("--no-browser", action="store_true")
    term = sub.add_parser("play", help="play in the terminal")
    term.add_argument("--variant", choices=["standard", "mini"], default="standard")
    term.add_argument("--level", type=int, choices=range(1, 6), default=3)
    term.add_argument("--human", choices=["white", "black"], default="white")
    sub.add_parser("uci", help="UCI mode for chess GUIs")
    perft = sub.add_parser("perft", help="verify move generation")
    perft.add_argument("depth", type=int)
    perft.add_argument("--fen")
    bench = sub.add_parser("bench", help="measure search speed")
    bench.add_argument("--seconds", type=float, default=3.0)
    args = parser.parse_args(argv)

    if args.command == "play":
        play(args.variant, args.level, args.human)
    elif args.command == "uci":
        from .uci import main as uci_main
        uci_main()
    elif args.command == "perft":
        print(Board(args.fen).perft(args.depth))
    elif args.command == "bench":
        r = Searcher().search(Board(), time_limit=args.seconds)
        print(f"depth {r.depth}  nodes {r.nodes}  time {r.seconds:.2f}s  nps {r.nps}")
    else:
        from .web.app import create_app
        host = getattr(args, "host", "127.0.0.1")
        port = free_port(host, getattr(args, "port", 5000))
        url = f"http://127.0.0.1:{port}"
        print(f"ChessAI running at {url}  (Ctrl+C to stop)")
        if not getattr(args, "no_browser", False):
            threading.Timer(1.0, webbrowser.open, [url]).start()
        create_app().run(host=host, port=port, debug=False, threaded=True)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print()
