from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.services.cjenik_service import activate_version
from app.services.izracun_service import (
    izracunaj_grupu_id_iz_paketa,
    postavi_rucnu_vrijednost,
    ukloni_rucnu_vrijednost,
)
from app.services.paket_service import get_veze_overview
from app.storage.db import get_connection, init_db
from app.storage.repo import (
    insert_grupa_prodana,
    insert_nadmetanje_log,
    list_izracun_dogadaji,
)


def _setup(data_dir: Path) -> tuple[int, int, int]:
    conn = get_connection(init_db(data_dir))
    try:
        nadmetanje_id = insert_nadmetanje_log(conn, {
            "godina": 2026,
            "broj_nadmetanja": "3-6",
            "datum_nadmetanja": "2026-04-01",
            "datum_provjere": "2026-01-01",
            "status": "uvezeno",
        })
        insert_grupa_prodana(conn, nadmetanje_id, {
            "rb_grupa": 1,
            "sumarija": "Ogulin",
            "rb_stavke": 1,
            "vrsta_drva": "BUKVA",
            "kds": "Trupci F-I",
            "kolicina_m3": 10.0,
        })
        grupa_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.execute(
            "INSERT INTO cjenik_verzija(status,naziv,datum_primjene,izvor,sha256,datoteka_putanja,broj_redaka,uvezeno_at,izvorni_naziv_datoteke) "
            "VALUES('aktivna','Cjenik A','2026-01-01','test','h','p',1,'2026-01-01','a.dbf')"
        )
        cjenik_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.execute(
            "INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) "
            "VALUES(?,?,?,?,?,?,?)",
            (cjenik_id, "01", "01", "03", "", 10.0, 1),
        )
        conn.execute(
            "INSERT INTO paketi(nadmetanje_id,naziv,izvor,status) VALUES(?,?,?,?)",
            (nadmetanje_id, "p.zip", "lokalno", "preuzet"),
        )
        paket_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.execute(
            "INSERT INTO paket_grupa_veza(paket_id,grupa_id,status,izvor,kreirano_at) "
            "VALUES(?,?,'potvrdjeno','rucno','2026-01-01')",
            (paket_id, grupa_id),
        )
        conn.execute(
            "INSERT INTO paket_stavka(paket_id,rb,redni_broj,vrsta_drva,sortiment,razred,kolicina_m3,jedinica,izvorni_tekst) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (paket_id, 1, 1, "BUKVA", "TRUPCI F-I", "", 2, "m3", "izvorni redak"),
        )
        conn.commit()
        return nadmetanje_id, grupa_id, cjenik_id
    finally:
        conn.close()


def _rezultat(data_dir: Path, grupa_id: int):
    conn = get_connection(init_db(data_dir))
    try:
        return conn.execute(
            "SELECT * FROM izracun_rezultat WHERE grupa_id=?", (grupa_id,)
        ).fetchone()
    finally:
        conn.close()


def _activate_new_cjenik(data_dir: Path, datum_primjene: str = "2026-02-01") -> int:
    conn = get_connection(init_db(data_dir))
    try:
        conn.execute(
            "INSERT INTO cjenik_verzija(status,naziv,datum_primjene,izvor,sha256,datoteka_putanja,broj_redaka,uvezeno_at,izvorni_naziv_datoteke) "
            "VALUES('validirana','Cjenik B',?,'test','h2','p2',1,'2026-01-01','b.dbf')",
            (datum_primjene,),
        )
        verzija_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.execute(
            "INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) "
            "VALUES(?,?,?,?,?,?,?)",
            (verzija_id, "01", "01", "03", "", 10.0, 1),
        )
        conn.commit()
    finally:
        conn.close()
    activation = activate_version(str(data_dir), verzija_id)
    assert activation["zastarjelo_grupa"] == 1
    return verzija_id


