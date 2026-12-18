from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.domain.models import (
    IZRACUN_RAZLOGI,
    IZRACUN_RAZLOG_PRIORITET,
    IZRACUN_STATUSES,
    odaberi_primarni_razlog,
)
from app.services.cjenik_service import activate_version, import_draft, validate_draft
from app.services.dashboard_service import build_dashboard
from app.services.izracun_service import (
    ALIAS_MAP,
    izracunaj_grupu,
    izracunaj_grupu_iz_paketa,
    izracunaj_godinu,
    izracunaj_grupu_id_iz_paketa,
    potvrdi_odabir_cjenika,
)
from app.services.local_import_service import get_dashboard_data
from app.services.paket_service import get_veze_overview
from app.storage.db import get_connection, init_db
from app.storage.repo import (
    get_cjenik_verzija,
    get_izracun_za_grupu,
    insert_grupa_prodana,
    insert_nadmetanje_log,
    list_izracun_dogadaji,
)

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
            "godina": 2026, "broj_nadmetanja": "1", "datum_nadmetanja": "2026-04-01",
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
        row = conn.execute("SELECT vrijednost_ps, status, razlog, razlozi_json FROM izracun_rezultat").fetchone()
        stavka = conn.execute("SELECT cijena_ps, vrijednost, cjenik_stavka_sifra FROM izracun_stavka").fetchone()
    finally:
        conn.close()
    assert row["status"] == "izracunato"
    assert row["razlog"] is None
    assert row["razlozi_json"] is None
    assert row["vrijednost_ps"] == 441.2
    assert stavka["cijena_ps"] == 44.12
    assert stavka["vrijednost"] == 441.2
    assert stavka["cjenik_stavka_sifra"] == "0082"



