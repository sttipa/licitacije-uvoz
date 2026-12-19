from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from app.services.izracun_service import (
    _spremi_izracun_s_tragom,
    _zabiljezi_gresku_izracuna,
    izracunaj_grupu,
    izracunaj_grupu_iz_paketa,
)
from app.storage.db import get_connection, init_db
from app.storage.repo import (
    broj_neprodanih_grupa,
    get_backfill_run,
    get_backfill_run_grupa,
    get_potvrdena_veza_za_grupu,
    insert_backfill_run,
    insert_backfill_run_grupa,
    list_backfill_grupe_u_opsegu,
    list_backfill_run_grupe,
    list_backfill_runs,
    update_backfill_run,
    update_backfill_run_grupa,
)

IZVOR_STARE_VRIJEDNOSTI = "franko_sumska_cesta_ukupno"
NAPOMENA_STARE_VRIJEDNOSTI = "Migrirana stara vrijednost po retku."


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _loads(value: Any) -> Any:
    if not value:
        return None
    try:
        return json.loads(str(value))
    except (TypeError, ValueError):
        return None


def _sada() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _parametri(godina: int, nadmetanje_id: int | None) -> dict[str, Any]:
    return {
        "godina": int(godina),
        "opseg": "nadmetanje" if nadmetanje_id is not None else "godina",
        "nadmetanje_id": nadmetanje_id,
    }


def get_backfill_preview(
    data_dir: str | Path, godina: int, nadmetanje_id: int | None = None
) -> dict[str, Any]:
    """Pregled opsega backfilla. Ne mijenja nijedan podatak."""
    conn = get_connection(init_db(data_dir))
    try:
        grupe = list_backfill_grupe_u_opsegu(conn, godina, nadmetanje_id)
        odustalo = [g for g in grupe if int(g.get("odustao") or 0) == 1]
        stare = [g for g in grupe if g.get("franko_sumska_cesta_ukupno") is not None]
        izracunato_ids = {
            int(row[0])
            for row in conn.execute(
                "SELECT grupa_id FROM izracun_rezultat WHERE status IN ('izracunato','rucno')"
            ).fetchall()
        }
        nadmetanja = []
        if nadmetanje_id is None:
            nadmetanja = [
                {
                    "id": int(row["id"]),
                    "broj_nadmetanja": row["broj_nadmetanja"],
                    "datum_nadmetanja": row["datum_nadmetanja"],
                    "broj_grupa": int(row["broj_grupa"]),
                }
                for row in conn.execute(
                    """
                    SELECT n.id, n.broj_nadmetanja, n.datum_nadmetanja, COUNT(g.id) AS broj_grupa
                    FROM nadmetanja n
                    JOIN grupe_prodane g ON g.nadmetanje_id = n.id
                    WHERE n.godina = ?
                    GROUP BY n.id
                    ORDER BY CAST(n.broj_nadmetanja AS INTEGER), n.id
                    """,
                    (int(godina),),
                ).fetchall()
            ]
        return {
            **_parametri(godina, nadmetanje_id),
            "prodano": len(grupe),
            "neprodano": broj_neprodanih_grupa(conn, godina, nadmetanje_id),
            "odustalo": len(odustalo),
            "stare_vrijednosti": len(stare),
            "postojeci_izracuni": sum(1 for g in grupe if int(g["id"]) in izracunato_ids),
            "za_obradu": len(grupe) - len(odustalo),
            "izracuni_nadmetanja": nadmetanja,
            "promjene_podataka": False,
        }
    finally:
        conn.close()


def _izracunaj_grupu(conn, grupa: dict[str, Any], izracunato_at: str) -> dict[str, Any]:
    """Koristi rekapitulaciju Paketa ako postoji potvrdena veza, inace legacy ulaz."""
    if get_potvrdena_veza_za_grupu(conn, int(grupa["id"])) is not None:
        return izracunaj_grupu_iz_paketa(conn, grupa, izracunato_at=izracunato_at)
    return izracunaj_grupu(conn, grupa, izracunato_at=izracunato_at)


