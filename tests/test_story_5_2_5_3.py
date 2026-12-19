from __future__ import annotations

from io import BytesIO
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.services.local_import_service import get_dashboard_data
from app.storage.db import get_connection, init_db
from app.storage.repo import insert_grupa_prodana
from tests.test_story_4_1 import _setup


def _dashboard_data(data_dir: Path) -> dict[str, int]:
    ids = _setup(data_dir)
    conn = get_connection(init_db(data_dir))
    try:
        cjenik_id = int(conn.execute("SELECT id FROM cjenik_verzija LIMIT 1").fetchone()[0])

        def add_group(
            auction_id: int,
            *,
            rb: int,
            place: str,
            sumarija: str,
            wood: str,
            kds: str,
            buyer: str,
            oib: str,
            bid: float,
        ) -> int:
            insert_grupa_prodana(
                conn,
                auction_id,
                {
                    "rb_grupa": rb,
                    "sumarija": sumarija,
                    "mjesto_prodaje": place,
                    "vrsta_drva": wood,
                    "kds": kds,
                    "kolicina_m3": 7.0,
                    "pocetna_eur": 80.0,
                    "izlicitirano_eur": bid,
                    "kupac_naziv": buyer,
                    "kupac_oib": oib,
                },
            )
            group_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
            return group_id

        calculated_id = add_group(
            ids["n1"],
            rb=11,
            place="JLS A",
            sumarija="Ogulin",
            wood="BUKVA",
            kds="Trupci F-I",
            buyer="=2+2",
            oib="98765432109",
            bid=120.0,
        )
        manual_id = add_group(
            ids["n1"],
            rb=12,
            place="JLS B",
            sumarija="Drenica",
            wood="JELA",
            kds="Celuloza",
            buyer="Kupac B",
            oib="12345678901",
            bid=100.0,
        )
        conn.execute(
            """
            INSERT INTO izracun_rezultat (
                grupa_id, cjenik_verzija_id, status, razlog, vrijednost_ps,
                izracunato_at, rucna_vrijednost_ps
            ) VALUES (?, ?, 'izracunato', NULL, 100, '2026-06-01T10:00:00', NULL)
            """,
            (calculated_id, cjenik_id),
        )
        conn.execute(
            """
            INSERT INTO izracun_rezultat (
                grupa_id, cjenik_verzija_id, status, razlog, vrijednost_ps,
                izracunato_at, rucna_vrijednost_ps
            ) VALUES (?, ?, 'rucno', ?, 75, '2026-06-01T10:00:00', 75)
            """,
            (manual_id, cjenik_id, "Ručna korekcija"),
        )
        conn.commit()
        return {**ids, "calculated": calculated_id, "manual": manual_id}
    finally:
        conn.close()


def _client(data_dir: Path) -> TestClient:
    app = FastAPI()
    app.state.data_dir = str(data_dir)
    from app.web.routes import router

    app.include_router(router)
    return TestClient(app)


def test_story_5_2_filters_every_dashboard_view_and_empty_results(tmp_path):
    data_dir = tmp_path / "data"
    ids = _dashboard_data(data_dir)

    data = get_dashboard_data(
        str(data_dir),
        2026,
        nadmetanje_id=ids["n1"],
        mjesto_prodaje="JLS A",
        sumarija="Ogulin",
        rb_grupa=11,
        vrsta_drva="BUKVA",
        kds="Trupci F-I",
        kupac="=2+2",
        izracun_status="izracunato",
    )

    assert [row["id"] for row in data["prodano"]] == [ids["calculated"]]
    assert data["dashboard"]["totals"]["ukupno_grupa"] == 1
    assert data["dashboard"]["totals"]["kolicina_m3"] == 7.0
    assert data["dashboard"]["totals"]["vrijednost_ps_izracun"] == 100.0
    assert data["dashboard"]["pivot_kupac"][0]["kupac"] == "=2+2"
    assert data["dashboard"]["pivot_kolicina"][-1]["total"] == 7.0

    page = _client(data_dir).get(
        "/dashboard?godina=2026&nadmetanje_id={}&mjesto_prodaje=JLS%20A"
        "&sumarija=Ogulin&rb_grupa=11&vrsta_drva=BUKVA&kds=Trupci%20F-I"
        "&kupac=%3D2%2B2&izracun_status=izracunato".format(ids["n1"])
    )
    assert page.status_code == 200
    assert "kupac=%3D2%2B2" in page.text
    assert "izracun_status=izracunato" in page.text

    empty = get_dashboard_data(str(data_dir), 2026, kupac="Nepostojeći kupac")
    assert empty["prodano"] == []
    assert empty["dashboard"]["totals"]["ukupno_grupa"] == 0
    assert empty["dashboard"]["totals"]["vrijednost_ps_izracun"] == 0.0
    assert empty["dashboard"]["totals"]["placeno_vise"] == 0.0
    empty_export = _client(data_dir).get("/dashboard/izvoz.xlsx?godina=2026&kupac=Nepostoje%C4%87i")
    empty_workbook = load_workbook(BytesIO(empty_export.content))
    empty_summary = {
        row[0]: row[1]
        for row in empty_workbook["Sažetak"].iter_rows(values_only=True)
        if row[0] is not None
    }
    assert empty_summary["Ukupno vrijednost PS EUR"] == 0
    assert empty_summary["Plaćeno više EUR"] == 0
    assert empty_workbook["Grupe"].max_row == 1

    manual = get_dashboard_data(
        str(data_dir), 2026, izracun_status="rucno", izracun_razlog="Ručna korekcija"
    )
    assert [row["id"] for row in manual["prodano"]] == [ids["manual"]]
    assert manual["prodano"][0]["rucna_vrijednost_ps_izracun"] == 75.0


