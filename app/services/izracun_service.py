from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from app.domain.models import IZRACUN_RAZLOGI, odaberi_primarni_razlog
from app.storage.db import get_connection, init_db
from app.storage.repo import (
    get_izracun_za_grupu,
    get_paket,
    get_potvrdena_veza_za_grupu,
    insert_izracun_dogadaj,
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


def _uzrok(kod: str, opis: str) -> dict[str, str]:
    if kod not in IZRACUN_RAZLOGI:
        raise ValueError(f"Nedopusteni kod razloga: {kod!r}")
    return {"kod": kod, "opis": opis}


def _neizracunato(
    grupa_id: int,
    uzroci: list[dict[str, str]],
    *,
    izracunato_at: str,
    stavke: list[dict[str, Any]] | None = None,
    cjenik_verzija_id: int | None = None,
) -> dict[str, Any]:
    if not uzroci:
        uzroci = [_uzrok("greska", "Vrijednost grupe nije moguce odrediti.")]
    return {
        "grupa_id": int(grupa_id),
        "status": "nije_izracunato",
        "razlog": odaberi_primarni_razlog([u["kod"] for u in uzroci]),
        "razlozi": uzroci,
        "vrijednost_ps": None,
        "stavke": list(stavke or []),
        "cjenik_verzija_id": cjenik_verzija_id,
        "izracunato_at": izracunato_at,
    }


def _rucno(
    grupa_id: int,
    *,
    vrijednost_ps: float | None,
    napomena: str,
    izracunato_at: str,
    auto: dict[str, Any],
) -> dict[str, Any]:
    return {
        "grupa_id": int(grupa_id),
        "status": "rucno",
        "razlog": napomena or "Rucni iznos je zakljucan.",
        "razlozi": [],
        "vrijednost_ps": vrijednost_ps,
        "stavke": [],
        "cjenik_verzija_id": None,
        "izracunato_at": izracunato_at,
        "rucna_vrijednost_ps": vrijednost_ps,
        "automatska_vrijednost_ps": auto.get("vrijednost_ps") if auto.get("status") == "izracunato" else None,
        "automatski_status": auto.get("status"),
        "automatski_razlog": auto.get("razlog"),
        "preskoceno_rucno": True,
    }


def _spremi_izracun_s_tragom(
    conn,
    result: dict[str, Any],
    *,
    izvor: str,
    vrsta_dogadaja: str | None = None,
    podaci_extra: dict[str, Any] | None = None,
    zadrzi_stavke: bool = False,
) -> int:
    grupa_id = int(result["grupa_id"])
    prethodno = conn.execute(
        "SELECT status, razlog, vrijednost_ps, izracunato_at, rucna_vrijednost_ps, "
        "automatska_vrijednost_ps, rucno_potvrdio, rucno_potvrdeno_at "
        "FROM izracun_rezultat WHERE grupa_id=?",
        (grupa_id,),
    ).fetchone()
    if result.get("status") == "rucno" and prethodno and str(prethodno["status"]) == "rucno":
        result.setdefault("rucno_potvrdio", prethodno["rucno_potvrdio"])
        result.setdefault("rucno_potvrdeno_at", prethodno["rucno_potvrdeno_at"])
    rid = upsert_izracun_rezultat(conn, result, commit=False)
    if not zadrzi_stavke:
        replace_izracun_stavke(conn, rid, result.get("stavke") or [], commit=False)
    dogadaj = vrsta_dogadaja or ("preracun" if prethodno else "izracun")
    podaci: dict[str, Any] = {
        "izvor": izvor,
        "prethodno": dict(prethodno) if prethodno else None,
        "novo": {
            "status": result["status"],
            "razlog": result.get("razlog"),
            "razlozi": result.get("razlozi") or [],
            "vrijednost_ps": result.get("vrijednost_ps"),
            "rucna_vrijednost_ps": result.get("rucna_vrijednost_ps"),
            "cjenik_verzija_id": result.get("cjenik_verzija_id"),
            "automatska_vrijednost_ps": result.get("automatska_vrijednost_ps"),
            "automatski_status": result.get("automatski_status"),
            "automatski_razlog": result.get("automatski_razlog"),
            "stavke": [
                {
                    "rb": stavka.get("rb"),
                    "vrsta_drva": stavka.get("vrsta_drva"),
                    "sortiment": stavka.get("kds"),
                    "razred": stavka.get("razred"),
                    "kolicina_m3": stavka.get("kolicina_m3"),
                    "cijena_ps": stavka.get("cijena_ps"),
                    "vrijednost": stavka.get("vrijednost"),
                    "status": stavka.get("status"),
                    "razlog": stavka.get("razlog"),
                    "cjenik_stavka_sifra": stavka.get("cjenik_stavka_sifra"),
                }
                for stavka in result.get("stavke") or []
            ],
        },
    }
    if podaci_extra:
        podaci.update(podaci_extra)
    insert_izracun_dogadaj(
        conn,
        grupa_id=grupa_id,
        vrsta=dogadaj,
        dogodilo_at=str(result["izracunato_at"]),
        podaci=podaci,
        commit=False,
    )
    return rid


def _zabiljezi_gresku_izracuna(
    conn,
    grupa_id: int,
    *,
    izvor: str,
    dogodilo_at: str,
    greska: Exception,
) -> None:
    conn.execute("BEGIN IMMEDIATE")
    insert_izracun_dogadaj(
        conn,
        grupa_id=int(grupa_id),
        vrsta="greska",
        dogodilo_at=dogodilo_at,
        podaci={
            "izvor": izvor,
            "greska": {
                "tip": type(greska).__name__,
                "poruka": str(greska),
            },
        },
        commit=False,
    )
    conn.commit()


def izracunaj_grupu(conn, grupa: dict[str, Any], *, izracunato_at: str, force_rucno: bool = False) -> dict[str, Any]:
    grupa_id = int(grupa["id"])
    existing = conn.execute("SELECT status, vrijednost_ps, razlog FROM izracun_rezultat WHERE grupa_id=?", (grupa_id,)).fetchone()
    if existing and str(existing["status"]) == "rucno" and not force_rucno:
        auto = izracunaj_grupu(conn, grupa, izracunato_at=izracunato_at, force_rucno=True)
        return _rucno(
            grupa_id,
            vrijednost_ps=existing["vrijednost_ps"],
            napomena=str(existing["razlog"] or "").strip()
            or "Rucni iznos je zakljucan; automatski izracun nije prepisao iznos.",
            izracunato_at=izracunato_at,
            auto=auto,
        )

    datum = str(grupa.get("datum_nadmetanja") or "")[:10] or None
    if not datum:
        return _neizracunato(
            grupa_id,
            [_uzrok("nema_datuma_nadmetanja", "Nema datuma nadmetanja; nema pouzdanog izbora cjenika.")],
            izracunato_at=izracunato_at,
        )
    row = conn.execute(
        "SELECT * FROM cjenik_verzija WHERE status='aktivna' AND datum_primjene<=? ORDER BY datum_primjene DESC, id DESC LIMIT 1",
        (datum,),
    ).fetchone()
    if row is None:
        return _neizracunato(
            grupa_id,
            [_uzrok("nema_cjenika_za_datum", f"Nema aktivnog cjenika za datum {datum} (bez fallbacka).")],
            izracunato_at=izracunato_at,
        )
    cjenik = dict(row)
    kolicina = grupa.get("kolicina_m3")
    if kolicina is None:
        return _neizracunato(
            grupa_id,
            [_uzrok("greska", "Nedostaje kolicina.")],
            izracunato_at=izracunato_at,
            stavke=[{
                "rb": 1, "vrsta_drva": grupa.get("vrsta_drva"), "kds": grupa.get("kds"),
                "razred": None, "kolicina_m3": None, "cijena_ps": None, "vrijednost": None,
                "status": "greska", "razlog": "Nedostaje kolicina.", "cjenik_stavka_sifra": None,
            }],
            cjenik_verzija_id=cjenik["id"],
        )

    kds = str(grupa.get("kds") or "")
    vrsta_drva = str(grupa.get("vrsta_drva") or "")
    if not _map_vrsta(vrsta_drva) or not _map_sortiment(kds):
        return _neizracunato(
            grupa_id,
            [_uzrok("nerijesena_vrsta", "Nepoznato mapiranje vrste/sortimenta.")],
            izracunato_at=izracunato_at,
            stavke=[{
                "rb": 1, "vrsta_drva": vrsta_drva or None, "kds": kds or None, "razred": None,
                "kolicina_m3": float(kolicina), "cijena_ps": None, "vrijednost": None,
                "status": "nerijeseno", "razlog": "Nepoznato mapiranje vrste/sortimenta.", "cjenik_stavka_sifra": None,
            }],
            cjenik_verzija_id=cjenik["id"],
        )

    hit, odluka, konflikti = _match_cijena(
        conn, int(cjenik["id"]), vrsta_drva=vrsta_drva, sortiment=kds, razred=_map_razred_for_lookup(kds, _map_sortiment(kds)), kds=kds,
    )
    if hit is None:
        status_stavke = "konflikt" if odluka == "konflikt" else "nerijeseno"
        razlog = ("Visestruki kandidati u cjeniku." if odluka == "konflikt" else "Nema jednoznacne cijene u aktivnom cjeniku.")
        kod = "nerijesen_konflikt" if odluka == "konflikt" else "nema_cijene"
        opis = f"{razlog} odluka={odluka or 'nema'}"
        return _neizracunato(
            grupa_id,
            [_uzrok(kod, opis)],
            izracunato_at=izracunato_at,
            stavke=[{
                "rb": 1, "vrsta_drva": vrsta_drva or None, "kds": kds or None,
                "razred": _map_razred_for_lookup(kds, _map_sortiment(kds)), "kolicina_m3": float(kolicina),
                "cijena_ps": None, "vrijednost": None, "status": status_stavke,
                "razlog": opis, "cjenik_stavka_sifra": None,
            }],
            cjenik_verzija_id=cjenik["id"],
        )

    cijena = Decimal(str(hit["cijena"]))
    kol = Decimal(str(kolicina))
    vrijednost = (cijena * kol).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {
        "grupa_id": grupa_id, "status": "izracunato", "razlog": None, "razlozi": [],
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
            try:
                result = izracunaj_grupu(conn, grupa, izracunato_at=izracunato_at, force_rucno=force_rucno)
                conn.execute("BEGIN IMMEDIATE")
                _spremi_izracun_s_tragom(conn, result, izvor="legacy")
                conn.commit()
            except Exception as exc:
                conn.rollback()
                _zabiljezi_gresku_izracuna(
                    conn,
                    int(grupa["id"]),
                    izvor="legacy",
                    dogodilo_at=izracunato_at,
                    greska=exc,
                )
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
        "SELECT id, sifra, vrsta, sortiment, razred, cijena FROM cjenik_stavka WHERE verzija_id=? ORDER BY redni_broj, id",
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
    if manual_lock:
        auto = izracunaj_grupu_iz_paketa(conn, grupa, izracunato_at=izracunato_at, force=True)
        vrijednost_ps = existing["vrijednost_ps"]
        return _rucno(
            grupa_id,
            vrijednost_ps=None if vrijednost_ps is None else float(vrijednost_ps),
            napomena=str(existing["razlog"] or "").strip()
            or "Rucni iznos je zakljucan; automatski izracun nije prepisao iznos.",
            izracunato_at=izracunato_at,
            auto=auto,
        )
    veza = get_potvrdena_veza_za_grupu(conn, grupa_id)
    if veza is None:
        return _neizracunato(
            grupa_id,
            [_uzrok("nema_para", "Nema potvrdene paket-grupa veze.")],
            izracunato_at=izracunato_at,
        )
    paket = get_paket(conn, int(veza["paket_id"]))
    stavke = list_paket_stavke(conn, int(veza["paket_id"]))
    if not paket:
        return _neizracunato(
            grupa_id,
            [_uzrok("greska", "Veza na paket postoji, ali zapis paketa nije pronaden.")],
            izracunato_at=izracunato_at,
        )
    if not stavke:
        return _neizracunato(
            grupa_id,
            [_uzrok("nema_paketa", "Paket nema ucitanih stavki rekapitulacije.")],
            izracunato_at=izracunato_at,
        )
    datum = str(grupa.get("datum_nadmetanja") or "")[:10] or None
    if not datum:
        return _neizracunato(
            grupa_id,
            [_uzrok("nema_datuma_nadmetanja", "Nema datuma nadmetanja; nema pouzdanog izbora cjenika.")],
            izracunato_at=izracunato_at,
        )
    cjenik = conn.execute(
        "SELECT * FROM cjenik_verzija WHERE status='aktivna' AND datum_primjene<=? ORDER BY datum_primjene DESC, id DESC LIMIT 1",
        (datum,),
    ).fetchone()
    if cjenik is None:
        return _neizracunato(
            grupa_id,
            [_uzrok("nema_cjenika_za_datum", f"Nema aktivnog cjenika za datum {datum} (bez fallbacka).")],
            izracunato_at=izracunato_at,
        )
    cjenik = dict(cjenik)
    out_stavke: list[dict[str, Any]] = []
    total = Decimal("0")
    uzroci: list[dict[str, str]] = []
    for s in stavke:
        rb = int(s.get("redni_broj") or 0)
        paket_stavka_id = int(s["id"])
        kolicina = s.get("kolicina_m3")
        if kolicina is None:
            opis = f"Stavka {rb}: Nedostaje kolicina."
            out_stavke.append({
                "rb": rb, "vrsta_drva": s.get("vrsta_drva"), "kds": s.get("sortiment"),
                "razred": s.get("razred"), "kolicina_m3": None, "cijena_ps": None, "vrijednost": None,
                "status": "greska", "razlog": opis, "cjenik_stavka_sifra": None,
            })
            uzroci.append(_uzrok("greska", opis))
            continue
        odluka = conn.execute(
            """
            SELECT cs.id, cs.sifra, cs.vrsta, cs.sortiment, cs.razred, cs.cijena
            FROM izracun_odluka_stavka io
            JOIN cjenik_stavka cs ON cs.id = io.cjenik_stavka_id
            WHERE io.grupa_id=? AND io.paket_stavka_id=? AND io.cjenik_verzija_id=?
            """,
            (grupa_id, paket_stavka_id, int(cjenik["id"])),
        ).fetchone()
        hit = dict(odluka) if odluka else None
        if hit:
            hit["_odluka"] = f"rucni_odabir:{hit['id']}"
        vrsta_raw = str(s.get("vrsta_drva") or "").strip()
        sortiment_raw = str(s.get("sortiment") or "").strip()
        vrsta_m = _map_vrsta(vrsta_raw) if vrsta_raw else None
        if vrsta_raw.isdigit():
            vrsta_m = vrsta_raw.zfill(2)
        sortiment_m = _map_sortiment(sortiment_raw) if sortiment_raw else None
        if sortiment_raw.isdigit():
            sortiment_m = sortiment_raw.zfill(2)
        if not hit and (not vrsta_m or not sortiment_m):
            opis = f"Stavka {rb}: Vrsta ili sortiment nije moguce jednoznacno preslikati u cjenik."
            out_stavke.append({
                "rb": rb, "vrsta_drva": s.get("vrsta_drva"), "kds": s.get("sortiment"),
                "razred": s.get("razred"), "kolicina_m3": float(kolicina), "cijena_ps": None, "vrijednost": None,
                "status": "nerijeseno", "razlog": opis, "cjenik_stavka_sifra": None,
            })
            uzroci.append(_uzrok("nerijesena_vrsta", opis))
            continue
        if not hit:
            hit, odluka, konflikti = _match_cijena(
                conn, int(cjenik["id"]), vrsta_drva=s.get("vrsta_drva"), sortiment=s.get("sortiment"), razred=s.get("razred"), kds=s.get("sortiment")
            )
        else:
            odluka, konflikti = "rucni_odabir", []
        if hit is None:
            status = "konflikt" if odluka == "konflikt" else "nerijeseno"
            kod = "nerijesen_konflikt" if odluka == "konflikt" else "nema_cijene"
            razlog = (f"Visestruki kandidati u cjeniku ({len(konflikti)})." if odluka == "konflikt"
                      else "Nema jednoznacne cijene u aktivnom cjeniku.")
            opis = f"Stavka {rb}: {razlog} odluka={odluka or 'nema'}"
            out_stavke.append({
                "rb": rb, "vrsta_drva": s.get("vrsta_drva"), "kds": s.get("sortiment"),
                "razred": s.get("razred"), "kolicina_m3": float(kolicina), "cijena_ps": None, "vrijednost": None,
                "status": status, "razlog": opis, "cjenik_stavka_sifra": None,
            })
            uzroci.append(_uzrok(kod, opis))
            continue
        cijena = Decimal(str(hit["cijena"]))
        vrijednost = (cijena * Decimal(str(kolicina))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total += vrijednost
        out_stavke.append({
            "rb": rb, "vrsta_drva": s.get("vrsta_drva"), "kds": s.get("sortiment"),
            "razred": s.get("razred"), "kolicina_m3": float(kolicina), "cijena_ps": float(cijena),
            "vrijednost": float(vrijednost), "status": "ok",
            "razlog": f"izvor={hit['_odluka']}", "cjenik_stavka_sifra": hit.get("sifra"),
        })
    if uzroci:
        return _neizracunato(
            grupa_id, uzroci, izracunato_at=izracunato_at,
            stavke=out_stavke, cjenik_verzija_id=cjenik["id"],
        )
    return {
        "grupa_id": grupa_id, "status": "izracunato", "razlog": None, "razlozi": [],
        "vrijednost_ps": float(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        "stavke": out_stavke, "cjenik_verzija_id": cjenik["id"], "izracunato_at": izracunato_at,
    }


def postavi_rucnu_vrijednost(
    data_dir: str | Path,
    grupa_id: int,
    *,
    vrijednost_ps: float,
    razlog: str,
    potvrdio: str = "korisnik",
) -> dict[str, Any]:
    """Spremi ručni iznos Grupe uz obavezan razlog i OS korisnika."""
    razlog = str(razlog or "").strip()
    if not razlog:
        raise ValueError("Ručna korekcija zahtijeva obavezan razlog.")
    try:
        iznos = Decimal(str(vrijednost_ps))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("Ručni iznos mora biti broj.") from exc
    if not iznos.is_finite() or iznos < 0:
        raise ValueError("Ručni iznos mora biti nenegativan broj.")
    iznos = float(iznos.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    izracunato_at = datetime.now().isoformat(timespec="seconds")
    try:
        postoji_grupa = conn.execute(
            "SELECT 1 FROM grupe_prodane WHERE id=?", (int(grupa_id),)
        ).fetchone()
        if postoji_grupa is None:
            raise ValueError("Grupa ne postoji.")
        prethodno = conn.execute(
            "SELECT * FROM izracun_rezultat WHERE grupa_id=?", (int(grupa_id),)
        ).fetchone()
        automatska = None
        automatski_status = None
        automatski_razlog = None
        cjenik_verzija_id = None
        if prethodno is not None:
            automatska = prethodno["automatska_vrijednost_ps"]
            if automatska is None and str(prethodno["status"]) == "izracunato":
                automatska = prethodno["vrijednost_ps"]
            automatski_status = prethodno["automatski_status"] or str(prethodno["status"])
            automatski_razlog = prethodno["automatski_razlog"]
            cjenik_verzija_id = prethodno["cjenik_verzija_id"]
        result: dict[str, Any] = {
            "grupa_id": int(grupa_id),
            "status": "rucno",
            "razlog": razlog,
            "razlozi": [],
            "vrijednost_ps": iznos,
            "rucna_vrijednost_ps": iznos,
            "automatska_vrijednost_ps": automatska,
            "automatski_status": automatski_status,
            "automatski_razlog": automatski_razlog,
            "cjenik_verzija_id": cjenik_verzija_id,
            "izracunato_at": izracunato_at,
            "zastarjelo": False,
            "zastarjelo_razlog": None,
            "rucno_potvrdio": str(potvrdio),
            "rucno_potvrdeno_at": izracunato_at,
        }
        conn.execute("BEGIN IMMEDIATE")
        _spremi_izracun_s_tragom(
            conn,
            result,
            izvor="rucna_korekcija",
            vrsta_dogadaja="rucna_korekcija",
            podaci_extra={
                "akcija": "postavljanje",
                "potvrdio": str(potvrdio),
                "razlog": razlog,
            },
            zadrzi_stavke=True,
        )
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def ukloni_rucnu_vrijednost(
    data_dir: str | Path,
    grupa_id: int,
    *,
    potvrdio: str = "korisnik",
) -> dict[str, Any]:
    """Ukloni ručnu korekciju i ponovno izračunaj Grupu iz trenutnih ulaza."""
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    izracunato_at = datetime.now().isoformat(timespec="seconds")
    try:
        prethodno = conn.execute(
            "SELECT * FROM izracun_rezultat WHERE grupa_id=?", (int(grupa_id),)
        ).fetchone()
        if prethodno is None or str(prethodno["status"]) != "rucno":
            raise ValueError("Grupa nema ručnu korekciju koju je moguće ukloniti.")
        grupa = conn.execute(
            """
            SELECT g.*, n.datum_nadmetanja, n.godina FROM grupe_prodane g
            JOIN nadmetanja n ON n.id=g.nadmetanje_id WHERE g.id=?
            """,
            (int(grupa_id),),
        ).fetchone()
        if not grupa:
            raise ValueError("Grupa ne postoji.")
        result = izracunaj_grupu_iz_paketa(
            conn, dict(grupa), izracunato_at=izracunato_at, force=True
        )
        conn.execute("BEGIN IMMEDIATE")
        _spremi_izracun_s_tragom(
            conn,
            result,
            izvor="rucna_korekcija",
            vrsta_dogadaja="rucna_korekcija",
            podaci_extra={
                "akcija": "uklanjanje",
                "potvrdio": str(potvrdio),
                "prethodna_rucna_vrijednost_ps": prethodno["rucna_vrijednost_ps"],
                "prethodni_razlog": prethodno["razlog"],
            },
        )
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def izracunaj_grupu_id_iz_paketa(
    data_dir: str | Path,
    grupa_id: int,
    *,
    force_rucno: bool = False,
    potvrdi_zastarjelo: bool = False,
) -> dict[str, Any]:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    izracunato_at = datetime.now().isoformat(timespec="seconds")
    grupa: dict[str, Any] | None = None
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
        grupa = dict(grupa)
        zastarjeli = conn.execute(
            """
            SELECT status, zastarjelo, zastarjelo_razlog, vrijednost_ps, rucna_vrijednost_ps
            FROM izracun_rezultat WHERE grupa_id=?
            """,
            (int(grupa_id),),
        ).fetchone()
        if zastarjeli and zastarjeli["zastarjelo"] and not potvrdi_zastarjelo:
            return {
                "grupa_id": int(grupa_id),
                "status": str(zastarjeli["status"]),
                "vrijednost_ps": zastarjeli["vrijednost_ps"],
                "rucna_vrijednost_ps": zastarjeli["rucna_vrijednost_ps"],
                "preskoceno_zastarjelo": True,
                "zastarjelo_razlog": zastarjeli["zastarjelo_razlog"],
            }
        try:
            result = izracunaj_grupu_iz_paketa(conn, grupa, izracunato_at=izracunato_at, force=force_rucno)
            conn.execute("BEGIN IMMEDIATE")
            _spremi_izracun_s_tragom(conn, result, izvor="paket")
            conn.commit()
        except Exception as exc:
            conn.rollback()
            _zabiljezi_gresku_izracuna(
                conn,
                int(grupa["id"]),
                izvor="paket",
                dogodilo_at=izracunato_at,
                greska=exc,
            )
            raise
        return result
    finally:
        conn.close()


def potvrdi_odabir_cjenika(
    data_dir: str | Path,
    *,
    nadmetanje_id: int,
    grupa_id: int,
    paket_stavka_id: int,
    cjenik_stavka_id: int,
    potvrdio: str = "korisnik",
) -> dict[str, Any]:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    izracunato_at = datetime.now().isoformat(timespec="seconds")
    odluka_spremljena = False
    try:
        conn.execute("BEGIN IMMEDIATE")
        grupa_row = conn.execute(
            """
            SELECT g.*, n.datum_nadmetanja, n.godina, n.id AS nadmetanje_id
            FROM grupe_prodane g JOIN nadmetanja n ON n.id=g.nadmetanje_id
            WHERE g.id=?
            """,
            (int(grupa_id),),
        ).fetchone()
        if not grupa_row or int(grupa_row["nadmetanje_id"]) != int(nadmetanje_id):
            raise ValueError("Grupa ne pripada odabranom nadmetanju.")
        veza = get_potvrdena_veza_za_grupu(conn, int(grupa_id))
        if not veza:
            raise ValueError("Za rješavanje cijene potrebna je potvrđena veza Paket–Grupa.")
        paket_stavka = conn.execute(
            "SELECT id, redni_broj FROM paket_stavka WHERE id=? AND paket_id=?",
            (int(paket_stavka_id), int(veza["paket_id"])),
        ).fetchone()
        if not paket_stavka:
            raise ValueError("Stavka ne pripada potvrđenom paketu ove grupe.")
        datum = str(grupa_row["datum_nadmetanja"] or "")[:10]
        if not datum:
            raise ValueError("Nedostaje datum nadmetanja; nije moguće odabrati važeći cjenik.")
        cjenik = conn.execute(
            "SELECT id FROM cjenik_verzija WHERE status='aktivna' AND datum_primjene<=? ORDER BY datum_primjene DESC, id DESC LIMIT 1",
            (datum,),
        ).fetchone()
        if not cjenik:
            raise ValueError(f"Nema aktivnog cjenika za datum {datum}.")
        cijena = conn.execute(
            "SELECT id FROM cjenik_stavka WHERE id=? AND verzija_id=?",
            (int(cjenik_stavka_id), int(cjenik["id"])),
        ).fetchone()
        if not cijena:
            raise ValueError("Odabrana cijena ne pripada važećem cjeniku za datum nadmetanja.")
        existing = conn.execute(
            "SELECT status FROM izracun_rezultat WHERE grupa_id=?",
            (int(grupa_id),),
        ).fetchone()
        if existing and str(existing["status"]) == "rucno":
            raise ValueError("Grupa ima ručni iznos; eksplicitno ga zamijenite prije rješavanja cijena.")

        before = izracunaj_grupu_iz_paketa(
            conn, dict(grupa_row), izracunato_at=izracunato_at, force=True
        )
        unresolved = next(
            (
                stavka for stavka in before["stavke"]
                if int(stavka["rb"]) == int(paket_stavka["redni_broj"])
            ),
            None,
        )
        if not unresolved or unresolved.get("status") not in {"konflikt", "nerijeseno"}:
            raise ValueError("Odluka se može spremiti samo za neriješenu stavku.")

        conn.execute(
            """
            INSERT INTO izracun_odluka_stavka
                (grupa_id, paket_stavka_id, cjenik_verzija_id, cjenik_stavka_id, potvrdio, odabrano_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(grupa_id, paket_stavka_id, cjenik_verzija_id) DO UPDATE SET
                cjenik_stavka_id=excluded.cjenik_stavka_id,
                potvrdio=excluded.potvrdio,
                odabrano_at=excluded.odabrano_at
            """,
            (
                int(grupa_id), int(paket_stavka_id), int(cjenik["id"]), int(cjenik_stavka_id),
                str(potvrdio), izracunato_at,
            ),
        )
        odluka_spremljena = True
        result = izracunaj_grupu_iz_paketa(
            conn, dict(grupa_row), izracunato_at=izracunato_at, force=True
        )
        _spremi_izracun_s_tragom(conn, result, izvor="odluka_cjenika")
        conn.commit()
        return result
    except Exception as exc:
        conn.rollback()
        if odluka_spremljena:
            _zabiljezi_gresku_izracuna(
                conn,
                int(grupa_id),
                izvor="odluka_cjenika",
                dogodilo_at=izracunato_at,
                greska=exc,
            )
        raise
    finally:
        conn.close()
