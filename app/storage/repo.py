from __future__ import annotations

import sqlite3
from typing import Any, Optional

from app.domain.models import validate_status


def insert_nadmetanje_log(conn: sqlite3.Connection, record: dict[str, Any]) -> int:
    status = validate_status(record["status"])
    cur = conn.execute(
        """
        INSERT INTO nadmetanja
            (godina, broj_nadmetanja, datum_nadmetanja, datum_provjere, status,
             pdf_objava_putanja, pdf_zapisnik_putanja, napomena)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(record["godina"]),
            str(record["broj_nadmetanja"]),
            record.get("datum_nadmetanja"),
            str(record["datum_provjere"]),
            status,
            record.get("pdf_objava_putanja"),
            record.get("pdf_zapisnik_putanja"),
            record.get("napomena"),
        ),
    )
    conn.commit()
    return int(cur.lastrowid)


def list_nadmetanja_log(conn: sqlite3.Connection, godina: Optional[int] = None) -> list[dict[str, Any]]:
    if godina is None:
        cur = conn.execute(
            """
            SELECT id, godina, broj_nadmetanja, datum_nadmetanja, datum_provjere, status,
                   pdf_objava_putanja, pdf_zapisnik_putanja, napomena
            FROM nadmetanja
            ORDER BY godina DESC, datum_provjere DESC, id DESC
            """
        )
    else:
        cur = conn.execute(
            """
            SELECT id, godina, broj_nadmetanja, datum_nadmetanja, datum_provjere, status,
                   pdf_objava_putanja, pdf_zapisnik_putanja, napomena
            FROM nadmetanja
            WHERE godina = ?
            ORDER BY datum_provjere DESC, id DESC
            """,
            (int(godina),),
        )
    return [dict(row) for row in cur.fetchall()]


def get_nadmetanje_by_key(conn: sqlite3.Connection, godina: int, broj_nadmetanja: str) -> Optional[dict[str, Any]]:
    cur = conn.execute(
        "SELECT * FROM nadmetanja WHERE godina = ? AND broj_nadmetanja = ?",
        (int(godina), str(broj_nadmetanja)),
    )
    row = cur.fetchone()
    return dict(row) if row else None