def _migrirana_stara_vrijednost(
    result: dict[str, Any], stara_vrijednost: float, izracunato_at: str
) -> dict[str, Any]:
    """Staru per-row vrijednost prenosi u novi model kao rucni iznos, a auto u trag."""
    automatska = result.get("vrijednost_ps") if result.get("status") == "izracunato" else None
    return {
        "grupa_id": int(result["grupa_id"]),
        "status": "rucno",
        "razlog": NAPOMENA_STARE_VRIJEDNOSTI,
        "razlozi": [],
        "vrijednost_ps": float(stara_vrijednost),
        "stavke": list(result.get("stavke") or []),
        "cjenik_verzija_id": result.get("cjenik_verzija_id"),
        "izracunato_at": izracunato_at,
        "rucna_vrijednost_ps": float(stara_vrijednost),
        "automatska_vrijednost_ps": automatska,
        "automatski_status": result.get("status"),
        "automatski_razlog": result.get("razlog"),
        "rucno_potvrdio": "migracija",
        "rucno_potvrdeno_at": izracunato_at,
    }


def _obradi_grupu(
    conn,
    run_id: int,
    grupa: dict[str, Any],
    *,
    zamijeni: bool = False,
) -> dict[str, Any]:
    """Izračuna jednu Grupu i sprema rezultat + ishod u jednoj transakciji."""
    grupa_id = int(grupa["id"])
    dogodilo_at = _sada()
    detalji: dict[str, Any] = {"izvor": "nepoznat"}
    result: dict[str, Any] | None = None
    vrsta_dogadaja: str | None = None
    podaci_extra: dict[str, Any] = {"run_id": run_id}

    if int(grupa.get("odustao") or 0) == 1:
        status = "preskoceno"
        razlog = "odustao"
        vrijednost = None
        detalji = {"izvor": "preskoceno", "napomena": "Grupa je odustala; nije izracunata."}
    else:
        try:
            result = _izracunaj_grupu(conn, grupa, dogodilo_at)
            detalji["izvor"] = (
                "paket" if get_potvrdena_veza_za_grupu(conn, grupa_id) is not None else "legacy"
            )
            podaci_extra["izvor_izracuna"] = detalji["izvor"]
            stara = grupa.get("franko_sumska_cesta_ukupno")
            prethodno = conn.execute(
                "SELECT status FROM izracun_rezultat WHERE grupa_id=?", (grupa_id,)
            ).fetchone()
            if (
                stara is not None
                and (prethodno is None or str(prethodno["status"]) != "rucno")
            ):
                result = _migrirana_stara_vrijednost(result, float(stara), dogodilo_at)
                vrsta_dogadaja = "migracija"
                detalji.update({
                    "migrirana_stara_vrijednost": float(stara),
                    "izvor_kolona": IZVOR_STARE_VRIJEDNOSTI,
                    "automatska_vrijednost_ps": result.get("automatska_vrijednost_ps"),
                })
                podaci_extra.update({
                    "stara_vrijednost_ps": float(stara),
                    "izvor_kolona": IZVOR_STARE_VRIJEDNOSTI,
                })
            status = str(result["status"])
            razlog = result.get("razlog")
            vrijednost = result.get("vrijednost_ps")
        except Exception as exc:
            conn.rollback()
            _zabiljezi_gresku_izracuna(
                conn,
                grupa_id,
                izvor="backfill",
                dogodilo_at=dogodilo_at,
                greska=exc,
            )
            conn.rollback()
            result = None
            status = "greska"
            razlog = f"{type(exc).__name__}: {exc}"
            vrijednost = None
            detalji["izvor"] = "greska"

    conn.execute("BEGIN IMMEDIATE")
    if result is not None:
        _spremi_izracun_s_tragom(
            conn,
            result,
            izvor="backfill",
            vrsta_dogadaja=vrsta_dogadaja,
            podaci_extra=podaci_extra,
        )
    zapis = {
        "run_id": run_id,
        "grupa_id": grupa_id,
        "status": status,
        "razlog": razlog,
        "vrijednost_ps": vrijednost,
        "dogodilo_at": dogodilo_at,
        "detalji_json": _dumps(detalji),
    }
    if zamijeni:
        update_backfill_run_grupa(conn, run_id, grupa_id, zapis, commit=False)
    else:
        insert_backfill_run_grupa(conn, zapis, commit=False)
    _azuriraj_brojace(conn, run_id)
    conn.commit()
    return zapis


