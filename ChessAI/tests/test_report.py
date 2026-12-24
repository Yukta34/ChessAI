import re
import zlib

import pytest

from chessai.board import Board
from chessai.coach import analyse_move, suggest
from chessai.db import SCHEMA, GameStore
from chessai.report import build_pdf, clean_analysis, clean_times, replay, summarise
from chessai.web.app import create_app

# 1.e4 e5 2.Qh5 Nc6 3.Bc4 Nf6 4.Qxf7#
SCHOLAR = ["e2e4", "e7e5", "d1h5", "b8c6", "f1c4", "g8f6", "h5f7"]
NOW = 1_800_000_000_000
TIMES = [{"at": NOW + 5000 * i, "spent": 5000} for i in range(len(SCHOLAR))]


@pytest.fixture
def client(tmp_path):
    return create_app(tmp_path / "r.db").test_client()


def analysed(moves, variant="standard"):
    board, out = Board(variant=variant), []
    for text in moves:
        move = board.parse_uci(text)
        out.append(analyse_move(board, move, seconds=0.15))
        board.make(move)
    return out


def pdf_text(document):
    """Check the file structure and return all text drawn on the pages."""
    assert document.startswith(b"%PDF-1.4") and document.rstrip().endswith(b"%%EOF")
    table = int(document.rsplit(b"startxref", 1)[1].split()[0])
    assert document[table:table + 4] == b"xref"
    for number, offset in enumerate(re.findall(rb"(\d{10}) 00000 n ", document), 1):
        assert document[int(offset):].startswith(b"%d 0 obj" % number)
    streams = re.findall(rb"stream\n(.*?)\nendstream", document, re.S)
    return b"\n".join(zlib.decompress(s) for s in streams).decode("cp1252")


def test_suggestions_for_the_position_and_for_one_piece():
    board = Board("4k3/8/8/3q4/8/8/3R4/4K3 w - - 0 1")
    overall = suggest(board)
    assert overall["moves"][0]["uci"] == "d2d5" and len(overall["moves"]) == 3
    king = suggest(board, "e1")
    assert king["piece"] == "king" and all(m["uci"].startswith("e1") for m in king["moves"])
    assert king["best"]["uci"] == "d2d5" and king["moves"][0]["label"] == "blunder"
    assert board.fen() == "4k3/8/8/3q4/8/8/3R4/4K3 w - - 0 1"


def test_analysis_names_the_missed_capture_and_the_hanging_piece():
    board = Board("4k3/8/8/3q4/8/8/3R4/4K3 w - - 0 1")
    missed = analyse_move(board, board.parse_uci("e1f1"), seconds=0.2)
    assert missed["label"] == "blunder" and missed["alternatives"][0]["san"].startswith("Rxd5")
    assert "queen" in missed["advice"]
    board = Board("4k3/8/8/3r4/8/8/8/3QK3 w - - 0 1")
    hung = analyse_move(board, board.parse_uci("d1d4"), seconds=0.2)
    assert hung["category"] == "hanging" and "undefended" in hung["advice"]


def test_analysis_of_a_short_game_and_its_report():
    analysis = analysed(SCHOLAR)
    assert analysis[5]["label"] == "blunder" and analysis[5]["category"] == "allowed_mate"
    assert analysis[6]["label"] == "best"
    data = replay(moves=SCHOLAR)
    assert len(data["positions"]) == 8 and data["result"] == "1-0"
    assert data["plies"][6] == {"number": 4, "side": "White", "san": "Qxf7#", "uci": "h5f7",
                                "piece": "queen", "from": "h5", "to": "f7"}
    cleaned = clean_analysis(analysis, 7)
    assert cleaned == analysis
    sides = summarise(data["plies"], cleaned, TIMES)
    assert sides["Black"]["blunder"] == 1 and sides["Black"]["tips"] and sides["White"]["seconds"] == 20
    text = pdf_text(build_pdf(data, cleaned, TIMES, 3, "white", -330))
    for expected in ("Game Report", "Every move from the start", "Qxf7#", "h5 - f7",
                     "Better moves you could have played", "Every position"):
        assert expected in text, expected
    assert "13:30:00" in text  # NOW shown in India time (UTC+05:30)


