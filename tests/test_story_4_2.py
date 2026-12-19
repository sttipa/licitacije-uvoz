from __future__ import annotations

import json
from datetime import datetime

import pytest

from app.services import backfill_service
from app.services.backfill_service import (
    get_backfill_izvjestaj,
    list_backfill_izvjestaji,
    nastavi_backfill,
    pokreni_backfill,
    ponovi_greske,
    zaustavi_backfill,
)
from app.services.izracun_service import postavi_rucnu_vrijednost
from app.storage.db import get_connection, init_db
from app.storage.repo import (
    insert_backfill_run,
    insert_backfill_run_grupa,
    list_izracun_dogadaji,
)
from tests.test_story_4_1 import (
    AUTO_VRIJEDNOST,
    STARA_VRIJEDNOST,
    _broj,
    _client,
    _setup,
)


def _pokreni_sa_prekidom(data_dir, ids, monkeypatch, *, nakon=None):
    """Simulira korisnika koji zatraži prekid nakon što je ciljna Grupa commitana."""
    original = backfill_service._obradi_grupu
    cilj = int(nakon if nakon is not None else ids["g1"])

    def obradi(conn, run_id, grupa, **kwargs):
        zapis = original(conn, run_id, grupa, **kwargs)
        if int(grupa["id"]) == cilj:
            zaustavi_backfill(str(data_dir), run_id)
        return zapis

    monkeypatch.setattr(backfill_service, "_obradi_grupu", obradi)
    return pokreni_backfill(str(data_dir), 2026, potvrdi=True)


def _zakazi_gresku(monkeypatch, grupa_ids):
    ciljevi = {int(grupa_ids)} if isinstance(grupa_ids, int) else {int(g) for g in grupa_ids}
    original = backfill_service._izracunaj_grupu

    def neuspio(conn, grupa, izracunato_at):
        if int(grupa["id"]) in ciljevi:
            raise RuntimeError("namerna greska")
        return original(conn, grupa, izracunato_at=izracunato_at)

    monkeypatch.setattr(backfill_service, "_izracunaj_grupu", neuspio)


def test_prekid_dovrsava_tekucu_grupu_i_cuva_vec_obradene(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)

    izvjestaj = _pokreni_sa_prekidom(data_dir, ids, monkeypatch)

    assert izvjestaj["status"] == "prekinut"
    assert izvjestaj["moze_nastaviti"] is True
    assert izvjestaj["ukupno_grupa"] == 4
    assert izvjestaj["obradeno_grupa"] == 1
    assert izvjestaj["prekid_razlog"] == "korisnik"
    assert izvjestaj["prekid_zatrazen"] == 0
    assert izvjestaj["zavrseno_at"] and izvjestaj["trajanje_sekundi"] is not None
    assert {g["grupa_id"] for g in izvjestaj["grupe"]} == {ids["g1"]}

    conn = get_connection(init_db(data_dir))
    try:
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_rezultat WHERE grupa_id=?", (ids["g1"],)) == 1
        assert _broj(
            conn,
            "SELECT COUNT(*) FROM izracun_stavka WHERE rezultat_id=(SELECT id FROM izracun_rezultat WHERE grupa_id=?)",
            (ids["g1"],),
        ) >= 1
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_dogadaj WHERE grupa_id=?", (ids["g1"],)) == 1
        for grupa_id in (ids["g2"], ids["g4"]):
            assert _broj(conn, "SELECT COUNT(*) FROM izracun_rezultat WHERE grupa_id=?", (grupa_id,)) == 0
            assert _broj(conn, "SELECT COUNT(*) FROM backfill_run_grupa WHERE grupa_id=?", (grupa_id,)) == 0
    finally:
        conn.close()


