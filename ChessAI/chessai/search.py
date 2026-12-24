"""Iterative-deepening principal variation search.

Features: Zobrist transposition table, quiescence search, MVV-LVA + killer +
history move ordering, aspiration windows, null-move pruning, late move
reductions, reverse futility pruning, delta pruning and check extensions.
"""
import time
from dataclasses import dataclass, field

from .board import EN_PASSANT, KING, PAWN
from .evaluate import MG_VALUE, evaluate

INF = 1_000_000
MATE = 100_000
MATE_BOUND = MATE - 1000
MAX_PLY = 64
EXACT, LOWER, UPPER = 0, 1, 2
MAX_CAPTURE_PLIES = 8


class _Timeout(Exception):
    pass


@dataclass
class SearchResult:
    move: int = None
    score: int = 0          # centipawns, side to move's point of view
    depth: int = 0
    nodes: int = 0
    seconds: float = 0.0
    pv: list = field(default_factory=list)

    @property
    def nps(self):
        return int(self.nodes / self.seconds) if self.seconds > 0 else 0

    @property
    def mate_in(self):
        """Moves until mate (negative if we are being mated), or None."""
        if abs(self.score) < MATE_BOUND:
            return None
        moves = (MATE - abs(self.score) + 1) // 2
        return moves if self.score > 0 else -moves


