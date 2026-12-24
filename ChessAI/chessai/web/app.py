"""REST API and static front end.

The API is stateless: the browser sends the start position and move list with
each request, so a refresh or server restart never corrupts a game.
"""
import os
import threading
from pathlib import Path

from flask import Flask, Response, jsonify, request
from werkzeug.exceptions import HTTPException

from .. import coach, engine, game, report
from ..db import GameStore
from ..search import Searcher


def create_app(db_path=None):
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024  # reports carry the analysis
    store = GameStore(db_path or os.environ.get("CHESSAI_DB") or Path.cwd() / "games.db")
    search_lock = threading.Lock()  # one search at a time keeps CPU use bounded
    suggestions = []  # running (searcher, cancel) pairs; anything else takes priority

    def interrupt_suggestions():
        for searcher, cancel in list(suggestions):
            cancel.set()
            searcher.stop()

    def body():
        try:
            data = request.get_json(silent=True)
        except RecursionError:
            data = None
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        return data

    def level_of(data):
        level = data.get("level", 3)
        if type(level) is not int or level not in engine.LEVELS:
            raise ValueError("level must be 1-5")
        return level

    def replay(data):
        return game.load(data.get("variant", "standard"), data.get("fen"), data.get("moves", []))

    def state(data, board, sans):
        over, result, reason = board.status()
        return {
            "fen": board.fen(),
            "width": board.width,
            "turn": "white" if board.side == 1 else "black",
            "legal": [] if over else [board.uci(m) for m in board.legal_moves()],
            "moves": list(data.get("moves", [])),
            "san": sans,
            "check": board.in_check(),
            "over": over,
            "result": result,
            "reason": reason,
        }

    @app.errorhandler(ValueError)
    def bad_request(error):
        return jsonify(error=str(error)), 400

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify(error=error.description), error.code

    @app.after_request
    def secure_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'self'"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.post("/api/state")
    def get_state():
        data = body()
        return jsonify(state(data, *replay(data)))

    @app.post("/api/move")
    def engine_move():
        data = body()
        level = level_of(data)
        board, sans = replay(data)
        if board.status()[0]:
            raise ValueError("the game is already over")
        interrupt_suggestions()
        with search_lock:
            move, info = engine.choose_move(board, level)
        uci = board.uci(move)
        sans.append(board.san(move))
        board.make(move)
        out = state(data, board, sans)
        out["moves"].append(uci)
        out.update(engine=info, played=uci)
        return jsonify(out)

    @app.post("/api/analyse")
    def analyse():
        data = body()
        board, _ = replay(data)
        interrupt_suggestions()
        with search_lock:
            results = engine.analyse(board, lines=3)
        lines = []
        for r in results:
            info = engine.describe(board, r)
            info["move"] = board.uci(r.move)
            lines.append(info)
        return jsonify(lines=lines)

    @app.post("/api/review")
    def review():
        """Review one move, so the browser can show progress over a whole game."""
        data = body()
        moves, index = data.get("moves"), data.get("index")
        if not isinstance(moves, list) or type(index) is not int or not 0 <= index < len(moves):
            raise ValueError("index must point at a move")
        board, _ = game.load(data.get("variant", "standard"), data.get("fen"), moves[:index])
        move = board.parse_uci(moves[index])
        interrupt_suggestions()
        with search_lock:
            return jsonify(engine.review_move(board, move, searcher=Searcher()))

    @app.post("/api/games")
    def save_game():
        data = body()
        level = level_of(data)
        human = data.get("human", "white")
        if human not in ("white", "black", "both"):
            raise ValueError("human must be white, black or both")
        variant, fen = data.get("variant", "standard"), data.get("fen")
        board, sans = replay(data)
        if not sans:
            raise ValueError("there are no moves to save")
        _, result, reason = board.status()
        text = game.pgn(variant, fen, sans, result, human, level)
        start = game.load(variant, fen)[0].fen()
        game_id = store.save(variant, level, human, result, reason or "unfinished",
                             start, data.get("moves", []), text,
                             report.clean_times(data.get("times"), len(sans)))
        return jsonify(id=game_id, pgn=text), 201

    @app.post("/api/pgn")
    def export_pgn():
        data = body()
        human = "black" if data.get("human") == "black" else "white"
        board, sans = replay(data)
        return jsonify(pgn=game.pgn(data.get("variant", "standard"), data.get("fen"), sans,
                                    board.status()[1], human, level_of(data)))

    @app.post("/api/import")
    def import_pgn():
        return jsonify(game.from_pgn(body().get("pgn")))

    @app.post("/api/suggest")
    def suggest():
        data = body()
        board, _ = replay(data)
        square = data.get("square")
        if square is not None and (not isinstance(square, str) or len(square) != 2):
            raise ValueError("bad square")
        if board.status()[0]:
            raise ValueError("the game is already over")
        interrupt_suggestions()
        job = (Searcher(), threading.Event())
        suggestions.append(job)
        searcher, cancel = job
        try:
            with search_lock:
                out = {} if cancel.is_set() else coach.suggest(board, square, searcher, cancel.is_set)
            out["cancelled"] = cancel.is_set()
            return jsonify(out)
        finally:
            suggestions.remove(job)

    @app.post("/api/replay")
    def replay_game():
        data = body()
        return jsonify(report.replay(data.get("variant", "standard"), data.get("fen"), data.get("moves", [])))

    @app.post("/api/analyse-move")
    def analyse_move():
        data = body()
        moves, index = data.get("moves"), data.get("index")
        if not isinstance(moves, list) or type(index) is not int or not 0 <= index < len(moves):
            raise ValueError("index must point at a move")
        board, _ = game.load(data.get("variant", "standard"), data.get("fen"), moves[:index])
        move = board.parse_uci(moves[index])
        interrupt_suggestions()
        with search_lock:
            return jsonify(coach.analyse_move(board, move))

    def report_parts(data):
        replayed = report.replay(data.get("variant", "standard"), data.get("fen"), data.get("moves", []))
        count = len(replayed["plies"])
        if not count:
            raise ValueError("there are no moves to report on")
        return (replayed, report.clean_analysis(data.get("analysis"), count),
                report.clean_times(data.get("times"), count))

    @app.post("/api/report")
    def report_summary():
        replayed, analysis, times = report_parts(body())
        return jsonify(sides=report.summarise(replayed["plies"], analysis, times))

    @app.post("/api/report.pdf")
    def report_pdf():
        data = body()
        replayed, analysis, times = report_parts(data)
        offset = data.get("tz")
        offset = offset if type(offset) is int and -900 <= offset <= 900 else 0
        human = data.get("human") if data.get("human") in ("white", "black", "both") else "white"
        document = report.build_pdf(replayed, analysis, times, level_of(data), human, offset)
        return Response(document, mimetype="application/pdf",
                        headers={"Content-Disposition": "attachment; filename=chessai-report.pdf"})

    @app.get("/api/games")
    def list_games():
        return jsonify(games=store.recent(), stats=store.stats())

    @app.get("/api/games/<int:game_id>")
    def get_game(game_id):
        found = store.get(game_id) if game_id < 2 ** 62 else None
        return (jsonify(found), 200) if found else (jsonify(error="not found"), 404)

    @app.delete("/api/games/<int:game_id>")
    def delete_game(game_id):
        ok = game_id < 2 ** 62 and store.delete(game_id)
        return ("", 204) if ok else (jsonify(error="not found"), 404)

    return app
