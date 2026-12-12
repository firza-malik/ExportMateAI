"""Local SQLite research history.

Stores only a SUMMARY of each run (company names, scores, public contacts). Scraped page
text, evidence quotes and email drafts are never saved. Every query is filtered by the
browser-session id, so one session cannot read another session's runs.
All SQL uses parameters (no string building).
"""
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

from agent.buyer_analyzer import AnalyzedLead
from models.schemas import ExportQuery

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "history.db"
RELEVANT = {"Highly Relevant", "Potentially Relevant"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    product TEXT NOT NULL,
    country TEXT NOT NULL,
    buyer_types TEXT NOT NULL,
    n_companies INTEGER NOT NULL,
    n_relevant INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_runs_session ON runs(session_id);
CREATE TABLE IF NOT EXISTS run_leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    domain TEXT NOT NULL,
    display_name TEXT NOT NULL,
    website TEXT NOT NULL,
    score INTEGER NOT NULL,
    category TEXT NOT NULL,
    role TEXT NOT NULL,
    emails TEXT NOT NULL,
    phones TEXT NOT NULL
);
"""


class HistoryStore:
    def __init__(self, path: Path = DB_PATH) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._open() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def save_run(self, session_id: str, query: ExportQuery, leads: list[AnalyzedLead],
                 researched_at: datetime) -> int:
        n_relevant = sum(1 for l in leads if l.analysis and l.analysis.match_category in RELEVANT)
        with self._open() as conn:
            cur = conn.execute(
                "INSERT INTO runs (session_id, created_at, product, country, buyer_types,"
                " n_companies, n_relevant) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (session_id, researched_at.strftime("%Y-%m-%d %H:%M UTC"), query.product_name,
                 query.country, ", ".join(query.buyer_types), len(leads), n_relevant),
            )
            run_id = int(cur.lastrowid)
            conn.executemany(
                "INSERT INTO run_leads (run_id, domain, display_name, website, score, category,"
                " role, emails, phones) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(run_id, l.company.candidate.domain, l.company.candidate.display_name,
                  l.company.candidate.homepage,
                  l.analysis.score if l.analysis else 0,
                  l.analysis.match_category if l.analysis else "Not analysed",
                  l.analysis.company_role if l.analysis else "unclear",
                  ", ".join(l.company.contacts.emails), ", ".join(l.company.contacts.phones))
                 for l in leads],
            )
        return run_id

    def list_runs(self, session_id: str) -> list[dict]:
        with self._open() as conn:
            rows = conn.execute(
                "SELECT id, created_at, product, country, buyer_types, n_companies, n_relevant"
                " FROM runs WHERE session_id = ? ORDER BY id DESC", (session_id,)).fetchall()
        return [dict(r) for r in rows]

    def get_leads(self, session_id: str, run_id: int) -> list[dict]:
        with self._open() as conn:
            rows = conn.execute(
                "SELECT l.domain, l.display_name, l.website, l.score, l.category, l.role,"
                " l.emails, l.phones FROM run_leads l JOIN runs r ON r.id = l.run_id"
                " WHERE r.session_id = ? AND r.id = ? ORDER BY l.score DESC",
                (session_id, run_id)).fetchall()
        return [dict(r) for r in rows]

    def clear(self, session_id: str) -> int:
        """Delete this session's saved runs. Returns how many runs were deleted."""
        with self._open() as conn:
            conn.execute("DELETE FROM run_leads WHERE run_id IN"
                         " (SELECT id FROM runs WHERE session_id = ?)", (session_id,))
            cur = conn.execute("DELETE FROM runs WHERE session_id = ?", (session_id,))
            return cur.rowcount