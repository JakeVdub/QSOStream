from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sqlite3


@dataclass
class WatchState:
    file_path: str
    file_device: int | None
    file_inode: int | None
    offset_bytes: int
    parser_buffer: str
    header_consumed: bool


class StateStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self._init_db()

    def close(self) -> None:
        self.conn.close()

    def _init_db(self) -> None:
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS uploaded_qsos (
                fingerprint TEXT PRIMARY KEY,
                station_callsign TEXT NOT NULL,
                call TEXT NOT NULL,
                qso_date TEXT NOT NULL,
                time_on TEXT NOT NULL,
                band TEXT NOT NULL,
                mode_value TEXT NOT NULL,
                freq TEXT NOT NULL,
                uploaded_at TEXT NOT NULL
            )
            """
        )
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS runtime_state (
                name TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        self.conn.commit()

    def has_fingerprint(self, fingerprint: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM uploaded_qsos WHERE fingerprint = ?", (fingerprint,)
        ).fetchone()
        return row is not None

    def mark_uploaded(
        self,
        *,
        fingerprint: str,
        station_callsign: str,
        call: str,
        qso_date: str,
        time_on: str,
        band: str,
        mode_value: str,
        freq: str,
        uploaded_at: str,
    ) -> bool:
        cur = self.conn.execute(
            """
            INSERT OR IGNORE INTO uploaded_qsos (
                fingerprint, station_callsign, call, qso_date, time_on,
                band, mode_value, freq, uploaded_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                fingerprint,
                station_callsign,
                call,
                qso_date,
                time_on,
                band,
                mode_value,
                freq,
                uploaded_at,
            ),
        )
        self.conn.commit()
        return cur.rowcount > 0

    def get_watch_state(self) -> WatchState | None:
        row = self.conn.execute(
            "SELECT value FROM runtime_state WHERE name = 'watch_state'"
        ).fetchone()
        if row is None:
            return None
        payload = json.loads(row["value"])
        return WatchState(**payload)

    def set_watch_state(self, state: WatchState) -> None:
        payload = json.dumps(asdict(state))
        self.conn.execute(
            """
            INSERT INTO runtime_state (name, value)
            VALUES ('watch_state', ?)
            ON CONFLICT(name) DO UPDATE SET value = excluded.value
            """,
            (payload,),
        )
        self.conn.commit()