def test_rucni_iznos_sprema_razlog_korisnika_i_vrijeme(tmp_path):
    data_dir = tmp_path / "data"
    _, grupa_id, _ = _setup(data_dir)
    assert izracunaj_grupu_id_iz_paketa(str(data_dir), grupa_id)["status"] == "izracunato"

    result = postavi_rucnu_vrijednost(
        str(data_dir), grupa_id, vrijednost_ps=123.456,
        razlog="Iznimka: oštećeno drvo", potvrdio="operator-1",
    )

    assert result["status"] == "rucno"
    assert result["vrijednost_ps"] == 123.46
    saved = _rezultat(data_dir, grupa_id)
    assert saved["status"] == "rucno"
    assert saved["vrijednost_ps"] == 123.46
    assert saved["rucna_vrijednost_ps"] == 123.46
    assert saved["automatska_vrijednost_ps"] == 20.0
    assert saved["razlog"] == "Iznimka: oštećeno drvo"
    assert saved["rucno_potvrdio"] == "operator-1"
    assert saved["rucno_potvrdeno_at"]
    assert saved["zastarjelo"] == 0
    dogadaji = list_izracun_dogadaji(get_connection(init_db(data_dir)), grupa_id)
    assert [d["vrsta"] for d in dogadaji] == ["rucna_korekcija", "izracun"]
    assert dogadaji[0]["podaci"]["akcija"] == "postavljanje"
    assert dogadaji[0]["podaci"]["potvrdio"] == "operator-1"


def test_rucni_iznos_zahtijeva_razlog_i_ispravan_broj(tmp_path):
    data_dir = tmp_path / "data"
    _, grupa_id, _ = _setup(data_dir)

    with pytest.raises(ValueError, match="razlog"):
        postavi_rucnu_vrijednost(
            str(data_dir), grupa_id, vrijednost_ps=10, razlog="   ",
        )
    with pytest.raises(ValueError, match="nenegativan"):
        postavi_rucnu_vrijednost(
            str(data_dir), grupa_id, vrijednost_ps=-1, razlog="razlog",
        )
    with pytest.raises(ValueError, match="broj"):
        postavi_rucnu_vrijednost(
            str(data_dir), grupa_id, vrijednost_ps="abc", razlog="razlog",
        )
    assert _rezultat(data_dir, grupa_id) is None


def test_aktivacija_cjenika_oznacava_zastarjelo_i_cuva_rucni_iznos(tmp_path):
    data_dir = tmp_path / "data"
    _, grupa_id, _ = _setup(data_dir)
    izracunaj_grupu_id_iz_paketa(str(data_dir), grupa_id)
    postavi_rucnu_vrijednost(
        str(data_dir), grupa_id, vrijednost_ps=99.0,
        razlog="Ručna iznimka", potvrdio="operator",
    )

    _activate_new_cjenik(data_dir)

    saved = _rezultat(data_dir, grupa_id)
    assert saved["status"] == "rucno"
    assert saved["rucna_vrijednost_ps"] == 99.0
    assert saved["zastarjelo"] == 1
    assert "Cjenik" in saved["zastarjelo_razlog"]
    conn = get_connection(init_db(data_dir))
    try:
        dogadaji = list_izracun_dogadaji(conn, grupa_id)
    finally:
        conn.close()
    assert any(d["vrsta"] == "cjenik_promijenjen" for d in dogadaji)
    promjena = next(d for d in dogadaji if d["vrsta"] == "cjenik_promijenjen")
    assert promjena["podaci"]["prethodna_rucna_vrijednost_ps"] == 99.0


