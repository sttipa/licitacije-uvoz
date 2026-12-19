from __future__ import annotations

import json
import sqlite3
from typing import Any, Optional

from app.domain.models import validate_status


def parse_izracun_razlozi(raw: Any) -> list[dict[str, str]]:
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(value, list):
        return []
    out: list[dict[str, str]] = []
    for item in value:
        if isinstance(item, dict):
            kod = str(item.get("kod") or "")
            opis = str(item.get("opis") or "")
        else:
            kod, opis = str(item), ""
        if kod:
            out.append({"kod": kod, "opis": opis})
    return out


def _serialize_izracun_razlozi(razlozi: list[dict[str, Any]] | None) -> str | None:
    if not razlozi:
        return None
    return json.dumps(razlozi, ensure_ascii=False)


def insert_izracun_dogadaj(
    conn: sqlite3.Connection,
    *,
    grupa_id: int,
    vrsta: str,
    dogodilo_at: str,
    podaci: dict[str, Any],
    commit: bool = False,
) -> int:
    allowed = {
        "izracun", "preracun", "rucna_korekcija", "migracija",
        "paket_povezan", "cjenik_promijenjen", "greska",
    }
    if vrsta not in allowed:
        raise ValueError(f"Nedopusten tip dogadaja izracuna: {vrsta!r}")
    cur = conn.execute(
        """
        INSERT INTO izracun_dogadaj (grupa_id, vrsta, dogodilo_at, podaci_json)
        VALUES (?, ?, ?, ?)
        """,
        (int(grupa_id), vrsta, str(dogodilo_at), json.dumps(podaci, ensure_ascii=False)),
    )
    if commit:
        conn.commit()
    return int(cur.lastrowid)


def list_izracun_dogadaji(conn: sqlite3.Connection, grupa_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT id, vrsta, dogodilo_at, podaci_json
        FROM izracun_dogadaj
        WHERE grupa_id=?
        ORDER BY id DESC
        """,
        (int(grupa_id),),
    ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["podaci"] = json.loads(item.pop("podaci_json"))
        result.append(item)
    return result


def insert_nadmetanje_log(conn: sqlite3.Connection, record: dict[str, Any], *, commit: bool = True) -> int:
    status = validate_status(record["status"])
    cur = conn.execute(
        """
        INSERT INTO nadmetanja
            (godina, broj_nadmetanja, datum_nadmetanja, datum_provjere, status,
             pdf_objava_putanja, pdf_zapisnik_putanja, napomena)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(record["godina"]),
            str(record["broj_nadmetanja"]),
            record.get("datum_nadmetanja"),
            str(record["datum_provjere"]),
            status,
            record.get("pdf_objava_putanja"),
            record.get("pdf_zapisnik_putanja"),
            record.get("napomena"),
        ),
    )
    if commit:
        conn.commit()
    return int(cur.lastrowid)


def update_nadmetanje_log(conn: sqlite3.Connection, nadmetanje_id: int, record: dict[str, Any], *, commit: bool = True) -> None:
    status = validate_status(record["status"])
    conn.execute(
        """
        UPDATE nadmetanja
        SET godina = ?, broj_nadmetanja = ?, datum_nadmetanja = ?, datum_provjere = ?,
            status = ?, pdf_objava_putanja = ?, pdf_zapisnik_putanja = ?, napomena = ?,
            portal_key = COALESCE(?, portal_key)
        WHERE id = ?
        """,
        (
            int(record["godina"]),
            str(record["broj_nadmetanja"]),
            record.get("datum_nadmetanja"),
            str(record["datum_provjere"]),
            status,
            record.get("pdf_objava_putanja"),
            record.get("pdf_zapisnik_putanja"),
            record.get("napomena"),
            record.get("portal_key"),
            int(nadmetanje_id),
        ),
    )
    if commit:
        conn.commit()


def list_nadmetanja_log(conn: sqlite3.Connection, godina: Optional[int] = None) -> list[dict[str, Any]]:
    base = """
            SELECT id, godina, broj_nadmetanja, datum_nadmetanja, datum_provjere, status,
                   pdf_objava_putanja, pdf_zapisnik_putanja, napomena,
                   datum_otvaranja, datum_otvaranja_izvor, datum_otvaranja_dohvaceno_at, portal_key, cjenik_status
            FROM nadmetanja
    """
    if godina is None:
        cur = conn.execute(base + " ORDER BY godina DESC, datum_provjere DESC, id DESC")
    else:
        cur = conn.execute(base + " WHERE godina = ? ORDER BY datum_provjere DESC, id DESC", (int(godina),))
    return [dict(row) for row in cur.fetchall()]


def get_nadmetanje_by_key(conn: sqlite3.Connection, godina: int, broj_nadmetanja: str) -> Optional[dict[str, Any]]:
    cur = conn.execute(
        "SELECT * FROM nadmetanja WHERE godina = ? AND broj_nadmetanja = ?",
        (int(godina), str(broj_nadmetanja)),
    )
    row = cur.fetchone()
    return dict(row) if row else None


def update_nadmetanje_datum_otvaranja(
    conn: sqlite3.Connection,
    nadmetanje_id: int,
    *,
    datum_otvaranja: str | None,
    izvor: str | None,
    dohvaceno_at: str | None,
    portal_key: str | None = None,
    cjenik_status: str | None = None,
    commit: bool = True,
) -> None:
    conn.execute(
        """
        UPDATE nadmetanja
        SET datum_otvaranja=?, datum_otvaranja_izvor=?, datum_otvaranja_dohvaceno_at=?,
            portal_key=COALESCE(?, portal_key),
            cjenik_status=COALESCE(?, cjenik_status)
        WHERE id=?
        """,
        (datum_otvaranja, izvor, dohvaceno_at, portal_key, cjenik_status, int(nadmetanje_id)),
    )
    if commit:
        conn.commit()


