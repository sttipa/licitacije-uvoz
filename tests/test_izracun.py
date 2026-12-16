from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from app.services.cjenik_service import activate_version, import_draft, validate_draft
from app.services.izracun_service import izracunaj_godinu
from app.storage.db import get_connection, init_db
from app.storage.repo import get_cjenik_verzija, insert_grupa_prodana, insert_nadmetanje_log

IMPORT = Path(__file__).resolve().parents[1] / "import_file"
REAL_DBF = IMPORT / "cjenikSD.DBF"
REAL_PDF = next(IMPORT.glob("*travanj*2026*.pdf"))


def _fake_rows(dbf_path: Path):
    from app.adapters.cjenik_dbf import read_dbf
    from app.adapters.cjenik_pdf import PdfSample
    rows = []
    ids = {"0711","0714","0716","0717","0718","0719","0720","0721","0722","0723","0724","0735","0532","0533","0534","0535","0536","0537","0538","0539","0540","0556"}
    for s in read_dbf(dbf_path).stavke:
        if str(s.sifra).zfill(4) in ids:
            rows.append(PdfSample(sifra=str(s.sifra).zfill(4), vrsta=s.vrsta, sortiment=s.sortiment, razred=s.razred, cijena=s.cijena, izvor="text", cijene=(s.cijena,)))
    return rows


def test_izracun_grupe_koristi_aktivni_cjenik(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        nad_id = insert_nadmetanje_log(conn, {
            "godina": 2026, "broj_nadmetanja": "1", "datum_nadmetanja": None,
            "datum_provjere": "2026-01-01", "status": "uvezeno",
        })
        insert_grupa_prodana(conn, nad_id, {
            "rb_grupa": 1, "sumarija": "Ogulin", "rb_stavke": 1, "vrsta_drva": "HRAST KITNJAK",
            "kds": "Ogrjevno drvo I klasa", "kolicina_m3": 10.0,
        })
        conn.commit()
    finally:
        conn.close()

    nacrt = import_draft(REAL_DBF, "Cjenik", "2026-04-01", "Izvor", data_dir)
    monkeypatch.setattr("app.adapters.cjenik_pdf.extract_rows", lambda path, use_ocr=True: _fake_rows(REAL_DBF))
    validate_draft(data_dir, nacrt["verzija_id"], REAL_PDF)
    activate_version(data_dir, nacrt["verzija_id"])

    summary = izracunaj_godinu(str(data_dir), 2026)
    assert summary["izracunato"] == 1

    conn = get_connection(db)
    try:
        row = conn.execute("SELECT vrijednost_ps, status, razlog FROM izracun_rezultat").fetchone()
        stavka = conn.execute("SELECT cijena_ps, vrijednost, cjenik_stavka_sifra FROM izracun_stavka").fetchone()
    finally:
        conn.close()
    assert row["status"] == "izracunato"
    assert row["vrijednost_ps"] == 441.2
    assert stavka["cijena_ps"] == 44.12
    assert stavka["vrijednost"] == 441.2
    assert stavka["cjenik_stavka_sifra"] == "0082"
