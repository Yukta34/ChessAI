"""Coaching: live move suggestions and per-move analysis with reasons."""
from .board import BISHOP, CASTLE, EN_PASSANT, KNIGHT, PAWN, WHITE
from .engine import classify, is_book_move, san_line
from .evaluate import breakdown
from .search import Searcher

NAMES = ("", "pawn", "knight", "bishop", "rook", "queen", "king")
VALUE = (0, 1, 3, 3, 5, 9, 100)

TIPS = {
    "hanging": "Before you move, check what your opponent can capture next.",
    "missed_capture": "Look at every capture first, especially of undefended pieces.",
    "missed_mate": "Look at every check: one of them may be checkmate.",
    "allowed_mate": "Look at the opponent's checks before moving, and keep your king an escape.",
    "development": "In the opening, bring out new pieces and castle before attacking.",
    "positional": "When there is no capture or threat, improve your least active piece.",
}

PHRASES = {
    "material": "keeps more material on your side",
    "placement": "puts your pieces on stronger squares",
    "pawns": "leaves you a healthier pawn structure",
    "activity": "gives your pieces more freedom",
    "king safety": "keeps your king better protected",
    "endgame technique": "pushes the enemy king towards the edge",
}


def _clamp(score):
    return max(-1500, min(1500, score))


def top_lines(board, searcher, allowed, count, seconds, cancelled=lambda: False):
    """The best `count` moves among `allowed`, strongest first."""
    barred = [m for m in board.legal_moves() if m not in allowed]
    found = []
    while len(found) < count and not cancelled():
        result = searcher.search(board, time_limit=seconds, exclude=barred + [r.move for r in found])
        if result.move is None:
            break
        found.append(result)
    return sorted(found, key=lambda r: r.score, reverse=True)


def suggest(board, square=None, searcher=None, cancelled=lambda: False):
    """Strongest moves for the side to move, or only for the piece on `square`."""
    searcher = searcher or Searcher()
    legal = board.legal_moves()
    overall = top_lines(board, searcher, legal, 1 if square else 3, 0.5, cancelled)
    lines, piece = overall, None
    if square:
        mine = [m for m in legal if board.square_name(m & 63) == square]
        piece = NAMES[abs(board.sq[mine[0] & 63])] if mine else None
        lines = top_lines(board, searcher, mine, 3, 0.4, cancelled)
    if not overall:
        return {"moves": [], "best": None, "piece": piece}
    best = max(r.score for r in overall + lines)

    def entry(r):
        loss = max(0, _clamp(best) - _clamp(r.score))
        return {"uci": board.uci(r.move), "san": board.san(r.move), "loss": loss, "label": classify(loss)}

    return {"moves": [entry(r) for r in lines], "best": entry(overall[0]), "piece": piece}


# ---------- reasons ----------

def _victim(board, move):
    """Kind of piece the move captures, or 0."""
    return abs(board.sq[(move >> 6) & 63]) or (PAWN if move >> 15 == EN_PASSANT else 0)


def _can_recapture(board, move):
    target = (move >> 6) & 63
    board.make(move)
    found = any((x >> 6) & 63 == target for x in board.legal_moves(captures_only=True))
    board.unmake()
    return found


def _hangs(board, move, line, loss):
    """(value, sentence) if the opponent's best reply wins material, else None."""
    if len(line) < 2:
        return None
    reply, gained = line[1], VALUE[_victim(board, move)]
    board.make(move)
    target, text = (reply >> 6) & 63, None
    lost = abs(board.sq[target])
    if lost:
        attacker = abs(board.sq[reply & 63])
        san, defended = board.san(reply), _can_recapture(board, reply)
        net = VALUE[lost] - gained - (VALUE[attacker] if defended else 0)
        # The engine's score must agree that something was really given away.
        if net > 0 and loss >= 60 * net:
            where = board.square_name(target)
            if defended:
                text = net, f"This allows {san}, giving up your {NAMES[lost]} for a {NAMES[attacker]}."
            else:
                text = net, f"This leaves your {NAMES[lost]} on {where} undefended, and {san} takes it."
    board.unmake()
    return text