def delete_parsed_records(conn: sqlite3.Connection, nadmetanje_id: int, *, commit: bool = False) -> None:
    conn.execute("DELETE FROM grupe_prodane WHERE nadmetanje_id = ?", (int(nadmetanje_id),))
    conn.execute("DELETE FROM grupe_neprodane WHERE nadmetanje_id = ?", (int(nadmetanje_id),))
    if commit:
        conn.commit()


def upsert_paket(conn: sqlite3.Connection, record: dict[str, Any], *, commit: bool = True) -> int:
    conn.execute(
        """
        INSERT INTO paketi (nadmetanje_id, grupa_id, naziv, izvor, status, lokalna_putanja, sha256, velicina_b, preuzet_at, napomena)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(nadmetanje_id, naziv, izvor) DO UPDATE SET
            grupa_id=COALESCE(excluded.grupa_id, paketi.grupa_id),
            status=excluded.status,
            lokalna_putanja=excluded.lokalna_putanja,
            sha256=excluded.sha256,
            velicina_b=excluded.velicina_b,
            preuzet_at=excluded.preuzet_at,
            napomena=excluded.napomena
        """,
        (
            int(record["nadmetanje_id"]),
            record.get("grupa_id"),
            str(record["naziv"]),
            str(record["izvor"]),
            str(record["status"]),
            record.get("lokalna_putanja"),
            record.get("sha256"),
            record.get("velicina_b"),
            record.get("preuzet_at"),
            record.get("napomena"),
        ),
    )
    row = conn.execute(
        "SELECT id FROM paketi WHERE nadmetanje_id=? AND naziv=? AND izvor=?",
        (int(record["nadmetanje_id"]), str(record["naziv"]), str(record["izvor"])),
    ).fetchone()
    if commit:
        conn.commit()
    return int(row["id"])


def list_paketi(conn: sqlite3.Connection, nadmetanje_id: int) -> list[dict[str, Any]]:
    cur = conn.execute(
        "SELECT * FROM paketi WHERE nadmetanje_id=? ORDER BY preuzet_at DESC, id DESC",
        (int(nadmetanje_id),),
    )
    return [dict(r) for r in cur.fetchall()]


def get_manual_fields_map(conn: sqlite3.Connection, nadmetanje_id: int) -> dict[tuple[int, str, int], dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT rb_grupa, sumarija, rb_stavke, franko_sumska_cesta_ukupno, napomena, odustao
        FROM grupe_prodane
        WHERE nadmetanje_id = ?
        """,
        (int(nadmetanje_id),),
    )
    out: dict[tuple[int, str, int], dict[str, Any]] = {}
    for row in cur.fetchall():
        out[(int(row["rb_grupa"]), str(row["sumarija"]), int(row["rb_stavke"]))] = {
            "franko_sumska_cesta_ukupno": row["franko_sumska_cesta_ukupno"],
            "napomena": row["napomena"],
            "odustao": int(row["odustao"] or 0),
        }
    return out


def get_manual_neprodane_map(conn: sqlite3.Connection, nadmetanje_id: int) -> dict[tuple[int, str, int], dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT rb_grupa, sumarija, rb_stavke, napomena
        FROM grupe_neprodane
        WHERE nadmetanje_id = ?
        """,
        (int(nadmetanje_id),),
    )
    out: dict[tuple[int, str, int], dict[str, Any]] = {}
    for row in cur.fetchall():
        out[(int(row["rb_grupa"]), str(row["sumarija"]), int(row["rb_stavke"]))] = {"napomena": row["napomena"]}
    return out


def insert_grupa_prodana(conn: sqlite3.Connection, nadmetanje_id: int, record: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO grupe_prodane (
            nadmetanje_id, rb_grupa, sumarija, rb_stavke, mjesto_prodaje, stovariste, gj, odjel, odsjek,
            vrsta_drva, kds, kolicina_m3, pocetna_eur, pocetna_eur_m3, posto_iznad_pocetne,
            izlicitirano_eur, izlicitirano_eur_m3, kupac_naziv, kupac_oib,
            franko_sumska_cesta_ukupno, napomena, odustao
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(nadmetanje_id),
            int(record["rb_grupa"]),
            str(record["sumarija"]),
            int(record.get("rb_stavke") or 1),
            record.get("mjesto_prodaje"),
            record.get("stovariste"),
            record.get("gj"),
            record.get("odjel"),
            record.get("odsjek"),
            record.get("vrsta_drva"),
            record.get("kds"),
            record.get("kolicina_m3"),
            record.get("pocetna_eur"),
            record.get("pocetna_eur_m3"),
            record.get("posto_iznad_pocetne"),
            record.get("izlicitirano_eur"),
            record.get("izlicitirano_eur_m3"),
            record.get("kupac_naziv"),
            record.get("kupac_oib"),
            record.get("franko_sumska_cesta_ukupno"),
            record.get("napomena"),
            int(record.get("odustao") or 0),
        ),
    )


def insert_grupa_neprodana(conn: sqlite3.Connection, nadmetanje_id: int, record: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO grupe_neprodane (
            nadmetanje_id, rb_grupa, sumarija, rb_stavke, mjesto_prodaje, stovariste, gj, odjel, odsjek,
            vrsta_drva, kds, kolicina_m3, pocetna_eur, pocetna_eur_m3, razlog, napomena
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(nadmetanje_id),
            int(record["rb_grupa"]),
            str(record["sumarija"]),
            int(record.get("rb_stavke") or 1),
            record.get("mjesto_prodaje"),
            record.get("stovariste"),
            record.get("gj"),
            record.get("odjel"),
            record.get("odsjek"),
            record.get("vrsta_drva"),
            record.get("kds"),
            record.get("kolicina_m3"),
            record.get("pocetna_eur"),
            record.get("pocetna_eur_m3"),
            record.get("razlog"),
            record.get("napomena"),
        ),
    )