def _prekid_zatrazen(conn, run_id: int) -> bool:
    row = conn.execute(
        "SELECT prekid_zatrazen FROM backfill_run WHERE id=?", (int(run_id),)
    ).fetchone()
    return bool(row and row["prekid_zatrazen"])


def _trajanje(zapoceto_at: Any, zavrseno_at: str) -> float:
    try:
        return round(
            (datetime.fromisoformat(zavrseno_at) - datetime.fromisoformat(str(zapoceto_at))).total_seconds(),
            3,
        )
    except (TypeError, ValueError):
        return 0.0


def _zavrsi_run(conn, run_id: int, status: str, *, prekid_razlog: str | None = None) -> None:
    zavrseno_at = _sada()
    run = get_backfill_run(conn, run_id)
    _azuriraj_brojace(conn, run_id)
    podaci: dict[str, Any] = {
        "status": status,
        "prekid_zatrazen": 0,
        "zavrseno_at": zavrseno_at,
        "trajanje_sekundi": _trajanje(run["zapoceto_at"] if run else None, zavrseno_at),
    }
    if status == "prekinut":
        podaci["prekid_razlog"] = prekid_razlog or "korisnik"
    else:
        podaci["prekid_razlog"] = None
    update_backfill_run(conn, run_id, podaci, commit=True)


def _oznaci_nedovrsene(conn, zavrseno_at: str | None = None) -> int:
    """Neočekivano zatvoreni runovi postaju vidljivi kao prekinuti."""
    zavrseno_at = zavrseno_at or _sada()
    runovi = conn.execute(
        "SELECT id, zapoceto_at, prekid_zatrazen FROM backfill_run WHERE status='u_toku'"
    ).fetchall()
    for run in runovi:
        update_backfill_run(
            conn,
            int(run["id"]),
            {
                "status": "prekinut",
                "zavrseno_at": zavrseno_at,
                "trajanje_sekundi": _trajanje(run["zapoceto_at"], zavrseno_at),
                "prekid_razlog": "korisnik" if run["prekid_zatrazen"] else "neočekivano_zatvaranje",
            },
            commit=True,
        )
    return len(runovi)


def oznaci_nedovrsene_runove(data_dir: str | Path) -> int:
    conn = get_connection(init_db(data_dir))
    try:
        return _oznaci_nedovrsene(conn)
    finally:
        conn.close()


def pokreni_backfill(
    data_dir: str | Path,
    godina: int,
    *,
    nadmetanje_id: int | None = None,
    potvrdi: bool = False,
) -> dict[str, Any]:
    """Pokrene backfill u zadanom opsegu. Svaka Grupa se sprema u zasebnoj transakciji."""
    if not potvrdi:
        raise ValueError("Potvrdite pokretanje backfilla prije promjene podataka.")
    parametri = _parametri(godina, nadmetanje_id)
    conn = get_connection(init_db(data_dir))
    try:
        grupe = list_backfill_grupe_u_opsegu(conn, godina, nadmetanje_id)
        parametri["neprodano_izvan_opsega"] = broj_neprodanih_grupa(
            conn, godina, nadmetanje_id
        )
        zapoceto_at = _sada()
        run_id = insert_backfill_run(
            conn,
            {
                **parametri,
                "parametri_json": _dumps(parametri),
                "status": "u_toku",
                "zapoceto_at": zapoceto_at,
                "ukupno_grupa": len(grupe),
            },
            commit=True,
        )

        for grupa in grupe:
            if _prekid_zatrazen(conn, run_id):
                break
            if get_backfill_run_grupa(conn, run_id, int(grupa["id"])) is not None:
                continue  # vec obradeno u ovom runu; nastavak ne duplicira zapise
            _obradi_grupu(conn, run_id, grupa)

        prekinut = _prekid_zatrazen(conn, run_id)
        _zavrsi_run(conn, run_id, "prekinut" if prekinut else "zavrsen")
        return get_backfill_izvjestaj(data_dir, run_id) or {}
    finally:
        conn.close()


