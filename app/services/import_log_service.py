from __future__ import annotations

from typing import Optional

from app.storage.db import get_connection, init_db
from app.storage.repo import list_nadmetanja_log


def get_import_log(data_dir: str | None = None, godina: Optional[int] = None) -> list[dict]:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        return list_nadmetanja_log(conn, godina=godina)
    finally:
        conn.close()
