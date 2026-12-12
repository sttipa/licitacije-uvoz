from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.parser import ParseError, parse_auction
from app.storage.db import get_connection, init_db
from app.storage.pdf_store import store_pdf
from app.storage.repo import (
    delete_parsed_records,
    get_manual_fields_map,
    get_manual_neprodane_map,
    get_nadmetanje_by_key,
    insert_grupa_neprodana,
    insert_grupa_prodana,
    insert_nadmetanje_log,
    list_neprodane_grupe,
    list_prodane_grupe,
    update_nadmetanje_log,
)

OBJAVA_RE = re.compile(r"objava\D*(20\d{2})[-_ ]?(\d{1,3})", re.IGNORECASE)
ZAPISNIK_RE = re.compile(r"zapisnik\D*(20\d{2})[-_ ]?(\d{1,3})", re.IGNORECASE)


def _detect_kind(path: Path) -> tuple[str, int, str] | None:
    name = path.name
    m = OBJAVA_RE.search(name)
    if m:
        return "objava", int(m.group(1)), str(int(m.group(2)))
    m = ZAPISNIK_RE.search(name)
    if m:
        return "zapisnik", int(m.group(1)), str(int(m.group(2)))
    m = re.search(r"(20\d{2})[-_ ](\d{1,3})", name)
    if not m:
        return None
    lower = name.lower()
    kind = "objava" if "objav" in lower else "zapisnik" if "zapis" in lower else None
    if kind is None:
        return None
    return kind, int(m.group(1)), str(int(m.group(2)))


