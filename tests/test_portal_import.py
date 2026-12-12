from __future__ import annotations

from pathlib import Path
from urllib.parse import unquote

import httpx

from app.services.portal_service import fetch_new_auctions, import_portal_auction
from app.storage.db import get_connection, init_db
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
