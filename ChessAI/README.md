# ChessAI

A chess engine and web app written from scratch in Python. It plays standard chess and a 4×8 mini variant, explains its evaluation, and reviews your games.

## Features

- **Engine:** iterative-deepening alpha-beta with principal variation search, Zobrist transposition table, quiescence search, move ordering (MVV-LVA, killers, history), aspiration windows, null-move pruning, late move reductions and tapered evaluation
- **Full rules:** castling, en passant, promotion, checkmate, stalemate, threefold repetition, fifty-move rule, insufficient material
- **Web app:** click or drag to move, five difficulty levels, evaluation bar, best-three-lines hint, game review (best to blunder), evaluation graph and average loss per side, PGN import and export, undo, board flip, FEN start positions, saved games and statistics (SQLite)
- **Live coaching:** on your turn, the three strongest moves; select a piece to see the best moves for that piece only (can be switched off)
- **Game report:** step-by-step replay of every move for both sides with timestamps, a plain-language reason and better alternatives for each weak move, and PDF download (the PDF writer is part of the project, so no extra library)
- **Also:** terminal play, UCI protocol for chess GUIs, REST API

## Run

Needs Python 3.9 or newer (tested on 3.11 to 3.13). The first run installs Flask, so it needs internet once.

- **Windows:** double-click `run.bat`
- **macOS / Linux:** `bash run.sh`

The app opens at http://127.0.0.1:5000 (or the next free port). Stop it with Ctrl+C.

Manual setup and other modes:

```bash
pip install -r requirements.txt
python -m chessai                 # web app
python -m chessai play --level 2  # terminal
python -m chessai uci             # for Arena, CuteChess and similar
python -m chessai perft 4         # expect 197281
python -m chessai bench           # search speed on your machine
```

Docker (a `Dockerfile` is included but has not been build-tested):
`docker build -t chessai . && docker run -p 127.0.0.1:5000:5000 chessai`

## Architecture

```
Browser (HTML/CSS/JS)
      |  JSON over HTTP
Flask REST API  (web/app.py) ---- SQLite (db.py)
      |
engine.py: levels, book, analysis, review
      |
search.py <---> evaluate.py
      |
board.py: move generation and rules
```

The API is stateless: each request carries the start position and move list.

## API

| Method and path | Purpose |
|---|---|
| `POST /api/state` | Validate a game; return position and legal moves |
| `POST /api/move` | Engine reply (`level` 1 to 5) |
| `POST /api/analyse` | Best three lines |
| `POST /api/review` | Grade one move (`index`) |
| `POST /api/pgn` | Export PGN |
| `POST /api/import` | Read a PGN (`pgn`) |
| `POST /api/suggest` | Strongest moves now (`square` limits them to one piece) |
| `POST /api/replay` | All positions and moves from the start |
| `POST /api/analyse-move` | Grade, reason and better moves for one move (`index`) |
| `POST /api/report`, `/api/report.pdf` | Summary and PDF (`analysis`, `times`, `tz`) |
| `GET, POST /api/games` | List or save games |
| `GET, DELETE /api/games/<id>` | Load or delete a game |

Request body: `{"variant": "standard", "fen": null, "moves": ["e2e4"], "level": 3}`

## Testing

```bash
pip install pytest
pytest -q
```

100 tests (98 run, 2 skip the slowest difficulty level) cover move generation against published perft counts, randomised make/unmake consistency, mates and endgames, PGN round trips, the API with bad input, UCI, and regressions.

Deeper perft runs, not part of the suite, also match the published counts: 4,865,609 (start position, depth 5), 4,085,603 (Kiwipete, depth 4) and four further positions.

Browser end-to-end check (needs `pip install playwright` and `playwright install chromium`):
`python tests/e2e/browser_check.py`

Tested on Linux with Chromium. `run.bat` has not been run on Windows.

## Measurements

Positions searched at depth 5, summed over five positions (`python benchmarks/ablation.py 5`):

| Configuration | Positions | Relative |
|---|---|---|
| All techniques | 40,436 | 1.00× |
| Without transposition table | 82,403 | 2.04× |
| Without move ordering | 892,282 | 22.07× |
| Without null-move pruning | 42,914 | 1.06× |
| Without late move reductions | 220,169 | 5.44× |

Fewer positions does not by itself prove stronger play, since pruning can miss things.

### Match against the reference bot

40 games on the 4×8 board, 0.3 s per move limit, each random opening played with both colours:

| Wins | Draws | Losses | Score |
|---|---|---|---|
| 8 | 32 | 0 | 60% |

Average time used per move: ChessAI 0.229 s, reference 0.240 s. Read with care: the reference bot was run through an adapter on this project's move generator and rules (its original board code is not published), the start position is this project's choice, and 40 games is a small sample. Most draws were closed or low-material positions.

To repeat it: `python benchmarks/vs_reference.py path/to/B23CM1044.py --games 40` (times vary, so results will too).

## Limitations

- Suggestions and report advice come from short searches (under a second per line), so they can be wrong in deep positions. Reasons are rule-based, not written by a language model.
- Pure Python: tens of thousands of positions per second, far below C++ engines.
- Hand-written evaluation weights, not tuned from data. No Elo rating has been measured.
- Built for local, single-user use. The server is Flask's development server and there are no accounts.

## Mini variant

4 files × 8 ranks with king, knight, bishops and pawns. Pawns promote to bishop or knight. The start position `nbkb/pppp/4/4/4/4/PPPP/NBKB` is this project's own choice; change it in `chessai/board.py`.

## Credits

The idea and the 4×8 board come from [nikhil3350/AI_chess_engine](https://github.com/nikhil3350/AI_chess_engine), a single-file bot. This project's code was written separately.
