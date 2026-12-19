from __future__ import annotations

from pathlib import Path
from urllib.parse import unquote

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.services.portal_service import (
    fetch_datum_otvaranja_for_nadmetanje,
    fetch_new_auctions,
    import_portal_auction,
)
from app.storage.db import get_connection, init_db
from app.storage.repo import insert_grupa_prodana, insert_nadmetanje_log
from tests.fixtures import OBJAVA_2026_42, ZAPISNIK_2026_42, fixture_path


HOME_HTML = """
<html><body>
<a href="prikaz.asp?kljucnaRijec=20261211_drazba">JAVNO NADMETANJE BROJ 2026-46</a>
<a href="prikaz.asp?kljucnaRijec=20261218_drazba">JAVNO NADMETANJE BROJ 2026-47</a>
<a href="prikaz.asp?kljucnaRijec=20261127_trupci2027">JAVNI POZIV TRUPCI 2027</a>
</body></html>
"""


def _prikaz_html(broj: str, *, with_objava: bool = True, with_zapisnik: bool = True) -> str:
    links = []
    if with_objava:
        links.append(f'<a href="JavnoNadmetanje/20261211_drazba/02 Objava {broj}.pdf">Objava</a>')
    if with_zapisnik:
        links.append(f'<a href="JavnoNadmetanje/20261211_drazba/04 Zapisnik {broj}.pdf">Zapisnik</a>')
    return "<html><body>" + "\n".join(links) + "</body></html>"


