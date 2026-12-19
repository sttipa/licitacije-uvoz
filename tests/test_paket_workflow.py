from __future__ import annotations

import io
import zipfile
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.services.paket_service import (
    _safe_extract_zip,
    download_paket_url,
    predlozi_veze_za_nadmetanje,
    potvrdi_paket_vezu,
    razvezi_paket_vezu,
    rucno_povezi_paket_grupu,
    ucitaj_rekapitulaciju_za_paket,
    get_veze_overview,
)
from app.storage.db import get_connection, init_db
from app.storage.repo import insert_grupa_prodana, insert_nadmetanje_log, upsert_paket


def _create_workbook(*, source_total: float = 2.5) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["RB", "Vrsta", "Sortiment", "Razred", "Količina m3", "Jedinica"])
    sheet.append([1, "HRAST", "TRUPCI", "A", 0.75, "m3"])
    sheet.append([1, "BUKVA", "OGRJEVNO", None, 1.25, "m3"])
    sheet.append(["Ukupno", None, None, None, source_total, None])
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def _create_zip(recap: bytes) -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("rekapitulacija.xlsx", recap)
    return stream.getvalue()


def _create_auction(data_dir: Path, *, number: str = "42") -> tuple[int, int]:
    conn = get_connection(init_db(data_dir))
    try:
        nadmetanje_id = insert_nadmetanje_log(conn, {
            "godina": 2026,
            "broj_nadmetanja": number,
            "datum_nadmetanja": "2026-04-15",
            "datum_provjere": "2026-01-01",
            "status": "uvezeno",
            "portal_key": f"20260415_drazba_{number}",
        })
        insert_grupa_prodana(conn, nadmetanje_id, {
            "rb_grupa": 7,
            "sumarija": "Ogulin",
            "rb_stavke": 1,
            "vrsta_drva": "HRAST",
            "kds": "Trupci",
            "kolicina_m3": 2.0,
        })
        grupa_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.commit()
        return nadmetanje_id, grupa_id
    finally:
        conn.close()


def _insert_paket(
    data_dir: Path,
    nadmetanje_id: int,
    *,
    name: str,
    quantity: float = 2.0,
    source: str = "portal",
) -> int:
    conn = get_connection(init_db(data_dir))
    try:
        paket_id = upsert_paket(conn, {
            "nadmetanje_id": nadmetanje_id,
            "grupa_id": None,
            "naziv": name,
            "izvor": source,
            "status": "preuzet",
            "lokalna_putanja": None,
            "sha256": "hash",
            "velicina_b": 100,
            "preuzet_at": "2026-12-18T10:00:00",
            "napomena": None,
        })
        conn.execute("UPDATE paketi SET kolicina_m3=? WHERE id=?", (quantity, paket_id))
        conn.commit()
        return paket_id
    finally:
        conn.close()


def _package_id(data_dir: Path, name: str, source: str) -> int:
    conn = get_connection(init_db(data_dir))
    try:
        row = conn.execute(
            "SELECT id FROM paketi WHERE naziv=? AND izvor=?",
            (name, source),
        ).fetchone()
        assert row is not None
        return int(row["id"])
    finally:
        conn.close()


