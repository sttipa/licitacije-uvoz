from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from app.storage.db import get_connection, init_db
from app.storage.repo import (
    get_izracun_za_grupu,
    get_paket,
    get_potvrdena_veza_za_grupu,
    list_grupe_za_izracun,
    list_paket_stavke,
    replace_izracun_stavke,
    upsert_izracun_rezultat,
)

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
    for token in ["F-III", "F-II", "F-I", "I-III", "II-III", "I-II", "III", "II", "I"]:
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


def izracunaj_grupu(conn, grupa: dict[str, Any], *, izracunato_at: str, force_rucno: bool = False) -> dict[str, Any]:
    grupa_id = int(grupa["id"])
    existing = conn.execute("SELECT status, vrijednost_ps FROM izracun_rezultat WHERE grupa_id=?", (grupa_id,)).fetchone()
    if existing and str(existing["status"]) == "rucno" and not force_rucno:
        manual_value = float(existing["vrijednost_ps"]) if existing["vrijednost_ps"] is not None else None
        auto = izracunaj_grupu(conn, grupa, izracunato_at=izracunato_at, force_rucno=True)
        auto_value = auto.get("vrijednost_ps") if auto.get("status") == "izracunato" else None
        return {
            "grupa_id": grupa_id, "status": "rucno",
            "razlog": "Rucni iznos je zakljucan; automatski izracun nije prepisao iznos.",
            "vrijednost_ps": manual_value,
            "stavke": [], "cjenik_verzija_id": None, "izracunato_at": izracunato_at,
            "rucna_vrijednost_ps": manual_value,
            "automatska_vrijednost_ps": auto_value,
            "automatski_status": auto.get("status"),
            "automatski_razlog": auto.get("razlog"),
            "preskoceno_rucno": True,
        }

    datum = str(grupa.get("datum_nadmetanja") or "")[:10] or None
    razlog_prefiks = None
    if datum:
        row = conn.execute(
            "SELECT * FROM cjenik_verzija WHERE status='aktivna' AND datum_primjene<=? ORDER BY datum_primjene DESC, id DESC LIMIT 1",
            (datum,),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT * FROM cjenik_verzija WHERE status='aktivna' ORDER BY datum_primjene DESC, id DESC LIMIT 1"
        ).fetchone()
        if row is not None:
            razlog_prefiks = "Datum nadmetanja nedostaje; koristen najnoviji aktivni cjenik."
    if row is None:
        kod = "nema_datuma_nadmetanja" if not datum else "nema_cjenika_za_datum"
        return {
            "grupa_id": grupa_id, "status": kod,
            "razlog": f"{kod}: Nema aktivnog cjenika za datum nadmetanja (bez fallbacka)." if datum else f"{kod}: Nema aktivnog cjenika.",
            "vrijednost_ps": None, "stavke": [], "cjenik_verzija_id": None, "izracunato_at": izracunato_at,
        }
    cjenik = dict(row)
    kolicina = grupa.get("kolicina_m3")
    if kolicina is None:
        return {
            "grupa_id": grupa_id, "status": "greska", "razlog": "Nedostaje kolicina.",
            "vrijednost_ps": None, "stavke": [{
                "rb": 1, "vrsta_drva": grupa.get("vrsta_drva"), "kds": grupa.get("kds"),
                "razred": None, "kolicina_m3": None, "cijena_ps": None, "vrijednost": None,
                "status": "greska", "razlog": "Nedostaje kolicina.", "cjenik_stavka_sifra": None,
            }], "cjenik_verzija_id": cjenik["id"], "izracunato_at": izracunato_at,
        }

    kds = str(grupa.get("kds") or "")
    vrsta_drva = str(grupa.get("vrsta_drva") or "")
    if not _map_vrsta(vrsta_drva) or not _map_sortiment(kds):
        return {
            "grupa_id": grupa_id, "status": "nerijesena_vrsta", "razlog": "nerijesena_vrsta: Nepoznato mapiranje vrste/sortimenta.",
            "vrijednost_ps": None, "stavke": [{
                "rb": 1, "vrsta_drva": vrsta_drva or None, "kds": kds or None, "razred": None,
                "kolicina_m3": float(kolicina), "cijena_ps": None, "vrijednost": None,
                "status": "nerijeseno", "razlog": "Nepoznato mapiranje vrste/sortimenta.", "cjenik_stavka_sifra": None,
            }], "cjenik_verzija_id": cjenik["id"], "izracunato_at": izracunato_at,
        }

    hit, odluka, konflikti = _match_cijena(
        conn, int(cjenik["id"]), vrsta_drva=vrsta_drva, sortiment=kds, razred=_map_razred_for_lookup(kds, _map_sortiment(kds)), kds=kds,
    )
    if hit is None:
        status_stavke = "konflikt" if odluka == "konflikt" else "nerijeseno"
        razlog = ("Visestruki kandidati u cjeniku." if odluka == "konflikt" else "Nema jednoznacne cijene u aktivnom cjeniku.")
        status_grupe = "nerijesen_konflikt" if odluka == "konflikt" else "nema_cijene"
        return {
            "grupa_id": grupa_id, "status": status_grupe, "razlog": f"{status_grupe}: {razlog} odluka={odluka or 'nema'}",
            "vrijednost_ps": None, "stavke": [{
                "rb": 1, "vrsta_drva": vrsta_drva or None, "kds": kds or None,
                "razred": _map_razred_for_lookup(kds, _map_sortiment(kds)), "kolicina_m3": float(kolicina),
                "cijena_ps": None, "vrijednost": None, "status": status_stavke,
                "razlog": f"{razlog} odluka={odluka or 'nema'}", "cjenik_stavka_sifra": None,
            }], "cjenik_verzija_id": cjenik["id"], "izracunato_at": izracunato_at,
        }

    cijena = Decimal(str(hit["cijena"]))
    kol = Decimal(str(kolicina))
    vrijednost = (cijena * kol).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {
        "grupa_id": grupa_id, "status": "izracunato", "razlog": razlog_prefiks,
        "vrijednost_ps": _money(vrijednost),
        "stavke": [{
            "rb": 1, "vrsta_drva": vrsta_drva or None, "kds": kds or None, "razred": hit.get("razred"),
            "kolicina_m3": float(kol), "cijena_ps": float(cijena), "vrijednost": _money(vrijednost),
            "status": "ok", "razlog": f"izvor={hit['_odluka']}", "cjenik_stavka_sifra": hit.get("sifra"),
        }], "cjenik_verzija_id": cjenik["id"], "izracunato_at": izracunato_at,
    }


