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
    list_odustale_grupe,
    list_prodane_grupe,
    set_odustajanje,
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
    pairs: dict[tuple[int, str], dict[str, list[Path]]] = {}
    issues: list[dict[str, Any]] = []
    if not base.exists() or not base.is_dir():
        return [], [{"godina": None, "broj_nadmetanja": "", "status": "greska", "poruka": f"Izvorna mapa ne postoji: {base}"}]

    for path in sorted(base.rglob("*.pdf")):
        detected = _detect_kind(path)
        if not detected:
            continue
        kind, godina, broj = detected
        pairs.setdefault((godina, broj), {}).setdefault(kind, []).append(path)

    complete: list[dict[str, Any]] = []
    for (godina, broj), files in sorted(pairs.items()):
        chosen: dict[str, Path] = {}
        for kind in ("objava", "zapisnik"):
            candidates = files.get(kind, [])
            # "Izmjena objave" je dodatak za druge USP-ove; ako postoji osnovna
            # objava, nju koristimo kao izvor za Ogulin (inače bi uvoz pukao).
            preferred = [p for p in candidates if "izmjen" not in p.name.lower()]
            if len(preferred) == 1:
                chosen[kind] = preferred[0]
            elif not preferred and len(candidates) == 1:
                chosen[kind] = candidates[0]
            elif len(candidates) > 1:
                issues.append({"godina": godina, "broj_nadmetanja": broj, "status": "greska", "poruka": f"Visestruke datoteke za {kind}: {', '.join(p.name for p in candidates)}"})
        objava = chosen.get("objava")
        zapisnik = chosen.get("zapisnik")
        if not objava or not zapisnik:
            if any(i["godina"] == godina and i["broj_nadmetanja"] == broj for i in issues):
                continue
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


