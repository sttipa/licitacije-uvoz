from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from app.adapters.cjenik_dbf import (
    ArtifactCopyError,
    CjenikError,
    InvalidRowError,
    MissingColumnError,
    _sha256,
    copy_artifact,
    read_dbf,
    remove_artifact,
)
from app.adapters.cjenik_pdf import PdfCjenikError, extract_control_samples
from app.storage.db import get_connection, init_db
from app.storage.repo import (
    delete_cjenik_validacija_rezultati,
    get_aktivna_za_datum,
    get_cjenik_verzija,
    insert_cjenik_aktivacija,
    insert_cjenik_stavka,
    insert_cjenik_validacija_rezultat,
    insert_cjenik_verzija,
    list_cjenik_aktivacije,
    list_cjenik_stavke,
    list_cjenik_validacija_rezultati,
    list_cjenik_verzije,
    list_cjenik_verzije_po_datumu,
    update_cjenik_verzija_pdf,
    update_cjenik_verzija_putanja,
    update_cjenik_verzija_status,
)

DUPLICAT_UPOZORENJE = "Već postoji verzija s tim datumom primjene; samo jedna verzija može biti aktivirana."


KONTROLNI_UZORCI: tuple[str, ...] = (
    "0711", "0714", "0716", "0717", "0718", "0719", "0720", "0721", "0722", "0723", "0724", "0735",
    "0532", "0533", "0534", "0535", "0536", "0537", "0538", "0539", "0540", "0556",
)

