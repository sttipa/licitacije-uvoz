from __future__ import annotations

import json
import sqlite3
from pathlib import Path

DEFAULT_DATA_DIR = Path("data")
DEFAULT_DB_NAME = "licitacije.db"

CREATE_GRUPE_PRODANE = """
CREATE TABLE IF NOT EXISTS grupe_prodane (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nadmetanje_id INTEGER NOT NULL REFERENCES nadmetanja(id) ON DELETE CASCADE,
    rb_grupa INTEGER NOT NULL,
    sumarija TEXT NOT NULL,
    rb_stavke INTEGER NOT NULL DEFAULT 1,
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
    odustao INTEGER NOT NULL DEFAULT 0,
    UNIQUE (nadmetanje_id, rb_grupa, sumarija, rb_stavke)
);
"""

CREATE_GRUPE_NEPRODANE = """
CREATE TABLE IF NOT EXISTS grupe_neprodane (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nadmetanje_id INTEGER NOT NULL REFERENCES nadmetanja(id) ON DELETE CASCADE,
    rb_grupa INTEGER NOT NULL,
    sumarija TEXT NOT NULL,
    rb_stavke INTEGER NOT NULL DEFAULT 1,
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
    UNIQUE (nadmetanje_id, rb_grupa, sumarija, rb_stavke)
);
"""

GRUPE_PRODANE_COLS = (
    "nadmetanje_id, rb_grupa, sumarija, rb_stavke, mjesto_prodaje, stovariste, "
    "gj, odjel, odsjek, vrsta_drva, kds, kolicina_m3, pocetna_eur, pocetna_eur_m3, "
    "posto_iznad_pocetne, izlicitirano_eur, izlicitirano_eur_m3, kupac_naziv, "
    "kupac_oib, franko_sumska_cesta_ukupno, napomena"
)

GRUPE_NEPRODANE_COLS = (
    "nadmetanje_id, rb_grupa, sumarija, rb_stavke, mjesto_prodaje, stovariste, "
    "gj, odjel, odsjek, vrsta_drva, kds, kolicina_m3, pocetna_eur, pocetna_eur_m3, "
    "razlog, napomena"
)

CREATE_CJENIK_VERZIJA = """
CREATE TABLE IF NOT EXISTS cjenik_verzija (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    status TEXT NOT NULL CHECK (status IN ('nacrt','validirana','aktivna','povucena')),
    naziv TEXT NOT NULL,
    datum_primjene TEXT NOT NULL,
    izvor TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    izvorni_naziv_datoteke TEXT NOT NULL,
    datoteka_putanja TEXT NOT NULL,
    broj_redaka INTEGER NOT NULL,
    uvezeno_at TEXT NOT NULL,
    pdf_izvorni_naziv_datoteke TEXT,
    pdf_sha256 TEXT,
    pdf_putanja TEXT,
    pdf_uvezeno_at TEXT,
    validirano_at TEXT,
    aktivirano_at TEXT
);
"""

CREATE_CJENIK_AKTIVACIJA = """
CREATE TABLE IF NOT EXISTS cjenik_aktivacija (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    verzija_id INTEGER NOT NULL REFERENCES cjenik_verzija(id) ON DELETE CASCADE,
    aktivirano_at TEXT NOT NULL,
    prethodna_verzija_id INTEGER REFERENCES cjenik_verzija(id)
);
"""

CREATE_PAKETI = """
CREATE TABLE IF NOT EXISTS paketi (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nadmetanje_id INTEGER NOT NULL REFERENCES nadmetanja(id) ON DELETE CASCADE,
    grupa_id INTEGER REFERENCES grupe_prodane(id) ON DELETE SET NULL,
    naziv TEXT NOT NULL,
    izvor TEXT NOT NULL CHECK (izvor IN ('portal','lokalno')),
    status TEXT NOT NULL,
    lokalna_putanja TEXT,
    sha256 TEXT,
    velicina_b INTEGER,
    preuzet_at TEXT,
    napomena TEXT,
    kolicina_m3 REAL,
    rekap_izvorni_zbroj_m3 REAL,
    rekap_upozorenja_json TEXT,
    UNIQUE (nadmetanje_id, naziv, izvor)
);
"""