def izracunaj_godinu(data_dir: str, godina: int, *, force_rucno: bool = False) -> dict[str, Any]:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    izracunato_at = datetime.now().isoformat(timespec="seconds")
    summary: dict[str, int] = {}
    try:
        grupe = list_grupe_za_izracun(conn, godina)
        for grupa in grupe:
            result = izracunaj_grupu(conn, grupa, izracunato_at=izracunato_at, force_rucno=force_rucno)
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


ALIAS_MAP = {
    ("BUKVA", "TRUPCI"): {"id": "bukva-trupci", "vrsta": "01", "sortiment": None},
    ("HRAST KITNJAK", "TRUPCI"): {"id": "hrast-kitnjak-trupci", "vrsta": "02", "sortiment": None},
    ("HRAST LUZNJAK", "TRUPCI"): {"id": "hrast-luznjak-trupci", "vrsta": "03", "sortiment": None},
    ("JELA", "TRUPCI"): {"id": "jela-trupci", "vrsta": "04", "sortiment": None},
    ("SMREKA", "TRUPCI"): {"id": "smreka-trupci", "vrsta": "05", "sortiment": None},
    ("BOR", "TRUPCI"): {"id": "bor-trupci", "vrsta": "07", "sortiment": None},
    ("GRAB", "TRUPCI"): {"id": "grab-trupci", "vrsta": "22", "sortiment": None},
}


