from __future__ import annotations

from io import BytesIO

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.parser.baseline_parser import BaselineParseError, parse_baseline
from app.services.backfill_service import pokreni_backfill
from app.services.regresija_service import (
    BaselineNedostupan,
    RegresijaError,
    get_status_baselinea,
    ucitaj_baseline,
    usporedi_backfill,
)
from app.storage.db import get_connection, init_db
from app.storage.repo import insert_backfill_run, insert_grupa_prodana
from tests.test_story_4_1 import _setup


def _baseline_bytes(
    *,
    first_value: float = 22.0,
    second_value: float = 1900.0,
    same_rb_other_sumarija: float | None = None,
) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "SVE"
    sheet.append(["Nadm. Br.", "R.BR. Grupe", "Šumarija", "Vrijednost na p.s."])
    sheet.append(["2026-1", 1, "Ogulin", first_value])
    sheet.append(["26-1", 2, "Drenica", second_value])
    if same_rb_other_sumarija is not None:
        sheet.append(["2026-1", 1, "Drenica", same_rb_other_sumarija])
    sheet.append(["2026-1", 3, "Ogulin", 999.0])
    sheet.append(["2026/2", 1, "Ogulin", 18.0])
    sheet.append(["2026-2", 9, "Ogulin", 50.0])
    sheet.append([
        "SVEUKUPNO",
        0,
        None,
        first_value + second_value + 1067.0 + (same_rb_other_sumarija or 0.0),
    ])
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def _client(data_dir) -> TestClient:
    app = FastAPI()
    app.state.data_dir = str(data_dir)
    from app.web.routes import router

    app.include_router(router)
    return TestClient(app)


def test_parser_groups_rows_by_auction_group_and_forestry_office(tmp_path):
    content = _baseline_bytes()
    path = tmp_path / "baseline.xlsx"
    path.write_bytes(content)

    parsed = parse_baseline(path, 2026)

    assert parsed.ukupni_iznos == 2989.0
    assert parsed.deklarirani_ukupni_iznos == 2989.0
    assert parsed.broj_grupa == 5
    assert parsed.grupe[("1", 1, "ogulin")].vrijednost == 22.0
    assert parsed.grupe[("1", 2, "drenica")].vrijednost == 1900.0
    assert parsed.grupe[("2", 1, "ogulin")].vrijednost == 18.0