def test_nastavak_obraduje_samo_preostale_iz_istog_opsega(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)

    prvi = _pokreni_sa_prekidom(data_dir, ids, monkeypatch)
    conn = get_connection(init_db(data_dir))
    try:
        prvi_rezultat_id = conn.execute(
            "SELECT id FROM izracun_rezultat WHERE grupa_id=?", (ids["g1"],)
        ).fetchone()[0]
    finally:
        conn.close()

    with pytest.raises(ValueError, match="Potvrdite nastavak"):
        nastavi_backfill(str(data_dir), prvi["id"])

    drugi = nastavi_backfill(str(data_dir), prvi["id"], potvrdi=True)

    assert drugi["id"] == prvi["id"]
    assert drugi["status"] == "zavrsen"
    assert drugi["moze_nastaviti"] is False
    assert drugi["obradeno_grupa"] == 4
    assert drugi["izracunato"] == 2
    assert drugi["rucno"] == 1
    assert drugi["preskoceno"] == 1
    assert drugi["broj_gresaka"] == 0
    assert len(drugi["grupe"]) == 4
    assert drugi["prekid_zatrazen"] == 0
    assert drugi["prekid_razlog"] is None

    conn = get_connection(init_db(data_dir))
    try:
        assert conn.execute(
            "SELECT id FROM izracun_rezultat WHERE grupa_id=?", (ids["g1"],)
        ).fetchone()[0] == prvi_rezultat_id
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_dogadaj WHERE grupa_id=?", (ids["g1"],)) == 1
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_rezultat") == 3
        assert _broj(conn, "SELECT COUNT(*) FROM backfill_run WHERE id=?", (prvi["id"],)) == 1
        assert _broj(conn, "SELECT COUNT(*) FROM backfill_run_grupa WHERE run_id=?", (prvi["id"],)) == 4
    finally:
        conn.close()


def test_neocekivano_zatvaranje_je_vidljivo_i_nastavak_ne_duplicira(tmp_path):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)

    conn = get_connection(init_db(data_dir))
    try:
        run_id = insert_backfill_run(
            conn,
            {
                "godina": 2026,
                "opseg": "godina",
                "parametri_json": json.dumps({"godina": 2026, "opseg": "godina", "nadmetanje_id": None}),
                "status": "u_toku",
                "zapoceto_at": datetime.now().isoformat(timespec="seconds"),
                "ukupno_grupa": 4,
            },
            commit=True,
        )
        insert_backfill_run_grupa(
            conn,
            {
                "run_id": run_id,
                "grupa_id": ids["g1"],
                "status": "izracunato",
                "vrijednost_ps": AUTO_VRIJEDNOST,
                "dogodilo_at": datetime.now().isoformat(timespec="seconds"),
            },
            commit=True,
        )
    finally:
        conn.close()

    runovi = list_backfill_izvjestaji(str(data_dir), 2026)
    prekinuti = next(r for r in runovi if r["id"] == run_id)
    assert prekinuti["status"] == "prekinut"
    assert prekinuti["prekid_razlog"] == "neočekivano_zatvaranje"
    assert get_backfill_izvjestaj(str(data_dir), run_id)["moze_nastaviti"] is True

    nastavljeni = nastavi_backfill(str(data_dir), run_id, potvrdi=True)

    assert nastavljeni["status"] == "zavrsen"
    assert nastavljeni["obradeno_grupa"] == 4
    assert len(nastavljeni["grupe"]) == 4
    conn = get_connection(init_db(data_dir))
    try:
        assert _broj(conn, "SELECT COUNT(*) FROM backfill_run_grupa WHERE run_id=? AND grupa_id=?", (run_id, ids["g1"])) == 1
        assert _broj(conn, "SELECT COUNT(*) FROM backfill_run_grupa WHERE run_id=?", (run_id,)) == 4
    finally:
        conn.close()


def test_novi_run_istog_opsega_ne_stvara_duplikate_i_povijest_ostaje_konzistentna(tmp_path):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)

    prvi = pokreni_backfill(str(data_dir), 2026, potvrdi=True)
    conn = get_connection(init_db(data_dir))
    try:
        prvi_rezultat_id = conn.execute(
            "SELECT id FROM izracun_rezultat WHERE grupa_id=?", (ids["g1"],)
        ).fetchone()[0]
        prvi_dogadaji = list_izracun_dogadaji(conn, ids["g1"])
        assert len(prvi_dogadaji) == 1
    finally:
        conn.close()

    drugi = pokreni_backfill(str(data_dir), 2026, potvrdi=True)

    assert drugi["id"] > prvi["id"]
    assert drugi["status"] == "zavrsen"
    assert drugi["izracunato"] == prvi["izracunato"]
    conn = get_connection(init_db(data_dir))
    try:
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_rezultat") == 3
        assert conn.execute(
            "SELECT id FROM izracun_rezultat WHERE grupa_id=?", (ids["g1"],)
        ).fetchone()[0] == prvi_rezultat_id
        dogadaji = list_izracun_dogadaji(conn, ids["g1"])
        assert len(dogadaji) == 2
        assert {d["podaci"]["run_id"] for d in dogadaji} == {prvi["id"], drugi["id"]}
        assert {d["vrsta"] for d in dogadaji} == {"izracun", "preracun"}
    finally:
        conn.close()


