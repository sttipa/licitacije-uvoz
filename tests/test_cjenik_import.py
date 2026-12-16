from __future__ import annotations

import hashlib
import struct
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.adapters.cjenik_dbf import (
    ArtifactCopyError,
    InvalidRowError,
    MissingColumnError,
    copy_artifact,
)
from app.services.cjenik_service import (
    get_cjenik_detalj,
    import_draft,
    provjeri_duplicirani_datum,
)
from app.storage.db import get_connection, init_db
from app.storage.repo import insert_cjenik_stavka, insert_cjenik_verzija, list_cjenik_verzije

REAL_DBF = Path(__file__).resolve().parents[1] / "import_file" / "cjenikSD.DBF"
POLJA = (("ID", 10), ("VRSTA", 2), ("SORTIMENT", 2), ("RAZRED", 1), ("CIJENA", 10))


def _write_dbf(path: Path, rows: list[dict[str, str]], fields=POLJA) -> Path:
    header_len = 32 + 32 * len(fields) + 1
    record_len = 1 + sum(length for _, length in fields)
    with path.open("wb") as stream:
        stream.write(bytes([0x03, 26, 1, 1]))
        stream.write(struct.pack("<I", len(rows)))
        stream.write(struct.pack("<HH", header_len, record_len))
        stream.write(b"\x00" * 20)
        for name, length in fields:
            descriptor = name.encode("ascii")[:11].ljust(11, b"\x00")
            descriptor += b"C" + b"\x00" * 4 + bytes([length, 0]) + b"\x00" * 14
            stream.write(descriptor)
        stream.write(b"\x0d")
        for row in rows:
            stream.write(b" ")
            for name, length in fields:
                value = str(row.get(name) or "").encode("cp852")[:length]
                stream.write(value.ljust(length, b" "))
        stream.write(b"\x1a")
    return path


def _otvori(data_dir: Path):
    return get_connection(init_db(data_dir))


def _broj_redaka(data_dir: Path, tablica: str) -> int:
    conn = _otvori(data_dir)
    try:
        return int(conn.execute(f"SELECT COUNT(*) FROM {tablica}").fetchone()[0])
    finally:
        conn.close()


def _kopije(data_dir: Path) -> list[Path]:
    root = data_dir / "cjenici"
    return [p for p in root.rglob("*") if p.is_file()] if root.exists() else []


def test_happy_dbf_691_redaka_cijena_i_metapodaci(tmp_path):
    data_dir = tmp_path / "data"

    result = import_draft(REAL_DBF, "Cjenik travanj 2026", "2026-04-01", "PDF travanj 2026", data_dir)

    assert result["status"] == "nacrt"
    assert result["broj_redaka"] == 691
    assert result["sha256"] == hashlib.sha256(REAL_DBF.read_bytes()).hexdigest()
    assert result["duplicirani_datum"] is False
    conn = _otvori(data_dir)
    try:
        verzija = conn.execute("SELECT * FROM cjenik_verzija WHERE id = ?", (result["verzija_id"],)).fetchone()
        stavke = conn.execute(
            "SELECT * FROM cjenik_stavka WHERE verzija_id = ? ORDER BY redni_broj",
            (result["verzija_id"],),
        ).fetchall()
    finally:
        conn.close()
    assert verzija["status"] == "nacrt"
    assert verzija["naziv"] == "Cjenik travanj 2026"
    assert verzija["datum_primjene"] == "2026-04-01"
    assert verzija["izvor"] == "PDF travanj 2026"
    assert verzija["izvorni_naziv_datoteke"] == REAL_DBF.name
    assert verzija["uvezeno_at"]
    assert len(stavke) == 691
    prva = stavke[0]
    assert prva["sifra"] == "0001"
    assert prva["vrsta"] == "01"
    assert prva["sortiment"] == "03"
    assert prva["razred"] == "A"
    assert prva["cijena"] == pytest.approx(466.73)
    assert prva["redni_broj"] == 1
    assert stavke[-1]["redni_broj"] == 691

    kopija = Path(result["datoteka_putanja"])
    assert kopija.is_file()
    assert kopija.parent.parent == data_dir / "cjenici"

    detalj = get_cjenik_detalj(data_dir, result["verzija_id"])
    assert detalj["verzija"]["sha256"] == result["sha256"]
    assert detalj["verzija"]["broj_redaka"] == 691
    assert detalj["stavke"][0]["sifra"] == "0001"