def test_parser_accepts_localized_numbers_and_rejects_unreadable_workbook(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "SVE"
    sheet.append(["Nadm. Br.", "R.BR. Grupe", "Šumarija", "Vrijednost na p.s."])
    sheet.append(["26-12", 1, "Ogulin", "1.234,56"])
    path = tmp_path / "localized.xlsx"
    workbook.save(path)

    assert parse_baseline(path, 2026).ukupni_iznos == 1234.56

    unreadable = tmp_path / "unreadable.xlsx"
    unreadable.write_bytes(b"not an Excel workbook")
    with pytest.raises(BaselineParseError, match="nije čitljiv"):
        parse_baseline(unreadable, 2026)


def test_parser_rejects_nonempty_invalid_group_amount(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "SVE"
    sheet.append(["Nadm. Br.", "R.BR. Grupe", "Šumarija", "Vrijednost na p.s."])
    sheet.append(["2026-12", 1, "Ogulin", "nije iznos"])
    path = tmp_path / "invalid-amount.xlsx"
    workbook.save(path)

    with pytest.raises(BaselineParseError, match="nevažeći iznos"):
        parse_baseline(path, 2026)


def test_parser_requires_expected_worksheet_and_columns(tmp_path):
    workbook = Workbook()
    workbook.active.title = "Podaci"
    path = tmp_path / "wrong-sheet.xlsx"
    workbook.save(path)

    with pytest.raises(BaselineParseError, match="nema list 'SVE'"):
        parse_baseline(path, 2026)


def test_baseline_upload_persists_hash_and_replacement_keeps_previous_file(tmp_path):
    data_dir = tmp_path / "data"
    first = ucitaj_baseline(data_dir, 2026, "analiza.xlsx", _baseline_bytes())
    first_path = data_dir / "regresija" / first["datoteka_putanja"]
    assert first_path.is_file()
    assert first["ukupni_iznos"] == 2989.0

    second = ucitaj_baseline(
        data_dir,
        2026,
        "analiza-nova.xlsx",
        _baseline_bytes(first_value=25.0),
    )

    status = get_status_baselinea(data_dir, 2026)
    assert status["ucitan"] is True
    assert status["datoteka_naziv"] == "analiza-nova.xlsx"
    assert status["sha256"] == second["sha256"]
    assert status["datoteka_putanja"] == second["datoteka_putanja"]
    assert first_path.is_file()


def test_baseline_upload_failure_does_not_replace_saved_reference(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    first = ucitaj_baseline(data_dir, 2026, "analiza.xlsx", _baseline_bytes())

    def fail_save(*args, **kwargs):
        raise RuntimeError("database write failed")

    monkeypatch.setattr("app.services.regresija_service.save_regresija_baseline", fail_save)
    with pytest.raises(RuntimeError, match="database write failed"):
        ucitaj_baseline(
            data_dir,
            2026,
            "analiza-nova.xlsx",
            _baseline_bytes(first_value=25.0),
        )

    status = get_status_baselinea(data_dir, 2026)
    assert status["ucitan"] is True
    assert status["sha256"] == first["sha256"]
    assert status["ukupni_iznos"] == first["ukupni_iznos"]


def test_baseline_status_and_comparison_reject_modified_file(tmp_path):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)
    run = pokreni_backfill(str(data_dir), 2026, potvrdi=True)
    saved = ucitaj_baseline(data_dir, 2026, "analiza.xlsx", _baseline_bytes())
    (data_dir / "regresija" / saved["datoteka_putanja"]).write_bytes(b"modified")

    status = get_status_baselinea(data_dir, 2026)
    assert status["ucitan"] is False
    assert "SHA-256" in status["greska"]
    with pytest.raises(BaselineNedostupan, match="SHA-256"):
        usporedi_backfill(data_dir, run["id"])


def test_comparison_reports_totals_differences_exclusions_and_filters(tmp_path):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)
    run = pokreni_backfill(str(data_dir), 2026, potvrdi=True)
    baseline = ucitaj_baseline(data_dir, 2026, "analiza.xlsx", _baseline_bytes())

    comparison = usporedi_backfill(data_dir, run["id"])

    assert comparison["backfill_iznos"] == 1978.5
    assert comparison["baseline_iznos"] == 1940.0
    assert comparison["baseline_referenca"] == baseline["ukupni_iznos"] == 2989.0
    assert comparison["apsolutna_razlika"] == 38.5
    assert comparison["relativna_razlika"] == 1.9845
    assert comparison["broj_grupa_usporedba"] == 3
    assert comparison["broj_grupa_u_runu"] == 4
    assert comparison["broj_izostavljeno"] == 1
    assert comparison["broj_bez_baselinea"] == 0
    assert comparison["broj_razlika"] == 3
    assert comparison["broj_neobjašnjive"] == 2
    assert comparison["baseline"]["je_referenca"] is True
    assert all(group["klasifikacija"] in {"objašnjiva", "neobjašnjiva"} for group in comparison["grupe"])
    assert comparison["izostavljene"][0]["grupa_id"] == ids["g3"]
    assert "nije u usporedbi" in comparison["izostavljene"][0]["razlog_izostavljanja"]

    razlike = usporedi_backfill(data_dir, run["id"], samo_razlike=True)
    assert len(razlike["grupe"]) == 3
    neobjasnjive = usporedi_backfill(
        data_dir,
        run["id"],
        samo_razlike=True,
        klasifikacija="neobjašnjiva",
    )
    assert {group["grupa_id"] for group in neobjasnjive["grupe"]} == {
        ids["g1"],
        ids["g4"],
    }


def test_comparison_refuses_missing_baseline_and_incomplete_run(tmp_path):
    data_dir = tmp_path / "data"
    _setup(data_dir)
    completed_run = pokreni_backfill(str(data_dir), 2026, potvrdi=True)
    with pytest.raises(BaselineNedostupan, match="nije učitan"):
        usporedi_backfill(data_dir, completed_run["id"])

    ucitaj_baseline(data_dir, 2026, "analiza.xlsx", _baseline_bytes())
    conn = get_connection(init_db(data_dir))
    try:
        run_id = insert_backfill_run(
            conn,
            {
                "godina": 2026,
                "opseg": "godina",
                "parametri_json": "{}",
                "status": "u_toku",
                "zapoceto_at": "2026-12-19T10:00:00",
                "ukupno_grupa": 1,
            },
            commit=True,
        )
    finally:
        conn.close()
    with pytest.raises(RegresijaError, match="Regresijska usporedba zahtijeva"):
        usporedi_backfill(data_dir, run_id)


def test_comparison_does_not_merge_same_rb_from_different_forestry_offices(tmp_path):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)
    conn = get_connection(init_db(data_dir))
    try:
        insert_grupa_prodana(conn, ids["n1"], {
            "rb_grupa": 1,
            "sumarija": "Drenica",
            "rb_stavke": 1,
            "vrsta_drva": "BUKVA",
            "kds": "Trupci F-I",
            "kolicina_m3": 2.0,
        })
        extra_group_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.commit()
    finally:
        conn.close()
    run = pokreni_backfill(str(data_dir), 2026, potvrdi=True)
    ucitaj_baseline(
        data_dir,
        2026,
        "analiza.xlsx",
        _baseline_bytes(same_rb_other_sumarija=13.0),
    )

    comparison = usporedi_backfill(data_dir, run["id"])
    extra_group = next(group for group in comparison["grupe"] if group["grupa_id"] == extra_group_id)

    assert extra_group["nadmetanje"] == "1"
    assert extra_group["rb_grupa"] == 1
    assert extra_group["sumarija"] == "Drenica"
    assert extra_group["baseline_iznos"] == 13.0
    assert extra_group["baseline_iznos"] != 22.0


