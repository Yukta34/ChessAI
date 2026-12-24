"""The game report: replay data, summary and the downloadable PDF."""
import textwrap
from collections import Counter
from datetime import datetime, timedelta, timezone

from . import game
from .coach import NAMES, TIPS
from .pdf import PDF, fit

LABELS = ("best", "good", "inaccuracy", "mistake", "blunder")
WEAK = ("inaccuracy", "mistake", "blunder")
COLOURS = {"best": (0, 0, 0), "good": (0.1, 0.45, 0.2), "inaccuracy": (0.65, 0.5, 0),
           "mistake": (0.85, 0.4, 0), "blunder": (0.8, 0.05, 0.05)}
GREY = (0.4, 0.4, 0.4)


def replay(variant="standard", fen=None, moves=()):
    """Every position and move from the start."""
    game.load(variant, fen, moves)  # validates all input
    board, _ = game.load(variant, fen)
    positions, plies = [board.fen()], []
    for text in moves:
        m = board.parse_uci(text)
        source, target = m & 63, (m >> 6) & 63
        plies.append({
            "number": board.fullmove,
            "side": "White" if board.side == 1 else "Black",
            "san": board.san(m),
            "uci": text,
            "piece": NAMES[abs(board.sq[source])],
            "from": board.square_name(source),
            "to": board.square_name(target),
        })
        board.make(m)
        positions.append(board.fen())
    _, result, reason = board.status()
    return {"positions": positions, "plies": plies, "width": board.width,
            "result": result, "reason": reason or "game not finished"}


# ---------- checking data sent back by the browser ----------

def _whole(value, low, high):
    return type(value) in (int, float) and low <= value <= high


def clean_times(raw, count):
    """One {"at": ms since 1970, "spent": ms} or None per move; bad entries become None."""
    raw = raw if isinstance(raw, list) else []
    out = []
    for item in raw[:count]:
        if (isinstance(item, dict) and _whole(item.get("at"), 1, 4_102_444_800_000)
                and _whole(item.get("spent"), 0, 10**10)):
            out.append({"at": int(item["at"]), "spent": int(item["spent"])})
        else:
            out.append(None)
    return out + [None] * (count - len(out))


def _text(value, limit=240):
    if not isinstance(value, str):
        raise ValueError("bad analysis text")
    return value[:limit]


def _number(value):
    if not _whole(value, -10**7, 10**7):
        raise ValueError("bad analysis number")
    return int(value)


def clean_analysis(raw, count):
    if not isinstance(raw, list) or len(raw) != count:
        raise ValueError("the analysis does not match the game")
    out = []
    for item in raw:
        if not isinstance(item, dict) or item.get("label") not in LABELS:
            raise ValueError("bad analysis entry")
        alternatives = item.get("alternatives", [])
        if not isinstance(alternatives, list) or len(alternatives) > 3:
            raise ValueError("bad alternatives")
        options = []
        for alt in alternatives:
            if not isinstance(alt, dict) or not isinstance(alt.get("line"), list):
                raise ValueError("bad alternative")
            options.append({"uci": _text(alt.get("uci"), 5), "san": _text(alt.get("san"), 12),
                            "score": _number(alt.get("score")),
                            "line": [_text(x, 12) for x in alt["line"][:8]]})
        category = item.get("category")
        out.append({"label": item["label"], "loss": _number(item.get("loss")),
                    "score": _number(item.get("score")), "best": _text(item.get("best"), 12),
                    "advice": _text(item.get("advice")),
                    "category": category if isinstance(category, str) and category in TIPS else None,
                    "alternatives": options})
    return out


# ---------- summary ----------

def summarise(plies, analysis, times):
    """Counts, average loss, time used and improvement tips for each side."""
    sides = {}
    for side in ("White", "Black"):
        mine = [i for i, p in enumerate(plies) if p["side"] == side]
        labels = Counter(analysis[i]["label"] for i in mine)
        causes = Counter(analysis[i]["category"] for i in mine
                         if analysis[i]["category"] and analysis[i]["label"] in WEAK)
        timed = [times[i]["spent"] for i in mine if times[i]]
        sides[side] = {
            "moves": len(mine),
            **{label: labels[label] for label in LABELS},
            "average_loss": round(sum(analysis[i]["loss"] for i in mine) / len(mine) / 100, 2) if mine else 0,
            "seconds": round(sum(timed) / 1000) if timed else None,
            "tips": [f"{TIPS[cause]} ({n} time{'s' if n > 1 else ''})" for cause, n in causes.most_common()],
        }
    return sides


