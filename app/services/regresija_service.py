from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from app.parser.baseline_parser import (
    BaselineParseError,
    _norm_nadmetanje,
    _norm_sumarija,
    parse_baseline,
)
from app.storage.db import get_connection, init_db
from app.storage.repo import (
    get_backfill_run,
    get_regresija_baseline,
    list_backfill_run_grupe,
    save_regresija_baseline,
)


class RegresijaError(Exception):
    """Regresijska usporedba nije moguća."""


class BaselineNedostupan(RegresijaError):
    """Excel baseline nije učitan ili je izgubljen."""


def _sada() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _putanja_baselinea(data_dir: str | Path, godina: int) -> Path:
    return Path(data_dir) / "regresija" / f"baseline_{int(godina)}.xlsx"


def ucitaj_baseline(
    data_dir: str | Path,
    godina: int,
    naziv_datoteke: str,
    sadrzaj: bytes,
) -> dict[str, Any]:
    """Sprema Excel baseline kao regresijsku referencu. Backfill ga ne mijenja."""
    if not sadrzaj:
        raise BaselineParseError("Excel baseline je prazan.")
    if Path(str(naziv_datoteke)).suffix.lower() not in {".xlsx", ".xlsm"}:
        raise BaselineParseError("Baseline mora biti Excel datoteka (.xlsx ili .xlsm).")

    direktorij = _putanja_baselinea(data_dir, godina).parent
    direktorij.mkdir(parents=True, exist_ok=True)
    sufiks = Path(str(naziv_datoteke)).suffix.lower()
    hash_datoteke = hashlib.sha256(sadrzaj).hexdigest()
    naziv_pohranjenog = f"baseline_{int(godina)}_{hash_datoteke}{sufiks}"
    putanja = direktorij / naziv_pohranjenog
    privremena = putanja.with_name(f"{putanja.stem}.tmp{sufiks}")
    privremena.write_bytes(sadrzaj)
    try:
        rezultat = parse_baseline(privremena, godina)
        if not putanja.is_file() or hashlib.sha256(putanja.read_bytes()).hexdigest() != hash_datoteke:
            os.replace(privremena, putanja)
    finally:
        privremena.unlink(missing_ok=True)

    zapis = {
        "godina": int(godina),
        "datoteka_naziv": Path(str(naziv_datoteke)).name,
        "datoteka_putanja": naziv_pohranjenog,
        "sha256": hash_datoteke,
        "ukupni_iznos": rezultat.ukupni_iznos,
        "broj_grupa": rezultat.broj_grupa,
        "ucitano_at": _sada(),
    }
    conn = get_connection(init_db(data_dir))
    try:
        conn.execute("BEGIN IMMEDIATE")
        save_regresija_baseline(conn, zapis, commit=False)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {**zapis, "ucitan": True, "upozorenja": rezultat.upozorenja}


def get_status_baselinea(data_dir: str | Path, godina: int) -> dict[str, Any]:
    conn = get_connection(init_db(data_dir))
    try:
        zapis = get_regresija_baseline(conn, godina)
    finally:
        conn.close()
    if zapis is None:
        return {
            "godina": int(godina),
            "ucitan": False,
            "greska": "Excel baseline nije učitan za ovu godinu.",
        }
    naziv_datoteke = Path(str(zapis["datoteka_putanja"]))
    if naziv_datoteke.name != str(zapis["datoteka_putanja"]):
        return {
            **zapis,
            "ucitan": False,
            "greska": "Putanja Excel baselinea nije valjana; učitajte baseline ponovno.",
        }
    putanja = _putanja_baselinea(data_dir, godina).parent / naziv_datoteke
    if not putanja.is_file():
        return {
            **zapis,
            "ucitan": False,
            "greska": "Excel baseline datoteka je izgubljena; učitajte je ponovno.",
        }
    hash_datoteke = hashlib.sha256(putanja.read_bytes()).hexdigest()
    if hash_datoteke != str(zapis["sha256"]):
        return {
            **zapis,
            "ucitan": False,
            "greska": "Excel baseline datoteka ne odgovara spremljenom SHA-256; učitajte je ponovno.",
        }
    return {**zapis, "ucitan": True, "putanja": str(putanja)}


