# Journal SQLite file: one connection, one runs table.
#
#   Store(path)
#     create → pending, with the mission text
#     ready(synthesis, tokens)
#     fail(code, message, tokens) / expire → failed
#     list_reports → summary rows, including the mission and the token total
#     get_report → detail row
#
#   status: pending | ready | failed
#   origin: auto | manual
#
# Cursor for the next auto period: latest ready auto until_at.
#
import sqlite3
from datetime import datetime, timedelta, timezone


class Store:
    def __init__(self, path):
        self._conn = sqlite3.connect(path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS runs (
                id TEXT PRIMARY KEY,
                origin TEXT NOT NULL,
                scope_kind TEXT NOT NULL,
                scope_name TEXT,
                window TEXT,
                until_at TEXT NOT NULL,
                status TEXT NOT NULL,
                prompt TEXT NOT NULL,
                synthesis TEXT,
                code TEXT,
                message TEXT,
                tokens INTEGER,
                created_at TEXT NOT NULL
            )
            """
        )
        columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(runs)")}
        if "tokens" not in columns:
            self._conn.execute("ALTER TABLE runs ADD COLUMN tokens INTEGER")
        self._conn.commit()

    def close(self):
        self._conn.close()

    def create(self, run_id, origin, scope, window, until, prompt, created_at):
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO runs (
                    id, origin, scope_kind, scope_name, window, until_at,
                    status, prompt, synthesis,
                    code, message, created_at
                ) VALUES (
                    ?, ?, ?, ?, ?, ?,
                    'pending', ?, NULL,
                    NULL, NULL, ?
                )
                """,
                (
                    run_id,
                    origin,
                    scope.kind,
                    scope.name,
                    window,
                    until,
                    prompt,
                    created_at,
                ),
            )

    def pending(self, run_id):
        row = self._conn.execute(
            "SELECT * FROM runs WHERE id = ? AND status = 'pending'",
            (run_id,),
        ).fetchone()
        return row

    def auto_pending(self):
        row = self._conn.execute(
            """
            SELECT 1 FROM runs
            WHERE origin = 'auto' AND status = 'pending'
            LIMIT 1
            """
        ).fetchone()
        return row is not None

    def latest_auto_until(self):
        row = self._conn.execute(
            """
            SELECT until_at FROM runs
            WHERE origin = 'auto' AND status = 'ready'
            ORDER BY created_at DESC, rowid DESC
            LIMIT 1
            """
        ).fetchone()
        if row is None:
            return None
        return row["until_at"]

    def ready(self, run_id, synthesis, tokens):
        with self._conn:
            cur = self._conn.execute(
                """
                UPDATE runs
                SET status = 'ready', synthesis = ?,
                    code = NULL, message = NULL, tokens = ?
                WHERE id = ? AND status = 'pending'
                """,
                (synthesis, tokens, run_id),
            )
        return cur.rowcount == 1

    def fail(self, run_id, code, message, tokens):
        with self._conn:
            cur = self._conn.execute(
                """
                UPDATE runs
                SET status = 'failed', code = ?, message = ?,
                    synthesis = NULL, tokens = ?
                WHERE id = ? AND status = 'pending'
                """,
                (code, message, tokens, run_id),
            )
        return cur.rowcount == 1

    def expire(self, timeout_seconds):
        cutoff = (
            datetime.now(timezone.utc) - timedelta(seconds=timeout_seconds)
        ).isoformat()
        with self._conn:
            cur = self._conn.execute(
                """
                UPDATE runs
                SET status = 'failed', code = 'EXPIRED', message = 'Run timed out.',
                    synthesis = NULL
                WHERE status = 'pending' AND created_at < ?
                """,
                (cutoff,),
            )
        return cur.rowcount

    def list_reports(self):
        rows = self._conn.execute(
            "SELECT * FROM runs ORDER BY created_at DESC, rowid DESC"
        ).fetchall()
        return [self._summary(row) for row in rows]

    def get_report(self, run_id):
        row = self._conn.execute(
            "SELECT * FROM runs WHERE id = ?",
            (run_id,),
        ).fetchone()
        if row is None:
            raise KeyError(run_id)
        return self._detail(row)

    def _summary(self, row):
        """list_reports row: id, at, origin, scope, window, status, prompt, tokens."""
        return {
            "id": row["id"],
            "at": row["created_at"],
            "origin": row["origin"],
            "scope": self._row_scope(row),
            "window": row["window"],
            "status": row["status"],
            "prompt": row["prompt"],
            "tokens": row["tokens"],
        }

    def _detail(self, row):
        """get_report row: summary, synthesis, and error."""
        report = self._summary(row)
        report["synthesis"] = row["synthesis"]
        report["code"] = row["code"]
        report["message"] = row["message"]
        return report

    def _row_scope(self, row):
        if row["scope_kind"] == "system":
            return {"kind": "system"}
        return {"kind": row["scope_kind"], "name": row["scope_name"]}