CREATE_PAKET_GRUPA_VEZA = """
CREATE TABLE IF NOT EXISTS paket_grupa_veza (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    paket_id INTEGER NOT NULL REFERENCES paketi(id) ON DELETE CASCADE,
    grupa_id INTEGER NOT NULL REFERENCES grupe_prodane(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK (status IN ('predlozeno','potvrdjeno','konflikt','odbijeno','nerijesen')),
    izvor TEXT NOT NULL,
    razlog TEXT,
    potvrdio TEXT,
    potvrdeno_at TEXT,
    kreirano_at TEXT NOT NULL,
    UNIQUE (paket_id, grupa_id)
);
"""

CREATE_PAKET_GRUPA_VEZA_DOGADAJ = """
CREATE TABLE IF NOT EXISTS paket_grupa_veza_dogadaj (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    veza_id INTEGER NOT NULL REFERENCES paket_grupa_veza(id) ON DELETE CASCADE,
    status TEXT NOT NULL,
    izvor TEXT NOT NULL,
    razlog TEXT,
    potvrdio TEXT,
    dogodilo_at TEXT NOT NULL
);
"""

CREATE_PAKET_STAVKA = """
CREATE TABLE IF NOT EXISTS paket_stavka (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    paket_id INTEGER NOT NULL REFERENCES paketi(id) ON DELETE CASCADE,
    rb INTEGER,
    redni_broj INTEGER NOT NULL,
    vrsta_drva TEXT,
    sortiment TEXT,
    razred TEXT,
    kolicina_m3 REAL,
    jedinica TEXT,
    izvorni_tekst TEXT,
    napomena TEXT
);
"""



CREATE_IZRACUN_REZULTAT = """
CREATE TABLE IF NOT EXISTS izracun_rezultat (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    grupa_id INTEGER NOT NULL REFERENCES grupe_prodane(id) ON DELETE CASCADE,
    cjenik_verzija_id INTEGER REFERENCES cjenik_verzija(id),
    status TEXT NOT NULL,
    razlog TEXT,
    vrijednost_ps REAL,
    izracunato_at TEXT NOT NULL,
    rucna_vrijednost_ps REAL,
    automatska_vrijednost_ps REAL,
    automatski_status TEXT,
    automatski_razlog TEXT,
    razlozi_json TEXT,
    zastarjelo INTEGER NOT NULL DEFAULT 0,
    zastarjelo_razlog TEXT,
    rucno_potvrdio TEXT,
    rucno_potvrdeno_at TEXT,
    UNIQUE (grupa_id)
);
"""

CREATE_IZRACUN_STAVKA = """
CREATE TABLE IF NOT EXISTS izracun_stavka (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rezultat_id INTEGER NOT NULL REFERENCES izracun_rezultat(id) ON DELETE CASCADE,
    rb INTEGER NOT NULL,
    vrsta_drva TEXT,
    kds TEXT,
    razred TEXT,
    kolicina_m3 REAL,
    cijena_ps REAL,
    vrijednost REAL,
    status TEXT NOT NULL,
    razlog TEXT,
    cjenik_stavka_sifra TEXT
);
"""

CREATE_IZRACUN_DOGADAJ = """
CREATE TABLE IF NOT EXISTS izracun_dogadaj (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    grupa_id INTEGER NOT NULL REFERENCES grupe_prodane(id) ON DELETE CASCADE,
    vrsta TEXT NOT NULL CHECK (vrsta IN (
        'izracun', 'preracun', 'rucna_korekcija', 'migracija',
        'paket_povezan', 'cjenik_promijenjen', 'greska'
    )),
    dogodilo_at TEXT NOT NULL,
    podaci_json TEXT NOT NULL
);
"""

