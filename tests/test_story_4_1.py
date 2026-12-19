from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.services.backfill_service import (
    get_backfill_izvjestaj,
    get_backfill_preview,
    pokreni_backfill,
)
from app.services.izracun_service import postavi_rucnu_vrijednost
from app.storage.db import get_connection, init_db
from app.storage.repo import (
    insert_grupa_prodana,
    insert_nadmetanje_log,
    list_izracun_dogadaji,
)

STARA_VRIJEDNOST = 1938.50
AUTO_VRIJEDNOST = 20.0


def _setup(data_dir: Path) -> dict[str, int]:
    conn = get_connection(init_db(data_dir))
    try:
        n1 = insert_nadmetanje_log(conn, {
            "godina": 2026, "broj_nadmetanja": "1", "datum_nadmetanja": "2026-04-01",
            "datum_provjere": "2026-01-01", "status": "uvezeno",
        })
        n2 = insert_nadmetanje_log(conn, {
            "godina": 2026, "broj_nadmetanja": "2", "datum_nadmetanja": "2026-05-01",
            "datum_provjere": "2026-01-01", "status": "uvezeno",
        })
        conn.execute(
            "INSERT INTO cjenik_verzija(status,naziv,datum_primjene,izvor,sha256,datoteka_putanja,broj_redaka,uvezeno_at,izvorni_naziv_datoteke) "
            "VALUES('aktivna','Cjenik','2026-01-01','test','h','p',1,'2026-01-01','c.dbf')"
        )
        cjenik_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        conn.execute(
            "INSERT INTO cjenik_stavka(verzija_id,sifra,vrsta,sortiment,razred,cijena,redni_broj) "
            "VALUES(?,?,?,?,?,?,?)",
            (cjenik_id, "01", "01", "03", "", 10.0, 1),
        )

        def dodaj_grupu(nadmetanje_id, rb, sumarija, **extra):
            zapis = {
                "rb_grupa": rb, "sumarija": sumarija, "rb_stavke": 1,
                "vrsta_drva": "BUKVA", "kds": "Trupci F-I", "kolicina_m3": 2.0,
                **extra,
            }
            insert_grupa_prodana(conn, nadmetanje_id, zapis)
            return int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])

        g1 = dodaj_grupu(n1, 1, "Ogulin")
        g2 = dodaj_grupu(n1, 2, "Drenica", franko_sumska_cesta_ukupno=STARA_VRIJEDNOST)
        g3 = dodaj_grupu(n1, 3, "Ogulin", odustao=1)
        g4 = dodaj_grupu(n2, 1, "Ogulin")
        conn.execute(
            "INSERT INTO grupe_neprodane(nadmetanje_id,rb_grupa,sumarija,rb_stavke,vrsta_drva,kds,kolicina_m3) "
            "VALUES(?,?,?,?,?,?,?)",
            (n1, 9, "Ogulin", 1, "BUKVA", "Trupci F-I", 5.0),
        )
        conn.commit()
        return {"n1": n1, "n2": n2, "g1": g1, "g2": g2, "g3": g3, "g4": g4}
    finally:
        conn.close()


def _broj(conn, sql, params=()) -> int:
    return int(conn.execute(sql, tuple(params)).fetchone()[0])


def _client(data_dir: Path) -> TestClient:
    app = FastAPI()
    app.state.data_dir = str(data_dir)
    from app.web.routes import router

    app.include_router(router)
    return TestClient(app)


def test_pregled_prikazuje_opseg_bez_ikakvih_promjena(tmp_path):
    data_dir = tmp_path / "data"
    _setup(data_dir)

    pregled = get_backfill_preview(str(data_dir), 2026)

    assert pregled["prodano"] == 4
    assert pregled["neprodano"] == 1
    assert pregled["stare_vrijednosti"] == 1
    assert pregled["odustalo"] == 1
    assert pregled["za_obradu"] == 3
    assert pregled["promjene_podataka"] is False
    conn = get_connection(init_db(data_dir))
    try:
        assert _broj(conn, "SELECT COUNT(*) FROM backfill_run") == 0
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_rezultat") == 0
    finally:
        conn.close()


