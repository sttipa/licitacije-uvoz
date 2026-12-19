from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.services.backfill_service import pokreni_backfill
from app.services.dashboard_service import build_dashboard
from app.storage.db import get_connection, init_db
from app.storage.repo import insert_grupa_prodana
from tests.test_story_4_1 import _setup


def _client(data_dir: Path) -> TestClient:
    app = FastAPI()
    app.state.data_dir = str(data_dir)
    from app.web.routes import router

    app.include_router(router)
    return TestClient(app)


def test_dashboard_totals_use_only_processed_groups_and_known_payments():
    dashboard = build_dashboard(
        [
            {
                "izracun_status": "izracunato",
                "vrijednost_ps_izracun": 100.0,
                "izlicitirano_eur": 150.0,
            },
            {
                "izracun_status": "rucno",
                "vrijednost_ps_izracun": 50.0,
                "izlicitirano_eur": 70.0,
            },
            {
                "izracun_status": "izracunato",
                "vrijednost_ps_izracun": 20.0,
                "izlicitirano_eur": None,
            },
            {
                "izracun_status": None,
                "vrijednost_ps_izracun": None,
                "izlicitirano_eur": 500.0,
            },
            {
                "izracun_status": "nije_izracunato",
                "izracun_razlog": "nema_paketa",
                "vrijednost_ps_izracun": None,
                "izlicitirano_eur": 400.0,
            },
            {
                "izracun_status": "rucno",
                "vrijednost_ps_izracun": None,
                "izlicitirano_eur": 200.0,
            },
        ],
        [],
    )
    totals = dashboard["totals"]

    assert totals["izracunato_grupa"] == 3
    assert totals["ukupno_grupa"] == 6
    assert totals["nije_izracunato_grupa"] == 3
    assert totals["pokrivenost_pct"] == 50.0
    assert totals["vrijednost_ps_izracun"] == 170.0
    assert totals["placeno_vise"] == 70.0
    assert totals["placeno_vise_grupa"] == 2
    assert dashboard["izracun_statusi"] == {
        "izracunato": 2,
        "rucno": 1,
        "nije_izracunato": 3,
    }
    assert dashboard["izracun_razlozi"]["nema_paketa"] == 1


def test_empty_dashboard_has_zero_coverage_without_percentage(tmp_path):
    response = _client(tmp_path / "data").get("/dashboard?godina=2026")

    assert response.status_code == 200
    assert "0/0" in response.text
    assert "Nema prodanih Grupa" in response.text
    assert "0.00 %" not in response.text


def test_dashboard_links_to_filtered_unprocessed_groups_with_reasons(tmp_path):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)
    pokreni_backfill(str(data_dir), 2026, potvrdi=True)
    conn = get_connection(init_db(data_dir))
    try:
        insert_grupa_prodana(
            conn,
            ids["n2"],
            {
                "rb_grupa": 2,
                "sumarija": "Ogulin",
                "rb_stavke": 1,
                "vrsta_drva": "BUKVA",
                "kds": "Trupci F-I",
                "kolicina_m3": 3.0,
                "izlicitirano_eur": 450.0,
            },
        )
        grupa_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.commit()
    finally:
        conn.close()

    client = _client(data_dir)
    dashboard = client.get("/dashboard?godina=2026")

    assert dashboard.status_code == 200
    assert "3/4" in dashboard.text
    assert "75.00 %" in dashboard.text
    assert "Izlicitirano EUR (sve prodane Grupe)" in dashboard.text
    assert "izracun_status=nije_izracunato" in dashboard.text

    filtered_dashboard = client.get("/dashboard?godina=2026&izracun_status=nije_izracunato")
    assert filtered_dashboard.status_code == 200
    assert str(grupa_id) in filtered_dashboard.text
    assert "Izračun nije pokrenut." in filtered_dashboard.text
    assert "Otvori razradu" in filtered_dashboard.text

    filtered = client.get("/grupe?godina=2026&neizracunate=1")

    assert filtered.status_code == 200
    assert str(grupa_id) in filtered.text
    assert "Izračun nije pokrenut." in filtered.text
    assert "Otvori Grupu za rješavanje" in filtered.text

    group_page = client.get(
        f"/nadmetanja/{ids['n2']}/paketi?godina=2026"
    )
    assert group_page.status_code == 200