def test_preracun_zastarjelog_zahtijeva_izricitu_potvrdu(tmp_path):
    data_dir = tmp_path / "data"
    _, grupa_id, _ = _setup(data_dir)
    izracunaj_grupu_id_iz_paketa(str(data_dir), grupa_id)
    postavi_rucnu_vrijednost(
        str(data_dir), grupa_id, vrijednost_ps=99.0,
        razlog="Ručna iznimka", potvrdio="operator",
    )
    _activate_new_cjenik(data_dir)

    preskoceno = izracunaj_grupu_id_iz_paketa(str(data_dir), grupa_id)
    assert preskoceno["preskoceno_zastarjelo"] is True
    saved = _rezultat(data_dir, grupa_id)
    assert saved["status"] == "rucno"
    assert saved["rucna_vrijednost_ps"] == 99.0
    assert saved["zastarjelo"] == 1

    potvrdeno = izracunaj_grupu_id_iz_paketa(
        str(data_dir), grupa_id, force_rucno=True, potvrdi_zastarjelo=True,
    )
    assert potvrdeno["status"] == "izracunato"
    assert potvrdeno["vrijednost_ps"] == 20.0
    saved = _rezultat(data_dir, grupa_id)
    assert saved["status"] == "izracunato"
    assert saved["zastarjelo"] == 0
    assert saved["rucna_vrijednost_ps"] is None
    conn = get_connection(init_db(data_dir))
    try:
        dogadaji = list_izracun_dogadaji(conn, grupa_id)
    finally:
        conn.close()
    preracun = next(d for d in dogadaji if d["vrsta"] == "preracun")
    assert preracun["podaci"]["prethodno"]["rucna_vrijednost_ps"] == 99.0
    assert preracun["podaci"]["prethodno"]["automatska_vrijednost_ps"] == 20.0
    assert preracun["podaci"]["novo"]["vrijednost_ps"] == 20.0