def list_prodane_grupe(conn: sqlite3.Connection, godina: int, *, include_odustale: bool = False) -> list[dict[str, Any]]:
    q = """
        SELECT n.godina, n.broj_nadmetanja, g.*, ir.vrijednost_ps AS vrijednost_ps_izracun, ir.status AS izracun_status,
               ir.razlog AS izracun_razlog, ir.razlozi_json AS izracun_razlozi_json
        FROM grupe_prodane g
        JOIN nadmetanja n ON n.id = g.nadmetanje_id
        LEFT JOIN izracun_rezultat ir ON ir.grupa_id = g.id
        WHERE n.godina = ?
    """
    if not include_odustale:
        q += " AND COALESCE(g.odustao, 0) = 0"
    q += " ORDER BY CAST(n.broj_nadmetanja AS INTEGER), g.rb_grupa, g.sumarija, g.rb_stavke"
    cur = conn.execute(q, (int(godina),))
    rows = [dict(row) for row in cur.fetchall()]
    for row in rows:
        row["izracun_razlozi"] = parse_izracun_razlozi(row.get("izracun_razlozi_json"))
    return rows


def list_odustale_grupe(
    conn: sqlite3.Connection,
    godina: int,
    sumarija: str | None = None,
) -> list[dict[str, Any]]:
    q = """
        SELECT n.godina, n.broj_nadmetanja, g.*
        FROM grupe_prodane g
        JOIN nadmetanja n ON n.id = g.nadmetanje_id
        WHERE n.godina = ? AND COALESCE(g.odustao, 0) = 1
    """
    params: list[Any] = [int(godina)]
    if sumarija:
        q += " AND g.sumarija = ?"
        params.append(sumarija)
    q += " ORDER BY CAST(n.broj_nadmetanja AS INTEGER), g.rb_grupa, g.sumarija, g.rb_stavke"
    cur = conn.execute(q, params)
    return [dict(row) for row in cur.fetchall()]


def list_neprodane_grupe(conn: sqlite3.Connection, godina: int) -> list[dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT n.godina, n.broj_nadmetanja, g.*
        FROM grupe_neprodane g
        JOIN nadmetanja n ON n.id = g.nadmetanje_id
        WHERE n.godina = ?
        ORDER BY CAST(n.broj_nadmetanja AS INTEGER), g.rb_grupa, g.sumarija, g.rb_stavke
        """,
        (int(godina),),
    )
    return [dict(row) for row in cur.fetchall()]


def list_prodane_filtered(
    conn: sqlite3.Connection,
    godina: int,
    sumarija: str | None = None,
    kupac: str | None = None,
    *,
    include_odustale: bool = False,
) -> list[dict[str, Any]]:
    q = """
        SELECT n.godina, n.broj_nadmetanja, g.*,
               ir.vrijednost_ps AS vrijednost_ps_izracun,
               ir.status AS izracun_status,
               ir.razlog AS izracun_razlog,
               ir.razlozi_json AS izracun_razlozi_json,
               ir.rucna_vrijednost_ps AS rucna_vrijednost_ps_izracun,
               ir.cjenik_verzija_id AS izracun_cjenik_verzija_id,
               cv.naziv AS izracun_cjenik_naziv,
               cv.datum_primjene AS izracun_cjenik_datum_primjene
        FROM grupe_prodane g
        JOIN nadmetanja n ON n.id = g.nadmetanje_id
        LEFT JOIN izracun_rezultat ir ON ir.grupa_id = g.id
        LEFT JOIN cjenik_verzija cv ON cv.id = ir.cjenik_verzija_id
        WHERE n.godina = ?
    """
    params: list[Any] = [int(godina)]
    if not include_odustale:
        q += " AND COALESCE(g.odustao, 0) = 0"
    if sumarija:
        q += " AND g.sumarija = ?"
        params.append(sumarija)
    if kupac:
        q += " AND COALESCE(g.kupac_naziv, '') = ?"
        params.append(kupac)
    q += " ORDER BY CAST(n.broj_nadmetanja AS INTEGER), g.rb_grupa, g.sumarija, g.rb_stavke"
    cur = conn.execute(q, params)
    rows = [dict(row) for row in cur.fetchall()]
    for row in rows:
        row["izracun_razlozi"] = parse_izracun_razlozi(row.get("izracun_razlozi_json"))
    return rows


def list_neprodane_filtered(
    conn: sqlite3.Connection,
    godina: int,
    sumarija: str | None = None,
) -> list[dict[str, Any]]:
    q = """
        SELECT n.godina, n.broj_nadmetanja, g.*
        FROM grupe_neprodane g
        JOIN nadmetanja n ON n.id = g.nadmetanje_id
        WHERE n.godina = ?
    """
    params: list[Any] = [int(godina)]
    if sumarija:
        q += " AND g.sumarija = ?"
        params.append(sumarija)
    q += " ORDER BY CAST(n.broj_nadmetanja AS INTEGER), g.rb_grupa, g.sumarija, g.rb_stavke"
    cur = conn.execute(q, params)
    return [dict(row) for row in cur.fetchall()]


def list_filter_options(conn: sqlite3.Connection, godina: int) -> dict[str, list[str]]:
    sumarije = conn.execute(
        """
        SELECT DISTINCT sumarija FROM (
            SELECT g.sumarija FROM grupe_prodane g JOIN nadmetanja n ON n.id=g.nadmetanje_id WHERE n.godina = ?
            UNION
            SELECT g.sumarija FROM grupe_neprodane g JOIN nadmetanja n ON n.id=g.nadmetanje_id WHERE n.godina = ?
        ) WHERE sumarija IS NOT NULL AND sumarija != '' ORDER BY sumarija
        """,
        (int(godina), int(godina)),
    ).fetchall()
    kupci = conn.execute(
        """
        SELECT DISTINCT g.kupac_naziv AS kupac
        FROM grupe_prodane g JOIN nadmetanja n ON n.id=g.nadmetanje_id
        WHERE n.godina = ? AND g.kupac_naziv IS NOT NULL AND g.kupac_naziv != ''
        ORDER BY kupac
        """,
        (int(godina),),
    ).fetchall()
    return {
        "sumarije": [r["sumarija"] for r in sumarije],
        "kupci": [r["kupac"] for r in kupci],
    }


def update_prodana_franko(conn: sqlite3.Connection, grupa_id: int, franko: float | None) -> None:
    conn.execute(
        "UPDATE grupe_prodane SET franko_sumska_cesta_ukupno = ? WHERE id = ?",
        (franko, int(grupa_id)),
    )
    conn.commit()


def set_odustajanje(conn: sqlite3.Connection, grupa_id: int, odustao: bool) -> None:
    conn.execute(
        "UPDATE grupe_prodane SET odustao = ? WHERE id = ?",
        (1 if odustao else 0, int(grupa_id)),
    )
    conn.commit()


def insert_cjenik_verzija(conn: sqlite3.Connection, record: dict[str, Any], *, commit: bool = False) -> int:
    cur = conn.execute(
        """
        INSERT INTO cjenik_verzija
            (status, naziv, datum_primjene, izvor, sha256, izvorni_naziv_datoteke,
             datoteka_putanja, broj_redaka, uvezeno_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(record["status"]),
            str(record["naziv"]),
            str(record["datum_primjene"]),
            str(record["izvor"]),
            str(record["sha256"]),
            str(record["izvorni_naziv_datoteke"]),
            str(record["datoteka_putanja"]),
            int(record["broj_redaka"]),
            str(record["uvezeno_at"]),
        ),
    )
    if commit:
        conn.commit()
    return int(cur.lastrowid)