def test_nedostajuca_kolona_ne_sprema_nista(tmp_path):
    data_dir = tmp_path / "data"
    dobri = {"ID": "0001", "VRSTA": "01", "SORTIMENT": "03", "RAZRED": "A", "CIJENA": "466.73"}
    for missing in ("CIJENA", "VRSTA"):
        polja = tuple((naziv, duljina) for naziv, duljina in POLJA if naziv != missing)
        redak = {k: v for k, v in dobri.items() if k != missing}
        dbf = _write_dbf(tmp_path / f"bez_{missing}.DBF", [redak], polja)

        with pytest.raises(MissingColumnError, match=missing):
            import_draft(dbf, "Test", "2026-04-01", "Izvor", data_dir)

    assert _broj_redaka(data_dir, "cjenik_verzija") == 0
    assert _broj_redaka(data_dir, "cjenik_stavka") == 0
    assert _kopije(data_dir) == []


def test_neispravan_redak_ponistava_cijeli_uvoz(tmp_path):
    data_dir = tmp_path / "data"
    dobri = {"ID": "0001", "VRSTA": "01", "SORTIMENT": "03", "RAZRED": "A", "CIJENA": "466.73"}
    losi = [
        ("broj", dict(dobri, ID="0002", CIJENA="abc")),
        ("kljuc", dict(dobri, ID="", CIJENA="466.73")),
    ]

    for naziv, redak in losi:
        dbf = _write_dbf(tmp_path / f"los_{naziv}.DBF", [dobri, redak])

        with pytest.raises(InvalidRowError, match="zapisu br. 2"):
            import_draft(dbf, "Test", "2026-04-01", "Izvor", data_dir)

    assert _broj_redaka(data_dir, "cjenik_verzija") == 0
    assert _broj_redaka(data_dir, "cjenik_stavka") == 0
    assert _kopije(data_dir) == []


def test_duplicirani_kljuc_ponistava_cijeli_uvoz(tmp_path):
    data_dir = tmp_path / "data"
    dobri = {"ID": "0001", "VRSTA": "01", "SORTIMENT": "03", "RAZRED": "A", "CIJENA": "466.73"}
    dbf = _write_dbf(tmp_path / "duplicirani.DBF", [dobri, dict(dobri)])

    with pytest.raises(InvalidRowError, match="Duplicirani ključ.*zapisu br. 2"):
        import_draft(dbf, "Test", "2026-04-01", "Izvor", data_dir)

    assert _broj_redaka(data_dir, "cjenik_verzija") == 0
    assert _broj_redaka(data_dir, "cjenik_stavka") == 0
    assert _kopije(data_dir) == []


def test_duplicirani_datum_sprema_novi_nacrt_i_prikazuje_upozorenje(tmp_path):
    data_dir = tmp_path / "data"
    datum = "2026-04-01"
    assert provjeri_duplicirani_datum(data_dir, datum) == []
    prvi = import_draft(REAL_DBF, "Prvi", datum, "Izvor A", data_dir)
    assert len(provjeri_duplicirani_datum(data_dir, datum)) == 1

    drugi = import_draft(REAL_DBF, "Drugi", datum, "Izvor B", data_dir)

    assert drugi["verzija_id"] != prvi["verzija_id"]
    assert drugi["duplicirani_datum"] is True
    assert "samo jedna verzija može biti aktivirana" in drugi["upozorenje"]
    assert len(provjeri_duplicirani_datum(data_dir, datum)) == 2
    conn = _otvori(data_dir)
    try:
        assert len(list_cjenik_verzije(conn)) == 2
    finally:
        conn.close()
    assert _broj_redaka(data_dir, "cjenik_stavka") == 2 * 691


def test_postojeca_aktivna_verzija_ostaje_nepromijenjena(tmp_path):
    data_dir = tmp_path / "data"
    conn = _otvori(data_dir)
    try:
        aktivna_id = insert_cjenik_verzija(
            conn,
            {
                "status": "aktivna",
                "naziv": "Aktivni cjenik",
                "datum_primjene": "2025-01-01",
                "izvor": "Stari izvor",
                "sha256": "abc",
                "izvorni_naziv_datoteke": "stari.DBF",
                "datoteka_putanja": "data/cjenici/1/stari.DBF",
                "broj_redaka": 1,
                "uvezeno_at": "2025-01-01T00:00:00",
            },
            commit=True,
        )
        insert_cjenik_stavka(
            conn,
            aktivna_id,
            {"sifra": "0001", "vrsta": "01", "sortiment": "03", "razred": "A", "cijena": 100.0, "redni_broj": 1},
            commit=True,
        )
        aktivna = dict(conn.execute("SELECT * FROM cjenik_verzija WHERE id = ?", (aktivna_id,)).fetchone())
        aktivne_stavke = [dict(r) for r in conn.execute("SELECT * FROM cjenik_stavka WHERE verzija_id = ?", (aktivna_id,))]
    finally:
        conn.close()

    nacrt = import_draft(REAL_DBF, "Novi nacrt", "2026-04-01", "Novi izvor", data_dir)

    conn = _otvori(data_dir)
    try:
        assert dict(conn.execute("SELECT * FROM cjenik_verzija WHERE id = ?", (aktivna_id,)).fetchone()) == aktivna
        assert [dict(r) for r in conn.execute("SELECT * FROM cjenik_stavka WHERE verzija_id = ?", (aktivna_id,))] == aktivne_stavke
        verzije = list_cjenik_verzije(conn)
    finally:
        conn.close()
    assert len(verzije) == 2
    assert nacrt["verzija_id"] != aktivna_id


