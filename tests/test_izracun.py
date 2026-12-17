from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from app.services.cjenik_service import activate_version, import_draft, validate_draft
from app.services.izracun_service import ALIAS_MAP, izracunaj_godinu, izracunaj_grupu_id_iz_paketa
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


def test_izracun_iz_paketa_bez_veze_je_nema_paketa(tmp_path):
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
    assert result["status"] == "nema_paketa"
    assert result["vrijednost_ps"] is None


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
    assert summary["nerijesen_konflikt"] == 1
    conn = get_connection(db)
    try:
        row = conn.execute("SELECT status, razlog, vrijednost_ps FROM izracun_rezultat").fetchone()
    finally:
        conn.close()
    assert row["status"] == "nerijesen_konflikt"
    assert row["vrijednost_ps"] is None
    assert "konflikt" in row["razlog"].lower()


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
    finally:
        conn.close()
    assert rez == 1
    assert stavke == 1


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
    assert summary["nerijesena_vrsta"] == 1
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