def _missed_capture(board, best, played, loss):
    """(value, sentence) if the best move would have won material, else None."""
    prize = _victim(board, best)
    if not prize or (best >> 6) & 63 == (played >> 6) & 63:
        return None
    attacker, san = abs(board.sq[best & 63]), board.san(best)
    defended = _can_recapture(board, best)
    net = VALUE[prize] - (VALUE[attacker] if defended else 0)
    if net <= 0 or loss < 60 * net:
        return None
    if defended:
        return net, f"{san} would have won material: your {NAMES[attacker]} for their {NAMES[prize]}."
    return net, f"{san} would have won an undefended {NAMES[prize]}."


def _terms_after(board, line):
    for m in line:
        board.make(m)
    terms = breakdown(board)
    for _ in line:
        board.unmake()
    return terms


def _positional(board, move, played_line, best):
    san = board.san(best.move)
    if best.move >> 15 == CASTLE:
        return f"{san} castles, tucking your king away and bringing a rook into play.", "development"
    home = 0 if board.side == WHITE else 7

    def develops(m):
        return abs(board.sq[m & 63]) in (KNIGHT, BISHOP) and (m & 63) // board.width == home

    if board.fullmove <= 10 and develops(best.move) and not develops(move):
        return f"{san} brings a new piece into play, which matters this early.", "development"
    plies = min(len(best.pv), len(played_line), 4) // 2 * 2
    if plies:
        ours, theirs = _terms_after(board, best.pv[:plies]), _terms_after(board, played_line[:plies])
        gains = {name: (ours[name] - theirs[name]) * board.side for name in ours}
        name = max(gains, key=gains.get)
        if gains[name] >= 15:
            return f"In the calculated line, {san} {PHRASES[name]}.", "positional"
    return f"The engine's calculation prefers {san}.", "positional"


def explain(board, move, played, best, label, loss):
    """Return (advice, category), stating only what the rules or search support."""
    if label == "best":
        first = move == best.move
        return ("The engine's first choice." if first else "As good as the engine's first choice."), None
    san = board.san(best.move)
    if best.mate_in and best.mate_in > 0:
        if best.mate_in == 1:
            return f"{san} was checkmate on the spot.", "missed_mate"
        return f"There was a forced checkmate in {best.mate_in}, starting with {san}.", "missed_mate"
    if played.mate_in and played.mate_in < 0 and len(played.pv) > 1:
        board.make(move)
        reply = board.san(played.pv[1])
        board.unmake()
        return f"This lets the opponent force checkmate, starting with {reply}. Better was {san}.", "allowed_mate"
    if label != "good":
        hung = _hangs(board, move, played.pv, loss)
        missed = _missed_capture(board, best.move, move, loss)
        if missed and (not hung or missed[0] > hung[0]):  # lead with the bigger of the two
            return missed[1], "missed_capture"
        if hung:
            return f"{hung[1]} Better was {san}.", "hanging"
    return _positional(board, move, played.pv, best)


# ---------- per-move analysis ----------

def analyse_move(board, move, seconds=0.3, searcher=None):
    """Grade one played move and list the better moves that were available."""
    searcher = searcher or Searcher()
    if is_book_move(board, move):
        score = top_lines(board, searcher, [move], 1, seconds)[0].score
        return {"label": "best", "loss": 0, "best": board.san(move), "score": _clamp(score) * board.side,
                "advice": "A standard opening move.", "category": None, "alternatives": []}
    legal = board.legal_moves()
    top = top_lines(board, searcher, legal, 3, seconds)
    best = top[0]
    played = next((r for r in top if r.move == move), None)
    if played is None:
        played = top_lines(board, searcher, [move], 1, seconds * 1.5)[0]
    loss = 0 if move == best.move else max(0, _clamp(best.score) - _clamp(played.score))
    label = classify(loss)
    advice, category = explain(board, move, played, best, label, loss)
    better = [] if label == "best" else [
        r for r in top if r.move != move and _clamp(r.score) > _clamp(played.score) + 15]
    return {
        "label": label,
        "loss": loss,
        "best": board.san(best.move),
        "score": _clamp(played.score) * board.side,  # White's point of view
        "advice": advice,
        "category": category,
        "alternatives": [{
            "uci": board.uci(r.move),
            "san": board.san(r.move),
            "score": _clamp(r.score) * board.side,
            "line": san_line(board, r.pv[:6]),
        } for r in better],
    }
