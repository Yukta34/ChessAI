"""Hand-crafted tapered evaluation.

Every term is scored twice (middlegame and endgame) and blended by the amount
of material left. Piece-square tables are generated from formulas, so they work
for any board width.
"""
from .board import BISHOP, KING, KNIGHT, PAWN, QUEEN, ROOK, WHITE, BLACK

MG_VALUE = (0, 90, 320, 330, 480, 950, 0)
EG_VALUE = (0, 115, 300, 320, 530, 970, 0)
PHASE = (0, 0, 1, 1, 2, 4, 0)
PASSED_MG = (0, 5, 10, 15, 30, 55, 90, 0)
PASSED_EG = (0, 10, 20, 35, 60, 100, 160, 0)
TERMS = ("material", "placement", "pawns", "activity", "king safety", "endgame technique")
TEMPO = 10

_TABLES = {}


def _centre(width, f, r):
    """0.0 in the corner, 1.0 in the middle of the board."""
    cf = (width - 1) / 2
    return 1.0 - (abs(f - cf) / cf + abs(r - 3.5) / 3.5) / 2


def _tables(width):
    """tables[piece] = list of (mg, eg) per square, from White's point of view."""
    if width in _TABLES:
        return _TABLES[width]
    tables = [None] * 7
    for kind in range(PAWN, KING + 1):
        table = []
        for s in range(width * 8):
            f, r = s % width, s // width
            c = _centre(width, f, r)
            file_c = 1.0 - abs(f - (width - 1) / 2) / ((width - 1) / 2)
            if kind == PAWN:
                mg = 4 * (r - 1) + (20 * file_c if r in (3, 4) else 0) - (15 * file_c if r == 1 else 0)
                eg = 3 * (r - 1) * (r - 1)
            elif kind == KNIGHT:
                mg = eg = 70 * c - 40
            elif kind == BISHOP:
                mg = eg = 35 * c - 18 - (12 if r == 0 else 0)
            elif kind == ROOK:
                mg = (25 if r == 6 else 0) + 8 * file_c - 4
                eg = 15 if r == 6 else 0
            elif kind == QUEEN:
                mg, eg = 10 * c - 5, 30 * c - 15
            else:
                mg = -22 * min(r, 4) + 30 * (1 - file_c) - 10
                eg = 60 * c - 30
            table.append((round(mg), round(eg)))
        tables[kind] = table
    _TABLES[width] = tables
    return tables


def _terms(board):
    """Return ({term: [mg, eg]}, phase), positive scores favouring White."""
    sq, w, g = board.sq, board.width, board.g
    tables = _tables(w)
    t = {name: [0, 0] for name in TERMS}
    material, placement, activity = t["material"], t["placement"], t["activity"]
    pawns = {WHITE: [], BLACK: []}
    rooks, bishops = [], {WHITE: 0, BLACK: 0}
    phase = 0
    non_king = {WHITE: 0, BLACK: 0}

    for s, p in enumerate(sq):
        if not p:
            continue
        colour = WHITE if p > 0 else BLACK
        kind = p * colour
        phase += PHASE[kind]
        if kind != KING:
            material[0] += colour * MG_VALUE[kind]
            material[1] += colour * EG_VALUE[kind]
            non_king[colour] += EG_VALUE[kind]
        view = s if colour == WHITE else (7 - s // w) * w + s % w
        mg, eg = tables[kind][view]
        placement[0] += colour * mg
        placement[1] += colour * eg
        if kind == PAWN:
            pawns[colour].append(s)
            continue
        if kind == KNIGHT:
            n = sum(1 for x in g.knight[s] if sq[x] * colour <= 0)
            activity[0] += colour * 4 * (n - 4)
            activity[1] += colour * 4 * (n - 4)
        elif kind != KING:
            rays = g.orth[s] if kind == ROOK else g.diag[s] if kind == BISHOP else g.orth[s] + g.diag[s]
            n = 0
            for ray in rays:
                for x in ray:
                    v = sq[x]
                    if not v:
                        n += 1
                        continue
                    if v * colour < 0:
                        n += 1
                    break
            weight, base = (5, 6) if kind == BISHOP else (3, 7) if kind == ROOK else (1, 14)
            activity[0] += colour * weight * (n - base)
            activity[1] += colour * weight * (n - base)
            if kind == ROOK:
                rooks.append((s, colour))
            elif kind == BISHOP:
                bishops[colour] += 1

    pawn_files = {c: [s % w for s in pawns[c]] for c in (WHITE, BLACK)}
    structure = t["pawns"]
    for colour in (WHITE, BLACK):
        files = pawn_files[colour]
        enemy = [(e % w, e // w) for e in pawns[-colour]]
        for s in pawns[colour]:
            f, r = s % w, s // w
            if files.count(f) > 1:
                structure[0] -= colour * 8
                structure[1] -= colour * 14
            if f - 1 not in files and f + 1 not in files:
                structure[0] -= colour * 12
                structure[1] -= colour * 14
            if not any(abs(ef - f) <= 1 and (er - r) * colour > 0 for ef, er in enemy):
                advance = r if colour == WHITE else 7 - r
                structure[0] += colour * PASSED_MG[advance]
                structure[1] += colour * PASSED_EG[advance]
        if bishops[colour] >= 2:
            activity[0] += colour * 30
            activity[1] += colour * 50

        king = board.kings[colour]
        shield = 0
        for x in g.king[king]:
            if sq[x] == colour * PAWN and (x // w - king // w) == colour:
                shield += 1
        t["king safety"][0] += colour * 14 * shield

    for s, colour in rooks:
        f = s % w
        if f not in pawn_files[colour]:
            activity[0] += colour * (12 if f in pawn_files[-colour] else 25)

    # Mop-up: without this, a shallow search cannot convert e.g. rook vs bare king.
    for colour in (WHITE, BLACK):
        if not pawns[-colour] and non_king[colour] >= non_king[-colour] + 450:
            us, them = board.kings[colour], board.kings[-colour]
            edge = 1.0 - _centre(w, them % w, them // w)
            distance = abs(us % w - them % w) + abs(us // w - them // w)
            t["endgame technique"][1] += colour * round(120 * edge + 10 * (14 - distance))
    return t, min(phase, 24)


def _blend(mg, eg, phase):
    return int((mg * phase + eg * (24 - phase)) / 24)


def evaluate(board):
    """Score in centipawns from the side to move's point of view."""
    t, phase = _terms(board)
    mg = sum(v[0] for v in t.values())
    eg = sum(v[1] for v in t.values())
    return _blend(mg, eg, phase) * board.side + TEMPO


def breakdown(board):
    """Per-term scores from White's point of view, for explaining an evaluation."""
    t, phase = _terms(board)
    return {name: _blend(mg, eg, phase) for name, (mg, eg) in t.items()}