def zaustavi_backfill(data_dir: str | Path, run_id: int) -> dict[str, Any]:
    """Zatraži prekid: tekuća Grupa se dovršava, a run prelazi u `prekinut`."""
    conn = get_connection(init_db(data_dir))
    try:
        run = get_backfill_run(conn, run_id)
        if run is None:
            raise ValueError("Backfill run ne postoji.")
        if str(run["status"]) != "u_toku":
            raise ValueError("Run nije u tijeku; nema što prekinuti.")
        update_backfill_run(
            conn,
            run_id,
            {"prekid_zatrazen": 1, "prekid_razlog": "korisnik"},
            commit=True,
        )
        return get_backfill_izvjestaj(data_dir, run_id) or {}
    finally:
        conn.close()


def nastavi_backfill(
    data_dir: str | Path, run_id: int, *, potvrdi: bool = False
) -> dict[str, Any]:
    """Nastavlja prekinuti run iz istog opsega, bez ponovne obrade dovršenih Grupa."""
    if not potvrdi:
        raise ValueError("Potvrdite nastavak backfilla.")
    conn = get_connection(init_db(data_dir))
    try:
        run = get_backfill_run(conn, run_id)
        if run is None:
            raise ValueError("Backfill run ne postoji.")
        if str(run["status"]) == "u_toku":
            _oznaci_nedovrsene(conn)
            run = get_backfill_run(conn, run_id)
        if str(run["status"]) != "prekinut":
            raise ValueError("Nastavak je moguć samo za prekinuti run.")

        parametri = _loads(run.get("parametri_json")) or _parametri(
            int(run["godina"]), run.get("nadmetanje_id")
        )
        grupe = list_backfill_grupe_u_opsegu(
            conn, parametri.get("godina", run["godina"]), parametri.get("nadmetanje_id")
        )
        obradene = {
            int(row["grupa_id"])
            for row in conn.execute(
                "SELECT grupa_id FROM backfill_run_grupa WHERE run_id=?", (int(run_id),)
            ).fetchall()
        }
        update_backfill_run(
            conn,
            run_id,
            {"status": "u_toku", "prekid_zatrazen": 0, "prekid_razlog": None},
            commit=True,
        )
        for grupa in grupe:
            if int(grupa["id"]) in obradene:
                continue
            if _prekid_zatrazen(conn, run_id):
                break
            _obradi_grupu(conn, run_id, grupa)

        prekinut = _prekid_zatrazen(conn, run_id)
        _zavrsi_run(conn, run_id, "prekinut" if prekinut else "zavrsen")
        return get_backfill_izvjestaj(data_dir, run_id) or {}
    finally:
        conn.close()


def ponovi_greske(
    data_dir: str | Path,
    run_id: int,
    *,
    grupa_id: int | None = None,
    potvrdi: bool = False,
) -> dict[str, Any]:
    """Ponovno obrađuje samo Grupe koje su u runu pale zbog greške."""
    if not potvrdi:
        raise ValueError("Potvrdite ponovni pokušaj.")
    conn = get_connection(init_db(data_dir))
    try:
        run = get_backfill_run(conn, run_id)
        if run is None:
            raise ValueError("Backfill run ne postoji.")
        if str(run["status"]) == "u_toku":
            raise ValueError("Run je još u tijeku; ponovni pokušaj nije moguć.")
        parametri = _loads(run.get("parametri_json")) or _parametri(
            int(run["godina"]), run.get("nadmetanje_id")
        )
        grupe_u_opsegu = {
            int(g["id"]): g
            for g in list_backfill_grupe_u_opsegu(
                conn, parametri.get("godina", run["godina"]), parametri.get("nadmetanje_id")
            )
        }
        neuspjele = [
            red for red in list_backfill_run_grupe(conn, run_id)
            if str(red["status"]) == "greska"
        ]
        if grupa_id is not None:
            neuspjele = [r for r in neuspjele if int(r["grupa_id"]) == int(grupa_id)]
            if not neuspjele:
                raise ValueError("Grupa nije neuspjela u ovom runu.")
        if not neuspjele:
            raise ValueError("Nema Grupa za ponovni pokušaj.")

        for red in neuspjele:
            gid = int(red["grupa_id"])
            grupa = grupe_u_opsegu.get(gid)
            if grupa is None:
                raise ValueError("Grupa više nije u opsegu runa.")
            _obradi_grupu(conn, run_id, grupa, zamijeni=True)

        ukupno = int(run.get("ukupno_grupa") or 0)
        obradeno = int(
            conn.execute(
                "SELECT COUNT(*) FROM backfill_run_grupa WHERE run_id=?", (int(run_id),)
            ).fetchone()[0]
        )
        if obradeno >= ukupno:
            _zavrsi_run(conn, run_id, "zavrsen")
        else:
            # Prekinuti run ostaje prekinut dok se ne obrade i preostale Grupe.
            _azuriraj_brojace(conn, run_id)
            update_backfill_run(
                conn,
                run_id,
                {"prekid_razlog": run.get("prekid_razlog") or "korisnik"},
                commit=True,
            )
        return get_backfill_izvjestaj(data_dir, run_id) or {}
    finally:
        conn.close()


