"""SQLite 持久化：保存 / 查询 / 删除知识卡片。零额外依赖。"""
import json
import sqlite3
import threading
from typing import List, Optional

from .config import settings
from .schemas import CardRecord, KnowledgeCard

_lock = threading.Lock()


def _conn():
    conn = sqlite3.connect(settings.DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with _lock, _conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS cards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT,
                source TEXT,
                platform TEXT,
                url TEXT,
                overview TEXT,
                key_points TEXT,
                timeline TEXT,
                highlights TEXT,
                questions TEXT,
                suggestions TEXT,
                raw_text TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            )
            """
        )
        conn.commit()


def _row_to_record(row: sqlite3.Row) -> CardRecord:
    return CardRecord(
        id=row["id"],
        title=row["title"] or "",
        source=row["source"] or "",
        platform=row["platform"] or "",
        url=row["url"] or "",
        overview=row["overview"] or "",
        key_points=json.loads(row["key_points"] or "[]"),
        timeline=json.loads(row["timeline"] or "[]"),
        highlights=json.loads(row["highlights"] or "[]"),
        questions=json.loads(row["questions"] or "[]"),
        suggestions=row["suggestions"] or "",
        raw_text=row["raw_text"] or "",
        created_at=row["created_at"] or "",
    )


def save_card(
    title: str,
    source: str,
    platform: str,
    url: str,
    card: KnowledgeCard,
    raw_text: str,
) -> int:
    with _lock, _conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO cards (
                title, source, platform, url, overview, key_points,
                timeline, highlights, questions, suggestions, raw_text
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                title,
                source,
                platform,
                url,
                card.overview,
                json.dumps(card.key_points, ensure_ascii=False),
                json.dumps([t.model_dump() for t in card.timeline], ensure_ascii=False),
                json.dumps(card.highlights, ensure_ascii=False),
                json.dumps(card.questions, ensure_ascii=False),
                card.suggestions,
                raw_text,
            ),
        )
        conn.commit()
        return cur.lastrowid


def list_cards(limit: int = 100) -> List[CardRecord]:
    with _conn() as conn:
        rows = conn.execute(
            "SELECT * FROM cards ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [_row_to_record(r) for r in rows]


def get_card(card_id: int) -> Optional[CardRecord]:
    with _conn() as conn:
        row = conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone()
    return _row_to_record(row) if row else None


def delete_card(card_id: int) -> bool:
    with _lock, _conn() as conn:
        cur = conn.execute("DELETE FROM cards WHERE id = ?", (card_id,))
        conn.commit()
        return cur.rowcount > 0
