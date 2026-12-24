# Interview preparation guide

Read this with the code open. Interviewers go past the headline quickly, and a project you can explain line by line helps far more than a bigger one you cannot. If asked, say honestly that you used AI assistance, then show that you understand and can change the code.

## 1. Your pitch

**30 seconds:** "I built a chess engine with a web interface in Python. It searches moves with alpha-beta pruning and several optimisations, explains its evaluation, reviews your game for mistakes, and stores results in SQLite behind a Flask REST API. Move generation is verified against published perft counts."

**2 minutes:** add one design decision (stateless API), one measurement (move ordering cuts the search about 22 times at depth 5) and one bug you fixed (section 6).

## 2. Map of the code

| File | What it does |
|---|---|
| `chessai/board.py` | Board, legal moves, make/unmake, FEN, SAN, draw rules |
| `chessai/evaluate.py` | Scores a position |
| `chessai/search.py` | Chooses the best move |
| `chessai/engine.py` | Difficulty levels, opening book, multi-line analysis, game review |
| `chessai/game.py` | Replays a move list, reads and writes PGN |
| `chessai/coach.py` | Live suggestions and the reasons given for weak moves |
| `chessai/report.py`, `pdf.py` | Game report and a small PDF writer |
| `chessai/db.py` | SQLite storage |
| `chessai/web/app.py` | REST API |
| `chessai/web/static/` | Front end in plain HTML, CSS and JavaScript |
| `chessai/uci.py` | Protocol used by chess GUIs |

**Path of one move:** click, then `POST /api/state` (validate), then `POST /api/move`, which replays the game, searches, and returns the new position with the engine's statistics.

## 3. Core ideas in plain words

- **Minimax:** assume both sides play their best move; pick the move whose worst outcome is best.
- **Negamax:** the same thing written once, because my score is minus your score.
- **Alpha-beta pruning:** stop examining a move once it is proven worse than one already found. Same answer as minimax. With perfect ordering it needs about the square root of the positions.
- **Move ordering:** try likely-good moves first (stored best move, captures of big pieces by small ones, "killer" moves, history).
- **Iterative deepening:** search depth 1, 2, 3 and so on. There is always an answer when time runs out, and each depth improves the ordering of the next.
- **Transposition table:** a hash map of positions already searched, because different move orders reach the same position.
- **Zobrist hashing:** one random 64-bit number per (piece, square), XORed together. A move updates the hash in a few XORs.
- **Quiescence search:** do not stop in the middle of an exchange of captures.
- **Null-move pruning:** if passing the turn still looks winning, cut the branch. Disabled in pawn endings, where being forced to move can lose.
- **Late move reductions:** search moves low in the ordering less deeply, and re-search if one turns out well.
- **Tapered evaluation:** blend middlegame and endgame scores by the material left (a king should hide early and advance late).
- **Perft:** count all move sequences to a depth and compare with published numbers. One wrong castling or en passant rule changes the count.

## 4. Likely questions

**Why Python? It is slow.** Quick to build and read. It searches tens of thousands of positions per second, while C++ engines reach millions. The algorithms are the same; a rewrite of move generation in C++ would be the next step.

**Time complexity?** Minimax is O(b^d), with branching factor b of about 35 and depth d. Alpha-beta with good ordering approaches O(b^(d/2)).

**Why make/unmake instead of copying the board?** Copying allocates on every node. Unmake restores a few values from a stack.

**Where is the AI?** Adversarial search with a heuristic evaluation is classical AI. It does not use machine learning. A natural extension is tuning the evaluation weights from game data.

**How do you stop bad input crashing the server?** Every request is validated; errors become HTTP 400 with a message. SQL uses `?` parameters, so input is never run as SQL. The page builds elements with `textContent`, not `innerHTML`, which blocks script injection.

**Why is the API stateless?** The browser sends the move list each time, so restarts and multiple tabs cannot corrupt a game. The cost is replaying moves on each request, which takes milliseconds here.

**How would you scale it?** Run several server processes behind a load balancer (easy because it is stateless), move searches to a job queue, and replace SQLite with PostgreSQL.