def update_cjenik_verzija_putanja(
    conn: sqlite3.Connection, verzija_id: int, putanja: str, *, commit: bool = False
) -> None:
    conn.execute(
        "UPDATE cjenik_verzija SET datoteka_putanja = ? WHERE id = ?",
        (str(putanja), int(verzija_id)),
    )
    if commit:
        conn.commit()


def insert_cjenik_stavka(
    conn: sqlite3.Connection, verzija_id: int, record: dict[str, Any], *, commit: bool = False
) -> None:
    conn.execute(
        """
        INSERT INTO cjenik_stavka
            (verzija_id, sifra, vrsta, sortiment, razred, cijena, redni_broj)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(verzija_id),
            str(record["sifra"]),
            record.get("vrsta"),
            record.get("sortiment"),
            record.get("razred"),
            float(record["cijena"]),
            int(record["redni_broj"]),
        ),
    )
    if commit:
        conn.commit()


def list_cjenik_verzije(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT v.id, v.status, v.naziv, v.datum_primjene, v.izvor, v.sha256, v.izvorni_naziv_datoteke,
               v.datoteka_putanja, v.broj_redaka, v.uvezeno_at, v.pdf_izvorni_naziv_datoteke, v.pdf_sha256,
               v.pdf_putanja, v.pdf_uvezeno_at, v.validirano_at, v.aktivirano_at,
               (SELECT COUNT(*) FROM cjenik_validacija_rezultat r WHERE r.verzija_id=v.id) AS validacija_ukupno,
               (SELECT SUM(CASE WHEN r.prolaz=1 THEN 1 ELSE 0 END) FROM cjenik_validacija_rezultat r WHERE r.verzija_id=v.id) AS validacija_prolaz
        FROM cjenik_verzija v
        ORDER BY v.id DESC
        """
    )
    return [dict(row) for row in cur.fetchall()]


def get_cjenik_verzija(conn: sqlite3.Connection, verzija_id: int) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM cjenik_verzija WHERE id = ?", (int(verzija_id),)).fetchone()
    return dict(row) if row else None


def list_cjenik_verzije_po_datumu(conn: sqlite3.Connection, datum_primjene: str) -> list[dict[str, Any]]:
    cur = conn.execute(
        "SELECT id, status, naziv, datum_primjene FROM cjenik_verzija WHERE datum_primjene = ? ORDER BY id",
        (str(datum_primjene),),
    )
    return [dict(row) for row in cur.fetchall()]


def list_cjenik_stavke(
    conn: sqlite3.Connection, verzija_id: int, *, limit: int | None = None
) -> list[dict[str, Any]]:
    q = """
        SELECT sifra, vrsta, sortiment, razred, cijena, redni_broj
        FROM cjenik_stavka
        WHERE verzija_id = ?
        ORDER BY redni_broj
    """
    params: list[Any] = [int(verzija_id)]
    if limit is not None:
        q += " LIMIT ?"
        params.append(int(limit))
    cur = conn.execute(q, params)
    return [dict(row) for row in cur.fetchall()]


def update_cjenik_verzija_status(
    conn: sqlite3.Connection, verzija_id: int, status: str, *, commit: bool = False
) -> None:
    conn.execute(
        "UPDATE cjenik_verzija SET status = ? WHERE id = ?",
        (str(status), int(verzija_id)),
    )
    if commit:
        conn.commit()