CREATE_BACKFILL_RUN = """
CREATE TABLE IF NOT EXISTS backfill_run (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    godina INTEGER NOT NULL,
    opseg TEXT NOT NULL CHECK (opseg IN ('godina','nadmetanje')),
    nadmetanje_id INTEGER,
    parametri_json TEXT,
    status TEXT NOT NULL CHECK (status IN ('u_toku','zavrsen','prekinut')),
    prekid_zatrazen INTEGER NOT NULL DEFAULT 0,
    prekid_razlog TEXT,
    zapoceto_at TEXT NOT NULL,
    zavrseno_at TEXT,
    ukupno_grupa INTEGER NOT NULL DEFAULT 0,
    obradeno_grupa INTEGER NOT NULL DEFAULT 0,
    izracunato INTEGER NOT NULL DEFAULT 0,
    rucno INTEGER NOT NULL DEFAULT 0,
    nije_izracunato INTEGER NOT NULL DEFAULT 0,
    preskoceno INTEGER NOT NULL DEFAULT 0,
    broj_gresaka INTEGER NOT NULL DEFAULT 0,
    ukupni_iznos REAL NOT NULL DEFAULT 0,
    trajanje_sekundi REAL
);
"""

CREATE_BACKFILL_RUN_GRUPA = """
CREATE TABLE IF NOT EXISTS backfill_run_grupa (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES backfill_run(id) ON DELETE CASCADE,
    grupa_id INTEGER NOT NULL REFERENCES grupe_prodane(id) ON DELETE CASCADE,
    status TEXT NOT NULL,
    razlog TEXT,
    vrijednost_ps REAL,
    dogodilo_at TEXT NOT NULL,
    detalji_json TEXT,
    UNIQUE (run_id, grupa_id)
);
"""

CREATE_REGRESIJA_BASELINE = """
CREATE TABLE IF NOT EXISTS regresija_baseline (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    godina INTEGER NOT NULL,
    datoteka_naziv TEXT NOT NULL,
    datoteka_putanja TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    ukupni_iznos REAL NOT NULL,
    broj_grupa INTEGER NOT NULL,
    ucitano_at TEXT NOT NULL,
    UNIQUE (godina)
);
"""

CREATE_CJENIK_STAVKA = """
CREATE TABLE IF NOT EXISTS cjenik_stavka (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    verzija_id INTEGER NOT NULL REFERENCES cjenik_verzija(id) ON DELETE CASCADE,
    sifra TEXT NOT NULL,
    vrsta TEXT,
    sortiment TEXT,
    razred TEXT,
    cijena REAL NOT NULL,
    redni_broj INTEGER NOT NULL,
    UNIQUE (verzija_id, sifra)
);
"""

CREATE_CJENIK_VALIDACIJA_REZULTAT = """
CREATE TABLE IF NOT EXISTS cjenik_validacija_rezultat (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    verzija_id INTEGER NOT NULL REFERENCES cjenik_verzija(id) ON DELETE CASCADE,
    sifra TEXT NOT NULL,
    vrsta TEXT,
    sortiment TEXT,
    razred TEXT,
    cijena_dbf REAL,
    cijena_pdf REAL,
    prolaz INTEGER NOT NULL,
    poruka TEXT,
    provjereno_at TEXT NOT NULL
);
"""

