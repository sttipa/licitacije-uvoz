from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from app.storage.db import get_connection, init_db
from app.storage.repo import get_izracun_za_grupu, list_grupe_za_izracun, replace_izracun_stavke, upsert_izracun_rezultat

VRSTA_MAP = {
    "BUKVA": "01",
    "HRAST KITNJAK": "02",
    "HRAST KITNJAK ": "02",
    "KITNJAK": "02",
    "HRAST LUZNJAK": "03",
    "LUZNJAK": "03",
    "HRAST LUZ": "03",
    "JELA": "04",
    "OBICNA JELA": "04",
    "SMREKA": "05",
    "OBICNA SMREKA": "05",
    "ARIŠ": "06",
    "ARIS": "06",
    "ARI�": "06",
    "BOR": "07",
    "CRNI BOR": "07",
    "C.BOR": "07",
    "BIJELI BOR": "08",
    "B.BOR": "08",
    "BOROVAC": "09",
    "GORSKI JAVOR": "10",
    "G.JAVOR": "10",
    "JAVOR": "10",
    "BRIJEST": "11",
    "JASEN": "12",
    "LIPA": "13",
    "DIVLJA TREŠNJA": "14",
    "DIVLJA TRESNJA": "14",
    "TRESNJA": "14",
    "CRNI ORAH": "15",
    "ORAH": "15",
    "KESTEN": "16",
    "PITOMI KESTEN": "16",
    "HRAST CER": "17",
    "CER": "17",
    "CRNA JOHA": "18",
    "JOHA": "18",
    "PLATANA": "19",
    "TOPOLE": "20",
    "TOPOLE ": "20",
    "TOPOLA": "20",
    "VRBE": "21",
    "VRBA": "21",
    "CRNI GRAB": "22",
    "C.GRAB": "22",
    "GRAB": "22",
    "OBICNI GRAB": "22",
    "BREZA": "23",
    "BAGREM": "24",
    "OSTALE TVRDE LISTACE": "25",
    "OST.TL": "25",
    "OSTALE MEKE LISTACE": "26",
    "OST.ML": "26",
    "OSTALE TVRDE": "25",
    "OSTALE MEKE": "26",
    "DUGLAZIJA": "59",
    "DUGLAZIJ": "59",
}


def _norm(text: Any) -> str:
    return " ".join(str(text or "").upper().replace("\n", " ").split())


def _map_vrsta(vrsta_drva: str | None) -> str | None:
    n = _norm(vrsta_drva)
    if not n:
        return None
    if n in VRSTA_MAP:
        return VRSTA_MAP[n]
    for k, v in VRSTA_MAP.items():
        if _norm(k) == n:
            return v
    # try contains for common noisy values
    for k, v in sorted(VRSTA_MAP.items(), key=lambda kv: -len(kv[0])):
        if _norm(k) and _norm(k) in n:
            return v
    return None


def _extract_razred(kds: str) -> str | None:
    n = _norm(kds)
    if not n:
        return None
    # Ogrjevno drvo I/II klasa
    if "OGRJEV" in n:
        if "II" in n:
            return "B"  # internal marker not used for lookup except by sortiment
        if " I " in f" {n} " or n.endswith(" I") or "I KLAS" in n:
            return "A"
    # Trupci: F-I F-II F-III I II III
    for token in ["F-I", "F-II", "F-III", "I-III", "II-III", "I-II", "III", "II", "I"]:
        if token in n.replace("KLASA", ""):
            return token
    return None


def _map_sortiment(kds: str) -> str | None:
    n = _norm(kds)
    if not n:
        return None
    # Ogrjevno
    if "OGRJEV" in n and "SJE" not in n and "CJEP" not in n:
        if "II" in n:
            return "32"  # ogrjevno II klasa
        return "31"  # ogrjevno I klasa
    if "SJE" in n and "CJEP" not in n:
        return "39"  # sjecenica/cjepanica mapping approximation? better unresolved
    if "CELULO" in n:
        return "24"
    # Trupci classes
    raz = _extract_razred(n)
    if raz == "F-I":
        return "03"
    if raz == "F-II":
        return "04"
    if raz == "F-III":
        return "08"
    if raz in ("I", "I-III", "I-II"):
        return "09"
    if raz == "II":
        return "10"
    if raz == "III" or raz == "II-III":
        return "12"
    return None