def update_cjenik_verzija_pdf(
    conn: sqlite3.Connection,
    verzija_id: int,
    *,
    pdf_izvorni_naziv_datoteke: str,
    pdf_sha256: str,
    pdf_putanja: str,
    pdf_uvezeno_at: str,
    validirano_at: str | None,
    commit: bool = False,
) -> None:
    conn.execute(
        """
        UPDATE cjenik_verzija
        SET pdf_izvorni_naziv_datoteke = ?, pdf_sha256 = ?, pdf_putanja = ?, pdf_uvezeno_at = ?, validirano_at = ?
        WHERE id = ?
        """,
        (
            str(pdf_izvorni_naziv_datoteke),
            str(pdf_sha256),
            str(pdf_putanja),
            str(pdf_uvezeno_at),
            validirano_at,
            int(verzija_id),
        ),
    )
    if commit:
        conn.commit()


def insert_cjenik_validacija_rezultat(
    conn: sqlite3.Connection, verzija_id: int, record: dict[str, Any], *, commit: bool = False
) -> None:
    conn.execute(
        """
        INSERT INTO cjenik_validacija_rezultat
            (verzija_id, sifra, vrsta, sortiment, razred, cijena_dbf, cijena_pdf, prolaz, poruka, provjereno_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(verzija_id),
            str(record["sifra"]),
            record.get("vrsta"),
            record.get("sortiment"),
            record.get("razred"),
            None if record.get("cijena_dbf") is None else float(record["cijena_dbf"]),
            None if record.get("cijena_pdf") is None else float(record["cijena_pdf"]),
            1 if record.get("prolaz") else 0,
            record.get("poruka"),
            str(record["provjereno_at"]),
        ),
    )
    if commit:
        conn.commit()


def delete_cjenik_validacija_rezultati(
    conn: sqlite3.Connection, verzija_id: int, *, commit: bool = False
) -> None:
    conn.execute("DELETE FROM cjenik_validacija_rezultat WHERE verzija_id = ?", (int(verzija_id),))
    if commit:
        conn.commit()


def list_cjenik_validacija_rezultati(conn: sqlite3.Connection, verzija_id: int) -> list[dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT sifra, vrsta, sortiment, razred, cijena_dbf, cijena_pdf, prolaz, poruka, provjereno_at
        FROM cjenik_validacija_rezultat
        WHERE verzija_id = ?
        ORDER BY id
        """,
        (int(verzija_id),),
    )
    return [dict(row) for row in cur.fetchall()]

def get_aktivna_za_datum(conn: sqlite3.Connection, datum_primjene: str) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT * FROM cjenik_verzija
        WHERE status = 'aktivna' AND datum_primjene = ?
        ORDER BY id DESC LIMIT 1
        """,
        (str(datum_primjene),),
    ).fetchone()
    return dict(row) if row else None


def insert_cjenik_aktivacija(
    conn: sqlite3.Connection,
    *,
    verzija_id: int,
    aktivirano_at: str,
    prethodna_verzija_id: int | None,
    commit: bool = False,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO cjenik_aktivacija (verzija_id, aktivirano_at, prethodna_verzija_id)
        VALUES (?, ?, ?)
        """,
        (int(verzija_id), str(aktivirano_at), prethodna_verzija_id),
    )
    if commit:
        conn.commit()
    return int(cur.lastrowid)


def list_cjenik_aktivacije(conn: sqlite3.Connection, verzija_id: int) -> list[dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT id, verzija_id, aktivirano_at, prethodna_verzija_id
        FROM cjenik_aktivacija
        WHERE verzija_id = ?
        ORDER BY id DESC
        """,
        (int(verzija_id),),
    )
    return [dict(row) for row in cur.fetchall()]

def upsert_izracun_rezultat(conn: sqlite3.Connection, record: dict[str, Any], *, commit: bool = False) -> int:
    conn.execute(
        """
        INSERT INTO izracun_rezultat (
            grupa_id, cjenik_verzija_id, status, razlog, vrijednost_ps, izracunato_at,
            rucna_vrijednost_ps, automatska_vrijednost_ps, automatski_status, automatski_razlog,
            razlozi_json, zastarjelo, zastarjelo_razlog, rucno_potvrdio, rucno_potvrdeno_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(grupa_id) DO UPDATE SET
            cjenik_verzija_id=excluded.cjenik_verzija_id,
            status=excluded.status,
            razlog=excluded.razlog,
            vrijednost_ps=excluded.vrijednost_ps,
            izracunato_at=excluded.izracunato_at,
            rucna_vrijednost_ps=excluded.rucna_vrijednost_ps,
            automatska_vrijednost_ps=excluded.automatska_vrijednost_ps,
            automatski_status=excluded.automatski_status,
            automatski_razlog=excluded.automatski_razlog,
            razlozi_json=excluded.razlozi_json,
            zastarjelo=excluded.zastarjelo,
            zastarjelo_razlog=excluded.zastarjelo_razlog,
            rucno_potvrdio=excluded.rucno_potvrdio,
            rucno_potvrdeno_at=excluded.rucno_potvrdeno_at
        """,
        (
            int(record["grupa_id"]),
            record.get("cjenik_verzija_id"),
            str(record["status"]),
            record.get("razlog"),
            record.get("vrijednost_ps"),
            str(record["izracunato_at"]),
            record.get("rucna_vrijednost_ps"),
            record.get("automatska_vrijednost_ps"),
            record.get("automatski_status"),
            record.get("automatski_razlog"),
            _serialize_izracun_razlozi(record.get("razlozi")),
            int(bool(record.get("zastarjelo", False))),
            record.get("zastarjelo_razlog"),
            record.get("rucno_potvrdio"),
            record.get("rucno_potvrdeno_at"),
        ),
    )
    row = conn.execute("SELECT id FROM izracun_rezultat WHERE grupa_id = ?", (int(record["grupa_id"]),)).fetchone()
    if commit:
        conn.commit()
    return int(row["id"])


def replace_izracun_stavke(conn: sqlite3.Connection, rezultat_id: int, rows: list[dict[str, Any]], *, commit: bool = False) -> None:
    conn.execute("DELETE FROM izracun_stavka WHERE rezultat_id = ?", (int(rezultat_id),))
    for r in rows:
        conn.execute(
            """
            INSERT INTO izracun_stavka
                (rezultat_id, rb, vrsta_drva, kds, razred, kolicina_m3, cijena_ps, vrijednost, status, razlog, cjenik_stavka_sifra)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(rezultat_id),
                int(r["rb"]),
                r.get("vrsta_drva"),
                r.get("kds"),
                r.get("razred"),
                r.get("kolicina_m3"),
                r.get("cijena_ps"),
                r.get("vrijednost"),
                str(r["status"]),
                r.get("razlog"),
                r.get("cjenik_stavka_sifra"),
            ),
        )
    if commit:
        conn.commit()