def _norm_sortiment(s: Any) -> str:
    return " ".join(str(s or "").upper().replace("-", " ").replace("/", " ").split())


def _alias_lookup(vrsta: str | None, sortiment: str | None) -> dict[str, Any] | None:
    key = (_norm(vrsta), _norm_sortiment(sortiment))
    if key in ALIAS_MAP:
        return ALIAS_MAP[key]
    for (v, s), val in ALIAS_MAP.items():
        if v == key[0] and s and s in key[1]:
            return val
    return None


def _cjenik_rows(conn, verzija_id: int) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(
        "SELECT sifra, vrsta, sortiment, razred, cijena FROM cjenik_stavka WHERE verzija_id=? ORDER BY redni_broj, id",
        (int(verzija_id),),
    ).fetchall()]


def _is_classless(row: dict[str, Any]) -> bool:
    return not str(row.get("razred") or "").strip()


def _is_trupci(s: Any) -> bool:
    n = _norm_sortiment(s)
    return "TRUP" in n


def _match_cijena(
    conn,
    verzija_id: int,
    *,
    vrsta_drva: str | None,
    sortiment: str | None,
    razred: str | None,
    kds: str | None = None,
) -> tuple[dict[str, Any] | None, str | None, list[dict[str, Any]]]:
    rows = _cjenik_rows(conn, verzija_id)
    vrsta = _map_vrsta(vrsta_drva)
    sifra_sort = _map_sortiment(kds or sortiment or "")
    alias = _alias_lookup(vrsta_drva, kds or sortiment)
    candidates: list[dict[str, Any]] = []
    trupci = _is_trupci(kds or sortiment)

    def find(pred) -> list[dict[str, Any]]:
        return [r for r in rows if pred(r)]

    if vrsta and sifra_sort:
        rk = str(razred or "").strip().upper()
        by_vs = find(lambda r: str(r.get("vrsta")) == vrsta and str(r.get("sortiment")) == sifra_sort)
        # 1) tocan pogodak (razred bitan za trupce; za ostale ignoriramo ako cjenik ne razlikuje)
        if rk:
            exact = [r for r in by_vs if str(r.get("razred") or "").strip().upper() == rk]
            if len(exact) == 1:
                c = dict(exact[0]); c["_odluka"] = "tocan_pogodak"; return c, "tocan_pogodak", []
            if len(exact) > 1:
                return None, "konflikt", exact
        # 2) jedinstveni class-less redak
        classless = [r for r in by_vs if _is_classless(r)]
        if len(classless) == 1:
            c = dict(classless[0]); c["_odluka"] = "classless"; return c, "classless", []
        if len(classless) > 1 and not rk:
            # vise classless bez razreda - konflikt
            pass
        # za trupce ne smijemo uzeti cijenu drugog razreda kao zamjenu
        if not trupci:
            # ostali sortiment: jedinstvena cijena za sortiment (razred ne utjece)
            if len(by_vs) == 1:
                c = dict(by_vs[0]); c["_odluka"] = "jedinstveni_sortiment"; return c, "jedinstveni_sortiment", []
            if len(by_vs) > 1:
                # ako su sve cijene iste, moze biti jedinstveno; ali sigurnije konflikt
                prices = {_norm_cijena(r.get("cijena")) for r in by_vs}
                if len(prices) == 1:
                    c = dict(by_vs[0]); c["_odluka"] = "jedinstveni_sortiment"; return c, "jedinstveni_sortiment", []
                return None, "konflikt", by_vs
        else:
            # trupci: ako nema tocnog razreda/classless, nema zamjene
            if by_vs:
                return None, "konflikt", by_vs
        # nema pogodaka po sortimentu -> padni na alias
    # 3) eksplicitni alias
    if alias:
        alias_rows = find(lambda r: str(r.get("vrsta")) == alias.get("vrsta") and (not alias.get("sortiment") or str(r.get("sortiment")) == alias.get("sortiment")))
        if len(alias_rows) == 1:
            c = dict(alias_rows[0]); c["_odluka"] = f"alias:{alias.get('id','unknown')}"; return c, f"alias:{alias.get('id','unknown')}", []
        if len(alias_rows) > 1:
            return None, "konflikt", alias_rows
    # nema jednoznacnog
    # Ako imamo mapiranu vrstu, ali nema cijene za sortiment, vracamo konflikt
    # umjesto tihe zamjene drugim sortimentom/vrstrom.
    if vrsta:
        vrsta_rows = find(lambda r: str(r.get("vrsta")) == vrsta)
        if vrsta_rows:
            return None, "konflikt", vrsta_rows
    return None, None, []