def test_pokretanje_stvara_run_i_obraduje_svaku_grupu_u_zasebnoj_transakciji(tmp_path):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)

    with pytest.raises(ValueError, match="Potvrdite"):
        pokreni_backfill(str(data_dir), 2026)

    izvjestaj = pokreni_backfill(str(data_dir), 2026, potvrdi=True)

    assert izvjestaj["status"] == "zavrsen"
    assert izvjestaj["zavrsen"] is True
    assert izvjestaj["ukupno_grupa"] == 4
    assert izvjestaj["obradeno_grupa"] == 4
    assert izvjestaj["izracunato"] == 2
    assert izvjestaj["rucno"] == 1
    assert izvjestaj["preskoceno"] == 1
    assert izvjestaj["broj_gresaka"] == 0
    assert izvjestaj["ukupni_iznos"] == STARA_VRIJEDNOST + 2 * AUTO_VRIJEDNOST
    assert izvjestaj["parametri"]["opseg"] == "godina"
    assert izvjestaj["zapoceto_at"] and izvjestaj["zavrseno_at"]
    assert izvjestaj["trajanje_sekundi"] is not None
    assert len(izvjestaj["grupe"]) == 4

    conn = get_connection(init_db(data_dir))
    try:
        for grupa_id in (ids["g1"], ids["g2"], ids["g4"]):
            assert _broj(
                conn, "SELECT COUNT(*) FROM izracun_rezultat WHERE grupa_id=?", (grupa_id,)
            ) == 1
            assert _broj(
                conn, "SELECT COUNT(*) FROM izracun_stavka WHERE rezultat_id=(SELECT id FROM izracun_rezultat WHERE grupa_id=?)",
                (grupa_id,),
            ) >= 1
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_rezultat WHERE grupa_id=?", (ids["g3"],)) == 0
        dogadaji = list_izracun_dogadaji(conn, ids["g1"])
        assert len(dogadaji) == 1
        assert dogadaji[0]["podaci"]["izvor"] == "backfill"
        assert dogadaji[0]["podaci"]["run_id"] == izvjestaj["id"]
    finally:
        conn.close()


def test_opseg_jednog_nadmetanja_ne_dira_ostale_grupe(tmp_path):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)

    izvjestaj = pokreni_backfill(str(data_dir), 2026, nadmetanje_id=ids["n1"], potvrdi=True)

    assert izvjestaj["parametri"]["opseg"] == "nadmetanje"
    assert izvjestaj["ukupno_grupa"] == 3
    assert len(izvjestaj["grupe"]) == 3
    conn = get_connection(init_db(data_dir))
    try:
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_rezultat WHERE grupa_id=?", (ids["g4"],)) == 0
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_rezultat WHERE grupa_id=?", (ids["g1"],)) == 1
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_dogadaj WHERE grupa_id=?", (ids["g4"],)) == 0
    finally:
        conn.close()


def test_stare_vrijednosti_se_migriraju_bez_dvostrukog_zbrajanja(tmp_path):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)

    izvjestaj = pokreni_backfill(str(data_dir), 2026, potvrdi=True)

    conn = get_connection(init_db(data_dir))
    try:
        rezultat = conn.execute(
            "SELECT * FROM izracun_rezultat WHERE grupa_id=?", (ids["g2"],)
        ).fetchone()
        assert rezultat["status"] == "rucno"
        assert rezultat["vrijednost_ps"] == STARA_VRIJEDNOST
        assert rezultat["rucna_vrijednost_ps"] == STARA_VRIJEDNOST
        assert rezultat["automatska_vrijednost_ps"] == AUTO_VRIJEDNOST
        assert "Migrirana" in rezultat["razlog"]
        assert rezultat["rucno_potvrdio"] == "migracija"
        assert conn.execute(
            "SELECT franko_sumska_cesta_ukupno FROM grupe_prodane WHERE id=?", (ids["g2"],)
        ).fetchone()[0] == STARA_VRIJEDNOST
        dogadaji = list_izracun_dogadaji(conn, ids["g2"])
        assert any(d["vrsta"] == "migracija" for d in dogadaji)
        migracija = next(d for d in dogadaji if d["vrsta"] == "migracija")
        assert migracija["podaci"]["stara_vrijednost_ps"] == STARA_VRIJEDNOST
        assert migracija["podaci"]["izvor_kolona"] == "franko_sumska_cesta_ukupno"
    finally:
        conn.close()
    assert izvjestaj["ukupni_iznos"] == STARA_VRIJEDNOST + 2 * AUTO_VRIJEDNOST


def test_neprodane_grupe_su_izvan_opsega_i_navedene_u_izvjestaju(tmp_path):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)

    izvjestaj = pokreni_backfill(str(data_dir), 2026, potvrdi=True)

    assert izvjestaj["parametri"]["neprodano_izvan_opsega"] == 1
    assert len(izvjestaj["grupe"]) == 4
    assert {g["grupa_id"] for g in izvjestaj["grupe"]} == {
        ids["g1"], ids["g2"], ids["g3"], ids["g4"]
    }
    conn = get_connection(init_db(data_dir))
    try:
        assert _broj(conn, "SELECT COUNT(*) FROM grupe_neprodane") == 1
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_rezultat") == 3
        assert _broj(
            conn, "SELECT COUNT(*) FROM backfill_run_grupa WHERE status='preskoceno'"
        ) == 1
    finally:
        conn.close()