def get_izracun_za_grupu(conn: sqlite3.Connection, grupa_id: int) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT ir.*, cv.naziv AS cjenik_naziv, cv.datum_primjene AS cjenik_datum_primjene
        FROM izracun_rezultat ir
        LEFT JOIN cjenik_verzija cv ON cv.id = ir.cjenik_verzija_id
        WHERE ir.grupa_id = ?
        """,
        (int(grupa_id),),
    ).fetchone()
    if not row:
        return None
    result = dict(row)
    result["razlozi"] = parse_izracun_razlozi(result.get("razlozi_json"))
    stavke = conn.execute(
        """
        SELECT rb, vrsta_drva, kds, razred, kolicina_m3, cijena_ps, vrijednost, status, razlog, cjenik_stavka_sifra
        FROM izracun_stavka WHERE rezultat_id = ? ORDER BY rb
        """,
        (int(result["id"]),),
    ).fetchall()
    result["stavke"] = [dict(s) for s in stavke]
    return result


def list_grupe_za_izracun(conn: sqlite3.Connection, godina: int) -> list[dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT g.id, g.vrsta_drva, g.kds, g.kolicina_m3, n.datum_nadmetanja, n.godina
        FROM grupe_prodane g
        JOIN nadmetanja n ON n.id = g.nadmetanje_id
        WHERE n.godina = ? AND COALESCE(g.odustao,0)=0
        ORDER BY g.id
        """,
        (int(godina),),
    )
    return [dict(r) for r in cur.fetchall()]


def list_prodane_grupe_za_nadmetanje(conn: sqlite3.Connection, nadmetanje_id: int) -> list[dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT g.*, n.godina, n.broj_nadmetanja, n.datum_nadmetanja
        FROM grupe_prodane g
        JOIN nadmetanja n ON n.id = g.nadmetanje_id
        WHERE g.nadmetanje_id = ? AND COALESCE(g.odustao,0)=0
        ORDER BY g.rb_grupa, g.sumarija, g.rb_stavke
        """,
        (int(nadmetanje_id),),
    )
    return [dict(r) for r in cur.fetchall()]


def get_paket(conn: sqlite3.Connection, paket_id: int) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM paketi WHERE id=?", (int(paket_id),)).fetchone()
    return dict(row) if row else None


def upsert_paket_grupa_veza(conn: sqlite3.Connection, record: dict[str, Any], *, commit: bool = False) -> int:
    conn.execute(
        """
        INSERT INTO paket_grupa_veza (paket_id, grupa_id, status, izvor, razlog, potvrdio, potvrdeno_at, kreirano_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(paket_id, grupa_id) DO UPDATE SET
            status=excluded.status,
            izvor=excluded.izvor,
            razlog=excluded.razlog,
            potvrdio=excluded.potvrdio,
            potvrdeno_at=excluded.potvrdeno_at
        """,
        (
            int(record["paket_id"]),
            int(record["grupa_id"]),
            str(record["status"]),
            str(record.get("izvor") or "sustav"),
            record.get("razlog"),
            record.get("potvrdio"),
            record.get("potvrdeno_at"),
            str(record.get("kreirano_at") or __import__("datetime").datetime.now().isoformat(timespec="seconds")),
        ),
    )
    row = conn.execute(
        "SELECT id FROM paket_grupa_veza WHERE paket_id=? AND grupa_id=?",
        (int(record["paket_id"]), int(record["grupa_id"])),
    ).fetchone()
    if commit:
        conn.commit()
    return int(row["id"])


def list_paket_grupa_veze(conn: sqlite3.Connection, nadmetanje_id: int) -> list[dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT v.*, p.naziv AS paket_naziv, p.izvor AS paket_izvor, p.lokalna_putanja AS paket_putanja,
               g.rb_grupa, g.sumarija, g.vrsta_drva, g.kolicina_m3, g.kupac_naziv
        FROM paket_grupa_veza v
        JOIN paketi p ON p.id = v.paket_id
        JOIN grupe_prodane g ON g.id = v.grupa_id
        WHERE p.nadmetanje_id = ?
        ORDER BY v.status DESC, p.naziv, g.rb_grupa, v.id DESC
        """,
        (int(nadmetanje_id),),
    )
    return [dict(r) for r in cur.fetchall()]


def insert_paket_grupa_veza_dogadaj(
    conn: sqlite3.Connection,
    *,
    veza_id: int,
    status: str,
    izvor: str,
    razlog: str | None,
    potvrdio: str | None,
    dogodilo_at: str,
    commit: bool = False,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO paket_grupa_veza_dogadaj
            (veza_id,status,izvor,razlog,potvrdio,dogodilo_at)
        VALUES (?,?,?,?,?,?)
        """,
        (int(veza_id), str(status), str(izvor), razlog, potvrdio, str(dogodilo_at)),
    )
    if commit:
        conn.commit()
    return int(cur.lastrowid)


def list_paket_grupa_veza_dogadaji(
    conn: sqlite3.Connection,
    veza_id: int,
) -> list[dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT status,izvor,razlog,potvrdio,dogodilo_at
        FROM paket_grupa_veza_dogadaj
        WHERE veza_id=?
        ORDER BY id
        """,
        (int(veza_id),),
    )
    return [dict(row) for row in cur.fetchall()]


def get_potvrdena_veza_za_paket(conn: sqlite3.Connection, paket_id: int) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM paket_grupa_veza WHERE paket_id=? AND status='potvrdjeno'", (int(paket_id),)).fetchone()
    return dict(row) if row else None


def get_potvrdena_veza_za_grupu(conn: sqlite3.Connection, grupa_id: int) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM paket_grupa_veza WHERE grupa_id=? AND status='potvrdjeno'", (int(grupa_id),)).fetchone()
    return dict(row) if row else None


def list_potvrdene_veze_za_nadmetanje(conn: sqlite3.Connection, nadmetanje_id: int) -> list[dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT v.*, p.naziv AS paket_naziv, p.izvor AS paket_izvor
        FROM paket_grupa_veza v
        JOIN paketi p ON p.id = v.paket_id
        WHERE p.nadmetanje_id = ? AND v.status='potvrdjeno'
        ORDER BY v.id
        """,
        (int(nadmetanje_id),),
    )
    return [dict(r) for r in cur.fetchall()]


def delete_paket_grupa_veza(conn: sqlite3.Connection, veza_id: int, *, commit: bool = False) -> None:
    conn.execute("DELETE FROM paket_grupa_veza WHERE id=?", (int(veza_id),))
    if commit:
        conn.commit()


def update_paket_grupa_veza_status(
    conn: sqlite3.Connection,
    veza_id: int,
    *,
    status: str,
    razlog: str | None = None,
    potvrdio: str | None = None,
    potvrdeno_at: str | None = None,
    commit: bool = False,
) -> None:
    conn.execute(
        """
        UPDATE paket_grupa_veza
        SET status=?, razlog=COALESCE(?, razlog), potvrdio=COALESCE(?, potvrdio), potvrdeno_at=?
        WHERE id=?
        """,
        (str(status), razlog, potvrdio, potvrdeno_at, int(veza_id)),
    )
    if commit:
        conn.commit()


def replace_paket_stavke(conn: sqlite3.Connection, paket_id: int, rows: list[dict[str, Any]], *, commit: bool = False) -> None:
    conn.execute("DELETE FROM paket_stavka WHERE paket_id=?", (int(paket_id),))
    for r in rows:
        conn.execute(
            """
            INSERT INTO paket_stavka
                (paket_id, rb, redni_broj, vrsta_drva, sortiment, razred, kolicina_m3, jedinica, izvorni_tekst, napomena)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(paket_id),
                r.get("rb"),
                int(r.get("redni_broj") or 0),
                r.get("vrsta_drva"),
                r.get("sortiment"),
                r.get("razred"),
                r.get("kolicina_m3"),
                r.get("jedinica"),
                r.get("izvorni_tekst"),
                r.get("napomena"),
            ),
        )
    if commit:
        conn.commit()


