from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import pytest

from app.services.local_import_service import get_groups_overview, import_local_folder
from app.storage.db import get_connection, init_db
from tests.fixtures import (
    OBJAVA_2026_29,
    OBJAVA_2026_42,
    ZAPISNIK_2026_29,
    ZAPISNIK_2026_42,
    fixture_path,
)


def _make_source(tmp_path: Path, pairs: list[tuple[str, str]]) -> Path:
    src = tmp_path / "src"
    src.mkdir()
    for objava_name, zapisnik_name in pairs:
        shutil.copy2(fixture_path(objava_name), src / objava_name)
        shutil.copy2(fixture_path(zapisnik_name), src / zapisnik_name)
    return src


def test_import_local_folder_happy_path_stores_pdfs_and_groups(tmp_path):
    src = _make_source(tmp_path, [(OBJAVA_2026_42, ZAPISNIK_2026_42)])
    data_dir = tmp_path / "data"

    result = import_local_folder(src, data_dir=data_dir)

    assert result["summary"]["uvezeno"] == 1
    assert result["summary"]["greska"] == 0
    assert result["summary"]["za_potvrdu"] == []

    pdf_dir = data_dir / "pdfs" / "2026" / "42"
    assert (pdf_dir / OBJAVA_2026_42).is_file()
    assert (pdf_dir / ZAPISNIK_2026_42).is_file()

    conn = get_connection(init_db(data_dir))
    try:
        log = conn.execute("SELECT * FROM nadmetanja WHERE godina=2026 AND broj_nadmetanja='42'").fetchone()
        assert log is not None
        assert log["status"] == "uvezeno"
        assert log["pdf_objava_putanja"].endswith(OBJAVA_2026_42)
        prod = conn.execute("SELECT * FROM grupe_prodane WHERE nadmetanje_id=?", (log["id"],)).fetchall()
        neprod = conn.execute("SELECT * FROM grupe_neprodane WHERE nadmetanje_id=?", (log["id"],)).fetchall()
    finally:
        conn.close()

    assert len(prod) == 4
    assert len(neprod) == 11
    g1 = next(r for r in prod if r["rb_grupa"] == 1)
    assert g1["kupac_naziv"] == "DRVO-M d.o.o."
    assert g1["kupac_oib"] == "25641390103"
    assert g1["izlicitirano_eur"] == 5054.72


def test_import_unsold_only_2026_29(tmp_path):
    src = _make_source(tmp_path, [(OBJAVA_2026_29, ZAPISNIK_2026_29)])
    data_dir = tmp_path / "data"

    result = import_local_folder(src, data_dir=data_dir)

    assert result["summary"]["uvezeno"] == 1
    overview = get_groups_overview(data_dir=data_dir, godina=2026)
    assert overview["prodano"] == []
    assert len(overview["neprodano"]) == 3
    assert {g["rb_grupa"] for g in overview["neprodano"]} == {1, 2, 3}


def test_reimport_requires_confirmation_and_does_not_change_data(tmp_path):
    src = _make_source(tmp_path, [(OBJAVA_2026_42, ZAPISNIK_2026_42)])
    data_dir = tmp_path / "data"
    first = import_local_folder(src, data_dir=data_dir)
    assert first["summary"]["uvezeno"] == 1

    # second import without confirmation
    second = import_local_folder(src, data_dir=data_dir, confirm_overwrite=False)
    assert second["summary"]["preskoceno"] == 1
    assert second["summary"]["uvezeno"] == 0
    assert len(second["summary"]["za_potvrdu"]) == 1

    conn = get_connection(init_db(data_dir))
    try:
        count = conn.execute("SELECT COUNT(*) FROM nadmetanja").fetchone()[0]
        prod = conn.execute("SELECT COUNT(*) FROM grupe_prodane").fetchone()[0]
    finally:
        conn.close()
    assert count == 1
    assert prod == 4


def test_reimport_with_confirmation_replaces_parser_data_but_keeps_manual(tmp_path):
    src = _make_source(tmp_path, [(OBJAVA_2026_42, ZAPISNIK_2026_42)])
    data_dir = tmp_path / "data"
    import_local_folder(src, data_dir=data_dir)

    conn = get_connection(init_db(data_dir))
    try:
        nad = conn.execute("SELECT id FROM nadmetanja WHERE broj_nadmetanja='42'").fetchone()
        conn.execute(
            "UPDATE grupe_prodane SET franko_sumska_cesta_ukupno=?, napomena=? WHERE nadmetanje_id=? AND rb_grupa=1 AND sumarija='Saborsko'",
            (123.45, "rucna biljeska", nad["id"]),
        )
        conn.commit()
    finally:
        conn.close()

    second = import_local_folder(src, data_dir=data_dir, confirm_overwrite=True)
    assert second["summary"]["uvezeno"] == 1

    conn = get_connection(init_db(data_dir))
    try:
        prod = conn.execute(
            "SELECT rb_grupa, sumarija, franko_sumska_cesta_ukupno, napomena FROM grupe_prodane WHERE nadmetanje_id=? ORDER BY rb_grupa",
            (nad["id"],),
        ).fetchall()
    finally:
        conn.close()
    g1 = next(r for r in prod if r["rb_grupa"] == 1 and r["sumarija"] == "Saborsko")
    assert g1["franko_sumska_cesta_ukupno"] == 123.45
    assert g1["napomena"] == "rucna biljeska"
    assert len(prod) == 4


def test_missing_pair_is_reported(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    shutil.copy2(fixture_path(OBJAVA_2026_42), src / OBJAVA_2026_42)
    data_dir = tmp_path / "data"

    result = import_local_folder(src, data_dir=data_dir)

    assert result["summary"]["preskoceno"] == 1
    assert any("Nedostaje" in r["poruka"] for r in result["results"])


def test_parse_error_does_not_break_other_imports(tmp_path, monkeypatch):
    src = _make_source(tmp_path, [(OBJAVA_2026_42, ZAPISNIK_2026_42), (OBJAVA_2026_29, ZAPISNIK_2026_29)])
    data_dir = tmp_path / "data"

    real = __import__("app.services.local_import_service", fromlist=["parse_auction"]).parse_auction

    def flaky(objava_path, zapisnik_path):
        if "2026-29" in objava_path:
            from app.parser import ParseError

            raise ParseError("namjerna greska")
        return real(objava_path, zapisnik_path)

    monkeypatch.setattr("app.services.local_import_service.parse_auction", flaky)
    result = import_local_folder(src, data_dir=data_dir)

    assert result["summary"]["uvezeno"] == 1
    assert result["summary"]["greska"] == 1
    conn = get_connection(init_db(data_dir))
    try:
        rows = conn.execute("SELECT broj_nadmetanja, status FROM nadmetanja ORDER BY broj_nadmetanja").fetchall()
    finally:
        conn.close()
    statuses = {r["broj_nadmetanja"]: r["status"] for r in rows}
    assert statuses["42"] == "uvezeno"
    assert statuses["29"] == "greska"