# ---------- PDF ----------

def duration(seconds):
    if seconds is None:
        return "-"
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def _when(entry, offset, pattern):
    """`offset` is JavaScript's getTimezoneOffset(): minutes from local time to UTC."""
    if not entry:
        return "-"
    utc = datetime.fromtimestamp(entry["at"] / 1000, tz=timezone.utc)
    return (utc - timedelta(minutes=offset)).strftime(pattern)


def _took(entry):
    if not entry:
        return "-"
    seconds = entry["spent"] / 1000
    return f"{seconds:.1f}s" if seconds < 60 else duration(seconds)


def _cost(loss):
    return "decisive" if loss >= 1000 else f"lost {loss / 100:.2f} pawns"


def _number_label(ply):
    return f"{ply['number']}." if ply["side"] == "White" else f"{ply['number']}..."


def _diagram(pdf, x, y, fen, cell, marks=()):
    """Draw a board. `marks` is a list of (square name, colour) to shade."""
    rows = fen.split()[0].split("/")
    shaded = dict(marks)
    for r, row in enumerate(rows):
        squares = "".join("." * int(c) if c.isdigit() else c for c in row)
        for f, piece in enumerate(squares):
            name = "abcdefgh"[f] + str(8 - r)
            colour = shaded.get(name, (0.93, 0.85, 0.72) if (r + f) % 2 == 0 else (0.69, 0.53, 0.39))
            pdf.rect(x + f * cell, y + r * cell, cell, cell, colour)
            if piece == ".":
                continue
            white = piece.isupper()
            cx, cy = x + (f + 0.5) * cell, y + (r + 0.5) * cell
            pdf.circle(cx, cy, cell * 0.4, (1, 1, 1) if white else (0.12, 0.12, 0.12), (0, 0, 0))
            size = cell * 0.55
            pdf.text(cx - size * 0.34, cy + size * 0.36, piece.upper(), size, True,
                     (0, 0, 0) if white else (1, 1, 1))


class _Writer:
    """Keeps a cursor and starts new pages when the current one is full."""

    def __init__(self):
        self.pdf, self.y = PDF(), 0
        self.page()

    def page(self):
        self.pdf.new_page()
        self.y = 50

    def room(self, height):
        if self.y + height > 805:
            self.page()
            return False
        return True

    def heading(self, text, keep=60):
        self.room(keep)
        self.y += 8
        self.pdf.text(40, self.y, text, 13, True)
        self.y += 18

    def paragraph(self, text, x=40, width=515, size=9, color=(0, 0, 0)):
        for line in textwrap.wrap(text, max(10, int(width / (size * 0.5)))):
            self.room(size + 3)
            self.pdf.text(x, self.y, line, size, False, color)
            self.y += size + 3


