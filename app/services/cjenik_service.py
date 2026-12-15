from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from app.adapters.cjenik_dbf import (
    ArtifactCopyError,
    CjenikError,
    InvalidRowError,
    MissingColumnError,
    copy_artifact,
    read_dbf,
    remove_artifact,
)
from app.storage.db import get_connection, init_db
from app.storage.repo import (
    get_cjenik_verzija,
    insert_cjenik_stavka,
    insert_cjenik_verzija,
    list_cjenik_stavke,
    list_cjenik_verzije,
    list_cjenik_verzije_po_datumu,
    update_cjenik_verzija_putanja,
)

DUPLICAT_UPOZORENJE = "Već postoji verzija s tim datumom primjene; samo jedna verzija može biti aktivirana."


__all__ = [
    "ArtifactCopyError",
    "CjenikError",
    "InvalidRowError",
    "MissingColumnError",
    "import_draft",
    "provjeri_duplicirani_datum",
    "get_cjenik_pregled",
    "get_cjenik_detalj",
]


def _upozorenje(postojece: list[dict[str, Any]], datum_primjene: str) -> str | None:
    if not postojece:
        return None
    return f"{DUPLICAT_UPOZORENJE} Datum primjene: {datum_primjene}; postojećih verzija: {len(postojece)}."


def provjeri_duplicirani_datum(data_dir: str | Path, datum_primjene: str) -> list[dict[str, Any]]:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        return list_cjenik_verzije_po_datumu(conn, datum_primjene)
    finally:
        conn.close()


def get_cjenik_pregled(data_dir: str | Path) -> dict[str, Any]:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        return {"verzije": list_cjenik_verzije(conn)}
    finally:
        conn.close()


def get_cjenik_detalj(data_dir: str | Path, verzija_id: int) -> dict[str, Any] | None:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        verzija = get_cjenik_verzija(conn, verzija_id)
        if verzija is None:
            return None
        return {"verzija": verzija, "stavke": list_cjenik_stavke(conn, verzija_id, limit=100)}
    finally:
        conn.close()


def import_draft(
    source: str | Path,
    naziv: str,
    datum_primjene: str,
    izvor: str,
    data_dir: str | Path = "data",
) -> dict[str, Any]:
    podaci = read_dbf(source)
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    postojece = list_cjenik_verzije_po_datumu(conn, datum_primjene)
    upozorenje = _upozorenje(postojece, datum_primjene)
    kopija: Path | None = None
    try:
        conn.commit()
        conn.execute("BEGIN IMMEDIATE")
        verzija_id = insert_cjenik_verzija(
            conn,
            {
                "status": "nacrt",
                "naziv": naziv,
                "datum_primjene": datum_primjene,
                "izvor": izvor,
                "sha256": podaci.sha256,
                "izvorni_naziv_datoteke": podaci.izvorni_naziv_datoteke,
                "datoteka_putanja": "",
                "broj_redaka": podaci.broj_redaka,
                "uvezeno_at": datetime.now().isoformat(timespec="seconds"),
            },
            commit=False,
        )
        kopija = copy_artifact(source, data_dir, verzija_id)
        update_cjenik_verzija_putanja(conn, verzija_id, str(kopija), commit=False)
        for stavka in podaci.stavke:
            insert_cjenik_stavka(
                conn,
                verzija_id,
                {
                    "sifra": stavka.sifra,
                    "vrsta": stavka.vrsta,
                    "sortiment": stavka.sortiment,
                    "razred": stavka.razred,
                    "cijena": stavka.cijena,
                    "redni_broj": stavka.redni_broj,
                },
                commit=False,
            )
        conn.commit()
    except Exception:
        conn.rollback()
        if kopija is not None and Path(kopija).resolve() != Path(source).resolve():
            remove_artifact(kopija)
        raise
    finally:
        conn.close()

    return {
        "verzija_id": verzija_id,
        "status": "nacrt",
        "naziv": naziv,
        "datum_primjene": datum_primjene,
        "izvor": izvor,
        "broj_redaka": podaci.broj_redaka,
        "sha256": podaci.sha256,
        "izvorni_naziv_datoteke": podaci.izvorni_naziv_datoteke,
        "datoteka_putanja": str(kopija),
        "upozorenje": upozorenje,
        "duplicirani_datum": bool(postojece),
    }