def _detalji_grupe(conn, grupa_id: int) -> dict[str, Any]:
    rezultat = conn.execute(
        "SELECT status, razlog, automatska_vrijednost_ps FROM izracun_rezultat WHERE grupa_id=?",
        (int(grupa_id),),
    ).fetchone()
    stavke = [
        dict(row)
        for row in conn.execute(
            """
            SELECT rb, vrsta_drva, kds, razred, kolicina_m3, cijena_ps, vrijednost, status, razlog
            FROM izracun_stavka
            WHERE rezultat_id=(SELECT id FROM izracun_rezultat WHERE grupa_id=?)
            ORDER BY rb, id
            """,
            (int(grupa_id),),
        ).fetchall()
    ]
    dogadaji = [
        dict(row)
        for row in conn.execute(
            """
            SELECT vrsta, dogodilo_at, podaci_json FROM izracun_dogadaj
            WHERE grupa_id=? ORDER BY id DESC LIMIT 5
            """,
            (int(grupa_id),),
        ).fetchall()
    ]
    for dogadaj in dogadaji:
        try:
            dogadaj["podaci"] = json.loads(dogadaj.pop("podaci_json") or "{}")
        except (TypeError, ValueError):
            dogadaj["podaci"] = {}
    return {
        "razlog_izracuna": rezultat["razlog"] if rezultat else None,
        "automatska_vrijednost_ps": rezultat["automatska_vrijednost_ps"] if rezultat else None,
        "stavke": stavke,
        "broj_dogadaja": len(dogadaji),
        "dogadaji": dogadaji,
    }


def _klasificiraj(status: str, razlika: float, detalji: dict[str, Any]) -> tuple[str, str]:
    if abs(razlika) <= 0.01:
        return "objašnjiva", "Razlika je unutar zaokruživanja (≤ 0,01 EUR)."
    if status == "rucno":
        napomena = str(detalji.get("razlog_izracuna") or "").strip()
        if "migriran" in napomena.lower():
            return (
                "objašnjiva",
                "Migrirana stara vrijednost iz Excela, zadržana kao ručni iznos s tragom.",
            )
        return (
            "objašnjiva",
            f"Ručno potvrđeni iznos s tragom: {napomena or 'bez napomene'}.",
        )
    return (
        "neobjašnjiva",
        "Izračunata vrijednost odstupa od baselinea; provjeriti razradu i događaje Grupe.",
    )