**What happens with two users at once?** A lock allows one search at a time to keep CPU use bounded, so the second waits. Python's GIL means threads would not search in parallel anyway.

**How are suggestions for one piece produced?** The search has an `exclude` list at the root. Excluding every move except that piece's gives its best moves, and excluding each result in turn gives the next best.

**How does it explain a mistake?** `coach.explain` checks facts in order of importance: missed mate, allowed mate, material left to be captured or not taken, then development, castling or the evaluation term that differs most.

**What if a suggestion is still computing when you move?** The server stops it, so the engine's reply is not delayed. Each running suggestion has a cancel flag.

**How did you add timestamps without breaking saved games?** A migration: `ALTER TABLE ... ADD COLUMN` with a default, only if the column is missing.

## 5. Topics to link to the project

- **OOP:** `Board`, `Searcher` and `GameStore` encapsulate state and behaviour. `benchmarks/ablation.py` uses inheritance and method overriding to switch features off. `SearchResult` is a dataclass with computed properties.
- **Exceptions:** `_Timeout` unwinds a deep recursion; `ValueError` maps to HTTP 400.
- **Data structures:** list (board), stack (undo), hash map (transposition table, opening book), set (pin lines), tuple (precomputed rays).
- **DBMS:** open `db.py` and explain the primary key, `CHECK` constraints, parameterised queries, transactions (`with conn`), and the `GROUP BY` query in `stats()`.
- **Practise in SQL:** "games won per level", "latest 5 losses", "level with the most draws".
- **HTTP:** GET, POST, DELETE; status codes 200, 201, 204, 400, 404.

## 6. Bugs found and fixed (good "challenge you faced" answers)

1. **Easy levels were the slowest** (12 to 20 seconds). They ran one full search per legal move. Fixed by scoring all moves in one pass with a pruning window.
2. **Evaluation favoured one colour by a point** in many positions. Python's `//` rounds toward minus infinity, so -25 // 24 is -2 while 25 // 24 is 1. Found by evaluating mirrored positions.
3. **Game review could run for a long time**: one search had a depth limit but no time limit.

4. **The engine could freeze** on positions with many queens: 51 seconds at the easiest level. Capture chains and check sequences grew without limit, and the first search depth ignored the clock. Fixed by capping both and enforcing a hard time limit. This is the best story to tell, because it shows you understand recursion that blows up.

Most have a test in `tests/`; the review time limit is in `engine.py`.

## 7. Resume bullets

Use only what you can explain.

- Built a chess engine and web app in Python (Flask, SQLite, JavaScript) using alpha-beta search with a transposition table, quiescence search and pruning heuristics.
- Measured a 22x reduction in positions searched from move ordering (depth 5, five positions).
- Verified move generation against published perft counts and wrote 100 automated tests covering rules, search and the REST API.
- Added game review that flags blunders, with PGN import and an evaluation graph.

## 8. What Capgemini asks

Candidate reports (Glassdoor, unofficial, and the process varies by drive) describe an online test with aptitude, English and technical MCQs (DBMS, OS, CS fundamentals), a coding round that decides eligibility for the 7.5 LPA Senior Analyst role, a communication assessment, then technical and HR interviews.

**The project helps in the interview. The coding round is what gets you there**, so practise arrays, strings, hashing, recursion, stacks, sorting and searching every day.

## 9. Practice before the interview

1. Change a piece value in `evaluate.py` and explain the effect.
2. Add a new saved-games statistic with SQL.
3. Explain `_negamax` line by line, out loud.
4. Run `python -m chessai perft 4` and explain the number 197281.
5. Draw an alpha-beta tree of depth 2 by hand and mark the pruned branch.

## 10. Putting it on GitHub

Create an empty repository named `chess-ai` on GitHub, then run this inside the project folder:

```bash
git init
git add .
git commit -m "ChessAI: chess engine and web app"
git branch -M main
git remote add origin https://github.com/YOUR-USERNAME/chess-ai.git
git push -u origin main
```

Open the Actions tab afterwards to see the tests run.
