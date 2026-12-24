"""Board representation, legal move generation, FEN, SAN and game status.

Squares are numbered rank * width + file, with rank 0 on White's side.
Pieces are small ints (positive = White, negative = Black), so one code path
serves both colours. Board width is configurable, which lets the same engine
play standard 8x8 chess and the 4x8 mini variant.

Moves are packed into one int: from | to << 6 | promotion << 12 | flag << 15.
"""
import random

PAWN, KNIGHT, BISHOP, ROOK, QUEEN, KING = 1, 2, 3, 4, 5, 6
WHITE, BLACK = 1, -1
NORMAL, DOUBLE, EN_PASSANT, CASTLE = 0, 1, 2, 3
SYMBOLS = " PNBRQK"
FILES = "abcdefgh"

VARIANTS = {
    "standard": {
        "width": 8,
        "fen": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
        "promotions": (QUEEN, ROOK, BISHOP, KNIGHT),
    },
    "mini": {
        "width": 4,
        "fen": "nbkb/pppp/4/4/4/4/PPPP/NBKB w - - 0 1",
        "promotions": (BISHOP, KNIGHT),
    },
}

ORTHOGONAL = ((1, 0), (-1, 0), (0, 1), (0, -1))
DIAGONAL = ((1, 1), (1, -1), (-1, 1), (-1, -1))
KNIGHT_STEPS = ((1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2))


class Geometry:
    """Lookup tables precomputed once per board width."""

    def __init__(self, width):
        self.width = width
        self.size = width * 8
        sqs = range(self.size)

        def step(sq, df, dr):
            f, r = sq % width + df, sq // width + dr
            return r * width + f if 0 <= f < width and 0 <= r < 8 else None

        def steps(sq, deltas):
            return tuple(t for t in (step(sq, *d) for d in deltas) if t is not None)

        def ray(sq, delta):
            out, t = [], step(sq, *delta)
            while t is not None:
                out.append(t)
                t = step(t, *delta)
            return tuple(out)

        self.knight = [steps(s, KNIGHT_STEPS) for s in sqs]
        self.king = [steps(s, ORTHOGONAL + DIAGONAL) for s in sqs]
        self.pawn = {c: [steps(s, ((-1, c), (1, c))) for s in sqs] for c in (WHITE, BLACK)}
        self.orth = [tuple(r for r in (ray(s, d) for d in ORTHOGONAL) if r) for s in sqs]
        self.diag = [tuple(r for r in (ray(s, d) for d in DIAGONAL) if r) for s in sqs]
        # Squares sharing a line with s: only pieces on these can be pinned to a king on s.
        self.lines = [frozenset(t for r in self.orth[s] + self.diag[s] for t in r) for s in sqs]

        rng = random.Random(20240101)  # fixed seed: hashes are reproducible
        key = lambda: rng.getrandbits(64)
        self.z_piece = {p: [key() for _ in sqs] for p in range(-6, 7) if p}
        self.z_side = key()
        self.z_castle = [key() for _ in range(16)]
        self.z_ep = [key() for _ in sqs]


_GEOMETRY = {}


def geometry(width):
    if width not in _GEOMETRY:
        _GEOMETRY[width] = Geometry(width)
    return _GEOMETRY[width]


def move_from(m):
    return m & 63


def move_to(m):
    return (m >> 6) & 63


def move_promo(m):
    return (m >> 12) & 7


def move_flag(m):
    return m >> 15