def usporedi_backfill(
    data_dir: str | Path,
    run_id: int,
    *,
    samo_razlike: bool = False,
    klasifikacija: str | None = None,
) -> dict[str, Any]:
    """Uspoređuje završeni backfill run s Excel baselineom; ne mijenja podatke."""
    conn = get_connection(init_db(data_dir))
    try:
        run = get_backfill_run(conn, run_id)
    finally:
        conn.close()
    if run is None:
        raise RegresijaError("Backfill run ne postoji.")
    if str(run["status"]) != "zavrsen":
        raise RegresijaError(
            "Regresijska usporedba zahtijeva završeni backfill run; odabrani run nije završen."
        )

    godina = int(run["godina"])
    status = get_status_baselinea(data_dir, godina)
    if not status["ucitan"]:
        raise BaselineNedostupan(status["greska"])
    try:
        baseline = parse_baseline(status["putanja"], godina)
    except BaselineParseError as exc:
        raise BaselineParseError(f"Excel baseline nije čitljiv: {exc}") from exc

    razlozi_izostavljanja = {
        "nije_izracunato": "Grupa nije izračunata; nije tretirana kao nula.",
        "greska": "Grupa je pala zbog greške; nije tretirana kao nula.",
        "preskoceno": "Grupa je preskočena (odustala); nije u usporedbi.",
    }

    conn = get_connection(init_db(data_dir))
    try:
        redovi = list_backfill_run_grupe(conn, run_id)
        ukljuceno: list[dict[str, Any]] = []
        izostavljeno: list[dict[str, Any]] = []
        bez_baselinea: list[dict[str, Any]] = []
        broj_grupa_po_nadmetanju_rb: dict[tuple[str, int], int] = {}
        for red in redovi:
            broj_nadmetanja = _norm_nadmetanje(red.get("broj_nadmetanja"), godina)
            if broj_nadmetanja:
                kljuc = (broj_nadmetanja, int(red["rb_grupa"]))
                broj_grupa_po_nadmetanju_rb[kljuc] = (
                    broj_grupa_po_nadmetanju_rb.get(kljuc, 0) + 1
                )

        for red in redovi:
            broj_nadmetanja = _norm_nadmetanje(red.get("broj_nadmetanja"), godina)
            sumarija = _norm_sumarija(red.get("sumarija"))
            kljuc = (
                (broj_nadmetanja, int(red["rb_grupa"]), sumarija)
                if broj_nadmetanja
                else None
            )
            grupa_baselinea = baseline.grupe.get(kljuc) if kljuc else None
            if grupa_baselinea is None and kljuc is not None and sumarija is not None:
                kandidati = [
                    grupa
                    for (broj, rb, naziv_sumarije), grupa in baseline.grupe.items()
                    if broj == broj_nadmetanja
                    and rb == int(red["rb_grupa"])
                    and naziv_sumarije is None
                ]
                if (
                    len(kandidati) == 1
                    and broj_grupa_po_nadmetanju_rb.get(
                        (broj_nadmetanja, int(red["rb_grupa"]))
                    ) == 1
                ):
                    grupa_baselinea = kandidati[0]
            status_grupe = str(red["status"])
            iznos = red.get("vrijednost_ps")
            osnov = {
                "grupa_id": int(red["grupa_id"]),
                "nadmetanje": broj_nadmetanja,
                "rb_grupa": int(red["rb_grupa"]),
                "sumarija": red.get("sumarija"),
                "status": status_grupe,
                "backfill_iznos": round(float(iznos), 2) if iznos is not None else None,
            }

            if status_grupe not in {"izracunato", "rucno"} or iznos is None:
                izostavljeno.append(
                    {
                        **osnov,
                        "razlog_izostavljanja": razlozi_izostavljanja.get(
                            status_grupe, f"Status '{status_grupe}' nema uporabljivu vrijednost."
                        ),
                    }
                )
                continue
            if grupa_baselinea is None:
                bez_baselinea.append(
                    {**osnov, "razlog_izostavljanja": "Grupa nema vrijednost u Excel baselineu."}
                )
                continue

            detalji = _detalji_grupe(conn, int(red["grupa_id"]))
            razlika = round(float(iznos) - grupa_baselinea.vrijednost, 2)
            klasa, razlog_klase = _klasificiraj(status_grupe, razlika, detalji)
            ukljuceno.append(
                {
                    **osnov,
                    "baseline_iznos": grupa_baselinea.vrijednost,
                    "baseline_redaka": grupa_baselinea.broj_redaka,
                    "razlika": razlika,
                    "relativna_razlika": (
                        round(razlika / grupa_baselinea.vrijednost * 100, 4)
                        if grupa_baselinea.vrijednost
                        else None
                    ),
                    "ima_razliku": abs(razlika) > 0.01,
                    "klasifikacija": klasa,
                    "razlog_klasifikacije": razlog_klase,
                    **detalji,
                }
            )
    finally:
        conn.close()

    backfill_iznos = round(sum(g["backfill_iznos"] for g in ukljuceno), 2)
    baseline_iznos = round(sum(g["baseline_iznos"] for g in ukljuceno), 2)
    apsolutna = round(backfill_iznos - baseline_iznos, 2)
    relativna = round(apsolutna / baseline_iznos * 100, 4) if baseline_iznos else None

    prikaz = ukljuceno
    if samo_razlike:
        prikaz = [g for g in prikaz if g["ima_razliku"]]
    if klasifikacija in {"objašnjiva", "neobjašnjiva"}:
        prikaz = [g for g in prikaz if g["klasifikacija"] == klasifikacija]

    return {
        "run_id": int(run_id),
        "run_status": str(run["status"]),
        "godina": godina,
        "baseline": {
            "ucitan": True,
            "je_referenca": True,
            "datoteka_naziv": status["datoteka_naziv"],
            "ucitano_at": status["ucitano_at"],
            "ukupni_iznos": baseline.ukupni_iznos,
            "deklarirani_ukupni_iznos": baseline.deklarirani_ukupni_iznos,
            "broj_grupa": baseline.broj_grupa,
            "broj_redaka": baseline.broj_redaka,
            "upozorenja": baseline.upozorenja,
        },
        "backfill_iznos": backfill_iznos,
        "baseline_iznos": baseline_iznos,
        "baseline_referenca": baseline.ukupni_iznos,
        "apsolutna_razlika": apsolutna,
        "relativna_razlika": relativna,
        "broj_grupa_usporedba": len(ukljuceno),
        "broj_grupa_u_runu": len(redovi),
        "broj_izostavljeno": len(izostavljeno),
        "broj_bez_baselinea": len(bez_baselinea),
        "broj_razlika": sum(1 for g in ukljuceno if g["ima_razliku"]),
        "broj_neobjašnjive": sum(
            1 for g in ukljuceno if g["klasifikacija"] == "neobjašnjiva"
        ),
        "grupe": prikaz,
        "izostavljene": izostavljeno,
        "bez_baselinea": bez_baselinea,
        "samo_razlike": bool(samo_razlike),
        "klasifikacija": klasifikacija,
    }