def test_comparison_does_not_reuse_ambiguous_baseline_without_forestry_office(tmp_path):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)
    conn = get_connection(init_db(data_dir))
    try:
        insert_grupa_prodana(conn, ids["n1"], {
            "rb_grupa": 1,
            "sumarija": "Drenica",
            "rb_stavke": 1,
            "vrsta_drva": "BUKVA",
            "kds": "Trupci F-I",
            "kolicina_m3": 2.0,
        })
        extra_group_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.commit()
    finally:
        conn.close()
    run = pokreni_backfill(str(data_dir), 2026, potvrdi=True)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "SVE"
    sheet.append(["Nadm. Br.", "R.BR. Grupe", "Vrijednost na p.s."])
    sheet.append(["2026-1", 1, 22.0])
    sheet.append(["2026-1", 2, 1900.0])
    sheet.append(["2026-2", 1, 18.0])
    output = BytesIO()
    workbook.save(output)
    ucitaj_baseline(data_dir, 2026, "analiza.xlsx", output.getvalue())

    comparison = usporedi_backfill(data_dir, run["id"])
    groups_without_baseline = {group["grupa_id"] for group in comparison["bez_baselinea"]}

    assert ids["g1"] in groups_without_baseline
    assert extra_group_id in groups_without_baseline


def test_regression_route_shows_missing_baseline_error_without_comparison(tmp_path):
    data_dir = tmp_path / "data"
    _setup(data_dir)

    response = _client(data_dir).get("/regresija?godina=2026")

    assert response.status_code == 200
    assert "Excel baseline nije učitan" in response.text
    assert "Apsolutna razlika" not in response.text


def test_regression_route_uploads_baseline_and_rejects_invalid_file(tmp_path):
    data_dir = tmp_path / "data"
    _setup(data_dir)
    run = pokreni_backfill(str(data_dir), 2026, potvrdi=True)
    client = _client(data_dir)

    invalid = client.post(
        "/regresija/baseline",
        data={"godina": "2026"},
        files={"datoteka": ("baseline.xlsx", b"invalid", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert invalid.status_code == 200
    assert "nije čitljiv" in invalid.text

    valid = client.post(
        "/regresija/baseline",
        data={"godina": "2026"},
        files={"datoteka": ("Izračun_LIC_ANALIZA.xlsx", _baseline_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert valid.status_code == 200
    assert "REGRESIJSKA REFERENCA — nije produkcijski izvor" in valid.text
    assert "Izračun_LIC_ANALIZA.xlsx" in valid.text
    assert "Usporedba runa #" in valid.text
    assert f"/backfill/{run['id']}" in valid.text
    assert "Apsolutna razlika" in valid.text
    assert "Relativna razlika" in valid.text
