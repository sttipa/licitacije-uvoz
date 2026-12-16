from app.services.portal_service import parse_prikaz_page


def test_parse_prikaz_page_extracts_links_broj_and_datum_otvaranja():
    html = """
    <html><body>
      <h1>Javno nadmetanje BROJ 2026 - 4</h1>
      <div>Datum otvaranja: 15.04.2026. u 10:00</div>
      <a href="/Dokumenti/Objava_2026_4.pdf">Objava</a>
      <a href="/Dokumenti/Zapisnik_2026_4.pdf">Zapisnik</a>
    </body></html>
    """
    out = parse_prikaz_page(html, "https://nadmetanja.hrsume.hr/prikaz.asp?kljucnaRijec=2026-04-0010-DRAZBA-DRVA-OGULIN")
    assert out["godina"] == 2026
    assert out["broj_nadmetanja"] == "4"
    assert out["objava_url"].endswith("/Dokumenti/Objava_2026_4.pdf")
    assert out["zapisnik_url"].endswith("/Dokumenti/Zapisnik_2026_4.pdf")
    assert out["datum_otvaranja"] == "2026-04-15T10:00"


def test_parse_prikaz_page_without_datum_returns_none():
    html = '<a href="Objava_2026_1.pdf">Objava</a><a href="Zapisnik_2026_1.pdf">Zapisnik</a>'
    out = parse_prikaz_page(html, "https://nadmetanja.hrsume.hr/prikaz.asp")
    assert out["datum_otvaranja"] is None
    assert out["godina"] == 2026

def test_import_portal_auction_upisuje_portal_key(tmp_path, monkeypatch):
    import httpx
    from app.services.portal_service import import_portal_auction
    from app.storage.db import get_connection, init_db

    html = """
    <html><body>
      <a href="/Dokumenti/Objava_2026_4.pdf">Objava</a>
      <a href="/Dokumenti/Zapisnik_2026_4.pdf">Zapisnik</a>
    </body></html>
    """

    def handler(request):
        url = str(request.url)
        if "prikaz.asp" in url:
            return httpx.Response(200, text=html)
        if url.endswith(".pdf"):
            return httpx.Response(200, content=b"%PDF-1.4 test")
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))

    def fake_import_local_folder(tmp_dir, data_dir="data", confirm_overwrite=False):
        db = init_db(data_dir)
        conn = get_connection(db)
        try:
            conn.execute(
                "INSERT OR IGNORE INTO nadmetanja (godina, broj_nadmetanja, datum_nadmetanja, datum_provjere, status, pdf_objava_putanja, pdf_zapisnik_putanja, napomena) VALUES (2026,'4',NULL,'2026-01-01T00:00:00','uvezeno','a','b',NULL)"
            )
            conn.commit()
        finally:
            conn.close()
        return {"results": [{"godina": 2026, "broj_nadmetanja": "4", "status": "uvezeno", "poruka": ""}], "summary": {}}

    monkeypatch.setattr("app.services.portal_service.import_local_folder", fake_import_local_folder)

    result = import_portal_auction("2026-04-0001-DRAZBA-DRVA-OGULIN", data_dir=tmp_path / "data", client=client)
    assert result["results"][0]["status"] == "uvezeno"

    db = init_db(tmp_path / "data")
    conn = get_connection(db)
    try:
        row = conn.execute("SELECT portal_key FROM nadmetanja WHERE godina=2026 AND broj_nadmetanja='4'").fetchone()
    finally:
        conn.close()
    assert row["portal_key"] == "2026-04-0001-DRAZBA-DRVA-OGULIN"