def _izlicitirano(prod_group: Any, kolicina_m3: float | None) -> float | None:
    winner = prod_group.winner if prod_group is not None else None
    if winner is None:
        return None
    if winner.ponudena_vrijednost_eur is not None:
        return winner.ponudena_vrijednost_eur
    if winner.isklicna_eur_m3 is None or not kolicina_m3:
        return None
    return round(winner.isklicna_eur_m3 * kolicina_m3, 2)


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

                counters: dict[tuple[int, str], int] = {}
                for line in parsed.lines:
                    notice = line.notice
                    minutes = line.minutes
                    winner = line.winner
                    key = (notice.rb, notice.sumarija)
                    counters[key] = counters.get(key, 0) + 1
                    rb_stavke = counters[key]
                    izlicitirano_eur = (
                        line.izlicitirano_eur
                        if line.izlicitirano_eur is not None
                        else _izlicitirano(minutes, notice.kolicina_m3)
                    )
                    izlicitirano_eur_m3 = None
                    if izlicitirano_eur is not None and notice.kolicina_m3:
                        izlicitirano_eur_m3 = round(izlicitirano_eur / notice.kolicina_m3, 2)
                    manual_key = (notice.rb, notice.sumarija, rb_stavke)
                    if winner is not None:
                        kept = manual.get(manual_key, {})
                        insert_grupa_prodana(
                            conn,
                            nadmetanje_id,
                            {
                                "rb_grupa": notice.rb,
                                "sumarija": notice.sumarija,
                                "rb_stavke": rb_stavke,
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
                                "posto_iznad_pocetne": winner.posto_iznad_pocetne,
                                "izlicitirano_eur": izlicitirano_eur,
                                "izlicitirano_eur_m3": izlicitirano_eur_m3,
                                "kupac_naziv": winner.naziv_kupca,
                                "kupac_oib": winner.oib,
                                "franko_sumska_cesta_ukupno": kept.get("franko_sumska_cesta_ukupno"),
                                "napomena": kept.get("napomena"),
                                "odustao": int(kept.get("odustao") or 0),
                            },
                        )
                    else:
                        kept_n = manual_neprodane.get(manual_key, {})
                        insert_grupa_neprodana(
                            conn,
                            nadmetanje_id,
                            {
                                "rb_grupa": notice.rb,
                                "sumarija": notice.sumarija,
                                "rb_stavke": rb_stavke,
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


def _as_neprodano(odustale: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Prikazi odustala prodana linija kao neprodano (kupac je odustao)."""
    out = []
    for row in odustale:
        item = dict(row)
        item["razlog"] = "odustajanje"
        out.append(item)
    return out


def get_groups_overview(data_dir: str | Path = "data", godina: int | None = None) -> dict[str, Any]:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        year = int(godina) if godina is not None else __import__("datetime").datetime.now().year
        return {
            "godina": year,
            "prodano": list_prodane_grupe(conn, year),
            "neprodano": list_neprodane_grupe(conn, year) + _as_neprodano(list_odustale_grupe(conn, year)),
        }
    finally:
        conn.close()


def get_dashboard_data(
    data_dir: str | Path = "data",
    godina: int | None = None,
    *,
    nadmetanje_id: int | None = None,
    mjesto_prodaje: str | None = None,
    sumarija: str | None = None,
    rb_grupa: int | None = None,
    vrsta_drva: str | None = None,
    kds: str | None = None,
    kupac: str | None = None,
    izracun_status: str | None = None,
    izracun_razlog: str | None = None,
    samo_neizracunate: bool = False,
) -> dict[str, Any]:
    from app.services.dashboard_service import build_dashboard, grupa_je_obradena
    from app.storage.repo import (
        list_filter_options,
        list_nadmetanja_log,
        list_neprodane_filtered,
        list_odustale_grupe,
        list_prodane_filtered,
    )

    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        year = int(godina) if godina is not None else __import__("datetime").datetime.now().year
        sve_prodano = list_prodane_filtered(conn, year)
        prodano = sve_prodano
        if nadmetanje_id is not None:
            prodano = [row for row in prodano if int(row["nadmetanje_id"]) == int(nadmetanje_id)]
        if mjesto_prodaje:
            prodano = [row for row in prodano if row.get("mjesto_prodaje") == mjesto_prodaje]
        if sumarija:
            prodano = [row for row in prodano if row.get("sumarija") == sumarija]
        if rb_grupa is not None:
            prodano = [row for row in prodano if int(row["rb_grupa"]) == int(rb_grupa)]
        if vrsta_drva:
            prodano = [row for row in prodano if row.get("vrsta_drva") == vrsta_drva]
        if kds:
            prodano = [row for row in prodano if row.get("kds") == kds]
        if kupac:
            prodano = [row for row in prodano if row.get("kupac_naziv") == kupac]
        if izracun_status:
            dopusteni_statusi = {"izracunato", "rucno", "nije_izracunato"}
            if izracun_status not in dopusteni_statusi:
                raise ValueError(f"Nedopušten status izračuna za filter: {izracun_status!r}.")
            if izracun_status == "nije_izracunato":
                prodano = [row for row in prodano if not grupa_je_obradena(row)]
            else:
                prodano = [row for row in prodano if row.get("izracun_status") == izracun_status]
        if izracun_razlog:
            prodano = [row for row in prodano if row.get("izracun_razlog") == izracun_razlog]
        if samo_neizracunate:
            prodano = [row for row in prodano if not grupa_je_obradena(row)]
        neprodano = list_neprodane_filtered(conn, year, sumarija=sumarija or None) + _as_neprodano(
            list_odustale_grupe(conn, year, sumarija=sumarija or None)
        )
        if kupac or izracun_status or izracun_razlog or samo_neizracunate:
            neprodano = []
        else:
            if nadmetanje_id is not None:
                neprodano = [
                    row for row in neprodano if int(row["nadmetanje_id"]) == int(nadmetanje_id)
                ]
            if mjesto_prodaje:
                neprodano = [
                    row for row in neprodano if row.get("mjesto_prodaje") == mjesto_prodaje
                ]
            if rb_grupa is not None:
                neprodano = [
                    row for row in neprodano if int(row["rb_grupa"]) == int(rb_grupa)
                ]
            if vrsta_drva:
                neprodano = [row for row in neprodano if row.get("vrsta_drva") == vrsta_drva]
            if kds:
                neprodano = [row for row in neprodano if row.get("kds") == kds]
        options = list_filter_options(conn, year)
        options.update(
            {
                "nadmetanja": [
                    {
                        "id": int(row["id"]),
                        "broj_nadmetanja": str(row["broj_nadmetanja"]),
                    }
                    for row in list_nadmetanja_log(conn, year)
                ],
                "mjesta_prodaje": sorted(
                    {str(row["mjesto_prodaje"]) for row in sve_prodano if row.get("mjesto_prodaje")}
                ),
                "rb_grupe": sorted({int(row["rb_grupa"]) for row in sve_prodano}),
                "vrste_drva": sorted(
                    {str(row["vrsta_drva"]) for row in sve_prodano if row.get("vrsta_drva")}
                ),
                "kds": sorted({str(row["kds"]) for row in sve_prodano if row.get("kds")}),
                "izracun_statusi": ("izracunato", "rucno", "nije_izracunato"),
                "izracun_razlozi": sorted(
                    {
                        str(row["izracun_razlog"])
                        for row in sve_prodano
                        if row.get("izracun_razlog")
                    }
                ),
            }
        )
        dashboard = build_dashboard(prodano, neprodano)
        return {
            "godina": year,
            "prodano": prodano,
            "neprodano": neprodano,
            "options": options,
            "dashboard": dashboard,
            "filters": {
                "nadmetanje_id": nadmetanje_id,
                "mjesto_prodaje": mjesto_prodaje or "",
                "sumarija": sumarija or "",
                "rb_grupa": rb_grupa,
                "vrsta_drva": vrsta_drva or "",
                "kds": kds or "",
                "kupac": kupac or "",
                "izracun_status": izracun_status or "",
                "izracun_razlog": izracun_razlog or "",
                "samo_neizracunate": samo_neizracunate,
            },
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


def save_odustajanje(data_dir: str | Path, grupa_id: int, odustao: bool) -> None:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        set_odustajanje(conn, grupa_id, odustao)
    finally:
        conn.close()