def test_greska_jedne_grupe_ne_prekida_run(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)

    original = pytest.importorskip("app.services.backfill_service").izracunaj_grupu

    def neuspio(conn, grupa, *, izracunato_at):
        if int(grupa["id"]) == ids["g1"]:
            raise RuntimeError("namerna greska")
        return original(conn, grupa, izracunato_at=izracunato_at)

    monkeypatch.setattr("app.services.backfill_service.izracunaj_grupu", neuspio)
    izvjestaj = pokreni_backfill(str(data_dir), 2026, potvrdi=True)

    assert izvjestaj["status"] == "zavrsen"
    assert izvjestaj["broj_gresaka"] == 1
    assert izvjestaj["izracunato"] == 1
    assert izvjestaj["rucno"] == 1
    assert izvjestaj["preskoceno"] == 1
    assert "greska" in izvjestaj["razlozi"]
    conn = get_connection(init_db(data_dir))
    try:
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_rezultat WHERE grupa_id=?", (ids["g1"],)) == 0
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_rezultat WHERE grupa_id=?", (ids["g4"],)) == 1
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_dogadaj WHERE grupa_id=? AND vrsta='greska'", (ids["g1"],)) >= 1
    finally:
        conn.close()


def test_rucna_korekcija_se_ne_prepisuje_backfillom(tmp_path):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)
    postavi_rucnu_vrijednost(
        str(data_dir), ids["g1"], vrijednost_ps=111.0, razlog="Ručni iznos", potvrdio="op"
    )

    izvjestaj = pokreni_backfill(str(data_dir), 2026, potvrdi=True)

    assert izvjestaj["rucno"] == 2
    conn = get_connection(init_db(data_dir))
    try:
        rezultat = conn.execute(
            "SELECT * FROM izracun_rezultat WHERE grupa_id=?", (ids["g1"],)
        ).fetchone()
        assert rezultat["status"] == "rucno"
        assert rezultat["vrijednost_ps"] == 111.0
        assert rezultat["automatska_vrijednost_ps"] == AUTO_VRIJEDNOST
    finally:
        conn.close()


def test_ponovno_pokretanje_ne_stvara_duplikate_rezultata(tmp_path):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)

    prvi = pokreni_backfill(str(data_dir), 2026, potvrdi=True)
    drugi = pokreni_backfill(str(data_dir), 2026, potvrdi=True)

    assert drugi["id"] > prvi["id"]
    assert drugi["izracunato"] == prvi["izracunato"]
    conn = get_connection(init_db(data_dir))
    try:
        assert _broj(conn, "SELECT COUNT(*) FROM backfill_run") == 2
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_rezultat") == 3
        for grupa_id in (ids["g1"], ids["g2"], ids["g4"]):
            assert _broj(
                conn, "SELECT COUNT(*) FROM izracun_rezultat WHERE grupa_id=?", (grupa_id,)
            ) == 1
        assert get_backfill_izvjestaj(str(data_dir), drugi["id"])["status"] == "zavrsen"
    finally:
        conn.close()


def test_rute_backfilla_prikazuju_pregled_i_izvjestaj(tmp_path):
    data_dir = tmp_path / "data"
    _setup(data_dir)
    client = _client(data_dir)

    stranica = client.get("/backfill?godina=2026")
    assert stranica.status_code == 200
    assert "Prodane Grupe u opsegu" in stranica.text
    assert "Stare vrijednosti za migraciju" in stranica.text
    conn = get_connection(init_db(data_dir))
    try:
        assert _broj(conn, "SELECT COUNT(*) FROM backfill_run") == 0
    finally:
        conn.close()

    bez_potvrde = client.post(
        "/backfill/pokreni", data={"godina": "2026", "nadmetanje_id": ""}
    )
    assert "Potvrdite pokretanje backfilla" in bez_potvrde.text
    conn = get_connection(init_db(data_dir))
    try:
        assert _broj(conn, "SELECT COUNT(*) FROM backfill_run") == 0
    finally:
        conn.close()

    odgovor = client.post(
        "/backfill/pokreni",
        data={"godina": "2026", "nadmetanje_id": "", "potvrdi": "da"},
    )
    assert odgovor.status_code == 200
    assert "Backfill #1 je završen" in odgovor.text
    assert "Izvještaj #1" in odgovor.text
    assert "neprodane Grupe isključene: 1" in odgovor.text
    assert client.get("/backfill/1").status_code == 200