SCHEMA_SQL = f"""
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

{CREATE_GRUPE_PRODANE}
{CREATE_GRUPE_NEPRODANE}
{CREATE_CJENIK_VERZIJA}
{CREATE_CJENIK_STAVKA}
{CREATE_CJENIK_VALIDACIJA_REZULTAT}
{CREATE_CJENIK_AKTIVACIJA}
{CREATE_IZRACUN_REZULTAT}
{CREATE_IZRACUN_STAVKA}
{CREATE_BACKFILL_RUN}
{CREATE_BACKFILL_RUN_GRUPA}
{CREATE_REGRESIJA_BASELINE}
{CREATE_PAKETI}
{CREATE_PAKET_GRUPA_VEZA}
{CREATE_PAKET_STAVKA}
CREATE INDEX IF NOT EXISTS idx_nadmetanja_godina ON nadmetanja(godina);
CREATE INDEX IF NOT EXISTS idx_grupe_prodane_nadmetanje ON grupe_prodane(nadmetanje_id);
CREATE INDEX IF NOT EXISTS idx_grupe_neprodane_nadmetanje ON grupe_neprodane(nadmetanje_id);
CREATE INDEX IF NOT EXISTS idx_cjenik_verzija_datum ON cjenik_verzija(datum_primjene);
CREATE INDEX IF NOT EXISTS idx_cjenik_stavka_verzija ON cjenik_stavka(verzija_id);
CREATE INDEX IF NOT EXISTS idx_cjenik_validacija_verzija ON cjenik_validacija_rezultat(verzija_id);
CREATE INDEX IF NOT EXISTS idx_cjenik_aktivacija_verzija ON cjenik_aktivacija(verzija_id);
CREATE INDEX IF NOT EXISTS idx_izracun_rezultat_grupa ON izracun_rezultat(grupa_id);
CREATE INDEX IF NOT EXISTS idx_izracun_stavka_rezultat ON izracun_stavka(rezultat_id);
CREATE INDEX IF NOT EXISTS idx_paketi_nadmetanje ON paketi(nadmetanje_id);
CREATE INDEX IF NOT EXISTS idx_paket_grupa_veza_paket ON paket_grupa_veza(paket_id);
CREATE INDEX IF NOT EXISTS idx_paket_grupa_veza_grupa ON paket_grupa_veza(grupa_id);
CREATE INDEX IF NOT EXISTS idx_paket_stavka_paket ON paket_stavka(paket_id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_paket_grupa_veza_potvrdjen_paket ON paket_grupa_veza(paket_id) WHERE status='potvrdjeno';
CREATE UNIQUE INDEX IF NOT EXISTS ux_paket_grupa_veza_potvrdjen_grupa ON paket_grupa_veza(grupa_id) WHERE status='potvrdjeno';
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


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _migrate_line_level_unique(conn: sqlite3.Connection) -> None:
    """Migriraj stare baze na jedinstveni kljuc po liniji (rb_stavke).

    Stara shema je imala UNIQUE (nadmetanje_id, rb_grupa, sumarija) sto je
    brisalo sve osim prve linije kad jedna grupa sadrzi vise vrsta drva.
    """
    migrations = (
        ("grupe_prodane", CREATE_GRUPE_PRODANE, GRUPE_PRODANE_COLS),
        ("grupe_neprodane", CREATE_GRUPE_NEPRODANE, GRUPE_NEPRODANE_COLS),
    )
    for table, create_sql, columns in migrations:
        cols = _table_columns(conn, table)
        if not cols or "rb_stavke" in cols:
            continue
        old = f"{table}_old"
        conn.executescript(
            f"""
            ALTER TABLE {table} RENAME TO {old};
            {create_sql}
            INSERT INTO {table} ({columns})
                SELECT {columns.replace("rb_stavke", "1 AS rb_stavke")} FROM {old};
            DROP TABLE {old};
            CREATE INDEX IF NOT EXISTS idx_{table}_nadmetanje ON {table}(nadmetanje_id);
            """
        )


def _migrate_add_odustao(conn: sqlite3.Connection) -> None:
    """Dodaj zastavicu odustajanja kupca na postojece baze."""
    cols = _table_columns(conn, "grupe_prodane")
    if cols and "odustao" not in cols:
        conn.execute("ALTER TABLE grupe_prodane ADD COLUMN odustao INTEGER NOT NULL DEFAULT 0")


def _migrate_cjenik_validacija(conn: sqlite3.Connection) -> None:
    cols = _table_columns(conn, "cjenik_verzija")
    if not cols:
        return
    for name, ddl in (
        ("pdf_izvorni_naziv_datoteke", "ALTER TABLE cjenik_verzija ADD COLUMN pdf_izvorni_naziv_datoteke TEXT"),
        ("pdf_sha256", "ALTER TABLE cjenik_verzija ADD COLUMN pdf_sha256 TEXT"),
        ("pdf_putanja", "ALTER TABLE cjenik_verzija ADD COLUMN pdf_putanja TEXT"),
        ("pdf_uvezeno_at", "ALTER TABLE cjenik_verzija ADD COLUMN pdf_uvezeno_at TEXT"),
        ("validirano_at", "ALTER TABLE cjenik_verzija ADD COLUMN validirano_at TEXT"),
    ):
        if name not in cols:
            conn.execute(ddl)

    if "aktivirano_at" not in cols:
        conn.execute("ALTER TABLE cjenik_verzija ADD COLUMN aktivirano_at TEXT")



def ensure_nadmetanja_datum_otvaranja_columns(conn: sqlite3.Connection) -> None:
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(nadmetanja)").fetchall()}
    for col, ddl in {
        "datum_otvaranja": "ALTER TABLE nadmetanja ADD COLUMN datum_otvaranja TEXT",
        "datum_otvaranja_izvor": "ALTER TABLE nadmetanja ADD COLUMN datum_otvaranja_izvor TEXT",
        "datum_otvaranja_dohvaceno_at": "ALTER TABLE nadmetanja ADD COLUMN datum_otvaranja_dohvaceno_at TEXT",
        "portal_key": "ALTER TABLE nadmetanja ADD COLUMN portal_key TEXT",
        "cjenik_status": "ALTER TABLE nadmetanja ADD COLUMN cjenik_status TEXT",
    }.items():
        if col not in existing:
            conn.execute(ddl)

def _migrate_paket_grupa_veza(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS paket_grupa_veza (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            paket_id INTEGER NOT NULL REFERENCES paketi(id) ON DELETE CASCADE,
            grupa_id INTEGER NOT NULL REFERENCES grupe_prodane(id) ON DELETE CASCADE,
            status TEXT NOT NULL CHECK (status IN ('predlozeno','potvrdjeno','konflikt','odbijeno','nerijesen')),
            izvor TEXT NOT NULL,
            razlog TEXT,
            potvrdio TEXT,
            potvrdeno_at TEXT,
            kreirano_at TEXT NOT NULL,
            UNIQUE (paket_id, grupa_id)
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_paketi_nadmetanje ON paketi(nadmetanje_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_paket_grupa_veza_paket ON paket_grupa_veza(paket_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_paket_grupa_veza_grupa ON paket_grupa_veza(grupa_id)")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_paket_grupa_veza_potvrdjen_paket ON paket_grupa_veza(paket_id) WHERE status='potvrdjeno'")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_paket_grupa_veza_potvrdjen_grupa ON paket_grupa_veza(grupa_id) WHERE status='potvrdjeno'")
    cols = {row[1] for row in conn.execute("PRAGMA table_info(paketi)").fetchall()}
    if cols and "kolicina_m3" not in cols:
        conn.execute("ALTER TABLE paketi ADD COLUMN kolicina_m3 REAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS paket_stavka (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            paket_id INTEGER NOT NULL REFERENCES paketi(id) ON DELETE CASCADE,
            rb INTEGER,
            redni_broj INTEGER NOT NULL,
            vrsta_drva TEXT,
            sortiment TEXT,
            razred TEXT,
            kolicina_m3 REAL,
            jedinica TEXT,
            izvorni_tekst TEXT,
            napomena TEXT
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_paket_stavka_paket ON paket_stavka(paket_id)")
    conn.execute(CREATE_PAKET_GRUPA_VEZA_DOGADAJ)
    conn.execute(
        """
        INSERT INTO paket_grupa_veza_dogadaj
            (veza_id,status,izvor,razlog,potvrdio,dogodilo_at)
        SELECT v.id,v.status,v.izvor,v.razlog,v.potvrdio,
               COALESCE(v.potvrdeno_at,v.kreirano_at)
        FROM paket_grupa_veza v
        WHERE NOT EXISTS (
            SELECT 1 FROM paket_grupa_veza_dogadaj d WHERE d.veza_id=v.id
        )
        """
    )


def ensure_paketi_rekap_columns(conn: sqlite3.Connection) -> None:
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(paketi)").fetchall()}
    for column, ddl in {
        "rekap_izvorni_zbroj_m3": "ALTER TABLE paketi ADD COLUMN rekap_izvorni_zbroj_m3 REAL",
        "rekap_upozorenja_json": "ALTER TABLE paketi ADD COLUMN rekap_upozorenja_json TEXT",
    }.items():
        if column not in existing:
            conn.execute(ddl)


def _migrate_izracun_diff_columns(conn: sqlite3.Connection) -> None:
    cols = {row[1] for row in conn.execute("PRAGMA table_info(izracun_rezultat)").fetchall()}
    for col, ddl in {
        "rucna_vrijednost_ps": "ALTER TABLE izracun_rezultat ADD COLUMN rucna_vrijednost_ps REAL",
        "automatska_vrijednost_ps": "ALTER TABLE izracun_rezultat ADD COLUMN automatska_vrijednost_ps REAL",
        "automatski_status": "ALTER TABLE izracun_rezultat ADD COLUMN automatski_status TEXT",
        "automatski_razlog": "ALTER TABLE izracun_rezultat ADD COLUMN automatski_razlog TEXT",
        "zastarjelo": "ALTER TABLE izracun_rezultat ADD COLUMN zastarjelo INTEGER NOT NULL DEFAULT 0",
        "zastarjelo_razlog": "ALTER TABLE izracun_rezultat ADD COLUMN zastarjelo_razlog TEXT",
        "rucno_potvrdio": "ALTER TABLE izracun_rezultat ADD COLUMN rucno_potvrdio TEXT",
        "rucno_potvrdeno_at": "ALTER TABLE izracun_rezultat ADD COLUMN rucno_potvrdeno_at TEXT",
    }.items():
        if col not in cols:
            conn.execute(ddl)


def _migrate_izracun_razlozi_json(conn: sqlite3.Connection) -> None:
    cols = _table_columns(conn, "izracun_rezultat")
    if cols and "razlozi_json" not in cols:
        conn.execute("ALTER TABLE izracun_rezultat ADD COLUMN razlozi_json TEXT")
    cols = _table_columns(conn, "izracun_rezultat")
    if not cols or "status" not in cols:
        return
    conn.execute(
        """
        UPDATE izracun_rezultat
        SET zastarjelo=1,
            zastarjelo_razlog=COALESCE(NULLIF(razlog,''), 'Postojeći izračun je zastario; pokrenite preračun.'),
            status=CASE WHEN rucna_vrijednost_ps IS NOT NULL THEN 'rucno' ELSE 'izracunato' END,
            razlog=CASE WHEN rucna_vrijednost_ps IS NOT NULL THEN razlog ELSE NULL END
        WHERE status='zastarjelo'
        """
    )
    allowed = (
        "nema_paketa",
        "nema_para",
        "nema_cijene",
        "nema_cjenika_za_datum",
        "nema_datuma_nadmetanja",
        "nerijesen_konflikt",
        "nerijesena_vrsta",
        "greska",
    )
    allowed_sql = ", ".join("?" for _ in allowed)
    conn.execute(
        f"""
        UPDATE izracun_rezultat
        SET razlog = CASE
            WHEN razlog IN ({allowed_sql}) THEN razlog
            WHEN status IN ({allowed_sql}) THEN status
            WHEN status = 'nema_stavki' THEN 'nema_paketa'
            WHEN status = 'konflikt' THEN 'nerijesen_konflikt'
            ELSE 'greska'
        END
        WHERE status NOT IN ('izracunato', 'rucno', 'nije_izracunato')
        """,
        (*allowed, *allowed),
    )
    conn.execute(
        """
        UPDATE izracun_rezultat
        SET status = 'nije_izracunato', vrijednost_ps = NULL
        WHERE status NOT IN ('izracunato', 'rucno', 'nije_izracunato')
        """
    )
    conn.execute(
        """
        UPDATE izracun_rezultat
        SET vrijednost_ps = COALESCE(vrijednost_ps, rucna_vrijednost_ps),
            razlog = CASE
                WHEN razlog IS NULL OR TRIM(razlog) = '' THEN 'Rucni iznos je zakljucan.'
                ELSE razlog
            END
        WHERE status = 'rucno'
        """
    )
    conn.execute(
        """
        UPDATE izracun_rezultat
        SET status = 'nije_izracunato',
            vrijednost_ps = NULL,
            razlog = 'greska',
            razlozi_json = '[{"kod":"greska","opis":"Migrirani rucni zapis nema iznos."}]'
        WHERE status = 'rucno' AND vrijednost_ps IS NULL
        """
    )
    conn.execute(
        """
        UPDATE izracun_rezultat
        SET vrijednost_ps = NULL
        WHERE status = 'nije_izracunato'
        """
    )
    conn.execute(
        """
        UPDATE izracun_rezultat
        SET razlog = NULL,
            razlozi_json = NULL
        WHERE status = 'izracunato'
        """
    )
    conn.execute(
        """
        UPDATE izracun_rezultat
        SET razlog = CASE
            WHEN razlog IN ('nema_paketa','nema_para','nema_cijene','nema_cjenika_za_datum','nema_datuma_nadmetanja','nerijesen_konflikt','nerijesena_vrsta','greska')
                THEN razlog
            ELSE 'greska'
        END
        WHERE status = 'nije_izracunato' AND (razlog IS NULL OR TRIM(razlog) = '' OR razlog NOT IN
            ('nema_paketa','nema_para','nema_cijene','nema_cjenika_za_datum','nema_datuma_nadmetanja','nerijesen_konflikt','nerijesena_vrsta','greska'))
        """
    )


def _migrate_izracun_odluka_stavka(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS izracun_odluka_stavka (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            grupa_id INTEGER NOT NULL REFERENCES grupe_prodane(id) ON DELETE CASCADE,
            paket_stavka_id INTEGER NOT NULL REFERENCES paket_stavka(id) ON DELETE CASCADE,
            cjenik_verzija_id INTEGER NOT NULL REFERENCES cjenik_verzija(id) ON DELETE CASCADE,
            cjenik_stavka_id INTEGER NOT NULL REFERENCES cjenik_stavka(id) ON DELETE CASCADE,
            potvrdio TEXT NOT NULL,
            odabrano_at TEXT NOT NULL,
            UNIQUE (grupa_id, paket_stavka_id, cjenik_verzija_id)
        )
        """
    )
    conn.execute(CREATE_IZRACUN_DOGADAJ)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_izracun_dogadaj_grupa ON izracun_dogadaj(grupa_id, id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_backfill_run_grupa_run ON backfill_run_grupa(run_id, id)")
    postojece = conn.execute(
        """
        SELECT ir.*
        FROM izracun_rezultat ir
        WHERE NOT EXISTS (
            SELECT 1 FROM izracun_dogadaj d WHERE d.grupa_id=ir.grupa_id
        )
        ORDER BY ir.grupa_id
        """
    ).fetchall()
    for rezultat in postojece:
        stavke = conn.execute(
            """
            SELECT rb, vrsta_drva, kds, razred, kolicina_m3, cijena_ps,
                   vrijednost, status, razlog, cjenik_stavka_sifra
            FROM izracun_stavka WHERE rezultat_id=? ORDER BY rb
            """,
            (int(rezultat["id"]),),
        ).fetchall()
        podaci = {
            "izvor": "migracija",
            "prethodno": None,
            "novo": {
                "status": rezultat["status"],
                "razlog": rezultat["razlog"],
                "vrijednost_ps": rezultat["vrijednost_ps"],
                "cjenik_verzija_id": rezultat["cjenik_verzija_id"],
                "stavke": [dict(stavka) for stavka in stavke],
            },
        }
        conn.execute(
            """
            INSERT INTO izracun_dogadaj (grupa_id, vrsta, dogodilo_at, podaci_json)
            VALUES (?, 'migracija', ?, ?)
            """,
            (
                int(rezultat["grupa_id"]),
                str(rezultat["izracunato_at"]),
                json.dumps(podaci, ensure_ascii=False),
            ),
        )


def _migrate_backfill_prekid(conn: sqlite3.Connection) -> None:
    cols = _table_columns(conn, "backfill_run")
    if not cols:
        return
    if "prekid_zatrazen" not in cols:
        conn.execute(
            "ALTER TABLE backfill_run ADD COLUMN prekid_zatrazen INTEGER NOT NULL DEFAULT 0"
        )
    if "prekid_razlog" not in cols:
        conn.execute("ALTER TABLE backfill_run ADD COLUMN prekid_razlog TEXT")


def init_db(data_dir: str | Path | None = None, db_name: str = DEFAULT_DB_NAME) -> Path:
    db_path = resolve_db_path(data_dir, db_name)
    conn = get_connection(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        _migrate_line_level_unique(conn)
        _migrate_add_odustao(conn)
        _migrate_cjenik_validacija(conn)
        ensure_nadmetanja_datum_otvaranja_columns(conn)
        _migrate_paket_grupa_veza(conn)
        ensure_paketi_rekap_columns(conn)
        _migrate_izracun_diff_columns(conn)
        _migrate_izracun_razlozi_json(conn)
        _migrate_izracun_odluka_stavka(conn)
        _migrate_backfill_prekid(conn)
        conn.commit()
    finally:
        conn.close()
    return db_path