def build_pdf(data, analysis, times, level=3, human="white", offset=0):
    """`data` comes from replay(); `analysis` and `times` are already cleaned."""
    plies, positions = data["plies"], data["positions"]
    sides = summarise(plies, analysis, times)
    w = _Writer()
    pdf = w.pdf
    pdf.text(40, w.y, "ChessAI - Game Report", 20, True)
    w.y += 24
    players = ("Two players / analysis board" if human == "both"
               else f"You ({human.title()}) against the engine, level {level}")
    first = next((t for t in times if t), None)
    total = sum(t["spent"] for t in times if t) / 1000 if first else None
    for line in (f"Played: {_when(first, offset, '%d %b %Y, %H:%M')}  |  {players}",
                 f"Board: {'4x8 mini' if data['width'] == 4 else 'standard'}  |  "
                 f"Result: {data['result']} ({data['reason']})  |  Moves: {len(plies)}  |  "
                 f"Time: {duration(total)}"):
        w.paragraph(line, size=10)

    w.heading("Summary")
    columns = [40, 100, 145, 185, 225, 295, 350, 405, 475]
    for x, title in zip(columns, ("Side", "Moves", "Best", "Good", "Inaccuracy", "Mistake",
                                  "Blunder", "Avg loss", "Time used")):
        pdf.text(x, w.y, title, 9, True)
    w.y += 14
    for side, s in sides.items():
        values = [side, s["moves"], *(s[label] for label in LABELS), f"{s['average_loss']:.2f}",
                  duration(s["seconds"])]
        for x, value in zip(columns, values):
            pdf.text(x, w.y, value, 9)
        w.y += 13

    w.heading("How to improve")
    for side, s in sides.items():
        w.paragraph(f"{side}:", size=10)
        for tip in s["tips"] or ["No clear pattern of mistakes in this game."]:
            w.paragraph("- " + tip, x=52, width=500)

    w.heading("Every move from the start", keep=80)
    columns = [40, 72, 108, 160, 218, 272, 312, 355, 425]
    titles = ("No.", "Side", "Move", "From - to", "Clock", "Took", "Eval", "Verdict", "Better move")

    def header():
        for x, title in zip(columns, titles):
            w.pdf.text(x, w.y, title, 9, True)
        w.y += 14

    header()
    for i, (ply, a, t) in enumerate(zip(plies, analysis, times)):
        if not w.room(12):
            header()
        better = a["best"] if a["label"] != "best" else "-"
        values = [_number_label(ply), ply["side"], ply["san"], f"{ply['from']} - {ply['to']}",
                  _when(t, offset, "%H:%M:%S"), _took(t),
                  f"{a['score'] / 100:+.2f}", a["label"], better]
        for column, (x, value) in enumerate(zip(columns, values)):
            colour = COLOURS[a["label"]] if column == 7 else (0, 0, 0)
            pdf.text(x, w.y, value, 9, False, colour)
        w.y += 12

    w.heading("Better moves you could have played", keep=180)
    weak = [i for i, a in enumerate(analysis) if a["label"] != "best" and a["alternatives"]]
    if not weak:
        w.paragraph("No clearly better alternatives were found.")
    else:
        w.paragraph("Diagrams show the position before the move. Red: the move played. "
                    "Green: the best alternative.", color=GREY)
        w.y += 6
    for i in weak:
        ply, a = plies[i], analysis[i]
        w.room(150)
        top, best = w.y, a["alternatives"][0]["uci"]
        red, green = (0.93, 0.45, 0.4), (0.45, 0.78, 0.45)
        _diagram(pdf, 40, top, positions[i], 14,
                 [(ply["from"], red), (ply["to"], red), (best[:2], green), (best[2:4], green)])
        x = 40 + 14 * data["width"] + 14
        w.y = top + 10
        pdf.text(x, w.y, f"{_number_label(ply)} {ply['san']} ({ply['side']}) - {a['label']}, "
                         f"{_cost(a['loss'])}", 10, True, COLOURS[a["label"]])
        w.y += 15
        w.paragraph(a["advice"], x=x, width=555 - x)
        w.y += 4
        for alt in a["alternatives"]:
            pdf.text(x, w.y, fit(f"{alt['san']}  ({alt['score'] / 100:+.2f})   line: {' '.join(alt['line'])}",
                                 555 - x, 9), 9)
            w.y += 12
        w.y = max(w.y, top + 14 * 8) + 14

    w.page()
    pdf.text(40, w.y, "Every position, move by move", 13, True)
    w.y += 14
    captions = ["Start"] + [f"{_number_label(p)} {p['san']}" for p in plies]
    stamps = [""] + [_when(t, offset, "%H:%M:%S") if t else "" for t in times]
    for k, fen in enumerate(positions):
        column = k % 4
        if column == 0 and k:
            w.y += 120
        if column == 0:
            w.room(120)
        x = 40 + column * 132 + (8 - data["width"]) * 6
        marks = [] if not k else [(plies[k - 1][key], (0.95, 0.85, 0.3)) for key in ("from", "to")]
        _diagram(pdf, x, w.y, fen, 12, marks)
        pdf.text(x, w.y + 108, f"{captions[k]}   {stamps[k]}".strip(), 8)

    for number, _ in enumerate(pdf.pages, 1):
        pdf.pages[number - 1].append(b"BT /F1 8 Tf 0.4 0.4 0.4 rg 270 24 Td (Page %d of %d) Tj ET"
                                     % (number, len(pdf.pages)))
    return pdf.build()