def _azuriraj_brojace(conn, run_id: int) -> None:
    brojevi = {
        row["status"]: int(row["broj"])
        for row in conn.execute(
            "SELECT status, COUNT(*) AS broj FROM backfill_run_grupa WHERE run_id=? GROUP BY status",
            (int(run_id),),
        ).fetchall()
    }
    ukupni_iznos = conn.execute(
        """
        SELECT COALESCE(SUM(vrijednost_ps), 0) FROM backfill_run_grupa
        WHERE run_id=? AND status IN ('izracunato','rucno')
        """,
        (int(run_id),),
    ).fetchone()[0]
    obradeno = sum(
        brojevi.get(status, 0)
        for status in ("izracunato", "rucno", "nije_izracunato", "preskoceno")
    )
    update_backfill_run(
        conn,
        run_id,
        {
            "izracunato": brojevi.get("izracunato", 0),
            "rucno": brojevi.get("rucno", 0),
            "nije_izracunato": brojevi.get("nije_izracunato", 0),
            "preskoceno": brojevi.get("preskoceno", 0),
            "broj_gresaka": brojevi.get("greska", 0),
            "obradeno_grupa": obradeno,
            "ukupni_iznos": round(float(ukupni_iznos or 0), 2),
        },
        commit=False,
    )


def get_backfill_izvjestaj(data_dir: str | Path, run_id: int) -> dict[str, Any] | None:
    conn = get_connection(init_db(data_dir))
    try:
        run = get_backfill_run(conn, run_id)
        if run is None:
            return None
        grupe = list_backfill_run_grupe(conn, run_id)
        razlozi: dict[str, int] = {}
        for grupa in grupe:
            if grupa["status"] in ("nije_izracunato", "greska", "preskoceno"):
                kod = str(grupa.get("razlog") or "nepoznat")
                if kod.startswith(("ValueError:", "Exception:", "RuntimeError:")):
                    kod = "greska"
                razlozi[kod] = razlozi.get(kod, 0) + 1
        status = str(run["status"])
        return {
            **run,
            "parametri": _loads(run.get("parametri_json")) or _parametri(
                int(run["godina"]), run.get("nadmetanje_id")
            ),
            "grupe": grupe,
            "razlozi": razlozi,
            "zavrsen": status == "zavrsen",
            "moze_nastaviti": status == "prekinut",
            "moze_ponoviti": int(run.get("broj_gresaka") or 0) > 0 and status != "u_toku",
        }
    finally:
        conn.close()


def list_backfill_izvjestaji(data_dir: str | Path, godina: int | None = None) -> list[dict[str, Any]]:
    conn = get_connection(init_db(data_dir))
    try:
        _oznaci_nedovrsene(conn)
        runs = list_backfill_runs(conn, godina)
        for run in runs:
            run["parametri"] = _loads(run.get("parametri_json")) or _parametri(
                int(run["godina"]), run.get("nadmetanje_id")
            )
        return runs
    finally:
        conn.close()