def test_izracun_iz_paketa_zahtijeva_potvrdjenu_vezu_i_koristi_stavke(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        nad_id = insert_nadmetanje_log(conn, {
            "godina": 2026, "broj_nadmetanja": "2", "datum_nadmetanja": "2026-04-01",
            "datum_provjere": "2026-01-01", "status": "uvezeno",
        })
        insert_grupa_prodana(conn, nad_id, {
            "rb_grupa": 1, "sumarija": "Ogulin", "rb_stavke": 1, "vrsta_drva": "BUKVA",
            "kds": "Trupci F-I", "kolicina_m3": 10.0,
        })
        grupa_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.execute("INSERT INTO cjenik_verzija(status,naziv,datum_primjene,izvor,sha256,datoteka_putanja,broj_redaka,uvezeno_at,izvorni_naziv_datoteke) VALUES('aktivna','x','2026-01-01','test','h','p',1,'2026-01-01','x.dbf')")
        conn.execute("INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) VALUES(1,'01','01','03','',10.0,1)")
        conn.execute("INSERT INTO paketi(nadmetanje_id,naziv,izvor,status) VALUES(?,?,?,?)", (nad_id, "p", "lokalno", "preuzet"))
        conn.execute("INSERT INTO paket_grupa_veza(paket_id,grupa_id,status,izvor,kreirano_at) VALUES(1,?,'potvrdjeno','rucno','2026-01-01')", (grupa_id,))
        conn.execute("INSERT INTO paket_stavka(paket_id,rb,redni_broj,vrsta_drva,sortiment,razred,kolicina_m3,jedinica,izvorni_tekst) VALUES(1,1,1,'BUKVA','TRUPCI F-I','',2,'m3','x')")
        conn.commit()
    finally:
        conn.close()

    result = izracunaj_grupu_id_iz_paketa(str(data_dir), int(grupa_id))
    assert result["status"] == "izracunato"
    assert result["vrijednost_ps"] == 20.0
    assert result["stavke"][0]["cijena_ps"] == 10.0
    assert result["stavke"][0]["vrijednost"] == 20.0
    assert result["stavke"][0]["razlog"] == "izvor=classless"
    overview = get_veze_overview(str(data_dir), int(nad_id))
    detail = overview["izracuni"][int(grupa_id)]
    assert detail["cjenik"]["naziv"] == "x"
    assert detail["cjenik"]["datum_primjene"] == "2026-01-01"
    assert detail["stavke"][0]["izvor_paket"]["izvorni_tekst"] == "x"
    assert detail["stavke"][0]["cjenik_stavka"]["sifra"] == "01"
    assert detail["dogadaji"][0]["vrsta"] == "izracun"
    assert detail["dogadaji"][0]["podaci"]["novo"]["stavke"][0]["vrijednost"] == 20.0
    assert detail["dogadaji"][0]["cjenik"]["datum_primjene"] == "2026-01-01"
    assert detail["dogadaji"][0]["podaci"]["novo"]["stavke"][0]["cjenik_stavka"]["sifra"] == "01"


def test_pregled_grupe_prikazuje_razradu_i_trag_izracuna(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        nad_id, grupa_id = _nova_grupa(conn, 75)
        _aktivni_cjenik(conn, [("001", "01", "03", "A", 10.0)])
        _povezan_paket(conn, nad_id, grupa_id, [("BUKVA", "TRUPCI F-I", "A", 2.0)])
        conn.commit()
    finally:
        conn.close()
    izracunaj_grupu_id_iz_paketa(str(data_dir), grupa_id)

    from app.web.routes import router

    app = FastAPI()
    app.state.data_dir = str(data_dir)
    app.include_router(router)
    response = TestClient(app).get(f"/nadmetanja/{nad_id}/paketi")

    assert response.status_code == 200
    assert "Razrada izračuna" in response.text
    assert "2.000 × 10.00 = 20.00 EUR" in response.text
    assert "Trag izračuna" in response.text


def test_izracun_iz_paketa_bez_veze_je_nema_para(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        nad_id = insert_nadmetanje_log(conn, {
            "godina": 2026, "broj_nadmetanja": "3", "datum_nadmetanja": "2026-04-01",
            "datum_provjere": "2026-01-01", "status": "uvezeno",
        })
        insert_grupa_prodana(conn, nad_id, {
            "rb_grupa": 1, "sumarija": "Ogulin", "rb_stavke": 1, "vrsta_drva": "BUKVA",
            "kds": "Trupci F-I", "kolicina_m3": 10.0,
        })
        grupa_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.commit()
    finally:
        conn.close()

    result = izracunaj_grupu_id_iz_paketa(str(data_dir), int(grupa_id))
    assert result["status"] == "nije_izracunato"
    assert result["razlog"] == "nema_para"
    assert result["vrijednost_ps"] is None


def test_paket_nepoznata_vrsta_daje_nerijesenu_vrstu(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        nad_id = insert_nadmetanje_log(conn, {
            "godina": 2026, "broj_nadmetanja": "3a", "datum_nadmetanja": "2026-04-01",
            "datum_provjere": "2026-01-01", "status": "uvezeno",
        })
        insert_grupa_prodana(conn, nad_id, {
            "rb_grupa": 1, "sumarija": "Ogulin", "rb_stavke": 1, "vrsta_drva": "NEPOZNATA VRSTA",
            "kds": "Trupci F-I", "kolicina_m3": 10.0,
        })
        grupa_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.execute("INSERT INTO cjenik_verzija(status,naziv,datum_primjene,izvor,sha256,datoteka_putanja,broj_redaka,uvezeno_at,izvorni_naziv_datoteke) VALUES('aktivna','x','2026-01-01','test','h','p',1,'2026-01-01','x.dbf')")
        conn.execute("INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) VALUES(1,'01','01','03','A',10.0,1)")
        conn.execute("INSERT INTO paketi(nadmetanje_id,naziv,izvor,status) VALUES(?,?,?,?)", (nad_id, "p", "lokalno", "preuzet"))
        conn.execute("INSERT INTO paket_grupa_veza(paket_id,grupa_id,status,izvor,kreirano_at) VALUES(1,?,'potvrdjeno','rucno','2026-01-01')", (grupa_id,))
        conn.execute("INSERT INTO paket_stavka(paket_id,rb,redni_broj,vrsta_drva,sortiment,razred,kolicina_m3,jedinica,izvorni_tekst) VALUES(1,1,1,'NEPOZNATA VRSTA','TRUPCI F-I','A',10,'m3','x')")
        conn.commit()
    finally:
        conn.close()

    result = izracunaj_grupu_id_iz_paketa(str(data_dir), int(grupa_id))
    assert result["status"] == "nije_izracunato"
    assert result["razlog"] == "nerijesena_vrsta"
    assert result["vrijednost_ps"] is None
    assert result["stavke"][0]["status"] == "nerijeseno"


def test_izracun_trupci_ne_koristi_cijenu_drugog_razreda(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        nad_id = insert_nadmetanje_log(conn, {
            "godina": 2026, "broj_nadmetanja": "4", "datum_nadmetanja": "2026-04-01",
            "datum_provjere": "2026-01-01", "status": "uvezeno",
        })
        insert_grupa_prodana(conn, nad_id, {
            "rb_grupa": 1, "sumarija": "Ogulin", "rb_stavke": 1, "vrsta_drva": "BUKVA",
            "kds": "Trupci F-I", "kolicina_m3": 10.0,
        })
        conn.execute("INSERT INTO cjenik_verzija(status,naziv,datum_primjene,izvor,sha256,datoteka_putanja,broj_redaka,uvezeno_at,izvorni_naziv_datoteke) VALUES('aktivna','x','2026-01-01','test','h','p',2,'2026-01-01','x.dbf')")
        conn.execute("INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) VALUES(1,'002','01','03','B',99.0,2)")
        conn.commit()
    finally:
        conn.close()

    summary = izracunaj_godinu(str(data_dir), 2026)
    assert summary["nije_izracunato"] == 1
    conn = get_connection(db)
    try:
        row = conn.execute("SELECT status, razlog, razlozi_json, vrijednost_ps FROM izracun_rezultat").fetchone()
    finally:
        conn.close()
    assert row["status"] == "nije_izracunato"
    assert row["razlog"] == "nerijesen_konflikt"
    assert "nerijesen_konflikt" in row["razlozi_json"]
    assert row["vrijednost_ps"] is None


def test_izracun_trupci_tocan_pogodak_razreda(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        nad_id = insert_nadmetanje_log(conn, {
            "godina": 2026, "broj_nadmetanja": "5", "datum_nadmetanja": "2026-04-01",
            "datum_provjere": "2026-01-01", "status": "uvezeno",
        })
        insert_grupa_prodana(conn, nad_id, {
            "rb_grupa": 1, "sumarija": "Ogulin", "rb_stavke": 1, "vrsta_drva": "BUKVA",
            "kds": "Trupci F-I", "kolicina_m3": 10.0,
        })
        grupa_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.execute("INSERT INTO cjenik_verzija(status,naziv,datum_primjene,izvor,sha256,datoteka_putanja,broj_redaka,uvezeno_at,izvorni_naziv_datoteke) VALUES('aktivna','x','2026-01-01','test','h','p',2,'2026-01-01','x.dbf')")
        conn.execute("INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) VALUES(1,'001','01','03','A',10.0,1)")
        conn.execute("INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) VALUES(1,'002','01','03','B',99.0,2)")
        conn.execute("INSERT INTO paketi(nadmetanje_id,naziv,izvor,status) VALUES(?,?,?,?)", (nad_id, "p", "lokalno", "preuzet"))
        conn.execute("INSERT INTO paket_grupa_veza(paket_id,grupa_id,status,izvor,kreirano_at) VALUES(1,?,'potvrdjeno','rucno','2026-01-01')", (grupa_id,))
        conn.execute("INSERT INTO paket_stavka(paket_id,rb,redni_broj,vrsta_drva,sortiment,razred,kolicina_m3,jedinica,izvorni_tekst) VALUES(1,1,1,'BUKVA','TRUPCI F-I','A',10,'m3','x')")
        conn.commit()
    finally:
        conn.close()

    result = izracunaj_grupu_id_iz_paketa(str(data_dir), int(grupa_id))
    assert result["status"] == "izracunato"
    assert result["vrijednost_ps"] == 100.0
    assert result["stavke"][0]["cjenik_stavka_sifra"] == "001"
    assert result["stavke"][0]["razlog"] == "izvor=tocan_pogodak"


def test_idempotentnost_izracuna_iz_paketa(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        nad_id = insert_nadmetanje_log(conn, {
            "godina": 2026, "broj_nadmetanja": "6", "datum_nadmetanja": "2026-04-01",
            "datum_provjere": "2026-01-01", "status": "uvezeno",
        })
        insert_grupa_prodana(conn, nad_id, {
            "rb_grupa": 1, "sumarija": "Ogulin", "rb_stavke": 1, "vrsta_drva": "BUKVA",
            "kds": "Trupci F-I", "kolicina_m3": 10.0,
        })
        grupa_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.execute("INSERT INTO cjenik_verzija(status,naziv,datum_primjene,izvor,sha256,datoteka_putanja,broj_redaka,uvezeno_at,izvorni_naziv_datoteke) VALUES('aktivna','x','2026-01-01','test','h','p',1,'2026-01-01','x.dbf')")
        conn.execute("INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) VALUES(1,'001','01','03','A',10.0,1)")
        conn.execute("INSERT INTO paketi(nadmetanje_id,naziv,izvor,status) VALUES(?,?,?,?)", (nad_id, "p", "lokalno", "preuzet"))
        conn.execute("INSERT INTO paket_grupa_veza(paket_id,grupa_id,status,izvor,kreirano_at) VALUES(1,?,'potvrdjeno','rucno','2026-01-01')", (grupa_id,))
        conn.execute("INSERT INTO paket_stavka(paket_id,rb,redni_broj,vrsta_drva,sortiment,razred,kolicina_m3,jedinica,izvorni_tekst) VALUES(1,1,1,'BUKVA','TRUPCI F-I','A',10,'m3','x')")
        conn.commit()
    finally:
        conn.close()

    r1 = izracunaj_grupu_id_iz_paketa(str(data_dir), int(grupa_id))
    r2 = izracunaj_grupu_id_iz_paketa(str(data_dir), int(grupa_id))
    assert r1["status"] == r2["status"] == "izracunato"
    assert r1["vrijednost_ps"] == r2["vrijednost_ps"] == 100.0
    conn = get_connection(db)
    try:
        rez = conn.execute("SELECT COUNT(*) FROM izracun_rezultat").fetchone()[0]
        stavke = conn.execute("SELECT COUNT(*) FROM izracun_stavka").fetchone()[0]
        dogadaji = list_izracun_dogadaji(conn, int(grupa_id))
    finally:
        conn.close()
    assert rez == 1
    assert stavke == 1
    assert [d["vrsta"] for d in reversed(dogadaji)] == ["izracun", "preracun"]
    assert dogadaji[0]["podaci"]["prethodno"]["vrijednost_ps"] == 100.0
    assert dogadaji[0]["podaci"]["novo"]["stavke"][0]["cjenik_stavka_sifra"] == "001"


def test_rucni_iznos_se_ne_prepisuje_bez_potvrde(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        nad_id = insert_nadmetanje_log(conn, {
            "godina": 2026, "broj_nadmetanja": "7", "datum_nadmetanja": "2026-04-01",
            "datum_provjere": "2026-01-01", "status": "uvezeno",
        })
        insert_grupa_prodana(conn, nad_id, {
            "rb_grupa": 1, "sumarija": "Ogulin", "rb_stavke": 1, "vrsta_drva": "BUKVA",
            "kds": "Trupci F-I", "kolicina_m3": 10.0,
        })
        grupa_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.execute("INSERT INTO cjenik_verzija(status,naziv,datum_primjene,izvor,sha256,datoteka_putanja,broj_redaka,uvezeno_at,izvorni_naziv_datoteke) VALUES('aktivna','x','2026-01-01','test','h','p',1,'2026-01-01','x.dbf')")
        conn.execute("INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) VALUES(1,'001','01','03','A',10.0,1)")
        conn.execute("INSERT INTO paketi(nadmetanje_id,naziv,izvor,status) VALUES(?,?,?,?)", (nad_id, "p", "lokalno", "preuzet"))
        conn.execute("INSERT INTO paket_grupa_veza(paket_id,grupa_id,status,izvor,kreirano_at) VALUES(1,?,'potvrdjeno','rucno','2026-01-01')", (grupa_id,))
        conn.execute("INSERT INTO paket_stavka(paket_id,rb,redni_broj,vrsta_drva,sortiment,razred,kolicina_m3,jedinica,izvorni_tekst) VALUES(1,1,1,'BUKVA','TRUPCI F-I','A',10,'m3','x')")
        conn.execute("INSERT INTO izracun_rezultat(grupa_id,status,razlog,vrijednost_ps,izracunato_at) VALUES(?,'rucno','rucni unos',999.0,'2026-01-01')", (grupa_id,))
        conn.commit()
    finally:
        conn.close()

    locked = izracunaj_grupu_id_iz_paketa(str(data_dir), int(grupa_id))
    assert locked["status"] == "rucno"
    assert locked["vrijednost_ps"] == 999.0
    assert locked["razlog"] == "rucni unos"
    assert locked["preskoceno_rucno"] is True
    forced = izracunaj_grupu_id_iz_paketa(str(data_dir), int(grupa_id), force_rucno=True)
    assert forced["status"] == "izracunato"
    assert forced["vrijednost_ps"] == 100.0


def test_legacni_izracun_koristi_isti_redoslijed_cijena(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        nad_id = insert_nadmetanje_log(conn, {
            "godina": 2026, "broj_nadmetanja": "8", "datum_nadmetanja": "2026-04-01",
            "datum_provjere": "2026-01-01", "status": "uvezeno",
        })
        insert_grupa_prodana(conn, nad_id, {
            "rb_grupa": 1, "sumarija": "Ogulin", "rb_stavke": 1, "vrsta_drva": "BUKVA",
            "kds": "Trupci F-II", "kolicina_m3": 10.0,
        })
        conn.execute("INSERT INTO cjenik_verzija(status,naziv,datum_primjene,izvor,sha256,datoteka_putanja,broj_redaka,uvezeno_at,izvorni_naziv_datoteke) VALUES('aktivna','x','2026-01-01','test','h','p',2,'2026-01-01','x.dbf')")
        conn.execute("INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) VALUES(1,'001','01','04','A',10.0,1)")
        conn.execute("INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) VALUES(1,'002','01','04','B',20.0,2)")
        conn.commit()
    finally:
        conn.close()

    summary = izracunaj_godinu(str(data_dir), 2026)
    assert summary["izracunato"] == 1
    conn = get_connection(db)
    try:
        row = conn.execute("SELECT vrijednost_ps, status FROM izracun_rezultat").fetchone()
        stavka = conn.execute("SELECT cijena_ps, razlog, cjenik_stavka_sifra FROM izracun_stavka").fetchone()
    finally:
        conn.close()
    assert row["status"] == "izracunato"
    assert row["vrijednost_ps"] == 100.0
    assert stavka["cijena_ps"] == 10.0
    assert stavka["cjenik_stavka_sifra"] == "001"
    assert stavka["razlog"] == "izvor=tocan_pogodak"


def test_eksplicitni_alias_je_zabiljezen_u_izvoru_odluke(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        nad_id = insert_nadmetanje_log(conn, {
            "godina": 2026, "broj_nadmetanja": "9", "datum_nadmetanja": "2026-04-01",
            "datum_provjere": "2026-01-01", "status": "uvezeno",
        })
        insert_grupa_prodana(conn, nad_id, {
            "rb_grupa": 1, "sumarija": "Ogulin", "rb_stavke": 1, "vrsta_drva": "BUKVA",
            "kds": "Trupci nepoznatog razreda", "kolicina_m3": 3.0,
        })
        grupa_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.execute("INSERT INTO cjenik_verzija(status,naziv,datum_primjene,izvor,sha256,datoteka_putanja,broj_redaka,uvezeno_at,izvorni_naziv_datoteke) VALUES('aktivna','x','2026-01-01','test','h','p',1,'2026-01-01','x.dbf')")
        conn.execute("INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) VALUES(1,'A1','01','03','',5.0,1)")
        conn.execute("INSERT INTO paketi(nadmetanje_id,naziv,izvor,status) VALUES(?,?,?,?)", (nad_id, "p", "lokalno", "preuzet"))
        conn.execute("INSERT INTO paket_grupa_veza(paket_id,grupa_id,status,izvor,kreirano_at) VALUES(1,?,'potvrdjeno','rucno','2026-01-01')", (grupa_id,))
        conn.execute("INSERT INTO paket_stavka(paket_id,rb,redni_broj,vrsta_drva,sortiment,razred,kolicina_m3,jedinica,izvorni_tekst) VALUES(1,1,1,'BUKVA','TRUPCI NEPOZNATOG RAZREDA','',3,'m3','x')")
        conn.commit()
    finally:
        conn.close()

    result = izracunaj_grupu_id_iz_paketa(str(data_dir), int(grupa_id))
    assert result["status"] == "izracunato"
    assert result["vrijednost_ps"] == 15.0
    assert result["stavke"][0]["cijena_ps"] == 5.0
    assert result["stavke"][0]["razlog"] == "izvor=alias:bukva-trupci"


def test_konflikt_u_paketu_nema_nula_zamjene(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        nad_id = insert_nadmetanje_log(conn, {
            "godina": 2026, "broj_nadmetanja": "10", "datum_nadmetanja": "2026-04-01",
            "datum_provjere": "2026-01-01", "status": "uvezeno",
        })
        insert_grupa_prodana(conn, nad_id, {
            "rb_grupa": 1, "sumarija": "Ogulin", "rb_stavke": 1, "vrsta_drva": "BUKVA",
            "kds": "Trupci F-I", "kolicina_m3": 10.0,
        })
        grupa_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.execute("INSERT INTO cjenik_verzija(status,naziv,datum_primjene,izvor,sha256,datoteka_putanja,broj_redaka,uvezeno_at,izvorni_naziv_datoteke) VALUES('aktivna','x','2026-01-01','test','h','p',2,'2026-01-01','x.dbf')")
        conn.execute("INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) VALUES(1,'001','01','03','A',10.0,1)")
        conn.execute("INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) VALUES(1,'002','01','03','A',20.0,2)")
        conn.execute("INSERT INTO paketi(nadmetanje_id,naziv,izvor,status) VALUES(?,?,?,?)", (nad_id, "p", "lokalno", "preuzet"))
        conn.execute("INSERT INTO paket_grupa_veza(paket_id,grupa_id,status,izvor,kreirano_at) VALUES(1,?,'potvrdjeno','rucno','2026-01-01')", (grupa_id,))
        conn.execute("INSERT INTO paket_stavka(paket_id,rb,redni_broj,vrsta_drva,sortiment,razred,kolicina_m3,jedinica,izvorni_tekst) VALUES(1,1,1,'BUKVA','TRUPCI F-I','A',10,'m3','x')")
        conn.commit()
    finally:
        conn.close()

    result = izracunaj_grupu_id_iz_paketa(str(data_dir), int(grupa_id))
    assert result["status"] == "nije_izracunato"
    assert result["razlog"] == "nerijesen_konflikt"
    assert result["vrijednost_ps"] is None
    assert all(s["vrijednost"] is None and s["status"] == "konflikt" for s in result["stavke"])
    conn = get_connection(db)
    try:
        row = conn.execute("SELECT status, vrijednost_ps FROM izracun_rezultat").fetchone()
    finally:
        conn.close()
    assert row["status"] == "nije_izracunato"
    assert row["vrijednost_ps"] is None


def test_grupni_iznos_je_zbroj_zaokruzenih_stavki(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        nad_id = insert_nadmetanje_log(conn, {
            "godina": 2026, "broj_nadmetanja": "11", "datum_nadmetanja": "2026-04-01",
            "datum_provjere": "2026-01-01", "status": "uvezeno",
        })
        insert_grupa_prodana(conn, nad_id, {
            "rb_grupa": 1, "sumarija": "Ogulin", "rb_stavke": 1, "vrsta_drva": "BUKVA",
            "kds": "Trupci F-I", "kolicina_m3": 2.0,
        })
        grupa_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.execute("INSERT INTO cjenik_verzija(status,naziv,datum_primjene,izvor,sha256,datoteka_putanja,broj_redaka,uvezeno_at,izvorni_naziv_datoteke) VALUES('aktivna','x','2026-01-01','test','h','p',1,'2026-01-01','x.dbf')")
        conn.execute("INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) VALUES(1,'001','01','03','',0.005,1)")
        conn.execute("INSERT INTO paketi(nadmetanje_id,naziv,izvor,status) VALUES(?,?,?,?)", (nad_id, "p", "lokalno", "preuzet"))
        conn.execute("INSERT INTO paket_grupa_veza(paket_id,grupa_id,status,izvor,kreirano_at) VALUES(1,?,'potvrdjeno','rucno','2026-01-01')", (grupa_id,))
        conn.executemany(
            "INSERT INTO paket_stavka(paket_id,rb,redni_broj,vrsta_drva,sortiment,razred,kolicina_m3,jedinica,izvorni_tekst) VALUES(1,?,?,'BUKVA','TRUPCI F-I','',1,'m3','x')",
            [(1, 1), (2, 2)],
        )
        conn.commit()
    finally:
        conn.close()

    result = izracunaj_grupu_id_iz_paketa(str(data_dir), int(grupa_id))
    assert result["status"] == "izracunato"
    assert [s["vrijednost"] for s in result["stavke"]] == [0.01, 0.01]
    assert result["vrijednost_ps"] == 0.02


def test_izracun_ne_ucenovi_nove_aliasa(tmp_path):
    prije = dict(ALIAS_MAP)
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        nad_id = insert_nadmetanje_log(conn, {
            "godina": 2026, "broj_nadmetanja": "12", "datum_nadmetanja": "2026-04-01",
            "datum_provjere": "2026-01-01", "status": "uvezeno",
        })
        insert_grupa_prodana(conn, nad_id, {
            "rb_grupa": 1, "sumarija": "Ogulin", "rb_stavke": 1, "vrsta_drva": "NEPOZNATO",
            "kds": "Nepoznati sortiment", "kolicina_m3": 1.0,
        })
        conn.execute("INSERT INTO cjenik_verzija(status,naziv,datum_primjene,izvor,sha256,datoteka_putanja,broj_redaka,uvezeno_at,izvorni_naziv_datoteke) VALUES('aktivna','x','2026-01-01','test','h','p',1,'2026-01-01','x.dbf')")
        conn.execute("INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) VALUES(1,'001','01','03','',10.0,1)")
        conn.commit()
    finally:
        conn.close()

    summary = izracunaj_godinu(str(data_dir), 2026)
    assert summary["nije_izracunato"] == 1
    conn = get_connection(db)
    try:
        row = conn.execute("SELECT status, razlog FROM izracun_rezultat").fetchone()
    finally:
        conn.close()
    assert row["status"] == "nije_izracunato"
    assert row["razlog"] == "nerijesena_vrsta"
    assert ALIAS_MAP == prije


def test_bulk_izracun_postuje_rucni_iznos_i_force(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        nad_id = insert_nadmetanje_log(conn, {
            "godina": 2026, "broj_nadmetanja": "13", "datum_nadmetanja": "2026-04-01",
            "datum_provjere": "2026-01-01", "status": "uvezeno",
        })
        insert_grupa_prodana(conn, nad_id, {
            "rb_grupa": 1, "sumarija": "Ogulin", "rb_stavke": 1, "vrsta_drva": "BUKVA",
            "kds": "Trupci F-I", "kolicina_m3": 10.0,
        })
        grupa_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.execute("INSERT INTO cjenik_verzija(status,naziv,datum_primjene,izvor,sha256,datoteka_putanja,broj_redaka,uvezeno_at,izvorni_naziv_datoteke) VALUES('aktivna','x','2026-01-01','test','h','p',1,'2026-01-01','x.dbf')")
        conn.execute("INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) VALUES(1,'001','01','03','',10.0,1)")
        conn.execute("INSERT INTO izracun_rezultat(grupa_id,status,razlog,vrijednost_ps,izracunato_at) VALUES(?,'rucno','rucni unos',999.0,'2026-01-01')", (grupa_id,))
        conn.commit()
    finally:
        conn.close()

    locked = izracunaj_godinu(str(data_dir), 2026)
    assert locked["rucno"] == 1
    conn = get_connection(db)
    try:
        row = conn.execute("SELECT status, vrijednost_ps, automatska_vrijednost_ps FROM izracun_rezultat").fetchone()
    finally:
        conn.close()
    assert row["vrijednost_ps"] == 999.0
    assert row["automatska_vrijednost_ps"] == 100.0

    forced = izracunaj_godinu(str(data_dir), 2026, force_rucno=True)
    assert forced["izracunato"] == 1
    conn = get_connection(db)
    try:
        row = conn.execute("SELECT status, vrijednost_ps FROM izracun_rezultat").fetchone()
    finally:
        conn.close()
    assert row["status"] == "izracunato"
    assert row["vrijednost_ps"] == 100.0


def _nova_grupa(conn, broj, *, datum="2026-04-01", vrsta="BUKVA", kds="Trupci F-I", kolicina=10.0):
    nad_id = insert_nadmetanje_log(conn, {
        "godina": 2026, "broj_nadmetanja": str(broj), "datum_nadmetanja": datum,
        "datum_provjere": "2026-01-01", "status": "uvezeno",
    })
    insert_grupa_prodana(conn, nad_id, {
        "rb_grupa": 1, "sumarija": "Ogulin", "rb_stavke": 1,
        "vrsta_drva": vrsta, "kds": kds, "kolicina_m3": kolicina,
    })
    return nad_id, int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])


def _aktivni_cjenik(conn, rows):
    cur = conn.execute(
        "INSERT INTO cjenik_verzija(status,naziv,datum_primjene,izvor,sha256,datoteka_putanja,broj_redaka,uvezeno_at,izvorni_naziv_datoteke) "
        "VALUES('aktivna','x','2026-01-01','test','h','p',?,'2026-01-01','x.dbf')",
        (len(rows),),
    )
    verzija_id = int(cur.lastrowid)
    conn.executemany(
        "INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) VALUES(?,?,?,?,?,?,?)",
        [(verzija_id, sifra, vrsta, sortiment, razred, cijena, redni) for redni, (sifra, vrsta, sortiment, razred, cijena) in enumerate(rows, start=1)],
    )
    return verzija_id


def _povezan_paket(conn, nad_id, grupa_id, stavke):
    cur = conn.execute(
        "INSERT INTO paketi(nadmetanje_id,naziv,izvor,status) VALUES(?,?,?,?)",
        (nad_id, "p", "lokalno", "preuzet"),
    )
    paket_id = int(cur.lastrowid)
    conn.execute(
        "INSERT INTO paket_grupa_veza(paket_id,grupa_id,status,izvor,kreirano_at) VALUES(?,?,'potvrdjeno','rucno','2026-01-01')",
        (paket_id, grupa_id),
    )
    conn.executemany(
        "INSERT INTO paket_stavka(paket_id,rb,redni_broj,vrsta_drva,sortiment,razred,kolicina_m3,jedinica,izvorni_tekst) VALUES(?,?,?,?,?,?,?,?,?)",
        [(paket_id, rb, rb, vrsta, sortiment, razred, kolicina, "m3", "x") for rb, (vrsta, sortiment, razred, kolicina) in enumerate(stavke, start=1)],
    )
    return paket_id


def _grupa_iz_baze(conn, grupa_id):
    row = conn.execute(
        "SELECT g.*, n.datum_nadmetanja, n.godina FROM grupe_prodane g "
        "JOIN nadmetanja n ON n.id=g.nadmetanje_id WHERE g.id=?",
        (int(grupa_id),),
    ).fetchone()
    return dict(row)


def test_izriciti_odabir_rjesava_konflikt_samo_za_jednu_stavku(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        nad_id, grupa_id = _nova_grupa(conn, 70)
        druga_nad_id, druga_grupa_id = _nova_grupa(conn, 71)
        verzija_id = _aktivni_cjenik(conn, [
            ("001", "01", "03", "A", 10.0),
            ("002", "01", "03", "A", 20.0),
        ])
        paket_id = _povezan_paket(conn, nad_id, grupa_id, [("BUKVA", "TRUPCI F-I", "A", 2.0)])
        drugi_paket_id = _povezan_paket(
            conn, druga_nad_id, druga_grupa_id, [("BUKVA", "TRUPCI F-I", "A", 2.0)]
        )
        conn.commit()
        paket_stavka_id = int(conn.execute(
            "SELECT id FROM paket_stavka WHERE paket_id=?",
            (paket_id,),
        ).fetchone()["id"])
        odabrana_cijena_id = int(conn.execute(
            "SELECT id FROM cjenik_stavka WHERE verzija_id=? AND sifra='002'",
            (verzija_id,),
        ).fetchone()["id"])
        druga_paket_stavka_id = int(conn.execute(
            "SELECT id FROM paket_stavka WHERE paket_id=?",
            (drugi_paket_id,),
        ).fetchone()["id"])
    finally:
        conn.close()

    before = izracunaj_grupu_id_iz_paketa(str(data_dir), druga_grupa_id)
    assert before["status"] == "nije_izracunato"
    assert before["razlog"] == "nerijesen_konflikt"

    result = potvrdi_odabir_cjenika(
        str(data_dir),
        nadmetanje_id=nad_id,
        grupa_id=grupa_id,
        paket_stavka_id=paket_stavka_id,
        cjenik_stavka_id=odabrana_cijena_id,
    )
    assert result["status"] == "izracunato"
    assert result["vrijednost_ps"] == 40.0
    assert result["stavke"][0]["cjenik_stavka_sifra"] == "002"
    assert result["stavke"][0]["razlog"].startswith("izvor=rucni_odabir:")

    after = izracunaj_grupu_id_iz_paketa(str(data_dir), druga_grupa_id)
    assert after["status"] == "nije_izracunato"
    conn = get_connection(db)
    try:
        decision = conn.execute(
            "SELECT grupa_id, paket_stavka_id, cjenik_verzija_id, cjenik_stavka_id FROM izracun_odluka_stavka"
        ).fetchone()
    finally:
        conn.close()
    assert dict(decision) == {
        "grupa_id": grupa_id,
        "paket_stavka_id": paket_stavka_id,
        "cjenik_verzija_id": verzija_id,
        "cjenik_stavka_id": odabrana_cijena_id,
    }
    assert druga_paket_stavka_id != paket_stavka_id


def test_izriciti_odabir_moze_potvrditi_nepoznatu_vrstu_i_izlozen_je_u_pregledu(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        nad_id, grupa_id = _nova_grupa(conn, 72)
        verzija_id = _aktivni_cjenik(conn, [("001", "01", "03", "", 15.0)])
        paket_id = _povezan_paket(
            conn, nad_id, grupa_id, [("NEPOZNATA VRSTA", "TRUPCI F-I", "A", 3.0)]
        )
        conn.commit()
        paket_stavka_id = int(conn.execute(
            "SELECT id FROM paket_stavka WHERE paket_id=?",
            (paket_id,),
        ).fetchone()["id"])
        cjenik_stavka_id = int(conn.execute(
            "SELECT id FROM cjenik_stavka WHERE verzija_id=?",
            (verzija_id,),
        ).fetchone()["id"])
    finally:
        conn.close()

    unresolved = izracunaj_grupu_id_iz_paketa(str(data_dir), grupa_id)
    assert unresolved["status"] == "nije_izracunato"
    assert unresolved["razlog"] == "nerijesena_vrsta"
    overview = get_veze_overview(str(data_dir), nad_id)
    line = overview["izracuni"][grupa_id]["stavke"][0]
    assert line["paket_stavka_id"] == paket_stavka_id
    assert line["cjenik_opcije"][0]["id"] == cjenik_stavka_id

    resolved = potvrdi_odabir_cjenika(
        str(data_dir),
        nadmetanje_id=nad_id,
        grupa_id=grupa_id,
        paket_stavka_id=paket_stavka_id,
        cjenik_stavka_id=cjenik_stavka_id,
    )
    assert resolved["status"] == "izracunato"
    assert resolved["vrijednost_ps"] == 45.0


def test_izriciti_odabir_blokira_cijenu_iz_nevazeceg_cjenika(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        nad_id, grupa_id = _nova_grupa(conn, 73)
        _aktivni_cjenik(conn, [("001", "01", "03", "A", 10.0), ("002", "01", "03", "A", 20.0)])
        paket_id = _povezan_paket(conn, nad_id, grupa_id, [("BUKVA", "TRUPCI F-I", "A", 1.0)])
        conn.execute(
            "INSERT INTO cjenik_verzija(status,naziv,datum_primjene,izvor,sha256,datoteka_putanja,broj_redaka,uvezeno_at,izvorni_naziv_datoteke) VALUES('nacrt','draft','2026-01-01','test','h','p',1,'2026-01-01','draft.dbf')"
        )
        draft_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.execute(
            "INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) VALUES(?,'099','01','03','A',99.0,1)",
            (draft_id,),
        )
        draft_stavka_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        paket_stavka_id = int(conn.execute("SELECT id FROM paket_stavka WHERE paket_id=?", (paket_id,)).fetchone()["id"])
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(ValueError, match="ne pripada važećem cjeniku"):
        potvrdi_odabir_cjenika(
            str(data_dir),
            nadmetanje_id=nad_id,
            grupa_id=grupa_id,
            paket_stavka_id=paket_stavka_id,
            cjenik_stavka_id=draft_stavka_id,
        )
    conn = get_connection(db)
    try:
        assert conn.execute("SELECT COUNT(*) FROM izracun_odluka_stavka").fetchone()[0] == 0
    finally:
        conn.close()


def test_primarni_razlog_po_fiksnom_prioritetu():
    for i, kod in enumerate(IZRACUN_RAZLOG_PRIORITET):
        assert odaberi_primarni_razlog(list(IZRACUN_RAZLOG_PRIORITET[i:])) == kod
    assert odaberi_primarni_razlog(["greska", "nerijesen_konflikt", "nema_cijene"]) == "nema_cijene"
    assert set(IZRACUN_RAZLOGI) == set(IZRACUN_RAZLOG_PRIORITET)
    assert set(IZRACUN_STATUSES) == {"izracunato", "rucno", "nije_izracunato"}


@pytest.mark.parametrize("scenario,kod", [
    ("bez_datuma", "nema_datuma_nadmetanja"),
    ("bez_cjenika", "nema_cjenika_za_datum"),
    ("bez_kolicine", "greska"),
    ("nepoznata_vrsta", "nerijesena_vrsta"),
    ("bez_cijene", "nema_cijene"),
    ("konflikt", "nerijesen_konflikt"),
])
def test_legacni_izracun_vraca_dopusteni_status_i_razlog(tmp_path, scenario, kod):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        datum = None if scenario == "bez_datuma" else "2026-04-01"
        _, grupa_id = _nova_grupa(conn, 20, datum=datum)
        if scenario == "bez_kolicine":
            conn.execute("UPDATE grupe_prodane SET kolicina_m3=NULL WHERE id=?", (grupa_id,))
        elif scenario == "nepoznata_vrsta":
            conn.execute(
                "UPDATE grupe_prodane SET vrsta_drva='NEPOZNATO', kds='Nepoznati sortiment' WHERE id=?",
                (grupa_id,),
            )
        if scenario not in {"bez_datuma", "bez_cjenika"}:
            if scenario == "konflikt":
                _aktivni_cjenik(conn, [
                    ("001", "01", "03", "A", 10.0),
                    ("002", "01", "03", "A", 20.0),
                ])
            elif scenario == "bez_cijene":
                _aktivni_cjenik(conn, [])
            else:
                _aktivni_cjenik(conn, [("001", "01", "03", "", 10.0)])
        conn.commit()
        result = izracunaj_grupu(conn, _grupa_iz_baze(conn, grupa_id), izracunato_at="2026-01-01T00:00:00")
    finally:
        conn.close()

    assert result["status"] in IZRACUN_STATUSES
    assert result["status"] == "nije_izracunato"
    assert result["razlog"] in IZRACUN_RAZLOGI
    assert result["razlog"] == kod
    assert result["vrijednost_ps"] is None
    assert result["razlozi"] and result["razlozi"][0]["kod"] == kod


@pytest.mark.parametrize("scenario,kod", [
    ("bez_veze", "nema_para"),
    ("bez_stavki", "nema_paketa"),
    ("bez_datuma", "nema_datuma_nadmetanja"),
    ("bez_cjenika", "nema_cjenika_za_datum"),
    ("bez_cijene", "nema_cijene"),
    ("konflikt", "nerijesen_konflikt"),
])
def test_izracun_iz_paketa_vraca_dopusteni_status_i_razlog(tmp_path, scenario, kod):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        datum = None if scenario == "bez_datuma" else "2026-04-01"
        nad_id, grupa_id = _nova_grupa(conn, 30, datum=datum)
        if scenario not in {"bez_veze", "bez_cjenika"}:
            _aktivni_cjenik(conn, [
                ("001", "01", "03", "A", 10.0),
                ("002", "01", "03", "A", 20.0),
            ] if scenario == "konflikt" else [("001", "01", "03", "", 10.0)])
        if scenario != "bez_veze":
            if scenario == "bez_stavki":
                stavke = []
            elif scenario == "konflikt":
                stavke = [("BUKVA", "TRUPCI F-I", "A", 1.0)]
            else:
                stavke = [("JELA", "OGRJEV", "", 1.0)]
            _povezan_paket(conn, nad_id, grupa_id, stavke)
        conn.commit()
        result = izracunaj_grupu_iz_paketa(conn, _grupa_iz_baze(conn, grupa_id), izracunato_at="2026-01-01T00:00:00")
    finally:
        conn.close()

    assert result["status"] == "nije_izracunato"
    assert result["status"] in IZRACUN_STATUSES
    assert result["razlog"] == kod
    assert result["razlog"] in IZRACUN_RAZLOGI
    assert result["vrijednost_ps"] is None
    assert result["razlozi"] and result["razlozi"][0]["kod"] == kod


def test_vise_uzroka_se_pohranjuju_a_primarni_je_po_prioritetu(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        nad_id, grupa_id = _nova_grupa(conn, 40)
        _aktivni_cjenik(conn, [
            ("001", "01", "03", "A", 10.0),
            ("002", "01", "03", "A", 20.0),
        ])
        _povezan_paket(conn, nad_id, grupa_id, [
            ("BUKVA", "TRUPCI F-I", "A", 1.0),
            ("BUKVA", "TRUPCI F-I", "A", None),
            ("JELA", "OGRJEV", "", 1.0),
        ])
        conn.commit()
    finally:
        conn.close()

    result = izracunaj_grupu_id_iz_paketa(str(data_dir), grupa_id)
    assert result["status"] == "nije_izracunato"
    assert result["razlog"] == "nema_cijene"
    assert {u["kod"] for u in result["razlozi"]} == {"nema_cijene", "nerijesen_konflikt", "greska"}

    conn = get_connection(db)
    try:
        stored = get_izracun_za_grupu(conn, grupa_id)
    finally:
        conn.close()
    assert stored["status"] == "nije_izracunato"
    assert stored["razlog"] == "nema_cijene"
    assert stored["vrijednost_ps"] is None
    assert {u["kod"] for u in stored["razlozi"]} == {"nema_cijene", "nerijesen_konflikt", "greska"}
    assert {s["status"] for s in stored["stavke"]} == {"konflikt", "greska", "nerijeseno"}
    assert all(s["vrijednost"] is None for s in stored["stavke"])


def test_dashboard_agregira_statuse_i_razloge_iz_baze(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        _, prvi = _nova_grupa(conn, 50)
        _, drugi = _nova_grupa(conn, 51)
        _, treci = _nova_grupa(conn, 52)
        conn.execute(
            "INSERT INTO izracun_rezultat(grupa_id,status,razlog,vrijednost_ps,izracunato_at) VALUES(?,'izracunato',NULL,12.5,'2026-01-01')",
            (prvi,),
        )
        conn.execute(
            "INSERT INTO izracun_rezultat(grupa_id,status,razlog,vrijednost_ps,izracunato_at) VALUES(?,'rucno','rucni unos',7.0,'2026-01-01')",
            (drugi,),
        )
        conn.execute(
            "INSERT INTO izracun_rezultat(grupa_id,status,razlog,vrijednost_ps,izracunato_at,razlozi_json) VALUES(?,'nije_izracunato','nema_paketa',NULL,'2026-01-01','[{\"kod\":\"nema_paketa\",\"opis\":\"nema\"}]')",
            (treci,),
        )
        conn.commit()
    finally:
        conn.close()

    dashboard = get_dashboard_data(str(data_dir), 2026)["dashboard"]
    assert dashboard["izracun_statusi"] == {"izracunato": 1, "rucno": 1, "nije_izracunato": 1}
    assert dashboard["izracun_razlozi"]["nema_paketa"] == 1
    assert dashboard["totals"]["vrijednost_ps_izracun"] == 19.5
    assert dashboard["totals"]["izracunato_grupa"] == 2
    assert dashboard["totals"]["nije_izracunato_grupa"] == 1
    assert dashboard["totals"]["ukupno_grupa"] == 3


def test_dashboard_nema_vrijednosti_vraca_none_a_ne_nulu():
    dashboard = build_dashboard([{"izracun_status": "nije_izracunato", "izracun_razlog": "greska", "vrijednost_ps_izracun": None}], [])
    assert dashboard["totals"]["vrijednost_ps_izracun"] is None
    assert dashboard["totals"]["izracunato_grupa"] == 0
    assert dashboard["totals"]["nije_izracunato_grupa"] == 1


def test_dashboard_ne_broji_stari_iznos_neizracunate_grupe():
    dashboard = build_dashboard([
        {
            "izracun_status": "nije_izracunato",
            "izracun_razlog": "nema_paketa",
            "vrijednost_ps_izracun": 999.0,
        }
    ], [])
    assert dashboard["totals"]["vrijednost_ps_izracun"] is None
    assert dashboard["totals"]["izracunato_grupa"] == 0
    assert dashboard["totals"]["placeno_vise"] is None
    assert dashboard["totals"]["nije_izracunato_grupa"] == 1


def test_migracija_stare_baze_dodaje_razlozi_json_i_normalizira_status(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        _, grupa_id = _nova_grupa(conn, 60)
        conn.execute("PRAGMA legacy_alter_table = ON")
        conn.executescript("""
            ALTER TABLE izracun_rezultat RENAME TO izracun_rezultat_stara;
            CREATE TABLE izracun_rezultat (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                grupa_id INTEGER NOT NULL REFERENCES grupe_prodane(id) ON DELETE CASCADE,
                cjenik_verzija_id INTEGER REFERENCES cjenik_verzija(id),
                status TEXT NOT NULL,
                razlog TEXT,
                vrijednost_ps REAL,
                izracunato_at TEXT NOT NULL,
                rucna_vrijednost_ps REAL,
                automatska_vrijednost_ps REAL,
                automatski_status TEXT,
                automatski_razlog TEXT,
                UNIQUE (grupa_id)
            );
        """)
        conn.execute(
            "INSERT INTO izracun_rezultat(grupa_id,status,razlog,vrijednost_ps,izracunato_at) VALUES(?,'nema_stavki',NULL,NULL,'2026-01-01')",
            (grupa_id,),
        )
        conn.commit()
    finally:
        conn.close()

    init_db(data_dir)
    conn = get_connection(db)
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(izracun_rezultat)").fetchall()}
        row = conn.execute("SELECT status, razlog, vrijednost_ps FROM izracun_rezultat WHERE grupa_id=?", (grupa_id,)).fetchone()
    finally:
        conn.close()
    assert "razlozi_json" in cols
    assert row["status"] == "nije_izracunato"
    assert row["razlog"] == "nema_paketa"
    assert row["vrijednost_ps"] is None


def test_migracija_ocisti_neuskladjena_polja_po_statusu(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        _, grupa_neizracunata = _nova_grupa(conn, 61)
        _, grupa_izracunata = _nova_grupa(conn, 62)
        conn.execute(
            "INSERT INTO izracun_rezultat(grupa_id,status,razlog,vrijednost_ps,izracunato_at,razlozi_json) VALUES(?,'nije_izracunato','nema_paketa',123.0,'2026-01-01','[{\"kod\":\"nema_paketa\",\"opis\":\"stari\"}]')",
            (grupa_neizracunata,),
        )
        conn.execute(
            "INSERT INTO izracun_rezultat(grupa_id,status,razlog,vrijednost_ps,izracunato_at,razlozi_json) VALUES(?,'izracunato','stari_kod',50.0,'2026-01-01','[{\"kod\":\"greska\",\"opis\":\"stari\"}]')",
            (grupa_izracunata,),
        )
        conn.commit()
    finally:
        conn.close()

    init_db(data_dir)
    conn = get_connection(db)
    try:
        neizracunata = conn.execute(
            "SELECT status, razlog, vrijednost_ps, razlozi_json FROM izracun_rezultat WHERE grupa_id=?",
            (grupa_neizracunata,),
        ).fetchone()
        izracunata = conn.execute(
            "SELECT status, razlog, razlozi_json FROM izracun_rezultat WHERE grupa_id=?",
            (grupa_izracunata,),
        ).fetchone()
    finally:
        conn.close()

    assert neizracunata["status"] == "nije_izracunato"
    assert neizracunata["vrijednost_ps"] is None
    assert neizracunata["razlozi_json"] is not None
    assert izracunata["status"] == "izracunato"
    assert izracunata["razlog"] is None
    assert izracunata["razlozi_json"] is None


def test_migracija_traga_zabiljezi_postojeci_izracun_jednom(tmp_path):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        _, grupa_id = _nova_grupa(conn, 74)
        conn.execute(
            "INSERT INTO izracun_rezultat(grupa_id,status,razlog,vrijednost_ps,izracunato_at) VALUES(?,'izracunato',NULL,12.5,'2026-01-01T10:00:00')",
            (grupa_id,),
        )
        conn.commit()
    finally:
        conn.close()

    init_db(data_dir)
    init_db(data_dir)
    conn = get_connection(db)
    try:
        dogadaji = list_izracun_dogadaji(conn, grupa_id)
    finally:
        conn.close()

    assert len(dogadaji) == 1
    assert dogadaji[0]["vrsta"] == "migracija"
    assert dogadaji[0]["podaci"]["novo"]["vrijednost_ps"] == 12.5


def test_iznimka_izracuna_se_zabiljezi_i_ponovno_baci(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    db = init_db(data_dir)
    conn = get_connection(db)
    try:
        _nova_grupa(conn, 76)
        conn.commit()
        grupa_id = int(conn.execute("SELECT id FROM grupe_prodane").fetchone()["id"])
    finally:
        conn.close()

    def fail_calculation(*args, **kwargs):
        raise RuntimeError("test calculation failure")

    monkeypatch.setattr("app.services.izracun_service.izracunaj_grupu", fail_calculation)
    with pytest.raises(RuntimeError, match="test calculation failure"):
        izracunaj_godinu(str(data_dir), 2026)

    conn = get_connection(db)
    try:
        dogadaji = list_izracun_dogadaji(conn, grupa_id)
    finally:
        conn.close()
    assert len(dogadaji) == 1
    assert dogadaji[0]["vrsta"] == "greska"
    assert dogadaji[0]["podaci"]["greska"]["poruka"] == "test calculation failure"
