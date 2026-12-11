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


def get_manual_fields_map(conn: sqlite3.Connection, nadmetanje_id: int) -> dict[tuple[int, str], dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT rb_grupa, sumarija, franko_sumska_cesta_ukupno, napomena
        FROM grupe_prodane
        WHERE nadmetanje_id = ?
        """,
        (int(nadmetanje_id),),
    )
    out: dict[tuple[int, str], dict[str, Any]] = {}
    for row in cur.fetchall():
        out[(int(row["rb_grupa"]), str(row["sumarija"]))] = {
            "franko_sumska_cesta_ukupno": row["franko_sumska_cesta_ukupno"],
            "napomena": row["napomena"],
        }
    return out


def get_manual_neprodane_map(conn: sqlite3.Connection, nadmetanje_id: int) -> dict[tuple[int, str], dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT rb_grupa, sumarija, napomena
        FROM grupe_neprodane
        WHERE nadmetanje_id = ?
        """,
        (int(nadmetanje_id),),
    )
    out: dict[tuple[int, str], dict[str, Any]] = {}
    for row in cur.fetchall():
        out[(int(row["rb_grupa"]), str(row["sumarija"]))] = {"napomena": row["napomena"]}
    return out


def insert_grupa_prodana(conn: sqlite3.Connection, nadmetanje_id: int, record: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO grupe_prodane (
            nadmetanje_id, rb_grupa, sumarija, mjesto_prodaje, stovariste, gj, odjel, odsjek,
            vrsta_drva, kds, kolicina_m3, pocetna_eur, pocetna_eur_m3, posto_iznad_pocetne,
            izlicitirano_eur, izlicitirano_eur_m3, kupac_naziv, kupac_oib,
            franko_sumska_cesta_ukupno, napomena
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(nadmetanje_id),
            int(record["rb_grupa"]),
            str(record["sumarija"]),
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
        ),
    )


def insert_grupa_neprodana(conn: sqlite3.Connection, nadmetanje_id: int, record: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO grupe_neprodane (
            nadmetanje_id, rb_grupa, sumarija, mjesto_prodaje, stovariste, gj, odjel, odsjek,
            vrsta_drva, kds, kolicina_m3, pocetna_eur, pocetna_eur_m3, razlog, napomena
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(nadmetanje_id),
            int(record["rb_grupa"]),
            str(record["sumarija"]),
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


def list_prodane_grupe(conn: sqlite3.Connection, godina: int) -> list[dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT n.godina, n.broj_nadmetanja, g.*
        FROM grupe_prodane g
        JOIN nadmetanja n ON n.id = g.nadmetanje_id
        WHERE n.godina = ?
        ORDER BY CAST(n.broj_nadmetanja AS INTEGER), g.rb_grupa, g.sumarija
        """,
        (int(godina),),
    )
    return [dict(row) for row in cur.fetchall()]


def list_neprodane_grupe(conn: sqlite3.Connection, godina: int) -> list[dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT n.godina, n.broj_nadmetanja, g.*
        FROM grupe_neprodane g
        JOIN nadmetanja n ON n.id = g.nadmetanje_id
        WHERE n.godina = ?
        ORDER BY CAST(n.broj_nadmetanja AS INTEGER), g.rb_grupa, g.sumarija
        """,
        (int(godina),),
    )
    return [dict(row) for row in cur.fetchall()]