def test_download_paket_saves_archive_hash_and_does_not_persist_credentials(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    nadmetanje_id, _ = _create_auction(data_dir)
    archive_bytes = _create_zip(_create_workbook())
    request_headers: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        request_headers.append(request.headers.get("authorization"))
        return httpx.Response(200, content=archive_bytes)

    client_type = httpx.Client
    monkeypatch.setattr(
        "app.services.paket_service.httpx.Client",
        lambda **kwargs: client_type(transport=httpx.MockTransport(handler), **kwargs),
    )

    result = download_paket_url(
        data_dir,
        nadmetanje_id,
        "https://prodaja.hrsume.hr/paketi/grupa-7.zip",
        username="operater",
        password="jednokratna-lozinka",
    )

    assert result["status"] == "preuzet"
    assert result["raspakirano"] == 1
    assert request_headers == ["Basic b3BlcmF0ZXI6amVkbm9rcmF0bmEtbG96aW5rYQ=="]
    assert Path(result["paket"]["lokalna_putanja"]).is_file()
    paket_id = _package_id(data_dir, result["paket"]["naziv"], "portal")
    conn = get_connection(init_db(data_dir))
    try:
        saved = conn.execute("SELECT * FROM paketi WHERE id=?", (paket_id,)).fetchone()
    finally:
        conn.close()
    assert saved["sha256"] == result["paket"]["sha256"]
    assert "jednokratna-lozinka" not in str(dict(saved))
    assert "operater" not in str(dict(saved))


def test_download_failure_leaves_no_partial_file_and_records_reason(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    nadmetanje_id, _ = _create_auction(data_dir)
    real_client = httpx.Client

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="portal unavailable")

    monkeypatch.setattr(
        "app.services.paket_service.httpx.Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs),
    )
    with pytest.raises(httpx.HTTPStatusError):
        download_paket_url(
            data_dir,
            nadmetanje_id,
            "https://prodaja.hrsume.hr/paketi/grupa-7.zip",
        )

    package_dir = data_dir / "paketi" / "2026-42"
    assert not list(package_dir.glob("*.tmp"))
    conn = get_connection(init_db(data_dir))
    try:
        record = conn.execute(
            "SELECT status,lokalna_putanja,napomena FROM paketi WHERE naziv='grupa-7.zip' AND izvor='portal'"
        ).fetchone()
    finally:
        conn.close()
    assert record["status"] == "greska"
    assert record["lokalna_putanja"] is None
    assert "503" in record["napomena"]


def test_zip_extraction_rejects_entries_outside_destination(tmp_path):
    archive_path = tmp_path / "malicious.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("../outside.txt", "not extracted")

    destination = tmp_path / "extracted"
    with pytest.raises(ValueError, match="izlazi iz ciljanog direktorija"):
        _safe_extract_zip(archive_path, destination)

    assert not (tmp_path / "outside.txt").exists()


def test_legacy_stale_result_migrates_without_changing_calculation_status(tmp_path):
    data_dir = tmp_path / "data"
    _, grupa_id = _create_auction(data_dir)
    conn = get_connection(init_db(data_dir))
    try:
        conn.execute(
            "INSERT INTO izracun_rezultat(grupa_id,status,razlog,vrijednost_ps,izracunato_at) VALUES(?,'zastarjelo','Datum promijenjen',25,'2026-12-18T10:00:00')",
            (grupa_id,),
        )
        conn.commit()
    finally:
        conn.close()

    init_db(data_dir)
    conn = get_connection(init_db(data_dir))
    try:
        result = conn.execute(
            "SELECT status,zastarjelo,zastarjelo_razlog FROM izracun_rezultat WHERE grupa_id=?",
            (grupa_id,),
        ).fetchone()
    finally:
        conn.close()

    assert result["status"] == "izracunato"
    assert result["zastarjelo"] == 1
    assert result["zastarjelo_razlog"] == "Datum promijenjen"


def test_link_suggestions_are_not_confirmed_until_user_confirms(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id, grupa_id = _create_auction(data_dir)
    paket_id = _insert_paket(data_dir, nadmetanje_id, name="2026-42-Grupa-7-Ogulin.zip")

    result = predlozi_veze_za_nadmetanje(data_dir, nadmetanje_id)
    assert result["kreirano"] == 1
    assert result["konflikti"] == 0

    conn = get_connection(init_db(data_dir))
    try:
        suggestion = conn.execute(
            "SELECT * FROM paket_grupa_veza WHERE paket_id=? AND grupa_id=?",
            (paket_id, grupa_id),
        ).fetchone()
    finally:
        conn.close()
    assert suggestion["status"] == "predlozeno"
    assert suggestion["potvrdio"] is None

    confirmation = potvrdi_paket_vezu(data_dir, int(suggestion["id"]), potvrdio="tester")
    assert confirmation["status"] == "potvrdjeno"
    conn = get_connection(init_db(data_dir))
    try:
        confirmed = conn.execute(
            "SELECT * FROM paket_grupa_veza WHERE id=?",
            (int(suggestion["id"]),),
        ).fetchone()
    finally:
        conn.close()
    assert confirmed["potvrdio"] == "tester"
    assert confirmed["potvrdeno_at"]
    assert confirmed["izvor"] == "portal"


def test_equal_link_candidates_remain_unresolved(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id, first_group_id = _create_auction(data_dir)
    conn = get_connection(init_db(data_dir))
    try:
        insert_grupa_prodana(conn, nadmetanje_id, {
            "rb_grupa": 7,
            "sumarija": "Josipdol",
            "rb_stavke": 1,
            "vrsta_drva": "HRAST",
            "kds": "Trupci",
            "kolicina_m3": 2.0,
        })
        second_group_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.commit()
    finally:
        conn.close()
    paket_id = _insert_paket(data_dir, nadmetanje_id, name="Grupa-7.zip")

    result = predlozi_veze_za_nadmetanje(data_dir, nadmetanje_id)
    assert result["konflikti"] == 1
    conn = get_connection(init_db(data_dir))
    try:
        suggestions = conn.execute(
            "SELECT grupa_id, status FROM paket_grupa_veza WHERE paket_id=? ORDER BY grupa_id",
            (paket_id,),
        ).fetchall()
    finally:
        conn.close()
    assert {row["grupa_id"] for row in suggestions} == {first_group_id, second_group_id}
    assert {row["status"] for row in suggestions} == {"nerijesen"}


def test_portal_and_local_sources_keep_distinct_suggestions_visible(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id, first_group_id = _create_auction(data_dir)
    conn = get_connection(init_db(data_dir))
    try:
        insert_grupa_prodana(conn, nadmetanje_id, {
            "rb_grupa": 8,
            "sumarija": "Ogulin",
            "rb_stavke": 1,
            "vrsta_drva": "BUKVA",
            "kds": "Ogrjevno",
            "kolicina_m3": 3.0,
        })
        second_group_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.commit()
    finally:
        conn.close()
    portal_package_id = _insert_paket(
        data_dir,
        nadmetanje_id,
        name="Grupa-7.zip",
        quantity=2.0,
        source="portal",
    )
    local_package_id = _insert_paket(
        data_dir,
        nadmetanje_id,
        name="Grupa-8.zip",
        quantity=3.0,
        source="lokalno",
    )

    predlozi_veze_za_nadmetanje(data_dir, nadmetanje_id)
    overview = get_veze_overview(data_dir, nadmetanje_id)
    portal_suggestion = next(v for v in overview["veze"] if v["paket_id"] == portal_package_id)
    local_suggestion = next(v for v in overview["veze"] if v["paket_id"] == local_package_id)

    assert portal_suggestion["grupa_id"] == first_group_id
    assert portal_suggestion["paket_izvor"] == "portal"
    assert portal_suggestion["status"] == "predlozeno"
    assert local_suggestion["grupa_id"] == second_group_id
    assert local_suggestion["paket_izvor"] == "lokalno"
    assert local_suggestion["status"] == "predlozeno"


def test_confirmed_links_cannot_be_reused_and_unlink_is_recorded(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id, first_group_id = _create_auction(data_dir)
    conn = get_connection(init_db(data_dir))
    try:
        insert_grupa_prodana(conn, nadmetanje_id, {
            "rb_grupa": 8,
            "sumarija": "Ogulin",
            "rb_stavke": 1,
            "vrsta_drva": "BUKVA",
            "kds": "Ogrjevno",
            "kolicina_m3": 3.0,
        })
        second_group_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.commit()
    finally:
        conn.close()
    first_package_id = _insert_paket(data_dir, nadmetanje_id, name="first.zip")
    second_package_id = _insert_paket(data_dir, nadmetanje_id, name="second.zip")

    rucno_povezi_paket_grupu(data_dir, first_package_id, first_group_id, potvrdio="operator")
    with pytest.raises(ValueError, match="već povezan|veza"):
        rucno_povezi_paket_grupu(data_dir, first_package_id, second_group_id)
    with pytest.raises(ValueError, match="već povezana|veza"):
        rucno_povezi_paket_grupu(data_dir, second_package_id, first_group_id)

    conn = get_connection(init_db(data_dir))
    try:
        old_link = conn.execute(
            "SELECT id FROM paket_grupa_veza WHERE paket_id=? AND grupa_id=?",
            (first_package_id, first_group_id),
        ).fetchone()
    finally:
        conn.close()
    razvezi_paket_vezu(data_dir, int(old_link["id"]), razlog="ispravak_povezivanja")
    rucno_povezi_paket_grupu(data_dir, second_package_id, first_group_id, potvrdio="operator")

    overview = get_veze_overview(data_dir, nadmetanje_id)
    old_history = next(v for v in overview["veze"] if v["id"] == old_link["id"])["dogadaji"]
    assert [event["status"] for event in old_history] == ["potvrdjeno", "odbijeno"]
    assert old_history[-1]["razlog"] == "ispravak_povezivanja"
    new_link = next(v for v in overview["veze"] if v["paket_id"] == second_package_id)
    assert new_link["izvor"] == "rucno"
    assert new_link["dogadaji"][-1]["potvrdio"] == "operator"


def test_recap_import_keeps_repeated_rows_and_exposes_totals(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id, grupa_id = _create_auction(data_dir)
    package_bytes = _create_zip(_create_workbook())
    source_zip = tmp_path / "paket.zip"
    source_zip.write_bytes(package_bytes)

    from app.services.paket_service import import_local_paket

    imported = import_local_paket(data_dir, nadmetanje_id, source_zip)
    paket_id = _package_id(data_dir, imported["paket"]["naziv"], "lokalno")
    rucno_povezi_paket_grupu(data_dir, paket_id, grupa_id, potvrdio="tester")

    result = ucitaj_rekapitulaciju_za_paket(data_dir, paket_id)
    assert result["broj_stavki"] == 2
    assert result["ukupna_kolicina_m3"] == 2.0
    assert result["izvorni_zbroj_m3"] == 2.5
    assert result["upozorenja"]

    conn = get_connection(init_db(data_dir))
    try:
        rows = conn.execute(
            "SELECT rb, redni_broj, vrsta_drva, kolicina_m3 FROM paket_stavka WHERE paket_id=? ORDER BY redni_broj",
            (paket_id,),
        ).fetchall()
    finally:
        conn.close()
    assert len(rows) == 2
    assert [row["rb"] for row in rows] == [1, 1]
    assert [row["redni_broj"] for row in rows] == [1, 2]
    assert [row["vrsta_drva"] for row in rows] == ["HRAST", "BUKVA"]

    overview = get_veze_overview(data_dir, nadmetanje_id)
    package_overview = next(p for p in overview["paketi"] if p["id"] == paket_id)
    assert package_overview["rekapitulacija"]["izvorni_zbroj_m3"] == 2.5
    assert package_overview["rekapitulacija"]["upozorenja"]
    assert package_overview["rekapitulacija"]["broj_stavki"] == 2
    assert {
        row["vrsta_drva"] for row in package_overview["rekapitulacija"]["sazetak_po_vrstama"]
    } == {"HRAST", "BUKVA"}

    app = FastAPI()
    app.state.data_dir = str(data_dir)
    from app.web.routes import router

    app.include_router(router)
    page = TestClient(app).get(f"/nadmetanja/{nadmetanje_id}/paketi")
    assert page.status_code == 200
    assert "Pregled Rekapitulacije" in page.text
    assert "HRAST" in page.text
    assert "2.50 m3" in page.text

def test_recap_import_requires_confirmation_to_replace_loaded_rows(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id, grupa_id = _create_auction(data_dir)
    source_zip = tmp_path / "paket.zip"
    source_zip.write_bytes(_create_zip(_create_workbook(source_total=2.0)))

    from app.services.paket_service import import_local_paket

    imported = import_local_paket(data_dir, nadmetanje_id, source_zip)
    paket_id = _package_id(data_dir, imported["paket"]["naziv"], "lokalno")
    rucno_povezi_paket_grupu(data_dir, paket_id, grupa_id)
    ucitaj_rekapitulaciju_za_paket(data_dir, paket_id)

    with pytest.raises(ValueError, match="potvr"):
        ucitaj_rekapitulaciju_za_paket(data_dir, paket_id)

    conn = get_connection(init_db(data_dir))
    try:
        conn.execute(
            "INSERT INTO izracun_rezultat(grupa_id,status,vrijednost_ps,izracunato_at) VALUES(?,'izracunato',25,'2026-12-18T10:00:00')",
            (grupa_id,),
        )
        conn.commit()
    finally:
        conn.close()
    imported_recap = Path(imported["paket"]["lokalna_putanja"]).with_suffix("") / "rekapitulacija.xlsx"
    imported_recap.write_bytes(_create_workbook(source_total=9.0))
    result = ucitaj_rekapitulaciju_za_paket(data_dir, paket_id, confirm_overwrite=True)
    assert result["izvorni_zbroj_m3"] == 9.0
    conn = get_connection(init_db(data_dir))
    try:
        calculation = conn.execute(
            "SELECT status, razlog, zastarjelo, zastarjelo_razlog FROM izracun_rezultat WHERE grupa_id=?",
            (grupa_id,),
        ).fetchone()
    finally:
        conn.close()
    assert calculation["status"] == "izracunato"
    assert calculation["zastarjelo"] == 1
    assert "Rekapitulacija" in calculation["zastarjelo_razlog"]


def test_recap_import_rejects_unconfirmed_package(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id, _ = _create_auction(data_dir)
    source_zip = tmp_path / "paket.zip"
    source_zip.write_bytes(_create_zip(_create_workbook()))

    from app.services.paket_service import import_local_paket

    imported = import_local_paket(data_dir, nadmetanje_id, source_zip)
    with pytest.raises(ValueError, match="potvr"):
        ucitaj_rekapitulaciju_za_paket(
            data_dir,
            _package_id(data_dir, imported["paket"]["naziv"], "lokalno"),
        )


def test_recap_import_failure_preserves_previously_loaded_rows(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id, grupa_id = _create_auction(data_dir)
    source_zip = tmp_path / "paket.zip"
    source_zip.write_bytes(_create_zip(_create_workbook()))

    from app.services.paket_service import import_local_paket
    from app.parser.recap_parser import RecapParseError

    imported = import_local_paket(data_dir, nadmetanje_id, source_zip)
    paket_id = _package_id(data_dir, imported["paket"]["naziv"], "lokalno")
    rucno_povezi_paket_grupu(data_dir, paket_id, grupa_id)
    ucitaj_rekapitulaciju_za_paket(data_dir, paket_id)
    imported_recap = Path(imported["paket"]["lokalna_putanja"]).with_suffix("") / "rekapitulacija.xlsx"
    imported_recap.write_bytes(b"not an xlsx file")

    with pytest.raises(RecapParseError):
        ucitaj_rekapitulaciju_za_paket(data_dir, paket_id, confirm_overwrite=True)

    conn = get_connection(init_db(data_dir))
    try:
        rows = conn.execute(
            "SELECT COUNT(*) FROM paket_stavka WHERE paket_id=?",
            (paket_id,),
        ).fetchone()[0]
    finally:
        conn.close()
    assert rows == 2