def test_neuspjela_kopija_ne_ostavlja_zapis_ni_datoteku(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"

    def fail(*args, **kwargs):
        raise ArtifactCopyError(f"Kopiranje DBF datoteke u {data_dir}/cjenici/1/test.DBF nije uspjelo: disk pun")

    monkeypatch.setattr("app.services.cjenik_service.copy_artifact", fail)

    with pytest.raises(ArtifactCopyError, match="disk pun"):
        import_draft(REAL_DBF, "Test", "2026-04-01", "Izvor", data_dir)

    assert _broj_redaka(data_dir, "cjenik_verzija") == 0
    assert _broj_redaka(data_dir, "cjenik_stavka") == 0
    assert _kopije(data_dir) == []


def test_djelomicna_kopija_se_cisti(tmp_path, monkeypatch):
    src = _write_dbf(tmp_path / "cjenik.DBF", [{"ID": "0001", "VRSTA": "01", "SORTIMENT": "03", "RAZRED": "A", "CIJENA": "466.73"}])
    data_dir = tmp_path / "data"

    def fail(source, dest):
        raise OSError("disk pun")

    monkeypatch.setattr("app.adapters.cjenik_dbf.shutil.copy2", fail)

    with pytest.raises(ArtifactCopyError, match="disk pun"):
        copy_artifact(src, data_dir, 7)

    assert _kopije(data_dir) == []


def test_admin_rute_prikazuju_uvoz_upozorenje_i_detail(tmp_path):
    from main import create_app

    data_dir = tmp_path / "data"
    client = TestClient(create_app(data_dir=data_dir))
    datum = "2026-04-01"

    assert client.get("/admin/cjenik").status_code == 200
    odgovor = client.post(
        "/admin/cjenik/import",
        data={
            "dbf_path": str(REAL_DBF),
            "naziv": "Cjenik travanj 2026",
            "datum_primjene": datum,
            "izvor": "PDF travanj 2026",
        },
    )
    assert odgovor.status_code == 200
    assert "Uvoz uspjesan" in odgovor.text
    assert "691" in odgovor.text

    detalj = client.get("/admin/cjenik/1")
    assert detalj.status_code == 200
    assert hashlib.sha256(REAL_DBF.read_bytes()).hexdigest() in detalj.text
    assert "466.73" in detalj.text

    upozorenje = client.get("/admin/cjenik", params={"datum_primjene": datum})
    assert "samo jedna verzija može biti aktivirana" in upozorenje.text


def test_statusi_modela_ukljucuju_buduce_faze(tmp_path):
    conn = _otvori(tmp_path / "data")
    try:
        for status in ("nacrt", "validirana", "aktivna", "povucena"):
            verzija_id = insert_cjenik_verzija(
                conn,
                {
                    "status": status,
                    "naziv": status,
                    "datum_primjene": "2026-04-01",
                    "izvor": "Test",
                    "sha256": "abc",
                    "izvorni_naziv_datoteke": "test.DBF",
                    "datoteka_putanja": "cjenici/1/test.DBF",
                    "broj_redaka": 1,
                    "uvezeno_at": "2026-04-01T00:00:00",
                },
                commit=True,
            )
            assert conn.execute(
                "SELECT status FROM cjenik_verzija WHERE id = ?", (verzija_id,)
            ).fetchone()[0] == status
    finally:
        conn.close()


def test_pad_nakon_kopije_ponistava_zapis_i_uklanja_kopiju(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"

    def fail(*args, **kwargs):
        raise RuntimeError("pad nakon kopije")

    monkeypatch.setattr("app.services.cjenik_service.insert_cjenik_stavka", fail)

    with pytest.raises(RuntimeError, match="pad nakon kopije"):
        import_draft(REAL_DBF, "Test", "2026-04-01", "Izvor", data_dir)

    assert _broj_redaka(data_dir, "cjenik_verzija") == 0
    assert _broj_redaka(data_dir, "cjenik_stavka") == 0
    assert _kopije(data_dir) == []
