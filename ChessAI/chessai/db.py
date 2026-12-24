"""SQLite storage for finished and saved games."""
import json
import sqlite3
from contextlib import closing

SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    played_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    variant    TEXT    NOT NULL,
    level      INTEGER NOT NULL CHECK (level BETWEEN 1 AND 5),
    human      TEXT    NOT NULL CHECK (human IN ('white', 'black', 'both')),
    result     TEXT    NOT NULL CHECK (result IN ('1-0', '0-1', '1/2-1/2', '*')),
    reason     TEXT    NOT NULL,
    start_fen  TEXT    NOT NULL,
    moves      TEXT    NOT NULL,
    pgn        TEXT    NOT NULL
);
"""


class GameStore:
    def __init__(self, path):
        self.path = str(path)
        self._run(lambda c: c.executescript(SCHEMA))
        self._run(self._upgrade)
        self._run(self._add_times)

    @staticmethod
    def _add_times(conn):
        """Move timestamps arrived later: add the column to existing databases."""
        if "times" not in [column[1] for column in conn.execute("PRAGMA table_info(games)")]:
            conn.execute("ALTER TABLE games ADD COLUMN times TEXT NOT NULL DEFAULT '[]'")

    @staticmethod
    def _upgrade(conn):
        """The first release rejected human='both'; rebuild such a table, keeping its rows."""
        sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'games'").fetchone()[0]
        if "'both'" not in sql:
            conn.executescript("BEGIN; ALTER TABLE games RENAME TO games_old;" + SCHEMA +
                               "INSERT INTO games SELECT * FROM games_old; DROP TABLE games_old; COMMIT;")

    def _run(self, work):
        with closing(sqlite3.connect(self.path, timeout=5)) as conn:
            conn.row_factory = sqlite3.Row
            with conn:  # commits or rolls back
                return work(conn)

    def save(self, variant, level, human, result, reason, start_fen, moves, pgn, times=()):
        return self._run(lambda c: c.execute(
            "INSERT INTO games (variant, level, human, result, reason, start_fen, moves, pgn, times) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (variant, level, human, result, reason, start_fen, json.dumps(moves), pgn,
             json.dumps(list(times)))).lastrowid)

    def recent(self, limit=20):
        rows = self._run(lambda c: c.execute(
            "SELECT id, played_at, variant, level, human, result, reason FROM games "
            "ORDER BY id DESC LIMIT ?", (limit,)).fetchall())
        return [dict(r) for r in rows]

    def get(self, game_id):
        row = self._run(lambda c: c.execute("SELECT * FROM games WHERE id = ?", (game_id,)).fetchone())
        if row is None:
            return None
        game = dict(row)
        game["moves"] = json.loads(game["moves"])
        game["times"] = json.loads(game["times"])
        return game

    def delete(self, game_id):
        return self._run(lambda c: c.execute("DELETE FROM games WHERE id = ?", (game_id,)).rowcount) > 0

    def stats(self):
        """Human win/loss/draw totals per difficulty level."""
        rows = self._run(lambda c: c.execute("""
            SELECT level,
                   SUM((result = '1-0' AND human = 'white') OR (result = '0-1' AND human = 'black')) AS wins,
                   SUM((result = '0-1' AND human = 'white') OR (result = '1-0' AND human = 'black')) AS losses,
                   SUM(result = '1/2-1/2') AS draws
            FROM games WHERE result <> '*' AND human <> 'both' GROUP BY level ORDER BY level""").fetchall())
        return [dict(r) for r in rows]