def test_rucni_iznos_se_ne_prepisuje_i_broji_se_kao_rucno(tmp_path):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)
    postavi_rucnu_vrijednost(
        str(data_dir), ids["g1"], vrijednost_ps=111.0, razlog="Ručni iznos", potvrdio="op"
    )

    izvjestaj = pokreni_backfill(str(data_dir), 2026, potvrdi=True)

    assert izvjestaj["rucno"] == 2
    assert izvjestaj["izracunato"] == 1
    conn = get_connection(init_db(data_dir))
    try:
        rezultat = conn.execute(
            "SELECT * FROM izracun_rezultat WHERE grupa_id=?", (ids["g1"],)
        ).fetchone()
        assert rezultat["status"] == "rucno"
        assert rezultat["vrijednost_ps"] == 111.0
        assert rezultat["automatska_vrijednost_ps"] == AUTO_VRIJEDNOST
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_rezultat WHERE grupa_id=?", (ids["g1"],)) == 1
        dogadaji = list_izracun_dogadaji(conn, ids["g1"])
        assert any(d["podaci"].get("izvor") == "backfill" for d in dogadaji)
    finally:
        conn.close()


def test_ponovni_pokusaj_obraduje_samo_neusjele_grupe(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)

    _zakazi_gresku(monkeypatch, ids["g1"])
    prvi = pokreni_backfill(str(data_dir), 2026, potvrdi=True)

    assert prvi["status"] == "zavrsen"
    assert prvi["broj_gresaka"] == 1
    assert prvi["moze_ponoviti"] is True
    assert prvi["izracunato"] == 1
    assert "greska" in prvi["razlozi"]
    conn = get_connection(init_db(data_dir))
    try:
        g2_id = conn.execute("SELECT id FROM izracun_rezultat WHERE grupa_id=?", (ids["g2"],)).fetchone()[0]
        g4_id = conn.execute("SELECT id FROM izracun_rezultat WHERE grupa_id=?", (ids["g4"],)).fetchone()[0]
        g2_dogadaji = len(list_izracun_dogadaji(conn, ids["g2"]))
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_rezultat WHERE grupa_id=?", (ids["g1"],)) == 0
    finally:
        conn.close()

    with pytest.raises(ValueError, match="Potvrdite ponovni"):
        ponovi_greske(str(data_dir), prvi["id"])

    monkeypatch.undo()
    drugi = ponovi_greske(str(data_dir), prvi["id"], potvrdi=True)

    assert drugi["id"] == prvi["id"]
    assert drugi["status"] == "zavrsen"
    assert drugi["broj_gresaka"] == 0
    assert drugi["moze_ponoviti"] is False
    assert drugi["izracunato"] == 2
    assert drugi["rucno"] == 1
    conn = get_connection(init_db(data_dir))
    try:
        assert conn.execute(
            "SELECT id FROM izracun_rezultat WHERE grupa_id=?", (ids["g1"],)
        ).fetchone()[0] > 0
        assert conn.execute("SELECT id FROM izracun_rezultat WHERE grupa_id=?", (ids["g2"],)).fetchone()[0] == g2_id
        assert conn.execute("SELECT id FROM izracun_rezultat WHERE grupa_id=?", (ids["g4"],)).fetchone()[0] == g4_id
        assert len(list_izracun_dogadaji(conn, ids["g2"])) == g2_dogadaji
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_rezultat") == 3
    finally:
        conn.close()


def test_ponovi_jednu_neusjelu_grupu_ostavlja_drugu_u_gresci(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)

    _zakazi_gresku(monkeypatch, [ids["g1"], ids["g4"]])
    prvi = pokreni_backfill(str(data_dir), 2026, potvrdi=True)
    assert prvi["broj_gresaka"] == 2

    monkeypatch.undo()
    drugi = ponovi_greske(str(data_dir), prvi["id"], grupa_id=ids["g1"], potvrdi=True)

    assert drugi["broj_gresaka"] == 1
    assert drugi["izracunato"] == 1
    assert drugi["moze_ponoviti"] is True
    assert {g["grupa_id"] for g in drugi["grupe"] if g["status"] == "greska"} == {ids["g4"]}
    conn = get_connection(init_db(data_dir))
    try:
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_rezultat WHERE grupa_id=?", (ids["g1"],)) == 1
        assert _broj(conn, "SELECT COUNT(*) FROM izracun_rezultat WHERE grupa_id=?", (ids["g4"],)) == 0
    finally:
        conn.close()