class Searcher:
    use_lmr = True  # switched off only by benchmarks/ablation.py

    def __init__(self, tt_limit=300_000):
        self.tt = {}
        self.tt_limit = tt_limit  # caps memory use
        self.history = {}
        self.killers = [[0, 0] for _ in range(MAX_PLY + 1)]
        self.nodes = 0
        self._deadline = self._node_limit = None
        self._stop = False
        self._root_move, self._root_depth = None, 1

    def stop(self):
        self._stop = True

    def search(self, board, max_depth=MAX_PLY, time_limit=None, node_limit=None,
               exclude=(), on_info=None):
        start = time.perf_counter()
        self.nodes, self._stop = 0, False
        # Hard limit from the start: even depth 1 can explode in extreme positions.
        self._deadline = None if time_limit is None else start + time_limit * 1.5
        self._node_limit = None
        self._root_move = None
        self.killers = [[0, 0] for _ in range(MAX_PLY + 1)]
        self.history = {}
        self._exclude = frozenset(exclude)
        moves = [m for m in board.legal_moves() if m not in self._exclude]
        result = SearchResult()
        if not moves:
            result.score = -MATE if board.in_check() else 0
            return result
        result.move = self._order(board, moves, 0, 0)[0]
        result.pv = [result.move]
        root = len(board.stack)
        score = 0
        for depth in range(1, min(max_depth, MAX_PLY) + 1):
            self._root_depth = depth
            try:
                score = self._aspirate(board, depth, score)
            except _Timeout:
                self._unwind(board, root)
                if not result.depth and self._root_move is not None:
                    result.move, result.pv = self._root_move, [self._root_move]
                break
            result.move, result.score, result.depth = self._root_move, score, depth
            result.nodes = self.nodes
            result.seconds = time.perf_counter() - start
            result.pv = self._principal_variation(board, result.move, depth)
            if on_info:
                on_info(result)
            # After depth 1 the normal (tighter) limits take over.
            if time_limit is not None:
                self._deadline = start + time_limit
                if result.seconds > time_limit * 0.55:
                    break
            self._node_limit = node_limit
            if abs(score) >= MATE_BOUND and depth >= MATE - abs(score) + 2:
                break
        result.nodes = self.nodes
        result.seconds = time.perf_counter() - start
        return result

    @staticmethod
    def _unwind(board, root):
        """Take back the moves of an interrupted line."""
        while len(board.stack) > root:
            if board.stack[-1][0] is None:
                board.unmake_null()
            else:
                board.unmake()

    def score_moves(self, board, depth, margin, time_limit=None):
        """Score every legal move, best first (used by the weaker levels).

        Scores within `margin` of the best are exact; worse ones are upper bounds,
        which lets the search cut them off early.
        """
        start = time.perf_counter()
        self.nodes, self._stop = 0, False
        self._deadline = None if time_limit is None else start + time_limit
        self._node_limit = None
        self.killers = [[0, 0] for _ in range(MAX_PLY + 1)]
        self._exclude, self._root_depth = frozenset(), depth
        scored, best, root = [], -INF, len(board.stack)
        moves = self._order(board, board.legal_moves(), 0, 0)
        try:
            for m in moves:
                alpha = max(-INF, best - margin - 1)
                board.make(m)
                score = -self._negamax(board, depth - 1, -INF, -alpha, 1, False)
                board.unmake()
                best = max(best, score)
                scored.append(SearchResult(move=m, score=score, depth=depth, pv=[m]))
        except _Timeout:  # keep what was scored; likely moves were ordered first
            self._unwind(board, root)
            if not scored:
                scored.append(SearchResult(move=moves[0], pv=[moves[0]]))
        for result in scored:
            result.nodes, result.seconds = self.nodes, time.perf_counter() - start
        return sorted(scored, key=lambda r: r.score, reverse=True)

    def _aspirate(self, board, depth, guess):
        window = 40
        alpha, beta = (-INF, INF) if depth < 4 else (guess - window, guess + window)
        while True:
            score = self._negamax(board, depth, alpha, beta, 0, False)
            if score <= alpha:
                alpha = -INF if window > 300 else alpha - window
            elif score >= beta:
                beta = INF if window > 300 else beta + window
            else:
                return score
            window *= 4

    def _tick(self):
        self.nodes += 1
        if not self.nodes & 127:
            if (self._stop or (self._deadline and time.perf_counter() > self._deadline)
                    or (self._node_limit and self.nodes >= self._node_limit)):
                raise _Timeout

    def _negamax(self, board, depth, alpha, beta, ply, can_null):
        self._tick()
        in_check = board.in_check()
        if ply:
            if board.repetitions() or board.insufficient_material():
                return 0
            if board.halfmove >= 100 and not (in_check and not board.legal_moves()):
                return 0
            alpha, beta = max(alpha, -MATE + ply), min(beta, MATE - ply - 1)
            if alpha >= beta:
                return alpha
        if ply >= MAX_PLY:
            return evaluate(board)
        if in_check and ply < 2 * self._root_depth:  # bounded, or checks can chain forever
            depth += 1
        if depth <= 0:
            return self._quiesce(board, alpha, beta, ply)

        pv_node = beta - alpha > 1
        key = board.hash
        entry = self.tt.get(key)
        tt_move = 0
        if entry:
            e_depth, e_flag, e_score, tt_move = entry
            if ply and not pv_node and e_depth >= depth:
                if e_score > MATE_BOUND:
                    e_score -= ply
                elif e_score < -MATE_BOUND:
                    e_score += ply
                if (e_flag == EXACT or (e_flag == LOWER and e_score >= beta)
                        or (e_flag == UPPER and e_score <= alpha)):
                    return e_score

        if not in_check and not pv_node and abs(beta) < MATE_BOUND:
            static = evaluate(board)
            if depth <= 3 and static - 130 * depth >= beta:
                return static
            if can_null and depth >= 3 and static >= beta and self._has_pieces(board):
                board.make_null()
                score = -self._negamax(board, depth - 3 - depth // 5, -beta, -beta + 1, ply + 1, False)
                board.unmake_null()
                if score >= beta:
                    return beta

        moves = board.legal_moves()
        if not moves:
            return -MATE + ply if in_check else 0
        if not ply and self._exclude:
            moves = [m for m in moves if m not in self._exclude]
        moves = self._order(board, moves, tt_move, ply)

        original_alpha, best, best_move = alpha, -INF, 0
        killers = self.killers[ply]
        for i, m in enumerate(moves):
            quiet = not board.sq[(m >> 6) & 63] and m >> 15 != EN_PASSANT and not (m >> 12) & 7
            board.make(m)
            if i == 0:
                score = -self._negamax(board, depth - 1, -beta, -alpha, ply + 1, True)
            else:
                reduction = 0
                if self.use_lmr and depth >= 3 and i >= 3 and quiet and not in_check and m not in killers and not board.in_check():
                    reduction = min(1 + (i >= 8) + (depth >= 7), depth - 2)
                score = -self._negamax(board, depth - 1 - reduction, -alpha - 1, -alpha, ply + 1, True)
                if reduction and score > alpha:
                    score = -self._negamax(board, depth - 1, -alpha - 1, -alpha, ply + 1, True)
                if alpha < score < beta:
                    score = -self._negamax(board, depth - 1, -beta, -alpha, ply + 1, True)
            board.unmake()

            if score > best:
                best, best_move = score, m
                if not ply and (score > alpha or i == 0):
                    self._root_move = m
            alpha = max(alpha, score)
            if alpha >= beta:
                if quiet:
                    if m != killers[0]:
                        killers[1], killers[0] = killers[0], m
                    self.history[m] = self.history.get(m, 0) + depth * depth
                break

        if ply or not self._exclude:
            flag = UPPER if best <= original_alpha else LOWER if best >= beta else EXACT
            stored = best + ply if best > MATE_BOUND else best - ply if best < -MATE_BOUND else best
            if len(self.tt) >= self.tt_limit:
                self.tt.clear()
            self.tt[key] = (depth, flag, stored, best_move)
        return best

    def _quiesce(self, board, alpha, beta, ply, captures=0):
        """Search captures until the position is quiet (avoids the horizon effect)."""
        self._tick()
        if ply >= MAX_PLY:
            return evaluate(board)
        in_check = board.in_check()
        if in_check:
            moves = board.legal_moves()
            if not moves:
                return -MATE + ply
            stand = -INF
        else:
            stand = evaluate(board)
            if stand >= beta or captures >= MAX_CAPTURE_PLIES:
                return stand
            alpha = max(alpha, stand)
            moves = board.legal_moves(captures_only=True)
        best = stand
        for m in self._order(board, moves, 0, ply):
            if not in_check and not (m >> 12) & 7:
                victim = abs(board.sq[(m >> 6) & 63]) or PAWN
                if stand + MG_VALUE[victim] + 200 < alpha:
                    continue
            board.make(m)
            score = -self._quiesce(board, -beta, -alpha, ply + 1, captures + 1)
            board.unmake()
            if score > best:
                best = score
                if score > alpha:
                    alpha = score
                    if alpha >= beta:
                        break
        return best

    def _order(self, board, moves, tt_move, ply):
        sq, history = board.sq, self.history
        k1, k2 = self.killers[ply]

        def score(m):
            if m == tt_move:
                return 10_000_000
            victim = abs(sq[(m >> 6) & 63]) or (PAWN if m >> 15 == EN_PASSANT else 0)
            promo = (m >> 12) & 7
            if victim or promo:
                attacker = abs(sq[m & 63])
                return 1_000_000 + 10 * (MG_VALUE[victim] + MG_VALUE[promo]) - attacker
            if m == k1:
                return 900_000
            if m == k2:
                return 800_000
            return min(history.get(m, 0), 700_000)

        return sorted(moves, key=score, reverse=True)

    @staticmethod
    def _has_pieces(board):
        """Null move is unsound in pawn-only endings (zugzwang)."""
        side = board.side
        return any(PAWN < p * side < KING for p in board.sq)

    def _principal_variation(self, board, first, depth):
        pv, m, made = [], first, 0
        while m and len(pv) < depth and m in board.legal_moves():
            pv.append(m)
            board.make(m)
            made += 1
            if board.repetitions():
                break
            entry = self.tt.get(board.hash)
            m = entry[3] if entry else 0
        for _ in range(made):
            board.unmake()
        return pv