def list_paket_stavke(conn: sqlite3.Connection, paket_id: int) -> list[dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT id, rb, redni_broj, vrsta_drva, sortiment, razred, kolicina_m3, jedinica, izvorni_tekst, napomena
        FROM paket_stavka WHERE paket_id=? ORDER BY redni_broj, id
        """,
        (int(paket_id),),
    )
    return [dict(r) for r in cur.fetchall()]


def delete_paket_stavke(conn: sqlite3.Connection, paket_id: int, *, commit: bool = False) -> None:
    conn.execute("DELETE FROM paket_stavka WHERE paket_id=?", (int(paket_id),))
    if commit:
        conn.commit()


def list_backfill_grupe_u_opsegu(
    conn: sqlite3.Connection, godina: int, nadmetanje_id: int | None = None
) -> list[dict[str, Any]]:
    """Prodane Grupe u opsegu backfilla (ukljucujuci odustale, koje se preskacu)."""
    sql = """
        SELECT g.id, g.nadmetanje_id, g.vrsta_drva, g.kds, g.kolicina_m3,
               g.odustao, g.franko_sumska_cesta_ukupno,
               n.godina, n.broj_nadmetanja, n.datum_nadmetanja
        FROM grupe_prodane g
        JOIN nadmetanja n ON n.id = g.nadmetanje_id
        WHERE n.godina = ?
    """
    params: list[Any] = [int(godina)]
    if nadmetanje_id is not None:
        sql += " AND g.nadmetanje_id = ?"
        params.append(int(nadmetanje_id))
    sql += " ORDER BY CAST(n.broj_nadmetanja AS INTEGER), g.rb_grupa, g.sumarija, g.rb_stavke, g.id"
    return [dict(row) for row in conn.execute(sql, tuple(params)).fetchall()]


def broj_neprodanih_grupa(
    conn: sqlite3.Connection, godina: int, nadmetanje_id: int | None = None
) -> int:
    sql = """
        SELECT COUNT(*) FROM grupe_neprodane gn
        JOIN nadmetanja n ON n.id = gn.nadmetanje_id
        WHERE n.godina = ?
    """
    params: list[Any] = [int(godina)]
    if nadmetanje_id is not None:
        sql += " AND gn.nadmetanje_id = ?"
        params.append(int(nadmetanje_id))
    return int(conn.execute(sql, tuple(params)).fetchone()[0])


def insert_backfill_run(conn: sqlite3.Connection, record: dict[str, Any], *, commit: bool = False) -> int:
    cur = conn.execute(
        """
        INSERT INTO backfill_run (
            godina, opseg, nadmetanje_id, parametri_json, status, prekid_zatrazen,
            prekid_razlog, zapoceto_at, zavrseno_at, ukupno_grupa, obradeno_grupa,
            izracunato, rucno, nije_izracunato, preskoceno, broj_gresaka,
            ukupni_iznos, trajanje_sekundi
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(record["godina"]),
            str(record["opseg"]),
            record.get("nadmetanje_id"),
            record.get("parametri_json"),
            str(record.get("status", "u_toku")),
            int(record.get("prekid_zatrazen", 0)),
            record.get("prekid_razlog"),
            str(record["zapoceto_at"]),
            record.get("zavrseno_at"),
            int(record.get("ukupno_grupa", 0)),
            int(record.get("obradeno_grupa", 0)),
            int(record.get("izracunato", 0)),
            int(record.get("rucno", 0)),
            int(record.get("nije_izracunato", 0)),
            int(record.get("preskoceno", 0)),
            int(record.get("broj_gresaka", 0)),
            float(record.get("ukupni_iznos", 0) or 0),
            record.get("trajanje_sekundi"),
        ),
    )
    if commit:
        conn.commit()
    return int(cur.lastrowid)