def test_uklanjanje_rucne_korekcije_vraca_automatski_izracun(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id, grupa_id, _ = _setup(data_dir)
    izracunaj_grupu_id_iz_paketa(str(data_dir), grupa_id)
    postavi_rucnu_vrijednost(
        str(data_dir), grupa_id, vrijednost_ps=99.0,
        razlog="Ručna iznimka", potvrdio="operator",
    )

    result = ukloni_rucnu_vrijednost(str(data_dir), grupa_id, potvrdio="operator-2")
    assert result["status"] == "izracunato"
    assert result["vrijednost_ps"] == 20.0
    saved = _rezultat(data_dir, grupa_id)
    assert saved["status"] == "izracunato"
    assert saved["vrijednost_ps"] == 20.0
    assert saved["rucna_vrijednost_ps"] is None
    assert saved["rucno_potvrdio"] is None
    conn = get_connection(init_db(data_dir))
    try:
        broj_zapisa = conn.execute(
            "SELECT COUNT(*) FROM izracun_rezultat WHERE grupa_id=?", (grupa_id,)
        ).fetchone()[0]
        dogadaji = list_izracun_dogadaji(conn, grupa_id)
    finally:
        conn.close()
    assert broj_zapisa == 1
    uklanjanje = next(
        d for d in dogadaji
        if d["vrsta"] == "rucna_korekcija" and d["podaci"].get("akcija") == "uklanjanje"
    )
    assert uklanjanje["podaci"]["prethodna_rucna_vrijednost_ps"] == 99.0
    assert uklanjanje["podaci"]["potvrdio"] == "operator-2"

    with pytest.raises(ValueError, match="nema ručnu korekciju"):
        ukloni_rucnu_vrijednost(str(data_dir), grupa_id)

    overview = get_veze_overview(str(data_dir), nadmetanje_id)
    assert overview["izracuni"][grupa_id]["status"] == "izracunato"


def test_rucna_korekcija_ne_mijenja_cjenik_paket_i_razradu(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id, grupa_id, cjenik_id = _setup(data_dir)
    izracunaj_grupu_id_iz_paketa(str(data_dir), grupa_id)
    conn = get_connection(init_db(data_dir))
    try:
        prije = {
            "cjenik": conn.execute(
                "SELECT COUNT(*) FROM cjenik_stavka WHERE verzija_id=?", (cjenik_id,)
            ).fetchone()[0],
            "paket": conn.execute("SELECT COUNT(*) FROM paket_stavka").fetchone()[0],
            "razrada": conn.execute("SELECT COUNT(*) FROM izracun_stavka").fetchone()[0],
        }
    finally:
        conn.close()

    postavi_rucnu_vrijednost(
        str(data_dir), grupa_id, vrijednost_ps=50,
        razlog="Ručna iznimka", potvrdio="operator",
    )

    conn = get_connection(init_db(data_dir))
    try:
        poslije = {
            "cjenik": conn.execute(
                "SELECT COUNT(*) FROM cjenik_stavka WHERE verzija_id=?", (cjenik_id,)
            ).fetchone()[0],
            "paket": conn.execute("SELECT COUNT(*) FROM paket_stavka").fetchone()[0],
            "razrada": conn.execute("SELECT COUNT(*) FROM izracun_stavka").fetchone()[0],
        }
    finally:
        conn.close()
    assert poslije == prije
    assert overview_izracun(data_dir, nadmetanje_id, grupa_id)["status"] == "rucno"


def overview_izracun(data_dir: Path, nadmetanje_id: int, grupa_id: int):
    return get_veze_overview(str(data_dir), nadmetanje_id)["izracuni"][grupa_id]


def _client(data_dir: Path) -> TestClient:
    app = FastAPI()
    app.state.data_dir = str(data_dir)
    from app.web.routes import router

    app.include_router(router)
    return TestClient(app)


def test_rute_rucne_korekcije_potvrde_i_uklanjanja(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id, grupa_id, _ = _setup(data_dir)
    izracunaj_grupu_id_iz_paketa(str(data_dir), grupa_id)
    client = _client(data_dir)
    putanja = f"/nadmetanja/{nadmetanje_id}"

    odgovor = client.post(
        f"{putanja}/paketi/rucna-vrijednost",
        data={"grupa_id": str(grupa_id), "godina": "2026", "vrijednost_ps": "77.50", "razlog": "Iznimka"},
    )
    assert odgovor.status_code == 200
    assert "ručni iznos 77.50 EUR spremljen" in odgovor.text
    stranica = client.get(f"{putanja}/paketi")
    assert "Ručna korekcija iznosa" in stranica.text
    assert "Ukloni ručnu korekciju" in stranica.text
    assert "Potvrđujem povratak na automatski izračun" in stranica.text

    conn = get_connection(init_db(data_dir))
    try:
        conn.execute(
            "UPDATE izracun_rezultat SET zastarjelo=1, zastarjelo_razlog='Promjena ulaza' WHERE grupa_id=?",
            (grupa_id,),
        )
        conn.commit()
    finally:
        conn.close()
    stranica = client.get(f"{putanja}/paketi")
    assert "Potvrđujem preračun nakon promjene ulaza" in stranica.text

    odgovor = client.post(
        f"{putanja}/paketi/izracunaj",
        data={"grupa_id": str(grupa_id), "godina": "2026"},
    )
    assert "ulaz je zastario" in odgovor.text
    assert _rezultat(data_dir, grupa_id)["rucna_vrijednost_ps"] == 77.5

    odgovor = client.post(
        f"{putanja}/paketi/izracunaj",
        data={
            "grupa_id": str(grupa_id), "godina": "2026",
            "potvrdi_preracun": "da", "potvrdi_prepis_rucnog": "da",
        },
    )
    assert "izracunata: 20.00 EUR" in odgovor.text
    assert _rezultat(data_dir, grupa_id)["status"] == "izracunato"

    postavi_rucnu_vrijednost(
        str(data_dir), grupa_id, vrijednost_ps=77.5,
        razlog="Iznimka", potvrdio="operator",
    )
    odgovor = client.post(
        f"{putanja}/paketi/ukloni-rucnu",
        data={"grupa_id": str(grupa_id), "godina": "2026"},
    )
    assert "Potvrdite povratak" in odgovor.text
    assert _rezultat(data_dir, grupa_id)["status"] == "rucno"

    odgovor = client.post(
        f"{putanja}/paketi/ukloni-rucnu",
        data={"grupa_id": str(grupa_id), "godina": "2026", "potvrdi_povratak": "da"},
    )
    assert "ručna korekcija uklonjena" in odgovor.text
    assert _rezultat(data_dir, grupa_id)["status"] == "izracunato"


def test_migracija_dodaje_nove_kolone_rucne_korekcije(tmp_path):
    data_dir = tmp_path / "data"
    init_db(data_dir)
    conn = get_connection(init_db(data_dir))
    try:
        kolone = {row[1] for row in conn.execute("PRAGMA table_info(izracun_rezultat)").fetchall()}
    finally:
        conn.close()
    assert {"rucno_potvrdio", "rucno_potvrdeno_at", "zastarjelo", "zastarjelo_razlog"} <= kolone
