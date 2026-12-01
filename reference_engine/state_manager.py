import sqlite3
import hashlib
from pathlib import Path
from datetime import datetime

BASE = Path(__file__).resolve().parent
DB = BASE / "studio.db"


class ClosingConnection(sqlite3.Connection):
    """Public demo fix: transaction context also closes the connection."""
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


def connect():
    db = sqlite3.connect(DB, timeout=30, factory=ClosingConnection)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")

    db.execute("""
        CREATE TABLE IF NOT EXISTS assets (
            asset_id TEXT PRIMARY KEY,
            batch TEXT NOT NULL,
            filename TEXT NOT NULL,
            status TEXT NOT NULL,
            platform_id TEXT,
            evidence TEXT,
            last_error TEXT,
            updated_at TEXT NOT NULL,
            UNIQUE(batch, filename)
        )
    """)

    db.commit()
    return db


def digest(path):
    h = hashlib.sha256()

    with path.open("rb") as f:
        for chunk in iter(
            lambda: f.read(1048576), b""
        ):
            h.update(chunk)

    return h.hexdigest()


def register(batch, path):
    asset_id = digest(path)

    with connect() as db:
        old = db.execute(
            "SELECT * FROM assets WHERE asset_id=?",
            (asset_id,)
        ).fetchone()

        if old:
            if old["batch"] != batch or old["filename"] != path.name:
                raise RuntimeError(
                    "동일 이미지 중복 발견: " + path.name
                )
            return asset_id

        db.execute("""
            INSERT INTO assets
            (asset_id,batch,filename,status,updated_at)
            VALUES (?,?,?,?,?)
        """, (
            asset_id,
            batch,
            path.name,
            "READY",
            datetime.now().isoformat()
        ))

    return asset_id


# Public demo guard: a confirmed submission must not move back to an earlier
# or uncertain state. Pass force=True for an explicit, audited recovery.
CONFIRMED = {"SUBMITTED", "APPROVED"}
BACKWARD = {"READY", "UPLOADING", "UPLOADED", "AI_CHECKED", "SUBMITTING", "UNKNOWN"}


def update(asset_id, status, evidence="", error="", force=False):
    with connect() as db:
        if not force and status in BACKWARD:
            row = db.execute(
                "SELECT status FROM assets WHERE asset_id=?", (asset_id,)
            ).fetchone()
            if row and row["status"] in CONFIRMED:
                raise RuntimeError(
                    "확정된 제출 상태는 되돌릴 수 없음: %s -> %s" % (row["status"], status)
                )
        db.execute("""
            UPDATE assets
            SET status=?, evidence=?,
                last_error=?, updated_at=?
            WHERE asset_id=?
        """, (
            status,
            evidence,
            error,
            datetime.now().isoformat(),
            asset_id
        ))


def get(asset_id):
    with connect() as db:
        row = db.execute(
            "SELECT * FROM assets WHERE asset_id=?",
            (asset_id,)
        ).fetchone()

    return dict(row) if row else None


def all_assets():
    with connect() as db:
        rows = db.execute("""
            SELECT * FROM assets
            ORDER BY batch, filename
        """).fetchall()

    return [dict(row) for row in rows]