def test_long_mini_report_without_timestamps_spans_pages():
    moves, board = [], Board(variant="mini")
    while len(moves) < 90 and not board.status()[0]:
        move = sorted(board.legal_moves())[len(moves) % len(board.legal_moves())]
        moves.append(board.uci(move))
        board.make(move)
    fake = [{"label": "mistake", "loss": 200, "score": 0, "best": "Nb3", "advice": "word " * 40,
             "category": "positional", "alternatives": [
                 {"uci": "a1b2", "san": "Nb3", "score": 5, "line": ["Nb3"] * 6}]}] * len(moves)
    data = replay("mini", None, moves)
    document = build_pdf(data, clean_analysis(fake, len(moves)), clean_times(None, len(moves)))
    assert document.count(b"/Type /Page ") > 5
    assert f"of {document.count(b'/Type /Page ')}" in pdf_text(document)


def test_report_endpoints(client):
    body = {"moves": SCHOLAR[:2], "times": TIMES[:2], "tz": -330}
    assert len(client.post("/api/replay", json=body).get_json()["positions"]) == 3
    body["analysis"] = [client.post("/api/analyse-move", json={**body, "index": i}).get_json() for i in (0, 1)]
    assert client.post("/api/report", json=body).get_json()["sides"]["White"]["moves"] == 1
    reply = client.post("/api/report.pdf", json=body)
    assert reply.mimetype == "application/pdf" and "attachment" in reply.headers["Content-Disposition"]
    pdf_text(reply.data)
    assert client.post("/api/suggest", json={"moves": [], "square": "g1"}).get_json()["piece"] == "knight"


@pytest.mark.parametrize("url,extra", [
    ("/api/report.pdf", {}),
    ("/api/report.pdf", {"analysis": [{"label": "great"}]}),
    ("/api/report.pdf", {"analysis": [{"label": "best", "loss": "1", "score": 0, "best": "e4",
                                       "advice": "", "alternatives": []}]}),
    ("/api/report", {"analysis": [{"label": "best", "loss": 0, "score": 0, "best": "e4",
                                   "advice": "", "alternatives": [{"line": 5}]}]}),
    ("/api/suggest", {"square": 7}),
    ("/api/analyse-move", {"index": 4}),
])
def test_bad_report_input_is_a_400(client, url, extra):
    assert client.post(url, json={"moves": ["e2e4"], **extra}).status_code == 400


def test_odd_times_and_category_are_ignored(client):
    assert clean_times([{"at": "x"}, {"at": float("inf"), "spent": 1}, 5], 4) == [None] * 4
    entry = {"label": "best", "loss": 0, "score": 0, "best": "e4", "advice": "", "category": ["x"],
             "alternatives": []}
    assert clean_analysis([entry], 1)[0]["category"] is None


def test_timestamps_are_saved_and_old_databases_gain_the_column(tmp_path, client):
    saved = client.post("/api/games", json={"moves": SCHOLAR, "times": TIMES}).get_json()
    assert client.get(f"/api/games/{saved['id']}").get_json()["times"] == TIMES
    import sqlite3
    with sqlite3.connect(tmp_path / "old.db") as old:
        old.executescript(SCHEMA)
        old.execute("INSERT INTO games (variant, level, human, result, reason, start_fen, moves, pgn) "
                    "VALUES ('standard', 3, 'white', '1-0', 'checkmate', 'f', '[]', 'p')")
    old.close()
    assert GameStore(tmp_path / "old.db").get(1)["times"] == []


def test_opening_book_moves_are_not_criticised():
    board = Board()
    graded = analyse_move(board, board.parse_uci("e2e4"), seconds=0.15)
    assert graded["label"] == "best" and graded["alternatives"] == [] and "opening" in graded["advice"]
