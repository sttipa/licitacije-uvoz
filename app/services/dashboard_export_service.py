from __future__ import annotations

from datetime import datetime
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font

from app.services.dashboard_service import grupa_je_obradena


FILTER_LABELS = {
    "nadmetanje_id": "Nadmetanje ID",
    "mjesto_prodaje": "Mjesto prodaje",
    "sumarija": "Šumarija",
    "rb_grupa": "RB grupe",
    "vrsta_drva": "Vrsta drva",
    "kds": "KDS",
    "kupac": "Kupac",
    "izracun_status": "Status izračuna",
    "izracun_razlog": "Razlog",
}

GROUP_COLUMNS = (
    ("Grupa ID", "id"),
    ("Godina", "godina"),
    ("Nadmetanje", "broj_nadmetanja"),
    ("Mjesto prodaje / JLS", "mjesto_prodaje"),
    ("Šumarija", "sumarija"),
    ("RB grupe", "rb_grupa"),
    ("RB stavke", "rb_stavke"),
    ("Vrsta drva", "vrsta_drva"),
    ("KDS", "kds"),
    ("Količina m3", "kolicina_m3"),
    ("Početna EUR", "pocetna_eur"),
    ("Izlicitirano EUR", "izlicitirano_eur"),
    ("Kupac", "kupac_naziv"),
    ("Vrijednost PS EUR", "vrijednost_ps_izracun"),
    ("Ručna vrijednost PS EUR", "rucna_vrijednost_ps_izracun"),
    ("Plaćeno više EUR", "_placeno_vise"),
    ("Status", "_status"),
    ("Razlog", "_razlog"),
    ("Razrada razloga", "izracun_razlozi"),
    ("ID verzije cjenika", "izracun_cjenik_verzija_id"),
    ("Verzija cjenika", "izracun_cjenik_naziv"),
    ("Primjena cjenika od", "izracun_cjenik_datum_primjene"),
)


def _safe_cell(value: Any) -> Any:
    if isinstance(value, str):
        if value.startswith(("\t", "\r", "\n")) or value.lstrip(" \t\r\n").startswith(
            ("=", "+", "-", "@")
        ):
            return "'" + value
    if isinstance(value, (list, tuple, set)):
        return ", ".join(str(item) for item in value)
    return value


def _group_cell(row: dict[str, Any], key: str) -> Any:
    processed = grupa_je_obradena(row)
    if key == "_status":
        return row.get("izracun_status") if processed else "nije_izracunato"
    if key == "_razlog":
        if row.get("izracun_razlog"):
            return row["izracun_razlog"]
        if not row.get("izracun_status"):
            return "Izračun nije pokrenut."
        if not processed:
            return "Nema uporabljivog iznosa."
        return None
    if key == "_placeno_vise":
        if processed and row.get("izlicitirano_eur") is not None:
            return round(float(row["izlicitirano_eur"]) - float(row["vrijednost_ps_izracun"]), 2)
        return None
    if key == "vrijednost_ps_izracun" and not processed:
        return None
    if key == "rucna_vrijednost_ps_izracun" and not processed:
        return None
    if key == "izracun_razlozi":
        return "; ".join(
            f"{item.get('kod')}{': ' + item['opis'] if item.get('opis') else ''}"
            for item in row.get(key) or []
        )
    return row.get(key)


def _style_header(sheet) -> None:
    for cell in sheet[1]:
        cell.font = Font(bold=True)


def export_dashboard_xlsx(data: dict[str, Any]) -> bytes:
    dashboard = data["dashboard"]
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Sažetak"
    summary.append(("Izvoz nadzorne ploče", None))
    summary.append(("Godina", data["godina"]))
    summary.append(("Vrijeme izvoza", datetime.now().astimezone().isoformat(timespec="seconds")))
    summary.append(("Broj grupa", dashboard["totals"]["ukupno_grupa"]))
    summary.append(("Obrađeno grupa", dashboard["totals"]["izracunato_grupa"]))
    summary.append(("Neobrađeno grupa", dashboard["totals"]["nije_izracunato_grupa"]))
    summary.append(("Pokrivenost %", dashboard["totals"]["pokrivenost_pct"]))
    summary.append(("Ukupna količina m3", dashboard["totals"]["kolicina_m3"]))
    summary.append(("Ukupno izlicitirano EUR", dashboard["totals"]["izlicitirano_eur"]))
    summary.append(("Ukupno vrijednost PS EUR", dashboard["totals"]["vrijednost_ps_izracun"]))
    summary.append(("Plaćeno više EUR", dashboard["totals"]["placeno_vise"]))
    summary.append(("Neprodane grupe", dashboard["neprodano_count"]))
    summary.append(("", ""))
    summary.append(("Filter", "Vrijednost"))
    _style_header(summary)
    for key, label in FILTER_LABELS.items():
        value = data["filters"].get(key)
        if value not in (None, ""):
            summary.append((_safe_cell(label), _safe_cell(str(value))))
    summary.append(("", ""))
    summary.append(("Status", "Broj grupa"))
    for status, count in dashboard["izracun_statusi"].items():
        summary.append((_safe_cell(status), count))
    summary.append(("", ""))
    summary.append(("Razlog", "Broj grupa"))
    for reason, count in dashboard["izracun_razlozi"].items():
        if count:
            summary.append((_safe_cell(reason), count))

    cjenik_versions = {}
    for row in data["prodano"]:
        version_id = row.get("izracun_cjenik_verzija_id")
        if version_id is not None:
            cjenik_versions[version_id] = (
                row.get("izracun_cjenik_naziv") or "",
                row.get("izracun_cjenik_datum_primjene") or "",
            )
    summary.append(("", ""))
    summary.append(("Verzija cjenika ID", "Verzija cjenika", "Primjena od"))
    for version_id, (name, effective_date) in sorted(cjenik_versions.items()):
        summary.append((version_id, _safe_cell(name), _safe_cell(effective_date)))

    groups = workbook.create_sheet("Grupe")
    groups.append([label for label, _ in GROUP_COLUMNS])
    _style_header(groups)
    for row in data["prodano"]:
        groups.append([_safe_cell(_group_cell(row, key)) for _, key in GROUP_COLUMNS])
    groups.freeze_panes = "A2"
    groups.auto_filter.ref = groups.dimensions

    output = BytesIO()
    workbook.save(output)
    return output.getvalue()