class Board:
    def __init__(self, fen=None, variant="standard"):
        if variant not in VARIANTS:
            raise ValueError(f"unknown variant: {variant}")
        spec = VARIANTS[variant]
        self.variant = variant
        self.width = spec["width"]
        self.promotions = spec["promotions"]
        self.g = geometry(self.width)
        self.set_fen(fen or spec["fen"])

    # ---------- FEN ----------
    def set_fen(self, fen):
        parts = str(fen).split()
        if len(parts) < 2:
            raise ValueError("FEN needs at least piece placement and side to move")
        parts += ["-", "-", "0", "1"][len(parts) - 2:]
        placement, side, castling, ep, half, full = parts[:6]
        rows = placement.split("/")
        if len(rows) != 8:
            raise ValueError("FEN must have 8 ranks")
        w = self.width
        self.sq = [0] * self.g.size
        for i, row in enumerate(rows):
            rank, f = 7 - i, 0
            for ch in row:
                if ch in "12345678":
                    f += int(ch)
                    continue
                piece = SYMBOLS.find(ch.upper())
                if piece < 1 or f >= w:
                    raise ValueError(f"bad FEN rank: {row}")
                if piece == PAWN and rank in (0, 7):
                    raise ValueError("pawns cannot stand on the first or last rank")
                self.sq[rank * w + f] = piece if ch.isupper() else -piece
                f += 1
            if f != w:
                raise ValueError(f"FEN rank has wrong length: {row}")
        for colour in (WHITE, BLACK):
            if self.sq.count(colour * KING) != 1:
                raise ValueError("each side needs exactly one king")
        if side not in ("w", "b"):
            raise ValueError("side to move must be w or b")
        self.side = WHITE if side == "w" else BLACK
        self.kings = {c: self.sq.index(c * KING) for c in (WHITE, BLACK)}

        # Keep only castling rights that match the piece placement.
        self.castling = 0
        if w == 8:
            for bit, ch, colour, ksq, rsq in ((1, "K", 1, 4, 7), (2, "Q", 1, 4, 0),
                                              (4, "k", -1, 60, 63), (8, "q", -1, 60, 56)):
                if ch in castling and self.sq[ksq] == colour * KING and self.sq[rsq] == colour * ROOK:
                    self.castling |= bit
        self.ep = -1
        if len(ep) == 2 and ep[0] in FILES[:w] and ep[1] == ("6" if self.side == WHITE else "3"):
            target = self.parse_square(ep)
            # Same rule as make(): keep the square only if the capture is really available.
            if (not self.sq[target] and self.sq[target - self.side * w] == -self.side * PAWN
                    and any(self.sq[x] == self.side * PAWN for x in self.g.pawn[-self.side][target])):
                self.ep = target
        try:
            self.halfmove, self.fullmove = max(0, int(half)), max(1, int(full))
        except ValueError:
            raise ValueError("move counters must be integers") from None
        if self.attacked(self.kings[-self.side], self.side):
            raise ValueError("illegal position: the side not to move is in check")
        self.stack = []
        self.hash = self.compute_hash()

    def fen(self):
        w, rows = self.width, []
        for rank in range(7, -1, -1):
            row, empty = "", 0
            for p in self.sq[rank * w:rank * w + w]:
                if not p:
                    empty += 1
                    continue
                if empty:
                    row, empty = row + str(empty), 0
                row += SYMBOLS[p] if p > 0 else SYMBOLS[-p].lower()
            rows.append(row + (str(empty) if empty else ""))
        castle = "".join(c for b, c in zip((1, 2, 4, 8), "KQkq") if self.castling & b) or "-"
        ep = self.square_name(self.ep) if self.ep >= 0 else "-"
        side = "w" if self.side == WHITE else "b"
        return f"{'/'.join(rows)} {side} {castle} {ep} {self.halfmove} {self.fullmove}"

    def square_name(self, s):
        return FILES[s % self.width] + str(s // self.width + 1)

    def parse_square(self, name):
        return (int(name[1]) - 1) * self.width + FILES.index(name[0])

    def compute_hash(self):
        g, h = self.g, 0
        for s, p in enumerate(self.sq):
            if p:
                h ^= g.z_piece[p][s]
        if self.side == BLACK:
            h ^= g.z_side
        h ^= g.z_castle[self.castling]
        if self.ep >= 0:
            h ^= g.z_ep[self.ep]
        return h

    # ---------- attacks ----------
    def attacked(self, s, by):
        """Is square s attacked by colour `by`?"""
        g, sq = self.g, self.sq
        for t in g.pawn[-by][s]:
            if sq[t] == by * PAWN:
                return True
        knight = by * KNIGHT
        for t in g.knight[s]:
            if sq[t] == knight:
                return True
        king = by * KING
        for t in g.king[s]:
            if sq[t] == king:
                return True
        for rays, slider in ((g.orth[s], ROOK), (g.diag[s], BISHOP)):
            a, b = by * slider, by * QUEEN
            for ray in rays:
                for t in ray:
                    p = sq[t]
                    if p:
                        if p == a or p == b:
                            return True
                        break
        return False

    def in_check(self):
        return self.attacked(self.kings[self.side], -self.side)

    # ---------- move generation ----------
    def pseudo_moves(self, captures_only=False):
        g, sq, side, w = self.g, self.sq, self.side, self.width
        moves = []
        add = moves.append
        forward = side * w
        start_rank = 1 if side == WHITE else 6
        last_rank = 7 if side == WHITE else 0
        for s, p in enumerate(sq):
            if p * side <= 0:
                continue
            kind = p * side
            if kind == PAWN:
                for t in g.pawn[side][s]:
                    if sq[t] * side < 0:
                        self._add_pawn(add, s, t, last_rank)
                    elif t == self.ep:
                        add(s | t << 6 | EN_PASSANT << 15)
                t = s + forward
                if not sq[t]:
                    if t // w == last_rank:
                        self._add_pawn(add, s, t, last_rank)
                    elif not captures_only:
                        add(s | t << 6)
                        if s // w == start_rank and not sq[t + forward]:
                            add(s | (t + forward) << 6 | DOUBLE << 15)
            elif kind == KNIGHT or kind == KING:
                for t in (g.knight if kind == KNIGHT else g.king)[s]:
                    v = sq[t] * side
                    if v < 0 or (v == 0 and not captures_only):
                        add(s | t << 6)
            else:
                rays = g.orth[s] if kind == ROOK else g.diag[s] if kind == BISHOP else g.orth[s] + g.diag[s]
                for ray in rays:
                    for t in ray:
                        v = sq[t] * side
                        if v > 0:
                            break
                        if v < 0:
                            add(s | t << 6)
                            break
                        if not captures_only:
                            add(s | t << 6)
        if self.castling and not captures_only:
            self._add_castles(add)
        return moves

    def _add_pawn(self, add, s, t, last_rank):
        if t // self.width == last_rank:
            for promo in self.promotions:
                add(s | t << 6 | promo << 12)
        else:
            add(s | t << 6)

    def _add_castles(self, add):
        sq, side = self.sq, self.side
        base = 0 if side == WHITE else 56
        king = base + 4
        rights = self.castling if side == WHITE else self.castling >> 2
        if not rights & 3 or self.attacked(king, -side):
            return
        if rights & 1 and not sq[base + 5] and not sq[base + 6] and not self.attacked(base + 5, -side):
            add(king | (base + 6) << 6 | CASTLE << 15)
        if (rights & 2 and not sq[base + 1] and not sq[base + 2] and not sq[base + 3]
                and not self.attacked(base + 3, -side)):
            add(king | (base + 2) << 6 | CASTLE << 15)

    def legal_moves(self, captures_only=False):
        side = self.side
        ksq = self.kings[side]
        check = self.attacked(ksq, -side)
        pinnable = self.g.lines[ksq]
        legal = []
        for m in self.pseudo_moves(captures_only):
            s = m & 63
            # Fast path: an unpinned non-king move while not in check is always legal.
            if not check and s != ksq and s not in pinnable and m >> 15 != EN_PASSANT:
                legal.append(m)
                continue
            self.make(m)
            if not self.attacked(self.kings[side], -side):
                legal.append(m)
            self.unmake()
        return legal

    # ---------- make / unmake ----------
    def make(self, m):
        g, sq, side, w = self.g, self.sq, self.side, self.width
        s, t, promo, flag = m & 63, (m >> 6) & 63, (m >> 12) & 7, m >> 15
        piece, captured, cap_sq = sq[s], sq[t], t
        if flag == EN_PASSANT:
            cap_sq = t - side * w
            captured = sq[cap_sq]
            sq[cap_sq] = 0
        self.stack.append((m, captured, self.castling, self.ep, self.halfmove, self.hash))
        h = self.hash ^ g.z_piece[piece][s]
        if captured:
            h ^= g.z_piece[captured][cap_sq]
        placed = side * promo if promo else piece
        sq[s], sq[t] = 0, placed
        h ^= g.z_piece[placed][t]
        if flag == CASTLE:
            rs, rt = (s + 3, s + 1) if t > s else (s - 4, s - 1)
            rook = sq[rs]
            sq[rs], sq[rt] = 0, rook
            h ^= g.z_piece[rook][rs] ^ g.z_piece[rook][rt]
        if piece * side == KING:
            self.kings[side] = t
        if self.ep >= 0:
            h ^= g.z_ep[self.ep]
            self.ep = -1
        if flag == DOUBLE:
            # Record en passant only if it can be captured, so repetition detection is exact.
            mid = s + side * w
            if any(sq[x] == -side * PAWN for x in g.pawn[side][mid]):
                self.ep = mid
                h ^= g.z_ep[mid]
        if self.castling:
            h ^= g.z_castle[self.castling]
            for x in (s, t):
                self.castling &= _CASTLE_MASK.get(x, 15)
            h ^= g.z_castle[self.castling]
        self.halfmove = 0 if captured or piece * side == PAWN else self.halfmove + 1
        if side == BLACK:
            self.fullmove += 1
        self.side = -side
        self.hash = h ^ g.z_side

    def unmake(self):
        m, captured, self.castling, self.ep, self.halfmove, self.hash = self.stack.pop()
        sq, w = self.sq, self.width
        side = self.side = -self.side
        s, t, flag = m & 63, (m >> 6) & 63, m >> 15
        piece = side * PAWN if (m >> 12) & 7 else sq[t]
        sq[s], sq[t] = piece, 0
        if flag == EN_PASSANT:
            sq[t - side * w] = captured
        else:
            sq[t] = captured
        if flag == CASTLE:
            rs, rt = (s + 3, s + 1) if t > s else (s - 4, s - 1)
            sq[rs], sq[rt] = sq[rt], 0
        if piece * side == KING:
            self.kings[side] = s
        if side == BLACK:
            self.fullmove -= 1

    def make_null(self):
        self.stack.append((None, 0, self.castling, self.ep, self.halfmove, self.hash))
        if self.ep >= 0:
            self.hash ^= self.g.z_ep[self.ep]
            self.ep = -1
        self.halfmove = 0  # a null move breaks any repetition chain
        self.side = -self.side
        self.hash ^= self.g.z_side

    def unmake_null(self):
        _, _, self.castling, self.ep, self.halfmove, self.hash = self.stack.pop()
        self.side = -self.side

    # ---------- game status ----------
    def repetitions(self):
        """How many earlier positions equal the current one."""
        count, n = 0, len(self.stack)
        for back in range(2, min(self.halfmove, n) + 1, 2):
            if self.stack[n - back][5] == self.hash:
                count += 1
        return count

    def insufficient_material(self):
        minors, bishop_colours = [], set()
        for s, p in enumerate(self.sq):
            kind = abs(p)
            if kind in (PAWN, ROOK, QUEEN):
                return False
            if kind in (KNIGHT, BISHOP):
                minors.append(kind)
                if kind == BISHOP:
                    bishop_colours.add((s % self.width + s // self.width) % 2)
        if len(minors) <= 1:
            return True
        return KNIGHT not in minors and len(bishop_colours) == 1

    def status(self):
        """Return (finished, result, reason)."""
        if not self.legal_moves():
            if self.in_check():
                return True, "0-1" if self.side == WHITE else "1-0", "checkmate"
            return True, "1/2-1/2", "stalemate"
        if self.halfmove >= 100:
            return True, "1/2-1/2", "fifty-move rule"
        if self.repetitions() >= 2:
            return True, "1/2-1/2", "threefold repetition"
        if self.insufficient_material():
            return True, "1/2-1/2", "insufficient material"
        return False, "*", ""

    # ---------- notation ----------
    def uci(self, m):
        promo = (m >> 12) & 7
        return (self.square_name(m & 63) + self.square_name((m >> 6) & 63)
                + (SYMBOLS[promo].lower() if promo else ""))

    def parse_uci(self, text):
        for m in self.legal_moves():
            if self.uci(m) == text:
                return m
        raise ValueError(f"illegal move: {text}")

    def san(self, m):
        """Standard algebraic notation for a legal move in this position."""
        s, t, promo, flag = m & 63, (m >> 6) & 63, (m >> 12) & 7, m >> 15
        kind = abs(self.sq[s])
        capture = bool(self.sq[t]) or flag == EN_PASSANT
        if flag == CASTLE:
            text = "O-O" if t > s else "O-O-O"
        else:
            text = ""
            if kind == PAWN:
                if capture:
                    text = FILES[s % self.width]
            else:
                text = SYMBOLS[kind]
                rivals = [x & 63 for x in self.legal_moves()
                          if (x >> 6) & 63 == t and x & 63 != s and abs(self.sq[x & 63]) == kind]
                if rivals:
                    name = self.square_name(s)
                    if all(r % self.width != s % self.width for r in rivals):
                        text += name[0]
                    elif all(r // self.width != s // self.width for r in rivals):
                        text += name[1]
                    else:
                        text += name
            text += ("x" if capture else "") + self.square_name(t)
            if promo:
                text += "=" + SYMBOLS[promo]
        self.make(m)
        if self.in_check():
            text += "+" if self.legal_moves() else "#"
        self.unmake()
        return text

    def perft(self, depth):
        """Count leaf nodes; the standard correctness test for move generation."""
        if depth == 0:
            return 1
        moves = self.legal_moves()
        if depth == 1:
            return len(moves)
        total = 0
        for m in moves:
            self.make(m)
            total += self.perft(depth - 1)
            self.unmake()
        return total


# Castling rights that survive when a piece leaves or arrives on these squares.
_CASTLE_MASK = {0: ~2 & 15, 4: ~3 & 15, 7: ~1 & 15, 56: ~8 & 15, 60: ~12 & 15, 63: ~4 & 15}
