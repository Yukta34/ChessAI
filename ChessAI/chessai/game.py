"""A game is a start position plus a list of moves; everything else is derived."""
import re
import textwrap

from .board import CASTLE, VARIANTS, WHITE, Board, move_flag, move_to

MAX_MOVES = 600
MAX_PGN = 20_000
_TAG = re.compile(r'^[ \t]*\[(\w+)[ \t]+"((?:\\.|[^"\\\n])*)"\][ \t\r]*$', re.M)
_RESULTS = ("1-0", "0-1", "1/2-1/2", "*")


def load(variant="standard", fen=None, moves=()):
    """Replay a game. Returns (board, san_list). Raises ValueError on bad input."""
    if not isinstance(variant, str) or variant not in VARIANTS:
        raise ValueError("unknown variant")
    if fen is not None and (not isinstance(fen, str) or len(fen) > 120):
        raise ValueError("bad FEN")
    if not isinstance(moves, (list, tuple)) or len(moves) > MAX_MOVES:
        raise ValueError("bad move list")
    board = Board(fen or None, variant)
    sans = []
    for text in moves:
        m = board.parse_uci(text)
        sans.append(board.san(m))
        board.make(m)
    return board, sans


def pgn(variant, fen, sans, result="*", human="white", level=3):
    start = Board(fen or None, variant)
    engine = f"ChessAI level {level}"
    tags = [("Event", "ChessAI game"), ("White", "Player" if human == "white" else engine),
            ("Black", "Player" if human == "black" else engine), ("Result", result)]
    if variant != "standard":
        tags.append(("Variant", "4x8 mini"))
    if start.fen() != Board(variant=variant).fen():
        tags += [("SetUp", "1"), ("FEN", start.fen())]
    tokens, number, side = [], start.fullmove, start.side
    for i, san in enumerate(sans):
        if side == WHITE:
            tokens.append(f"{number}. {san}")
        else:
            tokens.append(f"{number}... {san}" if i == 0 else san)
            number += 1
        side = -side
    tokens.append(result)
    header = "".join(f'[{k} "{v}"]\n' for k, v in tags)
    return header + "\n" + textwrap.fill(" ".join(tokens), 80) + "\n"


def _strip_comments(text):
    """Drop {comments}, ; comments and (side variations) in a single pass."""
    out, depth, closer = [], 0, None
    for ch in text:
        if closer:
            if ch == closer:
                closer = None
                out.append(" ")
        elif ch == "{":
            closer = "}"
        elif ch == ";":
            closer = "\n"
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
            out.append(" ")
        elif not depth:
            out.append(ch)
    return "".join(out)


def _from_san(board, token):
    want = token.rstrip("+#")
    squares = re.findall(r"[a-h][1-8]", want)
    for m in board.legal_moves():
        if want.startswith("O-O"):
            if move_flag(m) != CASTLE:
                continue
        elif not squares or board.square_name(move_to(m)) != squares[-1]:
            continue
        if board.san(m).rstrip("+#") == want:
            return m
    raise ValueError(f"cannot play move '{token[:12]}' (move {board.fullmove})")


def from_pgn(text):
    """Read the first game in a PGN. Returns {variant, fen, moves}."""
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_PGN:
        raise ValueError(f"paste a PGN of at most {MAX_PGN} characters")
    text = text.lstrip("\ufeff")
    tags = {}
    for line in text.splitlines():  # only the first game's header block
        found = _TAG.match(line)
        if found:
            tags[found[1]] = found[2]
        elif line.strip():
            break
    kind = tags.get("Variant", "standard").lower()
    if kind not in ("standard", "from position", "4x8 mini"):
        raise ValueError("unsupported PGN variant")
    variant = "mini" if kind == "4x8 mini" else "standard"
    fen = tags.get("FEN") or None
    board, _ = load(variant, fen)
    moves = []
    for token in _strip_comments(_TAG.sub("", text)).split():
        if token in _RESULTS:
            break
        token = re.sub(r"^\d*\.+", "", token).rstrip("!?")
        if not token or token.startswith("$"):
            continue
        if token.startswith("0-0"):
            token = token.replace("0", "O")
        token = re.sub(r"([18])([QRBN])(?=[+#]?$)", r"\1=\2", token)
        if len(moves) >= MAX_MOVES:
            raise ValueError("game is too long")
        m = _from_san(board, token)
        moves.append(board.uci(m))
        board.make(m)
    if not moves:
        raise ValueError("no moves found in the PGN")
    return {"variant": variant, "fen": fen, "moves": moves}