def update_backfill_run(
    conn: sqlite3.Connection, run_id: int, updates: dict[str, Any], *, commit: bool = False
) -> None:
    dopusteno = {
        "status", "prekid_zatrazen", "prekid_razlog", "zavrseno_at",
        "obradeno_grupa", "izracunato", "rucno", "nije_izracunato", "preskoceno",
        "broj_gresaka", "ukupni_iznos", "trajanje_sekundi",
    }
    stavke = {k: v for k, v in updates.items() if k in dopusteno}
    if not stavke:
        return
    sql = ", ".join(f"{k}=?" for k in stavke)
    conn.execute(
        f"UPDATE backfill_run SET {sql} WHERE id=?",
        (*stavke.values(), int(run_id)),
    )
    if commit:
        conn.commit()


def get_backfill_run(conn: sqlite3.Connection, run_id: int) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM backfill_run WHERE id=?", (int(run_id),)).fetchone()
    return dict(row) if row else None


def list_backfill_runs(conn: sqlite3.Connection, godina: int | None = None) -> list[dict[str, Any]]:
    if godina is None:
        rows = conn.execute("SELECT * FROM backfill_run ORDER BY id DESC").fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM backfill_run WHERE godina=? ORDER BY id DESC", (int(godina),)
        ).fetchall()
    return [dict(row) for row in rows]


def insert_backfill_run_grupa(
    conn: sqlite3.Connection, record: dict[str, Any], *, commit: bool = False
) -> None:
    conn.execute(
        """
        INSERT OR IGNORE INTO backfill_run_grupa (
            run_id, grupa_id, status, razlog, vrijednost_ps, dogodilo_at, detalji_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(record["run_id"]),
            int(record["grupa_id"]),
            str(record["status"]),
            record.get("razlog"),
            record.get("vrijednost_ps"),
            str(record["dogodilo_at"]),
            record.get("detalji_json"),
        ),
    )
    if commit:
        conn.commit()


def get_backfill_run_grupa(
    conn: sqlite3.Connection, run_id: int, grupa_id: int
) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM backfill_run_grupa WHERE run_id=? AND grupa_id=?",
        (int(run_id), int(grupa_id)),
    ).fetchone()
    return dict(row) if row else None


def update_backfill_run_grupa(
    conn: sqlite3.Connection,
    run_id: int,
    grupa_id: int,
    updates: dict[str, Any],
    *,
    commit: bool = False,
) -> None:
    dopusteno = {"status", "razlog", "vrijednost_ps", "dogodilo_at", "detalji_json"}
    stavke = {k: v for k, v in updates.items() if k in dopusteno}
    if not stavke:
        return
    sql = ", ".join(f"{k}=?" for k in stavke)
    conn.execute(
        f"UPDATE backfill_run_grupa SET {sql} WHERE run_id=? AND grupa_id=?",
        (*stavke.values(), int(run_id), int(grupa_id)),
    )
    if commit:
        conn.commit()


def list_backfill_run_grupe(conn: sqlite3.Connection, run_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT bg.*, g.rb_grupa, g.sumarija, g.rb_stavke, n.broj_nadmetanja
        FROM backfill_run_grupa bg
        JOIN grupe_prodane g ON g.id = bg.grupa_id
        JOIN nadmetanja n ON n.id = g.nadmetanje_id
        WHERE bg.run_id=?
        ORDER BY CAST(n.broj_nadmetanja AS INTEGER), g.rb_grupa, g.sumarija, g.rb_stavke, bg.id
        """,
        (int(run_id),),
    ).fetchall()
    return [dict(row) for row in rows]


def get_regresija_baseline(
    conn: sqlite3.Connection, godina: int
) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM regresija_baseline WHERE godina=?", (int(godina),)
    ).fetchone()
    return dict(row) if row else None


def save_regresija_baseline(
    conn: sqlite3.Connection, record: dict[str, Any], *, commit: bool = True
) -> None:
    conn.execute(
        """
        INSERT INTO regresija_baseline (
            godina, datoteka_naziv, datoteka_putanja, sha256, ukupni_iznos,
            broj_grupa, ucitano_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(godina) DO UPDATE SET
            datoteka_naziv=excluded.datoteka_naziv,
            datoteka_putanja=excluded.datoteka_putanja,
            sha256=excluded.sha256,
            ukupni_iznos=excluded.ukupni_iznos,
            broj_grupa=excluded.broj_grupa,
            ucitano_at=excluded.ucitano_at
        """,
        (
            int(record["godina"]),
            str(record["datoteka_naziv"]),
            str(record["datoteka_putanja"]),
            str(record["sha256"]),
            float(record["ukupni_iznos"]),
            int(record["broj_grupa"]),
            str(record["ucitano_at"]),
        ),
    )
    if commit:
        conn.commit()