def izracunaj_grupu_iz_paketa(conn, grupa: dict[str, Any], *, izracunato_at: str, force: bool = False) -> dict[str, Any]:
    grupa_id = int(grupa["id"])
    existing = conn.execute("SELECT status, vrijednost_ps, razlog FROM izracun_rezultat WHERE grupa_id=?", (grupa_id,)).fetchone()
    manual_lock = existing is not None and str(existing["status"]) == "rucno" and not force
    manual_value = float(existing["vrijednost_ps"]) if existing and existing["vrijednost_ps"] is not None else None
    if manual_lock:
        auto = izracunaj_grupu_iz_paketa(conn, grupa, izracunato_at=izracunato_at, force=True)
        auto_value = auto.get("vrijednost_ps") if auto.get("status") == "izracunato" else None
        return {
            "grupa_id": grupa_id, "status": "rucno",
            "razlog": "Rucni iznos je zakljucan; automatski izracun nije prepisao iznos.",
            "vrijednost_ps": manual_value,
            "stavke": [],
            "cjenik_verzija_id": None,
            "izracunato_at": izracunato_at,
            "rucna_vrijednost_ps": manual_value,
            "automatska_vrijednost_ps": auto_value,
            "automatski_status": auto.get("status"),
            "automatski_razlog": auto.get("razlog"),
            "preskoceno_rucno": True,
        }
    veza = get_potvrdena_veza_za_grupu(conn, grupa_id)
    if veza is None:
        return {
            "grupa_id": grupa_id, "status": "nema_paketa", "razlog": "nema_paketa: Nema potvrdene paket-grupa veze.",
            "vrijednost_ps": None, "stavke": [], "cjenik_verzija_id": None, "izracunato_at": izracunato_at,
        }
    paket = get_paket(conn, int(veza["paket_id"]))
    stavke = list_paket_stavke(conn, int(veza["paket_id"]))
    if not paket or not stavke:
        return {
            "grupa_id": grupa_id, "status": "nema_stavki", "razlog": "nema_stavki: Paket nema ucitanih stavki rekapitulacije.",
            "vrijednost_ps": None, "stavke": [], "cjenik_verzija_id": None, "izracunato_at": izracunato_at,
        }
    datum = str(grupa.get("datum_nadmetanja") or "")[:10] or None
    if datum:
        cjenik = conn.execute(
            "SELECT * FROM cjenik_verzija WHERE status='aktivna' AND datum_primjene<=? ORDER BY datum_primjene DESC, id DESC LIMIT 1",
            (datum,),
        ).fetchone()
    else:
        cjenik = None
    if cjenik is None:
        kod = "nema_datuma_nadmetanja" if not datum else "nema_cjenika_za_datum"
        return {
            "grupa_id": grupa_id, "status": kod,
            "razlog": f"{kod}: Nema aktivnog cjenika za datum nadmetanja (bez fallbacka).",
            "vrijednost_ps": None, "stavke": [], "cjenik_verzija_id": None, "izracunato_at": izracunato_at,
        }
    cjenik = dict(cjenik)
    out_stavke: list[dict[str, Any]] = []
    total = Decimal("0")
    ima_konflikta = False
    razlozi: list[str] = []
    for s in stavke:
        kolicina = s.get("kolicina_m3")
        if kolicina is None:
            out_stavke.append({
                "rb": int(s.get("redni_broj") or 0), "vrsta_drva": s.get("vrsta_drva"), "kds": s.get("sortiment"),
                "razred": s.get("razred"), "kolicina_m3": None, "cijena_ps": None, "vrijednost": None,
                "status": "greska", "razlog": "Nedostaje kolicina.", "cjenik_stavka_sifra": None,
            })
            ima_konflikta = True
            continue
        hit, odluka, konflikti = _match_cijena(
            conn, int(cjenik["id"]), vrsta_drva=s.get("vrsta_drva"), sortiment=s.get("sortiment"), razred=s.get("razred"), kds=s.get("sortiment")
        )
        if hit is None:
            status = "konflikt" if odluka == "konflikt" else "nerijeseno"
            razlog = (f"Visestruki kandidati u cjeniku ({len(konflikti)})." if odluka == "konflikt"
                      else "Nema jednoznacne cijene u aktivnom cjeniku.")
            out_stavke.append({
                "rb": int(s.get("redni_broj") or 0), "vrsta_drva": s.get("vrsta_drva"), "kds": s.get("sortiment"),
                "razred": s.get("razred"), "kolicina_m3": float(kolicina), "cijena_ps": None, "vrijednost": None,
                "status": status, "razlog": f"{razlog} odluka={odluka or 'nema'}", "cjenik_stavka_sifra": None,
            })
            ima_konflikta = True
            razlozi.append(f"stavka {s.get('redni_broj')}: {razlog}")
            continue
        cijena = Decimal(str(hit["cijena"]))
        vrijednost = (cijena * Decimal(str(kolicina))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total += vrijednost
        out_stavke.append({
            "rb": int(s.get("redni_broj") or 0), "vrsta_drva": s.get("vrsta_drva"), "kds": s.get("sortiment"),
            "razred": s.get("razred"), "kolicina_m3": float(kolicina), "cijena_ps": float(cijena),
            "vrijednost": float(vrijednost), "status": "ok",
            "razlog": f"izvor={hit['_odluka']}", "cjenik_stavka_sifra": hit.get("sifra"),
        })
    if ima_konflikta:
        return {
            "grupa_id": grupa_id, "status": "nije_izracunato", "razlog": " | ".join(razlozi) or "Barem jedna stavka nema jednoznacnu cijenu.",
            "vrijednost_ps": None, "stavke": out_stavke, "cjenik_verzija_id": cjenik["id"], "izracunato_at": izracunato_at,
        }
    return {
        "grupa_id": grupa_id, "status": "izracunato", "razlog": None,
        "vrijednost_ps": float(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        "stavke": out_stavke, "cjenik_verzija_id": cjenik["id"], "izracunato_at": izracunato_at,
    }


def izracunaj_grupu_id_iz_paketa(data_dir: str | Path, grupa_id: int, *, force_rucno: bool = False) -> dict[str, Any]:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    izracunato_at = datetime.now().isoformat(timespec="seconds")
    try:
        grupa = conn.execute(
            """
            SELECT g.*, n.datum_nadmetanja, n.godina FROM grupe_prodane g
            JOIN nadmetanja n ON n.id=g.nadmetanje_id WHERE g.id=?
            """,
            (int(grupa_id),),
        ).fetchone()
        if not grupa:
            raise ValueError("Grupa ne postoji.")
        result = izracunaj_grupu_iz_paketa(conn, dict(grupa), izracunato_at=izracunato_at, force=force_rucno)
        conn.execute("BEGIN IMMEDIATE")
        try:
            rid = upsert_izracun_rezultat(conn, result, commit=False)
            replace_izracun_stavke(conn, rid, result["stavke"], commit=False)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        return result
    finally:
        conn.close()