__all__ = [
    "ArtifactCopyError",
    "CjenikError",
    "InvalidRowError",
    "MissingColumnError",
    "PdfCjenikError",
    "KONTROLNI_UZORCI",
    "import_draft",
    "provjeri_duplicirani_datum",
    "get_cjenik_pregled",
    "get_cjenik_detalj",
    "validate_draft",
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
        return {
            "verzija": verzija,
            "stavke": list_cjenik_stavke(conn, verzija_id, limit=100),
            "validacija": list_cjenik_validacija_rezultati(conn, verzija_id),
            "aktivacije": list_cjenik_aktivacije(conn, verzija_id),
        }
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


def _norm_cijena(value: Any) -> str:
    return f"{float(value):.2f}"


def validate_draft(
    data_dir: str | Path,
    verzija_id: int,
    pdf_source: str | Path,
) -> dict[str, Any]:
    pdf_path = Path(pdf_source)
    if not pdf_path.is_file():
        raise CjenikError(f"PDF datoteka ne postoji: {pdf_path}")

    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    kopija: Path | None = None
    try:
        verzija = get_cjenik_verzija(conn, verzija_id)
        if verzija is None:
            raise CjenikError(f"Verzija cjenika ne postoji: {verzija_id}")
        if str(verzija["status"]) != "nacrt":
            raise CjenikError("Validacija je dozvoljena samo za nacrt verziju.")

        stavke = list_cjenik_stavke(conn, verzija_id)
        stavke_po_sifri = {str(s["sifra"]).strip().zfill(4): s for s in stavke}

        try:
            pdf_samples = extract_control_samples(pdf_path, list(KONTROLNI_UZORCI))
        except PdfCjenikError as exc:
            raise CjenikError(str(exc)) from exc
        pdf_po_sifri = {s.sifra: s for s in pdf_samples}

        missing_ids = [s for s in KONTROLNI_UZORCI if s not in pdf_po_sifri]
        if missing_ids:
            try:
                from app.adapters.cjenik_pdf import extract_rows
                rows = extract_rows(pdf_path, use_ocr=True)
            except PdfCjenikError as exc:
                raise CjenikError(str(exc)) from exc
            for sifra in missing_ids:
                dbf = stavke_po_sifri.get(sifra)
                if not dbf:
                    continue
                dbf_v = str(dbf.get("vrsta") or "").strip()
                dbf_s = str(dbf.get("sortiment") or "").strip()
                dbf_r = str(dbf.get("razred") or "").strip().upper()
                dbf_c = _norm_cijena(dbf["cijena"])
                for row in rows:
                    row_prices = {_norm_cijena(x) for x in (row.cijene or (row.cijena,))}
                    if (
                        str(row.vrsta or "").strip() == dbf_v
                        and str(row.sortiment or "").strip() == dbf_s
                        and str(row.razred or "").strip().upper() == dbf_r
                        and dbf_c in row_prices
                    ):
                        pdf_po_sifri[sifra] = type(row)(
                            sifra=sifra, vrsta=row.vrsta, sortiment=row.sortiment, razred=row.razred,
                            cijena=row.cijena, izvor=row.izvor, cijene=row.cijene,
                        )
                        break

        provjereno_at = datetime.now().isoformat(timespec="seconds")
        rezultati: list[dict[str, Any]] = []
        for sifra in KONTROLNI_UZORCI:
            dbf = stavke_po_sifri.get(sifra)
            pdf = pdf_po_sifri.get(sifra)
            if dbf is None:
                rezultati.append({
                    "sifra": sifra, "vrsta": None, "sortiment": None, "razred": None,
                    "cijena_dbf": None, "cijena_pdf": float(pdf.cijena) if pdf else None,
                    "prolaz": False, "poruka": "Uzorak ne postoji u DBF verziji.", "provjereno_at": provjereno_at,
                })
                continue
            if pdf is None:
                rezultati.append({
                    "sifra": sifra, "vrsta": dbf.get("vrsta"), "sortiment": dbf.get("sortiment"), "razred": dbf.get("razred"),
                    "cijena_dbf": float(dbf["cijena"]), "cijena_pdf": None,
                    "prolaz": False, "poruka": "Uzorak nije prona?en u PDF-u.", "provjereno_at": provjereno_at,
                })
                continue

            razlike: list[str] = []
            pdf_vrsta = str(pdf.vrsta or "").strip() if pdf.vrsta is not None else None
            pdf_sortiment = str(pdf.sortiment or "").strip() if pdf.sortiment is not None else None
            pdf_razred = str(pdf.razred or "").strip().upper() if pdf.razred is not None else None
            if pdf_vrsta is None:
                razlike.append("vrsta PDF nije procitana")
            elif str(dbf.get("vrsta") or "").strip() != pdf_vrsta:
                razlike.append(f"vrsta DBF={dbf.get('vrsta')!r} PDF={pdf.vrsta!r}")
            if pdf_sortiment is None:
                razlike.append("sortiment PDF nije procitan")
            elif str(dbf.get("sortiment") or "").strip() != pdf_sortiment:
                razlike.append(f"sortiment DBF={dbf.get('sortiment')!r} PDF={pdf.sortiment!r}")
            if pdf_razred is None:
                razlike.append("razred PDF nije procitan")
            elif str(dbf.get("razred") or "").strip().upper() != pdf_razred:
                razlike.append(f"razred DBF={dbf.get('razred')!r} PDF={pdf.razred!r}")
            pdf_prices = {_norm_cijena(x) for x in (pdf.cijene or (pdf.cijena,))}
            if _norm_cijena(dbf["cijena"]) not in pdf_prices:
                razlike.append(f"cijena DBF={_norm_cijena(dbf['cijena'])} PDF={_norm_cijena(pdf.cijena)}")

            rezultati.append({
                "sifra": sifra,
                "vrsta": dbf.get("vrsta"),
                "sortiment": dbf.get("sortiment"),
                "razred": dbf.get("razred"),
                "cijena_dbf": float(dbf["cijena"]),
                "cijena_pdf": float(pdf.cijena),
                "prolaz": len(razlike) == 0,
                "poruka": "OK" if not razlike else "; ".join(razlike),
                "provjereno_at": provjereno_at,
            })

        svi_prolaze = all(r["prolaz"] for r in rezultati)
        novi_status = "validirana" if svi_prolaze else "nacrt"

        conn.execute("BEGIN IMMEDIATE")
        kopija = copy_artifact(pdf_path, data_dir, verzija_id)
        if kopija.name == Path(verzija.get("datoteka_putanja") or "").name:
            # avoid collision with DBF copy name
            target = kopija.parent / f"validacija_{pdf_path.name}"
            if Path(pdf_path).resolve() != target.resolve():
                import shutil
                tmp = target.parent / f".{target.name}.tmp"
                shutil.copy2(pdf_path, tmp)
                tmp.replace(target)
                kopija = target
        pdf_sha = _sha256(pdf_path)
        delete_cjenik_validacija_rezultati(conn, verzija_id, commit=False)
        for r in rezultati:
            insert_cjenik_validacija_rezultat(conn, verzija_id, r, commit=False)
        update_cjenik_verzija_pdf(
            conn,
            verzija_id,
            pdf_izvorni_naziv_datoteke=pdf_path.name,
            pdf_sha256=pdf_sha,
            pdf_putanja=str(kopija),
            pdf_uvezeno_at=provjereno_at,
            validirano_at=provjereno_at if svi_prolaze else None,
            commit=False,
        )
        update_cjenik_verzija_status(conn, verzija_id, novi_status, commit=False)
        conn.commit()
    except Exception:
        conn.rollback()
        if kopija is not None and Path(kopija).resolve() != Path(pdf_source).resolve():
            remove_artifact(kopija)
        raise
    finally:
        conn.close()

    neprolaz = [r for r in rezultati if not r["prolaz"]]
    return {
        "verzija_id": verzija_id,
        "status": novi_status,
        "pdf_izvorni_naziv_datoteke": pdf_path.name,
        "pdf_sha256": pdf_sha,
        "pdf_putanja": str(kopija),
        "rezultati": rezultati,
        "broj_uzoraka": len(rezultati),
        "broj_prolaz": len(rezultati) - len(neprolaz),
        "broj_pad": len(neprolaz),
        "greska": None if svi_prolaze else (neprolaz[0]["poruka"] if neprolaz else "Validacija nije pro?la."),
    }


def activate_version(data_dir: str | Path, verzija_id: int) -> dict[str, Any]:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        verzija = get_cjenik_verzija(conn, verzija_id)
        if verzija is None:
            raise CjenikError(f"Verzija cjenika ne postoji: {verzija_id}")
        if str(verzija["status"]) != "validirana":
            raise CjenikError("Aktivirati se moze samo verzija koja je validirana.")

        aktivna_ista_datum = get_aktivna_za_datum(conn, str(verzija["datum_primjene"]))
        if aktivna_ista_datum is not None:
            raise CjenikError(
                "Za isti datum primjene vec postoji aktivna verzija "
                f"(#{aktivna_ista_datum['id']}). Aktivacija je blokirana."
            )

        aktivirano_at = datetime.now().isoformat(timespec="seconds")
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT status, datum_primjene FROM cjenik_verzija WHERE id = ?",
            (int(verzija_id),),
        ).fetchone()
        if row is None:
            raise CjenikError(f"Verzija cjenika ne postoji: {verzija_id}")
        if str(row["status"]) != "validirana":
            raise CjenikError("Aktivirati se moze samo verzija koja je validirana.")
        existing = conn.execute(
            "SELECT id FROM cjenik_verzija WHERE status='aktivna' AND datum_primjene = ? LIMIT 1",
            (str(row["datum_primjene"]),),
        ).fetchone()
        if existing is not None:
            raise CjenikError(
                "Za isti datum primjene vec postoji aktivna verzija "
                f"(#{existing['id']}). Aktivacija je blokirana."
            )
        conn.execute(
            "UPDATE cjenik_verzija SET status='aktivna', aktivirano_at=? WHERE id=?",
            (aktivirano_at, int(verzija_id)),
        )
        insert_cjenik_aktivacija(
            conn,
            verzija_id=int(verzija_id),
            aktivirano_at=aktivirano_at,
            prethodna_verzija_id=None,
            commit=False,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return {
        "verzija_id": int(verzija_id),
        "status": "aktivna",
        "aktivirano_at": aktivirano_at,
    }


def odaberi_cjenik_za_datum(data_dir: str | Path, datum_nadmetanja: str) -> dict[str, Any] | None:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT * FROM cjenik_verzija
            WHERE status='aktivna' AND datum_primjene <= ?
            ORDER BY datum_primjene DESC, id DESC
            LIMIT 1
            """,
            (str(datum_nadmetanja),),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()