def test_ponovni_pokusaj_na_prekinutom_runu_ne_zatvara_preostale_grupe(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)

    _zakazi_gresku(monkeypatch, ids["g1"])
    original = backfill_service._obradi_grupu

    def obradi(conn, run_id, grupa, **kwargs):
        zapis = original(conn, run_id, grupa, **kwargs)
        if int(grupa["id"]) == ids["g2"]:
            zaustavi_backfill(str(data_dir), run_id)
        return zapis

    monkeypatch.setattr(backfill_service, "_obradi_grupu", obradi)
    prvi = pokreni_backfill(str(data_dir), 2026, potvrdi=True)
    assert prvi["status"] == "prekinut"
    assert prvi["broj_gresaka"] == 1

    monkeypatch.undo()
    ponovljeni = ponovi_greske(str(data_dir), prvi["id"], potvrdi=True)

    assert ponovljeni["status"] == "prekinut"
    assert ponovljeni["moze_nastaviti"] is True
    assert ponovljeni["broj_gresaka"] == 0
    assert ponovljeni["obradeno_grupa"] == 2
    conn = get_connection(init_db(data_dir))
    try:
        assert _broj(
            conn,
            "SELECT COUNT(*) FROM backfill_run_grupa WHERE run_id=?",
            (prvi["id"],),
        ) == 2
    finally:
        conn.close()

    zavrseni = nastavi_backfill(str(data_dir), prvi["id"], potvrdi=True)
    assert zavrseni["status"] == "zavrsen"
    assert zavrseni["obradeno_grupa"] == 4
    assert zavrseni["broj_gresaka"] == 0


def test_ruta_za_zaustavljanje_oznacava_run_prekinutim(tmp_path):
    data_dir = tmp_path / "data"
    _setup(data_dir)
    conn = get_connection(init_db(data_dir))
    try:
        run_id = insert_backfill_run(
            conn,
            {
                "godina": 2026,
                "opseg": "godina",
                "parametri_json": json.dumps({"godina": 2026, "opseg": "godina", "nadmetanje_id": None}),
                "status": "u_toku",
                "zapoceto_at": datetime.now().isoformat(timespec="seconds"),
                "ukupno_grupa": 4,
            },
            commit=True,
        )
    finally:
        conn.close()

    odgovor = _client(data_dir).post(f"/backfill/{run_id}/zaustavi")

    assert odgovor.status_code == 200
    assert f"Prekid backfilla #{run_id} je zatražen" in odgovor.text
    assert "Nastavi preostale Grupe" in odgovor.text
    conn = get_connection(init_db(data_dir))
    try:
        run = conn.execute("SELECT * FROM backfill_run WHERE id=?", (run_id,)).fetchone()
        assert run["status"] == "prekinut"
        assert run["prekid_razlog"] == "korisnik"
    finally:
        conn.close()


def test_rute_za_nastavak_i_ponovni_pokusaj(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    ids = _setup(data_dir)
    client = _client(data_dir)

    prekinuti = _pokreni_sa_prekidom(data_dir, ids, monkeypatch)
    stranica = client.get(f"/backfill/{prekinuti['id']}")
    assert stranica.status_code == 200
    assert "Nastavi preostale Grupe" in stranica.text

    bez_potvrde = client.post(f"/backfill/{prekinuti['id']}/nastavi")
    assert "Potvrdite nastavak backfilla" in bez_potvrde.text
    assert get_backfill_izvjestaj(str(data_dir), prekinuti["id"])["status"] == "prekinut"

    nastavljeni = client.post(
        f"/backfill/{prekinuti['id']}/nastavi", data={"potvrdi": "da"}
    )
    assert "je nastavljen i završen" in nastavljeni.text
    assert "Izvještaj #" in nastavljeni.text
    assert get_backfill_izvjestaj(str(data_dir), prekinuti["id"])["status"] == "zavrsen"

    monkeypatch.undo()
    _zakazi_gresku(monkeypatch, ids["g4"])
    neuspjeli = pokreni_backfill(str(data_dir), 2026, potvrdi=True)
    stranica = client.get(f"/backfill/{neuspjeli['id']}")
    assert "Ponovi neuspjele Grupe" in stranica.text
    assert ">Ponovi</button>" in stranica.text

    monkeypatch.undo()
    ponovljeni = client.post(
        f"/backfill/{neuspjeli['id']}/ponovi",
        data={"potvrdi": "da", "grupa_id": str(ids["g4"])},
    )
    assert "Ponovni pokušaj za run" in ponovljeni.text
    izvjestaj = get_backfill_izvjestaj(str(data_dir), neuspjeli["id"])
    assert izvjestaj["broj_gresaka"] == 0
    assert izvjestaj["izracunato"] == 2