def discover_local_auction_files(source_dir: str | Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    base = Path(source_dir)
    pairs: dict[tuple[int, str], dict[str, Path]] = {}
    issues: list[dict[str, Any]] = []
    if not base.exists() or not base.is_dir():
        return [], [{"godina": None, "broj_nadmetanja": "", "status": "greska", "poruka": f"Izvorna mapa ne postoji: {base}"}]

    for path in sorted(base.rglob("*.pdf")):
        detected = _detect_kind(path)
        if not detected:
            continue
        kind, godina, broj = detected
        key = (godina, broj)
        pairs.setdefault(key, {})
        if kind in pairs[key] and pairs[key][kind] != path:
            issues.append({"godina": godina, "broj_nadmetanja": broj, "status": "greska", "poruka": f"Visestruke datoteke za {kind}: {path.name}"})
            continue
        pairs[key][kind] = path

    complete: list[dict[str, Any]] = []
    for (godina, broj), files in sorted(pairs.items()):
        objava = files.get("objava")
        zapisnik = files.get("zapisnik")
        if not objava or not zapisnik:
            missing = "objava" if not objava else "zapisnik"
            issues.append({"godina": godina, "broj_nadmetanja": broj, "status": "preskoceno", "poruka": f"Nedostaje {missing} PDF."})
            continue
        complete.append(
            {
                "godina": godina,
                "broj_nadmetanja": broj,
                "objava_path": str(objava),
                "zapisnik_path": str(zapisnik),
            }
        )
    return complete, issues


def _store_pdf(source: str | Path, data_dir: str | Path, godina: int, broj_nadmetanja: str) -> str:
    return store_pdf(source, data_dir, godina, broj_nadmetanja)


def _find_notice_for_group(notice_groups: list[Any], rb: int):
    for group in notice_groups:
        if group.rb == rb:
            return group
    return None


def _izlicitirano(prod_group: Any) -> float | None:
    winner = prod_group.winner
    if winner is None:
        return None
    if winner.ponudena_vrijednost_eur is not None:
        return winner.ponudena_vrijednost_eur
    return round(winner.isklicna_eur_m3 * prod_group.kolicina_m3, 2)


def import_local_folder(source_dir: str | Path, data_dir: str | Path = "data", *, confirm_overwrite: bool = False) -> dict[str, Any]:
    db_path = init_db(data_dir)
    complete, issues = discover_local_auction_files(source_dir)

    conn = get_connection(db_path)
    summary = {"uvezeno": 0, "preskoceno": 0, "greska": 0, "nema_ogulin_podataka": 0, "za_potvrdu": []}
    results: list[dict[str, Any]] = list(issues)
    for item in issues:
        status = item.get("status")
        if status in summary:
            summary[status] += 1

    def _begin() -> None:
        conn.commit()  # end any implicit read txn
        conn.execute("BEGIN IMMEDIATE")

    try:
        for item in complete:
            godina = int(item["godina"])
            broj = str(item["broj_nadmetanja"])
            objava_path = item["objava_path"]
            zapisnik_path = item["zapisnik_path"]
            existing = get_nadmetanje_by_key(conn, godina, broj)
            if existing and not confirm_overwrite and existing["status"] != "greska":
                summary["za_potvrdu"].append({"godina": godina, "broj_nadmetanja": broj})
                results.append({"godina": godina, "broj_nadmetanja": broj, "status": "preskoceno", "poruka": "Nadmetanje već postoji; potreban je ponovni uvoz s potvrdom."})
                summary["preskoceno"] += 1
                continue

            datum_provjere = __import__("datetime").datetime.now().isoformat(timespec="seconds")
            try:
                parsed = parse_auction(objava_path, zapisnik_path)
            except ParseError as exc:
                msg = str(exc)
                # Objave bez Ogulin sekcije su valjan slučaj (FR-5): ne diramo postojeći zapis.
                if ("nije pronađena ni jedna" in msg or "nije pronadena ni jedna" in msg) and "Ogulin" in msg:
                    _begin()
                    try:
                        record = {
                            "godina": godina,
                            "broj_nadmetanja": broj,
                            "datum_nadmetanja": None,
                            "datum_provjere": datum_provjere,
                            "status": "nema_ogulin_podataka",
                            "pdf_objava_putanja": _store_pdf(objava_path, data_dir, godina, broj),
                            "pdf_zapisnik_putanja": _store_pdf(zapisnik_path, data_dir, godina, broj),
                            "napomena": msg,
                        }
                        if existing:
                            update_nadmetanje_log(conn, int(existing["id"]), record, commit=False)
                            delete_parsed_records(conn, int(existing["id"]), commit=False)
                        else:
                            insert_nadmetanje_log(conn, record, commit=False)
                        conn.commit()
                    except Exception:
                        conn.rollback()
                        raise
                    results.append({"godina": godina, "broj_nadmetanja": broj, "status": "nema_ogulin_podataka", "poruka": msg})
                    summary["nema_ogulin_podataka"] += 1
                    continue

                # Na parse grešci ne diramo postojeće ispravne podatke; bilježimo grešku samo za novi zapis.
                if existing:
                    results.append({"godina": godina, "broj_nadmetanja": broj, "status": "greska", "poruka": f"Parsiranje nije uspjelo, postojeci podaci nisu mijenjani: {exc}"})
                    summary["greska"] += 1
                    continue
                _begin()
                try:
                    insert_nadmetanje_log(
                        conn,
                        {
                            "godina": godina,
                            "broj_nadmetanja": broj,
                            "datum_nadmetanja": None,
                            "datum_provjere": datum_provjere,
                            "status": "greska",
                            "pdf_objava_putanja": None,
                            "pdf_zapisnik_putanja": None,
                            "napomena": str(exc),
                        },
                        commit=False,
                    )
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
                results.append({"godina": godina, "broj_nadmetanja": broj, "status": "greska", "poruka": str(exc)})
                summary["greska"] += 1
                continue

            stored_objava = _store_pdf(objava_path, data_dir, godina, broj)
            stored_zapisnik = _store_pdf(zapisnik_path, data_dir, godina, broj)

            _begin()
            try:
                manual = get_manual_fields_map(conn, int(existing["id"])) if existing else {}
                manual_neprodane = get_manual_neprodane_map(conn, int(existing["id"])) if existing else {}
                base_record = {
                    "godina": godina,
                    "broj_nadmetanja": broj,
                    "datum_nadmetanja": None,
                    "datum_provjere": datum_provjere,
                    "status": "uvezeno",
                    "pdf_objava_putanja": stored_objava,
                    "pdf_zapisnik_putanja": stored_zapisnik,
                    "napomena": None,
                }
                if not parsed.notice_groups:
                    base_record["status"] = "nema_ogulin_podataka"
                    base_record["napomena"] = "Nema Ogulin podataka u objavi."
                    if existing:
                        update_nadmetanje_log(conn, int(existing["id"]), base_record, commit=False)
                        nadmetanje_id = int(existing["id"])
                        delete_parsed_records(conn, nadmetanje_id, commit=False)
                    else:
                        nadmetanje_id = insert_nadmetanje_log(conn, base_record, commit=False)
                    conn.commit()
                    results.append({"godina": godina, "broj_nadmetanja": broj, "status": "nema_ogulin_podataka", "poruka": base_record["napomena"]})
                    summary["nema_ogulin_podataka"] += 1
                    continue

                if existing:
                    update_nadmetanje_log(conn, int(existing["id"]), base_record, commit=False)
                    nadmetanje_id = int(existing["id"])
                    delete_parsed_records(conn, nadmetanje_id, commit=False)
                else:
                    nadmetanje_id = insert_nadmetanje_log(conn, base_record, commit=False)

                seen_prod: set[tuple[int, str]] = set()
                for prod in parsed.prodano:
                    notice = _find_notice_for_group(parsed.notice_groups, prod.rb)
                    if notice is None:
                        raise ParseError(f"Grupa {prod.rb} iz zapisnika nema par u objavi.")
                    key = (notice.rb, notice.sumarija)
                    if key in seen_prod:
                        continue
                    seen_prod.add(key)
                    izlicitirano_eur = _izlicitirano(prod)
                    winner = prod.winner
                    izlicitirano_eur_m3 = None
                    if izlicitirano_eur is not None and notice.kolicina_m3:
                        izlicitirano_eur_m3 = round(izlicitirano_eur / notice.kolicina_m3, 2)
                    kept = manual.get(key, {})
                    insert_grupa_prodana(
                        conn,
                        nadmetanje_id,
                        {
                            "rb_grupa": notice.rb,
                            "sumarija": notice.sumarija,
                            "mjesto_prodaje": notice.mjesto_prodaje,
                            "stovariste": notice.naziv_stovarista,
                            "gj": None,
                            "odjel": None,
                            "odsjek": None,
                            "vrsta_drva": notice.vrsta_drva,
                            "kds": notice.kds,
                            "kolicina_m3": notice.kolicina_m3,
                            "pocetna_eur": notice.pocetna_eur,
                            "pocetna_eur_m3": notice.pocetna_eur_m3,
                            "posto_iznad_pocetne": winner.posto_iznad_pocetne if winner else None,
                            "izlicitirano_eur": izlicitirano_eur,
                            "izlicitirano_eur_m3": izlicitirano_eur_m3,
                            "kupac_naziv": winner.naziv_kupca if winner else None,
                            "kupac_oib": winner.oib if winner else None,
                            "franko_sumska_cesta_ukupno": kept.get("franko_sumska_cesta_ukupno"),
                            "napomena": kept.get("napomena"),
                        },
                    )

                seen_neprod: set[tuple[int, str]] = set()
                for notice in parsed.neprodano:
                    nkey = (notice.rb, notice.sumarija)
                    if nkey in seen_neprod:
                        continue
                    seen_neprod.add(nkey)
                    kept_n = manual_neprodane.get(nkey, {})
                    insert_grupa_neprodana(
                        conn,
                        nadmetanje_id,
                        {
                            "rb_grupa": notice.rb,
                            "sumarija": notice.sumarija,
                            "mjesto_prodaje": notice.mjesto_prodaje,
                            "stovariste": notice.naziv_stovarista,
                            "gj": None,
                            "odjel": None,
                            "odsjek": None,
                            "vrsta_drva": notice.vrsta_drva,
                            "kds": notice.kds,
                            "kolicina_m3": notice.kolicina_m3,
                            "pocetna_eur": notice.pocetna_eur,
                            "pocetna_eur_m3": notice.pocetna_eur_m3,
                            "razlog": "nema_ponude",
                            "napomena": kept_n.get("napomena"),
                        },
                    )

                conn.commit()
                results.append({"godina": godina, "broj_nadmetanja": broj, "status": "uvezeno", "poruka": f"Prodano: {len(parsed.prodano)}, neprodano: {len(parsed.neprodano)}."})
                summary["uvezeno"] += 1
            except Exception as exc:
                conn.rollback()
                # Kod neočekivane greške pri spremanju: ne ostavljamo djelomične podatke.
                _begin()
                try:
                    record = {
                        "godina": godina,
                        "broj_nadmetanja": broj,
                        "datum_nadmetanja": None,
                        "datum_provjere": datum_provjere,
                        "status": "greska",
                        "pdf_objava_putanja": None,
                        "pdf_zapisnik_putanja": None,
                        "napomena": f"Greška pri spremanju: {exc}",
                    }
                    existing2 = get_nadmetanje_by_key(conn, godina, broj)
                    if existing2:
                        update_nadmetanje_log(conn, int(existing2["id"]), record, commit=False)
                        delete_parsed_records(conn, int(existing2["id"]), commit=False)
                    else:
                        insert_nadmetanje_log(conn, record, commit=False)
                    conn.commit()
                except Exception:
                    conn.rollback()
                results.append({"godina": godina, "broj_nadmetanja": broj, "status": "greska", "poruka": f"Greška pri spremanju: {exc}"})
                summary["greska"] += 1
    finally:
        conn.close()

    return {"results": results, "summary": summary}


def get_groups_overview(data_dir: str | Path = "data", godina: int | None = None) -> dict[str, Any]:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        year = int(godina) if godina is not None else __import__("datetime").datetime.now().year
        return {
            "godina": year,
            "prodano": list_prodane_grupe(conn, year),
            "neprodano": list_neprodane_grupe(conn, year),
        }
    finally:
        conn.close()


def get_dashboard_data(
    data_dir: str | Path = "data",
    godina: int | None = None,
    *,
    sumarija: str | None = None,
    kupac: str | None = None,
) -> dict[str, Any]:
    from app.services.dashboard_service import build_dashboard
    from app.storage.repo import list_filter_options, list_neprodane_filtered, list_prodane_filtered

    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        year = int(godina) if godina is not None else __import__("datetime").datetime.now().year
        prodano = list_prodane_filtered(conn, year, sumarija=sumarija or None, kupac=kupac or None)
        # neprodano ne filtriramo po kupcu (nema kupca), samo sumarija
        neprodano = list_neprodane_filtered(conn, year, sumarija=sumarija or None)
        options = list_filter_options(conn, year)
        dashboard = build_dashboard(prodano, neprodano)
        return {
            "godina": year,
            "prodano": prodano,
            "neprodano": neprodano,
            "options": options,
            "dashboard": dashboard,
            "filters": {"sumarija": sumarija or "", "kupac": kupac or ""},
        }
    finally:
        conn.close()


def save_franko(data_dir: str | Path, grupa_id: int, franko: float | None) -> None:
    from app.storage.repo import update_prodana_franko

    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        update_prodana_franko(conn, grupa_id, franko)
    finally:
        conn.close()
