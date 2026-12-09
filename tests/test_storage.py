from __future__ import annotations

import sqlite3

import pytest

from app.storage.db import get_connection, init_db
from app.storage.repo import get_nadmetanje_by_key, insert_nadmetanje_log, list_nadmetanja_log


def test_init_db_creates_tables(tmp_path):
    db_path = init_db(tmp_path / "data")
    conn = get_connection(db_path)
    try:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
        names = {r["name"] for r in rows}
    finally:
        conn.close()
    assert {"nadmetanja", "dokumenti", "grupe_prodane", "grupe_neprodane", "ponuditelji"}.issubset(names)


def test_insert_and_list_nadmetanje_log(tmp_path):
    db_path = init_db(tmp_path / "data")
    conn = get_connection(db_path)
    try:
        row_id = insert_nadmetanje_log(conn, {
            "godina": 2026,
            "broj_nadmetanja": "2026-42",
            "datum_nadmetanja": "2026-04-12",
            "datum_provjere": "2026-12-09T10:00:00",
            "status": "uvezeno",
            "pdf_objava_putanja": "data/pdfs/2026/2026-42/objava.pdf",
            "pdf_zapisnik_putanja": "data/pdfs/2026/2026-42/zapisnik.pdf",
            "napomena": "ok",
        })
        assert row_id > 0
        logs = list_nadmetanja_log(conn, godina=2026)
        assert len(logs) == 1
        assert logs[0]["broj_nadmetanja"] == "2026-42"
        assert logs[0]["status"] == "uvezeno"
        assert logs[0]["pdf_objava_putanja"].endswith("objava.pdf")
        by_key = get_nadmetanje_by_key(conn, 2026, "2026-42")
        assert by_key is not None
        assert by_key["napomena"] == "ok"
    finally:
        conn.close()


def test_invalid_status_rejected(tmp_path):
    db_path = init_db(tmp_path / "data")
    conn = get_connection(db_path)
    try:
        with pytest.raises(ValueError):
            insert_nadmetanje_log(conn, {
                "godina": 2026,
                "broj_nadmetanja": "2026-99",
                "datum_provjere": "2026-12-09T10:00:00",
                "status": "krivo",
            })
        logs = list_nadmetanja_log(conn, godina=2026)
        assert logs == []
    finally:
        conn.close()


def test_reopen_existing_db_keeps_data(tmp_path):
    data_dir = tmp_path / "data"
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        insert_nadmetanje_log(conn, {
            "godina": 2026,
            "broj_nadmetanja": "2026-01",
            "datum_provjere": "2026-12-09T10:00:00",
            "status": "greska",
            "napomena": "test",
        })
    finally:
        conn.close()
    db_path2 = init_db(data_dir)
    conn2 = get_connection(db_path2)
    try:
        logs = list_nadmetanja_log(conn2, godina=2026)
        assert len(logs) == 1
        assert logs[0]["broj_nadmetanja"] == "2026-01"
    finally:
        conn2.close()
    assert db_path == db_path2