def _mock_client(routes: dict[str, bytes | str | int]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        value = routes.get(url)
        if value is None:
            value = routes.get(unquote(url))
        if value is None:
            return httpx.Response(404, text="not found")
        if isinstance(value, int):
            return httpx.Response(value, text="err")
        if isinstance(value, bytes):
            return httpx.Response(200, content=value, headers={"content-type": "application/pdf"})
        return httpx.Response(200, text=value)

    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


def test_fetch_new_auctions_filters_existing_and_non_drazba(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        conn.execute(
            "INSERT INTO nadmetanja(godina,broj_nadmetanja,datum_provjere,status) VALUES (2026,'46','2026-12-11T10:00:00','uvezeno')"
        )
        conn.commit()
    finally:
        conn.close()

    base = "https://nadmetanja.hrsume.hr/"
    routes = {
        base: HOME_HTML,
        base + "prikaz.asp?kljucnaRijec=20261211_drazba": _prikaz_html("2026-46"),
        base + "prikaz.asp?kljucnaRijec=20261218_drazba": _prikaz_html("2026-47"),
    }
    client = _mock_client(routes)
    result = fetch_new_auctions(data_dir=data_dir, client=client, base_url=base)

    assert [i["broj_nadmetanja"] for i in result["items"]] == ["47"]
    assert result["items"][0]["godina"] == 2026
    assert result["errors"] == []


def test_fetch_new_auctions_portal_error_returns_message(tmp_path):
    data_dir = tmp_path / "data"
    client = _mock_client({})
    result = fetch_new_auctions(data_dir=data_dir, client=client, base_url="https://nadmetanja.hrsume.hr/")
    assert result["items"] == []
    assert result["errors"]
    assert "Provjera portala nije uspjela" in result["errors"][0]


def test_fetch_opening_date_persists_date_source_and_fetch_time(tmp_path):
    data_dir = tmp_path / "data"
    conn = get_connection(init_db(data_dir))
    try:
        conn.execute(
            "INSERT INTO nadmetanja(godina,broj_nadmetanja,datum_provjere,status,portal_key) VALUES (2026,'42','2026-01-01','uvezeno','20260412_drazba')"
        )
        conn.commit()
        nadmetanje_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
    finally:
        conn.close()

    base = "https://nadmetanja.hrsume.hr/"
    page_url = base + "prikaz.asp?kljucnaRijec=20260412_drazba"
    client = _mock_client({
        page_url: "<html><body>Datum otvaranja: 15.04.2026. u 10:00</body></html>",
    })
    conn = get_connection(init_db(data_dir))
    try:
        result = fetch_datum_otvaranja_for_nadmetanje(
            conn,
            nadmetanje_id,
            client=client,
            base_url=base,
        )
        row = conn.execute(
            "SELECT datum_otvaranja, datum_otvaranja_izvor, datum_otvaranja_dohvaceno_at FROM nadmetanja WHERE id=?",
            (nadmetanje_id,),
        ).fetchone()
    finally:
        conn.close()

    assert result["datum_otvaranja"] == "2026-04-15T10:00"
    assert row["datum_otvaranja"] == result["datum_otvaranja"]
    assert row["datum_otvaranja_izvor"] == page_url
    assert row["datum_otvaranja_dohvaceno_at"]


def test_fetch_opening_date_failure_does_not_store_an_invented_date(tmp_path):
    data_dir = tmp_path / "data"
    conn = get_connection(init_db(data_dir))
    try:
        conn.execute(
            "INSERT INTO nadmetanja(godina,broj_nadmetanja,datum_provjere,status,portal_key) VALUES (2026,'42','2026-01-01','uvezeno','20260412_drazba')"
        )
        conn.commit()
        nadmetanje_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
    finally:
        conn.close()

    base = "https://nadmetanja.hrsume.hr/"
    page_url = base + "prikaz.asp?kljucnaRijec=20260412_drazba"
    client = _mock_client({page_url: "<html><body>datum nije objavljen</body></html>"})
    conn = get_connection(init_db(data_dir))
    try:
        with pytest.raises(ValueError, match="Datum otvaranja"):
            fetch_datum_otvaranja_for_nadmetanje(
                conn,
                nadmetanje_id,
                client=client,
                base_url=base,
            )
        row = conn.execute(
            "SELECT datum_otvaranja FROM nadmetanja WHERE id=?",
            (nadmetanje_id,),
        ).fetchone()
    finally:
        conn.close()
    assert row["datum_otvaranja"] is None


@pytest.mark.parametrize(
    ("with_active_price", "expected_price_status"),
    [(False, "nema_cjenika_za_datum"), (True, "ok")],
)
def test_opening_date_route_selects_price_and_marks_existing_result_stale(
    tmp_path,
    monkeypatch,
    with_active_price,
    expected_price_status,
):
    data_dir = tmp_path / "data"
    conn = get_connection(init_db(data_dir))
    try:
        nadmetanje_id = insert_nadmetanje_log(conn, {
            "godina": 2026,
            "broj_nadmetanja": "42",
            "datum_nadmetanja": "2026-04-15",
            "datum_provjere": "2026-01-01",
            "status": "uvezeno",
            "portal_key": "20260415_drazba_42",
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
        conn.execute(
            "UPDATE nadmetanja SET datum_otvaranja='2026-04-01T10:00' WHERE id=?",
            (nadmetanje_id,),
        )
        conn.execute(
            "INSERT INTO izracun_rezultat(grupa_id,status,vrijednost_ps,izracunato_at) VALUES(?,'izracunato',25,'2026-12-18T10:00:00')",
            (grupa_id,),
        )
        if with_active_price:
            conn.execute(
                """
                INSERT INTO cjenik_verzija(
                    status,naziv,datum_primjene,izvor,sha256,izvorni_naziv_datoteke,
                    datoteka_putanja,broj_redaka,uvezeno_at
                ) VALUES('aktivna','Cjenik travanj','2026-04-01','test','hash','cjenik.dbf','cjenik.dbf',1,'2026-01-01')
                """
            )
        conn.commit()
    finally:
        conn.close()

    def fake_fetch(conn, requested_id):
        conn.execute(
            """
            UPDATE nadmetanja
            SET datum_otvaranja='2026-04-15T10:00',
                datum_otvaranja_izvor='https://nadmetanja.hrsume.hr/prikaz.asp?key=42',
                datum_otvaranja_dohvaceno_at='2026-12-18T10:00:00'
            WHERE id=?
            """,
            (requested_id,),
        )
        conn.commit()
        return {
            "datum_otvaranja": "2026-04-15T10:00",
            "izvor": "https://nadmetanja.hrsume.hr/prikaz.asp?key=42",
            "dohvaceno_at": "2026-12-18T10:00:00",
        }

    monkeypatch.setattr("app.web.routes.fetch_datum_otvaranja_for_nadmetanje", fake_fetch)
    app = FastAPI()
    app.state.data_dir = str(data_dir)
    from app.web.routes import router

    app.include_router(router)
    response = TestClient(app).post(
        f"/nadmetanja/{nadmetanje_id}/dohvati-datum",
        data={"godina": "2026"},
    )
    assert response.status_code == 200
    conn = get_connection(init_db(data_dir))
    try:
        auction = conn.execute(
            "SELECT datum_otvaranja,cjenik_status FROM nadmetanja WHERE id=?",
            (nadmetanje_id,),
        ).fetchone()
        calculation = conn.execute(
            "SELECT status,zastarjelo,zastarjelo_razlog FROM izracun_rezultat WHERE grupa_id=?",
            (grupa_id,),
        ).fetchone()
    finally:
        conn.close()
    assert auction["datum_otvaranja"] == "2026-04-15T10:00"
    assert auction["cjenik_status"] == expected_price_status
    if with_active_price:
        assert "Cjenik travanj" in response.text
    assert calculation["status"] == "izracunato"
    assert calculation["zastarjelo"] == 1
    assert "Datum otvaranja" in calculation["zastarjelo_razlog"]
    detail = TestClient(app).get(f"/nadmetanja/{nadmetanje_id}/paketi")
    assert "2026-04-15T10:00" in detail.text
    assert "https://nadmetanja.hrsume.hr/prikaz.asp?key=42" in detail.text
    if with_active_price:
        assert "Cjenik travanj" in detail.text


def test_import_portal_auction_downloads_and_imports(tmp_path):
    data_dir = tmp_path / "data"
    base = "https://nadmetanja.hrsume.hr/"
    objava_bytes = Path(fixture_path(OBJAVA_2026_42)).read_bytes()
    zapisnik_bytes = Path(fixture_path(ZAPISNIK_2026_42)).read_bytes()
    routes = {
        base + "prikaz.asp?kljucnaRijec=20260412_drazba": _prikaz_html("2026-42"),
        "https://nadmetanja.hrsume.hr/JavnoNadmetanje/20261211_drazba/02 Objava 2026-42.pdf": objava_bytes,
        "https://nadmetanja.hrsume.hr/JavnoNadmetanje/20261211_drazba/04 Zapisnik 2026-42.pdf": zapisnik_bytes,
    }
    client = _mock_client(routes)

    result = import_portal_auction("20260412_drazba", data_dir=data_dir, client=client, base_url=base)

    assert result["summary"]["uvezeno"] == 1
    assert result["summary"]["greska"] == 0
    pdf_dir = data_dir / "pdfs" / "2026" / "42"
    assert (pdf_dir / "Objava 2026-42.pdf").is_file()
    assert (pdf_dir / "Zapisnik 2026-42.pdf").is_file()


def test_import_portal_auction_download_failure_records_error_without_partial_groups(tmp_path):
    data_dir = tmp_path / "data"
    base = "https://nadmetanja.hrsume.hr/"
    routes = {
        base + "prikaz.asp?kljucnaRijec=20260412_drazba": _prikaz_html("2026-42"),
        "https://nadmetanja.hrsume.hr/JavnoNadmetanje/20261211_drazba/02 Objava 2026-42.pdf": 500,
    }
    client = _mock_client(routes)

    result = import_portal_auction("20260412_drazba", data_dir=data_dir, client=client, base_url=base)

    assert result["summary"]["greska"] == 1
    conn = get_connection(init_db(data_dir))
    try:
        log = conn.execute("SELECT * FROM nadmetanja WHERE godina=2026 AND broj_nadmetanja='42'").fetchone()
        prod = conn.execute("SELECT COUNT(*) FROM grupe_prodane").fetchone()[0]
        neprod = conn.execute("SELECT COUNT(*) FROM grupe_neprodane").fetchone()[0]
    finally:
        conn.close()
    assert log["status"] == "greska"
    assert "Preuzimanje s portala nije uspjelo" in (log["napomena"] or "")
    assert prod == 0
    assert neprod == 0


def test_import_portal_auction_existing_requires_confirmation(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        conn.execute(
            "INSERT INTO nadmetanja(godina,broj_nadmetanja,datum_provjere,status) VALUES (2026,'42','2026-12-11T10:00:00','uvezeno')"
        )
        conn.commit()
    finally:
        conn.close()

    base = "https://nadmetanja.hrsume.hr/"
    routes = {base + "prikaz.asp?kljucnaRijec=20260412_drazba": _prikaz_html("2026-42")}
    client = _mock_client(routes)

    result = import_portal_auction(
        "20260412_drazba",
        data_dir=data_dir,
        client=client,
        base_url=base,
        confirm_overwrite=False,
    )

    assert result["summary"]["preskoceno"] == 1
    assert result["summary"]["za_potvrdu"] == [{"godina": 2026, "broj_nadmetanja": "42"}]