def test_story_5_3_export_matches_filter_and_omits_oib(tmp_path):
    data_dir = tmp_path / "data"
    ids = _dashboard_data(data_dir)
    client = _client(data_dir)

    response = client.get(
        "/dashboard/izvoz.xlsx?godina=2026&nadmetanje_id={}&mjesto_prodaje=JLS%20A"
        "&sumarija=Ogulin&rb_grupa=11&vrsta_drva=BUKVA&kds=Trupci%20F-I"
        "&kupac=%3D2%2B2&izracun_status=izracunato".format(ids["n1"])
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    workbook = load_workbook(BytesIO(response.content), data_only=False)
    summary = workbook["Sažetak"]
    groups = workbook["Grupe"]
    group_rows = list(groups.iter_rows(values_only=True))
    assert len(group_rows) == 2
    headers = group_rows[0]
    row = dict(zip(headers, group_rows[1]))
    assert row["Grupa ID"] == ids["calculated"]
    assert row["Status"] == "izracunato"
    assert row["Vrijednost PS EUR"] == 100
    assert row["Plaćeno više EUR"] == 20
    assert row["Verzija cjenika"] == "Cjenik"
    assert row["Kupac"] == "'=2+2"
    assert groups.cell(row=2, column=headers.index("Kupac") + 1).data_type == "s"
    values = [
        str(value)
        for sheet in workbook.worksheets
        for line in sheet.iter_rows(values_only=True)
        for value in line
        if value is not None
    ]
    assert "98765432109" not in values
    assert "OIB" not in " ".join(values)
    summary_values = [value for line in summary.iter_rows(values_only=True) for value in line]
    assert "Neobrađeno grupa" in summary_values
    assert "Vrijeme izvoza" in summary_values

    unprocessed = client.get(
        f"/dashboard/izvoz.xlsx?godina=2026&nadmetanje_id={ids['n2']}"
    )
    unprocessed_rows = list(
        load_workbook(BytesIO(unprocessed.content))["Grupe"].iter_rows(values_only=True)
    )
    assert len(unprocessed_rows) == 2
    unprocessed_row = dict(zip(unprocessed_rows[0], unprocessed_rows[1]))
    assert unprocessed_row["Status"] == "nije_izracunato"
    assert unprocessed_row["Razlog"] == "Izračun nije pokrenut."
    assert unprocessed_row["Vrijednost PS EUR"] is None
    assert unprocessed_row["Plaćeno više EUR"] is None

    manual = client.get(
        "/dashboard/izvoz.xlsx?godina=2026&izracun_status=rucno&izracun_razlog=Ručna%20korekcija"
    )
    manual_rows = list(load_workbook(BytesIO(manual.content))["Grupe"].iter_rows(values_only=True))
    assert len(manual_rows) == 2
    manual_row = dict(zip(manual_rows[0], manual_rows[1]))
    assert manual_row["Grupa ID"] == ids["manual"]
    assert manual_row["Status"] == "rucno"
    assert manual_row["Razlog"] == "Ručna korekcija"
    assert manual_row["Ručna vrijednost PS EUR"] == 75
