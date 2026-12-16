from __future__ import annotations

import sqlite3
from typing import Any, Optional

from app.domain.models import validate_status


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
            status = ?, pdf_objava_putanja = ?, pdf_zapisnik_putanja = ?, napomena = ?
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
            int(nadmetanje_id),
        ),
    )
    if commit:
        conn.commit()


def list_nadmetanja_log(conn: sqlite3.Connection, godina: Optional[int] = None) -> list[dict[str, Any]]:
    if godina is None:
        cur = conn.execute(
            """
            SELECT id, godina, broj_nadmetanja, datum_nadmetanja, datum_provjere, status,
                   pdf_objava_putanja, pdf_zapisnik_putanja, napomena
            FROM nadmetanja
            ORDER BY godina DESC, datum_provjere DESC, id DESC
            """
        )
    else:
        cur = conn.execute(
            """
            SELECT id, godina, broj_nadmetanja, datum_nadmetanja, datum_provjere, status,
                   pdf_objava_putanja, pdf_zapisnik_putanja, napomena
            FROM nadmetanja
            WHERE godina = ?
            ORDER BY datum_provjere DESC, id DESC
            """,
            (int(godina),),
        )
    return [dict(row) for row in cur.fetchall()]


def get_nadmetanje_by_key(conn: sqlite3.Connection, godina: int, broj_nadmetanja: str) -> Optional[dict[str, Any]]:
    cur = conn.execute(
        "SELECT * FROM nadmetanja WHERE godina = ? AND broj_nadmetanja = ?",
        (int(godina), str(broj_nadmetanja)),
    )
    row = cur.fetchone()
    return dict(row) if row else None


def delete_parsed_records(conn: sqlite3.Connection, nadmetanje_id: int, *, commit: bool = False) -> None:
    conn.execute("DELETE FROM grupe_prodane WHERE nadmetanje_id = ?", (int(nadmetanje_id),))
    conn.execute("DELETE FROM grupe_neprodane WHERE nadmetanje_id = ?", (int(nadmetanje_id),))
    if commit:
        conn.commit()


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
        SELECT n.godina, n.broj_nadmetanja, g.*
        FROM grupe_prodane g
        JOIN nadmetanja n ON n.id = g.nadmetanje_id
        WHERE n.godina = ?
    """
    if not include_odustale:
        q += " AND COALESCE(g.odustao, 0) = 0"
    q += " ORDER BY CAST(n.broj_nadmetanja AS INTEGER), g.rb_grupa, g.sumarija, g.rb_stavke"
    cur = conn.execute(q, (int(godina),))
    return [dict(row) for row in cur.fetchall()]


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
        SELECT n.godina, n.broj_nadmetanja, g.*
        FROM grupe_prodane g
        JOIN nadmetanja n ON n.id = g.nadmetanje_id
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
    return [dict(row) for row in cur.fetchall()]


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
        SELECT id, status, naziv, datum_primjene, izvor, sha256, izvorni_naziv_datoteke,
               datoteka_putanja, broj_redaka, uvezeno_at, pdf_izvorni_naziv_datoteke, pdf_sha256,
               pdf_putanja, pdf_uvezeno_at, validirano_at
        FROM cjenik_verzija
        ORDER BY id DESC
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