def _map_razred_for_lookup(kds: str, sortiment: str | None) -> str | None:
    n = _norm(kds)
    if sortiment in {"31", "32", "24", "25", "26", "27", "28", "29", "30", "39"}:
        return "A"
    raz = _extract_razred(n)
    if raz in {"F-I", "F-II", "F-III"}:
        return {"F-I": "A", "F-II": "A", "F-III": "A"}.get(raz)
    # class I/II/III often map A/B/C in cjenik; but ambiguous. leave None to try unique match.
    if raz == "I":
        return "A"
    if raz == "II":
        return "B"
    if raz == "III":
        return "C"
    if raz in ("I-III", "I-II", "II-III"):
        return None
    return None


def _money(v: Decimal) -> float:
    return float(v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def izracunaj_grupu(conn, grupa: dict[str, Any], *, izracunato_at: str) -> dict[str, Any]:
    grupa_id = int(grupa["id"])
    datum = grupa.get("datum_nadmetanja")
    datum_str = str(datum)[:10] if datum else None
    razlog_prefiks = None
    if datum_str:
        row = conn.execute(
            """
            SELECT * FROM cjenik_verzija
            WHERE status='aktivna' AND datum_primjene <= ?
            ORDER BY datum_primjene DESC, id DESC LIMIT 1
            """,
            (datum_str,),
        ).fetchone()
    else:
        row = conn.execute(
            """
            SELECT * FROM cjenik_verzija
            WHERE status='aktivna'
            ORDER BY datum_primjene DESC, id DESC LIMIT 1
            """
        ).fetchone()
        if row is not None:
            razlog_prefiks = "Datum nadmetanja nedostaje; koristen najnoviji aktivni cjenik."
    if row is None:
        return {
            "grupa_id": grupa_id,
            "status": "nema_cjenika_za_datum",
            "razlog": "Nema aktivnog cjenika za datum nadmetanja." if datum_str else "Nema aktivnog cjenika.",
            "vrijednost_ps": None,
            "stavke": [],
            "cjenik_verzija_id": None,
            "izracunato_at": izracunato_at,
        }
    cjenik = dict(row)

    vrsta = _map_vrsta(grupa.get("vrsta_drva"))
    sortiment = _map_sortiment(grupa.get("kds") or "")
    razred = _map_razred_for_lookup(grupa.get("kds") or "", sortiment)
    kolicina = grupa.get("kolicina_m3")
    if kolicina is None:
        stavka = {
            "rb": 1,
            "vrsta_drva": grupa.get("vrsta_drva"),
            "kds": grupa.get("kds"),
            "razred": razred,
            "kolicina_m3": None,
            "cijena_ps": None,
            "vrijednost": None,
            "status": "greska",
            "razlog": "Nedostaje kolicina.",
            "cjenik_stavka_sifra": None,
        }
        return {"grupa_id": grupa_id, "status": "greska", "razlog": stavka["razlog"], "vrijednost_ps": None, "stavke": [stavka], "cjenik_verzija_id": cjenik["id"], "izracunato_at": izracunato_at}
    if not vrsta or not sortiment:
        stavka = {
            "rb": 1,
            "vrsta_drva": grupa.get("vrsta_drva"),
            "kds": grupa.get("kds"),
            "razred": razred,
            "kolicina_m3": float(kolicina),
            "cijena_ps": None,
            "vrijednost": None,
            "status": "nerijeseno",
            "razlog": f"Nepoznato mapiranje vrste/sortimenta (vrsta={vrsta!r}, sortiment={sortiment!r}).",
            "cjenik_stavka_sifra": None,
        }
        return {"grupa_id": grupa_id, "status": "nerijeseno", "razlog": stavka["razlog"], "vrijednost_ps": None, "stavke": [stavka], "cjenik_verzija_id": cjenik["id"], "izracunato_at": izracunato_at}

    params = [int(cjenik["id"]), vrsta, sortiment]
    q = "SELECT sifra, vrsta, sortiment, razred, cijena FROM cjenik_stavka WHERE verzija_id=? AND vrsta=? AND sortiment=?"
    if razred is not None:
        q += " AND UPPER(COALESCE(razred,''))=?"
        params.append(razred.upper())
    rows = [dict(r) for r in conn.execute(q, params).fetchall()]
    if not rows:
        # try class-less
        rows = [dict(r) for r in conn.execute(
            "SELECT sifra, vrsta, sortiment, razred, cijena FROM cjenik_stavka WHERE verzija_id=? AND vrsta=? AND sortiment=?",
            (int(cjenik["id"]), vrsta, sortiment),
        ).fetchall()]
    if len(rows) != 1:
        razlog = "Nema odgovarajuce stavke cjenika." if not rows else f"Visestruki kandidati u cjeniku ({len(rows)})."
        stavka = {
            "rb": 1,
            "vrsta_drva": grupa.get("vrsta_drva"),
            "kds": grupa.get("kds"),
            "razred": razred,
            "kolicina_m3": float(kolicina),
            "cijena_ps": None,
            "vrijednost": None,
            "status": "nerijeseno" if rows else "nema_stavke",
            "razlog": razlog,
            "cjenik_stavka_sifra": None,
        }
        return {"grupa_id": grupa_id, "status": stavka["status"], "razlog": razlog, "vrijednost_ps": None, "stavke": [stavka], "cjenik_verzija_id": cjenik["id"], "izracunato_at": izracunato_at}

    hit = rows[0]
    cijena = Decimal(str(hit["cijena"]))
    kol = Decimal(str(kolicina))
    vrijednost = (cijena * kol).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    stavka = {
        "rb": 1,
        "vrsta_drva": grupa.get("vrsta_drva"),
        "kds": grupa.get("kds"),
        "razred": hit.get("razred"),
        "kolicina_m3": float(kol),
        "cijena_ps": float(cijena),
        "vrijednost": _money(vrijednost),
        "status": "ok",
        "razlog": None,
        "cjenik_stavka_sifra": hit.get("sifra"),
    }
    return {
        "grupa_id": grupa_id,
        "status": "izracunato",
        "razlog": razlog_prefiks,
        "vrijednost_ps": _money(vrijednost),
        "stavke": [stavka],
        "cjenik_verzija_id": cjenik["id"],
        "izracunato_at": izracunato_at,
    }


def izracunaj_godinu(data_dir: str, godina: int) -> dict[str, Any]:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    izracunato_at = datetime.now().isoformat(timespec="seconds")
    summary = {"izracunato": 0, "nema_cjenika_za_datum": 0, "nema_datuma": 0, "nerijeseno": 0, "nema_stavke": 0, "greska": 0}
    try:
        grupe = list_grupe_za_izracun(conn, godina)
        for grupa in grupe:
            result = izracunaj_grupu(conn, grupa, izracunato_at=izracunato_at)
            conn.execute("BEGIN IMMEDIATE")
            try:
                rid = upsert_izracun_rezultat(conn, result, commit=False)
                replace_izracun_stavke(conn, rid, result["stavke"], commit=False)
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            summary[result["status"]] = summary.get(result["status"], 0) + 1
        summary["ukupno"] = len(grupe)
        return summary
    finally:
        conn.close()


def get_izracun_grupe(data_dir: str, grupa_id: int) -> dict[str, Any] | None:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        return get_izracun_za_grupu(conn, grupa_id)
    finally:
        conn.close()
