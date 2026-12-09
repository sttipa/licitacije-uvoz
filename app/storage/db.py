from __future__ import annotations

import sqlite3
from pathlib import Path

DEFAULT_DATA_DIR = Path("data")
DEFAULT_DB_NAME = "licitacije.db"

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS nadmetanja (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    godina INTEGER NOT NULL,
    broj_nadmetanja TEXT NOT NULL,
    datum_nadmetanja TEXT,
    datum_provjere TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('uvezeno','nema_ogulin_podataka','greska','preskoceno')),
    pdf_objava_putanja TEXT,
    pdf_zapisnik_putanja TEXT,
    napomena TEXT,
    UNIQUE (godina, broj_nadmetanja)
);

CREATE TABLE IF NOT EXISTS dokumenti (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nadmetanje_id INTEGER NOT NULL REFERENCES nadmetanja(id) ON DELETE CASCADE,
    tip TEXT NOT NULL CHECK (tip IN ('objava','zapisnik')),
    lokalna_putanja TEXT NOT NULL,
    izvor_url TEXT,
    preuzeto_at TEXT
);

CREATE TABLE IF NOT EXISTS ponuditelji (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    oib TEXT NOT NULL UNIQUE,
    naziv TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS grupe_prodane (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nadmetanje_id INTEGER NOT NULL REFERENCES nadmetanja(id) ON DELETE CASCADE,
    rb_grupa INTEGER NOT NULL,
    sumarija TEXT NOT NULL,
    mjesto_prodaje TEXT,
    stovariste TEXT,
    gj TEXT,
    odjel TEXT,
    odsjek TEXT,
    vrsta_drva TEXT,
    kds TEXT,
    kolicina_m3 REAL,
    pocetna_eur REAL,
    pocetna_eur_m3 REAL,
    posto_iznad_pocetne REAL,
    izlicitirano_eur REAL,
    izlicitirano_eur_m3 REAL,
    kupac_naziv TEXT,
    kupac_oib TEXT,
    franko_sumska_cesta_ukupno REAL,
    napomena TEXT,
    UNIQUE (nadmetanje_id, rb_grupa, sumarija)
);

CREATE TABLE IF NOT EXISTS grupe_neprodane (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nadmetanje_id INTEGER NOT NULL REFERENCES nadmetanja(id) ON DELETE CASCADE,
    rb_grupa INTEGER NOT NULL,
    sumarija TEXT NOT NULL,
    mjesto_prodaje TEXT,
    stovariste TEXT,
    gj TEXT,
    odjel TEXT,
    odsjek TEXT,
    vrsta_drva TEXT,
    kds TEXT,
    kolicina_m3 REAL,
    pocetna_eur REAL,
    pocetna_eur_m3 REAL,
    razlog TEXT,
    napomena TEXT,
    UNIQUE (nadmetanje_id, rb_grupa, sumarija)
);

CREATE INDEX IF NOT EXISTS idx_nadmetanja_godina ON nadmetanja(godina);
CREATE INDEX IF NOT EXISTS idx_grupe_prodane_nadmetanje ON grupe_prodane(nadmetanje_id);
CREATE INDEX IF NOT EXISTS idx_grupe_neprodane_nadmetanje ON grupe_neprodane(nadmetanje_id);
"""


def resolve_db_path(data_dir: str | Path | None = None, db_name: str = DEFAULT_DB_NAME) -> Path:
    base = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
    base.mkdir(parents=True, exist_ok=True)
    return base / db_name


def get_connection(db_path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(data_dir: str | Path | None = None, db_name: str = DEFAULT_DB_NAME) -> Path:
    db_path = resolve_db_path(data_dir, db_name)
    conn = get_connection(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        conn.commit()
    finally:
        conn.close()
    return db_path
