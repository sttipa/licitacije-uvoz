from __future__ import annotations

import getpass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, urlencode

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from app.services.backfill_service import (
    get_backfill_izvjestaj,
    get_backfill_preview,
    list_backfill_izvjestaji,
    nastavi_backfill,
    oznaci_nedovrsene_runove,
    pokreni_backfill,
    ponovi_greske,
    zaustavi_backfill,
)
from app.services.import_log_service import get_import_log
from app.parser.baseline_parser import BaselineParseError
from app.services.local_import_service import (
    get_dashboard_data,
    get_groups_overview,
    import_local_folder,
    save_franko,
    save_odustajanje,
)
from app.services.izracun_service import (
    izracunaj_godinu,
    izracunaj_grupu_id_iz_paketa,
    potvrdi_odabir_cjenika,
    postavi_rucnu_vrijednost,
    ukloni_rucnu_vrijednost,
)
from app.services.regresija_service import (
    RegresijaError,
    get_status_baselinea,
    ucitaj_baseline,
    usporedi_backfill,
)
from app.services.dashboard_export_service import export_dashboard_xlsx
from app.services.portal_service import fetch_new_auctions, import_portal_auction, fetch_datum_otvaranja_for_nadmetanje
from app.services.paket_service import (
    download_paket_url,
    download_paketi_s_portala,
    import_local_paket,
    get_paketi_for_logs,
    predlozi_veze_za_nadmetanje,
    potvrdi_paket_vezu,
    razvezi_paket_vezu,
    get_rekapitulacija_overview,
    get_veze_overview,
    rucno_povezi_paket_grupu,
    ucitaj_rekapitulaciju_za_paket,
)
from app.storage.db import get_connection, init_db

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))

DASHBOARD_FILTER_KEYS = (
    "nadmetanje_id",
    "mjesto_prodaje",
    "sumarija",
    "rb_grupa",
    "vrsta_drva",
    "kds",
    "kupac",
    "izracun_status",
    "izracun_razlog",
)


def _data_dir(request: Request) -> str:
    return str(getattr(request.app.state, "data_dir", "data"))


def _dashboard_filteri(
    *,
    nadmetanje_id: int | None = None,
    mjesto_prodaje: str = "",
    sumarija: str = "",
    rb_grupa: int | None = None,
    vrsta_drva: str = "",
    kds: str = "",
    kupac: str = "",
    izracun_status: str | None = None,
    izracun_razlog: str = "",
) -> dict[str, Any]:
    return {
        "nadmetanje_id": nadmetanje_id,
        "mjesto_prodaje": mjesto_prodaje or None,
        "sumarija": sumarija or None,
        "rb_grupa": rb_grupa,
        "vrsta_drva": vrsta_drva or None,
        "kds": kds or None,
        "kupac": kupac or None,
        "izracun_status": izracun_status or None,
        "izracun_razlog": izracun_razlog or None,
    }


def _dashboard_url(path: str, godina: int, filteri: dict[str, Any]) -> str:
    params: dict[str, Any] = {"godina": int(godina)}
    params.update(
        {
            key: value
            for key, value in filteri.items()
            if key in DASHBOARD_FILTER_KEYS and value not in (None, "")
        }
    )
    return f"{path}?{urlencode(params)}"


def _years(request: Request, selected_year: int) -> list[int]:
    all_logs = get_import_log(data_dir=_data_dir(request), godina=None)
    return sorted({row["godina"] for row in all_logs} | {selected_year}, reverse=True)


def _render_uvoz(
    request: Request,
    *,
    godina: int | None = None,
    tab: str = "prodano",
    import_result=None,
    source_dir: str = "",
    portal_check=None,
):
    selected_year = godina or datetime.now().year
    logs = get_import_log(data_dir=_data_dir(request), godina=selected_year)
    years = _years(request, selected_year)
    overview = get_groups_overview(data_dir=_data_dir(request), godina=selected_year)
    status_counts = {"uvezeno": 0, "greska": 0, "nema_ogulin_podataka": 0, "preskoceno": 0}
    for row in logs:
        status = row.get("status")
        if status in status_counts:
            status_counts[status] += 1
    summary = {
        "logs": len(logs),
        "prodano": len(overview["prodano"]),
        "neprodano": len(overview["neprodano"]),
        **status_counts,
    }
    paketi_by_nadmetanje = get_paketi_for_logs(_data_dir(request), [int(r["id"]) for r in logs]) if logs else {}
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "selected_year": selected_year,
            "years": years,
            "logs": logs,
            "prodano": overview["prodano"],
            "neprodano": overview["neprodano"],
            "tab": tab if tab in {"prodano", "neprodano"} else "prodano",
            "active_page": "uvoz",
            "import_result": import_result,
            "last_import": import_result,
            "source_dir": source_dir,
            "portal_check": portal_check,
            "summary": summary,
            "filters": {"sumarija": "", "kupac": ""},
            "options": {"sumarije": [], "kupci": []},
            "dashboard": None,
            "paketi_by_nadmetanje": paketi_by_nadmetanje,
        },
    )


def _render_grupe(
    request: Request,
    *,
    godina: int | None = None,
    tab: str = "prodano",
    sumarija: str = "",
    kupac: str = "",
    samo_neizracunate: bool = False,
):
    selected_year = godina or datetime.now().year
    data = get_dashboard_data(
        data_dir=_data_dir(request),
        godina=selected_year,
        sumarija=sumarija or None,
        kupac=kupac or None,
        samo_neizracunate=samo_neizracunate,
    )
    years = _years(request, selected_year)
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "selected_year": selected_year,
            "years": years,
            "logs": [],
            "prodano": data["prodano"],
            "neprodano": data["neprodano"],
            "tab": "prodano" if samo_neizracunate else (tab if tab in {"prodano", "neprodano"} else "prodano"),
            "active_page": "grupe",
            "import_result": None,
            "source_dir": "",
            "portal_check": None,
            "summary": None,
            "filters": data["filters"],
            "options": data["options"],
            "dashboard": data["dashboard"],
            "samo_neizracunate": samo_neizracunate,
        },
    )


def _render_pivot(
    request: Request,
    *,
    godina: int | None = None,
    filteri: dict[str, Any] | None = None,
    izracun_poruka: str | None = None,
):
    selected_year = godina or datetime.now().year
    data = get_dashboard_data(
        data_dir=_data_dir(request),
        godina=selected_year,
        **(filteri or {}),
    )
    export_params = {"godina": selected_year}
    export_params.update(
        {
            key: value
            for key, value in data["filters"].items()
            if key in DASHBOARD_FILTER_KEYS and value not in (None, "")
        }
    )
    export_url = f"/dashboard/izvoz.xlsx?{urlencode(export_params)}"
    neizracunate_filters = dict(data["filters"])
    neizracunate_filters["izracun_status"] = "nije_izracunato"
    neizracunate_url = _dashboard_url("/dashboard", selected_year, neizracunate_filters)
    years = _years(request, selected_year)
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "selected_year": selected_year,
            "years": years,
            "logs": [],
            "prodano": data["prodano"],
            "neprodano": data["neprodano"],
            "tab": "prodano",
            "active_page": "dashboard",
            "import_result": None,
            "source_dir": "",
            "portal_check": None,
            "summary": None,
            "filters": data["filters"],
            "options": data["options"],
            "dashboard": data["dashboard"],
            "izracun_poruka": izracun_poruka,
            "export_url": export_url,
            "neizracunate_url": neizracunate_url,
        },
    )


@router.get("/", response_class=HTMLResponse)
def uvoz_page(request: Request, godina: int | None = None, tab: str = "prodano"):
    return _render_uvoz(request, godina=godina, tab=tab)


@router.get("/grupe", response_class=HTMLResponse)
def grupe_page(
    request: Request,
    godina: int | None = None,
    tab: str = "prodano",
    sumarija: str = "",
    kupac: str = "",
    neizracunate: str | None = None,
):
    return _render_grupe(
        request,
        godina=godina,
        tab=tab,
        sumarija=sumarija,
        kupac=kupac,
        samo_neizracunate=str(neizracunate).lower() in {"1", "da", "true"},
    )


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard_page(
    request: Request,
    godina: int | None = None,
    nadmetanje_id: int | None = None,
    mjesto_prodaje: str = "",
    sumarija: str = "",
    rb_grupa: int | None = None,
    vrsta_drva: str = "",
    kds: str = "",
    kupac: str = "",
    izracun_status: Literal["izracunato", "rucno", "nije_izracunato"] | None = None,
    izracun_razlog: str = "",
    izracun_poruka: str | None = None,
):
    return _render_pivot(
        request,
        godina=godina,
        filteri=_dashboard_filteri(
            nadmetanje_id=nadmetanje_id,
            mjesto_prodaje=mjesto_prodaje,
            sumarija=sumarija,
            rb_grupa=rb_grupa,
            vrsta_drva=vrsta_drva,
            kds=kds,
            kupac=kupac,
            izracun_status=izracun_status,
            izracun_razlog=izracun_razlog,
        ),
        izracun_poruka=izracun_poruka,
    )


@router.get("/dashboard/izvoz.xlsx")
def dashboard_export(
    request: Request,
    godina: int | None = None,
    nadmetanje_id: int | None = None,
    mjesto_prodaje: str = "",
    sumarija: str = "",
    rb_grupa: int | None = None,
    vrsta_drva: str = "",
    kds: str = "",
    kupac: str = "",
    izracun_status: Literal["izracunato", "rucno", "nije_izracunato"] | None = None,
    izracun_razlog: str = "",
):
    selected_year = godina or datetime.now().year
    data = get_dashboard_data(
        _data_dir(request),
        selected_year,
        **_dashboard_filteri(
            nadmetanje_id=nadmetanje_id,
            mjesto_prodaje=mjesto_prodaje,
            sumarija=sumarija,
            rb_grupa=rb_grupa,
            vrsta_drva=vrsta_drva,
            kds=kds,
            kupac=kupac,
            izracun_status=izracun_status,
            izracun_razlog=izracun_razlog,
        ),
    )
    content = export_dashboard_xlsx(data)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="dashboard-{selected_year}.xlsx"'},
    )


@router.post("/import-lokalni", response_class=HTMLResponse)
def import_lokalni(
    request: Request,
    source_dir: str = Form(""),
    godina: int = Form(...),
    tab: str = Form("prodano"),
    confirm_overwrite: str | None = Form(None),
):
    result = import_local_folder(
        source_dir=source_dir.strip(),
        data_dir=_data_dir(request),
        confirm_overwrite=confirm_overwrite == "da",
    )
    return _render_uvoz(request, godina=godina, tab=tab, import_result=result, source_dir=source_dir)


@router.post("/portal/provjeri", response_class=HTMLResponse)
def portal_provjeri(
    request: Request,
    godina: int = Form(...),
    tab: str = Form("prodano"),
):
    portal_check = fetch_new_auctions(data_dir=_data_dir(request))
    return _render_uvoz(request, godina=godina, tab=tab, portal_check=portal_check)


@router.post("/portal/uvezi", response_class=HTMLResponse)
def portal_uvezi(
    request: Request,
    portal_key: str = Form(...),
    godina: int = Form(...),
    tab: str = Form("prodano"),
    confirm_overwrite: str | None = Form(None),
):
    result = import_portal_auction(
        portal_key,
        data_dir=_data_dir(request),
        confirm_overwrite=confirm_overwrite == "da",
    )
    return _render_uvoz(request, godina=godina, tab=tab, import_result=result)


@router.post("/grupe/franko")
def grupe_franko(
    request: Request,
    grupa_id: int = Form(...),
    franko: str = Form(""),
    godina: int = Form(...),
    tab: str = Form("prodano"),
    sumarija: str = Form(""),
    kupac: str = Form(""),
    nadmetanje_id: int | None = Form(None),
    mjesto_prodaje: str = Form(""),
    rb_grupa: int | None = Form(None),
    vrsta_drva: str = Form(""),
    kds: str = Form(""),
    izracun_status: Literal["izracunato", "rucno", "nije_izracunato"] | None = Form(None),
    izracun_razlog: str = Form(""),
    next_page: str = Form("grupe"),
):
    value = None
    raw = (franko or "").strip().replace(" ", "").replace(",", ".")
    if raw:
        try:
            value = float(raw)
        except ValueError:
            value = None
    save_franko(_data_dir(request), grupa_id, value)
    target = "/dashboard" if next_page == "dashboard" else "/grupe"
    if target == "/dashboard":
        filteri = _dashboard_filteri(
            nadmetanje_id=nadmetanje_id,
            mjesto_prodaje=mjesto_prodaje,
            sumarija=sumarija,
            rb_grupa=rb_grupa,
            vrsta_drva=vrsta_drva,
            kds=kds,
            kupac=kupac,
            izracun_status=izracun_status,
            izracun_razlog=izracun_razlog,
        )
        return RedirectResponse(url=_dashboard_url(target, godina, filteri), status_code=303)
    params = urlencode({"godina": godina, "tab": tab, "sumarija": sumarija, "kupac": kupac})
    return RedirectResponse(url=f"{target}?{params}", status_code=303)


def _render_backfill(
    request: Request,
    *,
    godina: int,
    nadmetanje_id: int | None = None,
    preview: dict[str, Any] | None = None,
    izvjestaj: dict[str, Any] | None = None,
    poruka: str | None = None,
    greska: str | None = None,
):
    data_dir = _data_dir(request)
    return templates.TemplateResponse(
        request,
        "backfill.html",
        {
            "active_page": "backfill",
            "selected_year": godina,
            "years": _years(request, godina),
            "nadmetanje_id": nadmetanje_id,
            "preview": preview or get_backfill_preview(data_dir, godina, nadmetanje_id),
            "runs": list_backfill_izvjestaji(data_dir, godina),
            "izvjestaj": izvjestaj,
            "poruka": poruka,
            "greska": greska,
        },
    )


def _id_ili_none(value: Any) -> int | None:
    if value is None or str(value).strip() == "":
        return None
    return int(value)


@router.get("/backfill", response_class=HTMLResponse)
def backfill(request: Request, godina: int | None = None, nadmetanje_id: str | None = None):
    return _render_backfill(
        request,
        godina=godina or datetime.now().year,
        nadmetanje_id=_id_ili_none(nadmetanje_id),
    )


@router.post("/backfill/pregled", response_class=HTMLResponse)
def backfill_pregled(
    request: Request,
    godina: int = Form(...),
    nadmetanje_id: str | None = Form(None),
):
    return _render_backfill(
        request,
        godina=godina,
        nadmetanje_id=_id_ili_none(nadmetanje_id),
        poruka="Pregled je spreman; nijedan podatak nije promijenjen.",
    )


@router.post("/backfill/pokreni", response_class=HTMLResponse)
def backfill_pokreni(
    request: Request,
    godina: int = Form(...),
    nadmetanje_id: str | None = Form(None),
    potvrdi: str | None = Form(None),
):
    odabrani_nadmetanje = _id_ili_none(nadmetanje_id)
    if potvrdi != "da":
        return _render_backfill(
            request,
            godina=godina,
            nadmetanje_id=odabrani_nadmetanje,
            greska="Potvrdite pokretanje backfilla prije promjene podataka.",
        )
    try:
        izvjestaj = pokreni_backfill(
            _data_dir(request), godina, nadmetanje_id=odabrani_nadmetanje, potvrdi=True
        )
        poruka = (
            f"Backfill #{izvjestaj['id']} je prekinut."
            if izvjestaj["status"] == "prekinut"
            else f"Backfill #{izvjestaj['id']} je završen."
        )
        return _render_backfill(
            request,
            godina=godina,
            nadmetanje_id=odabrani_nadmetanje,
            izvjestaj=izvjestaj,
            poruka=poruka,
        )
    except Exception as exc:
        return _render_backfill(
            request, godina=godina, nadmetanje_id=odabrani_nadmetanje, greska=str(exc)
        )


@router.post("/backfill/{run_id}/zaustavi", response_class=HTMLResponse)
def backfill_zaustavi(request: Request, run_id: int):
    try:
        zaustavi_backfill(_data_dir(request), run_id)
        # Ako obrada nije aktivna u ovom procesu, run odmah postaje vidljiv kao prekinut.
        oznaci_nedovrsene_runove(_data_dir(request))
        izvjestaj = get_backfill_izvjestaj(_data_dir(request), run_id)
        poruka = f"Prekid backfilla #{run_id} je zatražen."
        greska = None
    except Exception as exc:
        izvjestaj = get_backfill_izvjestaj(_data_dir(request), run_id)
        poruka = None
        greska = str(exc)
    return _render_backfill(
        request,
        godina=int(izvjestaj["godina"]) if izvjestaj else datetime.now().year,
        nadmetanje_id=izvjestaj.get("nadmetanje_id") if izvjestaj else None,
        izvjestaj=izvjestaj,
        poruka=poruka,
        greska=greska,
    )


@router.post("/backfill/{run_id}/nastavi", response_class=HTMLResponse)
def backfill_nastavi(request: Request, run_id: int, potvrdi: str | None = Form(None)):
    if potvrdi != "da":
        izvjestaj = get_backfill_izvjestaj(_data_dir(request), run_id)
        return _render_backfill(
            request,
            godina=int(izvjestaj["godina"]) if izvjestaj else datetime.now().year,
            nadmetanje_id=izvjestaj.get("nadmetanje_id") if izvjestaj else None,
            izvjestaj=izvjestaj,
            greska="Potvrdite nastavak backfilla.",
        )
    try:
        izvjestaj = nastavi_backfill(_data_dir(request), run_id, potvrdi=True)
        poruka = f"Backfill #{run_id} je nastavljen i završen."
        greska = None
    except Exception as exc:
        izvjestaj = get_backfill_izvjestaj(_data_dir(request), run_id)
        poruka = None
        greska = str(exc)
    return _render_backfill(
        request,
        godina=int(izvjestaj["godina"]) if izvjestaj else datetime.now().year,
        nadmetanje_id=izvjestaj.get("nadmetanje_id") if izvjestaj else None,
        izvjestaj=izvjestaj,
        poruka=poruka,
        greska=greska,
    )


@router.post("/backfill/{run_id}/ponovi", response_class=HTMLResponse)
def backfill_ponovi(
    request: Request,
    run_id: int,
    grupa_id: int | None = Form(None),
    potvrdi: str | None = Form(None),
):
    if potvrdi != "da":
        izvjestaj = get_backfill_izvjestaj(_data_dir(request), run_id)
        return _render_backfill(
            request,
            godina=int(izvjestaj["godina"]) if izvjestaj else datetime.now().year,
            nadmetanje_id=izvjestaj.get("nadmetanje_id") if izvjestaj else None,
            izvjestaj=izvjestaj,
            greska="Potvrdite ponovni pokušaj.",
        )
    try:
        izvjestaj = ponovi_greske(
            _data_dir(request), run_id, grupa_id=grupa_id, potvrdi=True
        )
        poruka = f"Ponovni pokušaj za run #{run_id} je završen."
        greska = None
    except Exception as exc:
        izvjestaj = get_backfill_izvjestaj(_data_dir(request), run_id)
        poruka = None
        greska = str(exc)
    return _render_backfill(
        request,
        godina=int(izvjestaj["godina"]) if izvjestaj else datetime.now().year,
        nadmetanje_id=izvjestaj.get("nadmetanje_id") if izvjestaj else None,
        izvjestaj=izvjestaj,
        poruka=poruka,
        greska=greska,
    )


@router.get("/backfill/{run_id}", response_class=HTMLResponse)
def backfill_izvjestaj(request: Request, run_id: int, godina: int | None = None):
    izvjestaj = get_backfill_izvjestaj(_data_dir(request), run_id)
    if izvjestaj is None:
        return RedirectResponse(url="/backfill", status_code=303)
    return _render_backfill(
        request,
        godina=godina or int(izvjestaj["godina"]),
        nadmetanje_id=izvjestaj.get("nadmetanje_id"),
        izvjestaj=izvjestaj,
    )


def _render_regresija(
    request: Request,
    *,
    godina: int,
    run_id: int | None = None,
    samo_razlike: bool = False,
    klasifikacija: str | None = None,
    poruka: str | None = None,
    greska: str | None = None,
):
    data_dir = _data_dir(request)
    status = get_status_baselinea(data_dir, godina)
    runovi = [r for r in list_backfill_izvjestaji(data_dir, godina) if r["status"] == "zavrsen"]
    odabrani = int(run_id) if run_id is not None else (int(runovi[0]["id"]) if runovi else None)
    usporedba = None
    if odabrani is None:
        greska = greska or "Nema završenih backfill runova za ovu godinu."
    else:
        try:
            usporedba = usporedi_backfill(
                data_dir,
                odabrani,
                samo_razlike=samo_razlike,
                klasifikacija=klasifikacija,
            )
        except (RegresijaError, BaselineParseError) as exc:
            greska = greska or str(exc)
    return templates.TemplateResponse(
        request,
        "regresija.html",
        {
            "active_page": "regresija",
            "selected_year": godina,
            "years": _years(request, godina),
            "status_baselinea": status,
            "runovi": runovi,
            "odabrani_run_id": odabrani,
            "usporedba": usporedba,
            "samo_razlike": samo_razlike,
            "klasifikacija": klasifikacija,
            "poruka": poruka,
            "greska": greska,
        },
    )


@router.get("/regresija", response_class=HTMLResponse)
def regresija(
    request: Request,
    godina: int | None = None,
    run_id: int | None = None,
    samo_razlike: str | None = None,
    klasifikacija: str | None = None,
):
    return _render_regresija(
        request,
        godina=godina or datetime.now().year,
        run_id=run_id,
        samo_razlike=str(samo_razlike).lower() in {"1", "da", "true"},
        klasifikacija=klasifikacija or None,
    )


@router.post("/regresija/baseline", response_class=HTMLResponse)
async def regresija_ucitaj_baseline(
    request: Request,
    godina: int = Form(...),
    datoteka: UploadFile = File(...),
):
    try:
        ucitaj_baseline(
            _data_dir(request),
            godina,
            datoteka.filename or "baseline.xlsx",
            await datoteka.read(),
        )
        return RedirectResponse(url=f"/regresija?godina={godina}", status_code=303)
    except BaselineParseError as exc:
        return _render_regresija(request, godina=godina, greska=str(exc))


@router.post("/izracun/pokreni")
def pokreni_izracun(
    request: Request,
    godina: int = Form(...),
    sumarija: str = Form(""),
    kupac: str = Form(""),
    nadmetanje_id: int | None = Form(None),
    mjesto_prodaje: str = Form(""),
    rb_grupa: int | None = Form(None),
    vrsta_drva: str = Form(""),
    kds: str = Form(""),
    izracun_status: Literal["izracunato", "rucno", "nije_izracunato"] | None = Form(None),
    izracun_razlog: str = Form(""),
):
    data_dir = _data_dir(request)
    summary = izracunaj_godinu(data_dir, godina)
    filteri = _dashboard_filteri(
        nadmetanje_id=nadmetanje_id,
        mjesto_prodaje=mjesto_prodaje,
        sumarija=sumarija,
        rb_grupa=rb_grupa,
        vrsta_drva=vrsta_drva,
        kds=kds,
        kupac=kupac,
        izracun_status=izracun_status,
        izracun_razlog=izracun_razlog,
    )
    dashboard = get_dashboard_data(data_dir, godina, **filteri)["dashboard"]
    razlozi = [f"{kod}={broj}" for kod, broj in dashboard["izracun_razlozi"].items() if broj]
    poruka = (
        f"Izracun zavrsen: {summary.get('izracunato', 0)} izracunato, "
        f"{summary.get('rucno', 0)} rucno, {summary.get('nije_izracunato', 0)} nije izracunato."
        + (f" Razlozi: {', '.join(razlozi)}." if razlozi else "")
    )
    url = f"{_dashboard_url('/dashboard', godina, filteri)}&izracun_poruka={quote(poruka, safe='')}"
    return RedirectResponse(url=url, status_code=303)


@router.post("/grupe/odustajanje")
def grupe_odustajanje(
    request: Request,
    grupa_id: int = Form(...),
    odustao: str = Form("1"),
    godina: int = Form(...),
    tab: str = Form("prodano"),
    sumarija: str = Form(""),
    kupac: str = Form(""),
    nadmetanje_id: int | None = Form(None),
    mjesto_prodaje: str = Form(""),
    rb_grupa: int | None = Form(None),
    vrsta_drva: str = Form(""),
    kds: str = Form(""),
    izracun_status: Literal["izracunato", "rucno", "nije_izracunato"] | None = Form(None),
    izracun_razlog: str = Form(""),
    next_page: str = Form("grupe"),
):
    save_odustajanje(_data_dir(request), grupa_id, odustao == "1")
    target = "/dashboard" if next_page == "dashboard" else "/grupe"
    if target == "/dashboard":
        filteri = _dashboard_filteri(
            nadmetanje_id=nadmetanje_id,
            mjesto_prodaje=mjesto_prodaje,
            sumarija=sumarija,
            rb_grupa=rb_grupa,
            vrsta_drva=vrsta_drva,
            kds=kds,
            kupac=kupac,
            izracun_status=izracun_status,
            izracun_razlog=izracun_razlog,
        )
        return RedirectResponse(url=_dashboard_url(target, godina, filteri), status_code=303)
    params = urlencode({"godina": godina, "tab": tab, "sumarija": sumarija, "kupac": kupac})
    return RedirectResponse(url=f"{target}?{params}", status_code=303)


@router.post('/nadmetanja/{nadmetanje_id}/dohvati-datum')
def dohvati_datum_otvaranja(
    request: Request,
    nadmetanje_id: int,
    godina: int = Form(...),
    tab: str = Form('prodano'),
):
    data_dir = _data_dir(request)
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    error = None
    info = None
    try:
        old = conn.execute('SELECT datum_otvaranja FROM nadmetanja WHERE id=?', (int(nadmetanje_id),)).fetchone()
        old_datum = old['datum_otvaranja'] if old else None
        info = fetch_datum_otvaranja_for_nadmetanje(conn, nadmetanje_id)
        from app.services.cjenik_service import odaberi_cjenik_za_datum
        odabir = odaberi_cjenik_za_datum(data_dir, str(info['datum_otvaranja'])[:10])
        status = 'ok' if odabir is not None else 'nema_cjenika_za_datum'
        conn.execute('UPDATE nadmetanja SET cjenik_status=? WHERE id=?', (status, int(nadmetanje_id)))
        if old_datum and str(old_datum)[:10] != str(info['datum_otvaranja'])[:10]:
            conn.execute(
                '''
                UPDATE izracun_rezultat
                SET zastarjelo=1, zastarjelo_razlog='Datum otvaranja promijenjen; pokrenite preracun.'
                WHERE grupa_id IN (SELECT id FROM grupe_prodane WHERE nadmetanje_id=?)
                  AND status IN ('izracunato','rucno')
                ''',
                (int(nadmetanje_id),),
            )
        conn.commit()
        info['cjenik_status'] = status
        info['cjenik'] = odabir
    except Exception as exc:
        conn.rollback()
        error = str(exc)
    finally:
        conn.close()
    last_import = {'results': [], 'summary': {'uvezeno':0,'preskoceno':0,'greska':0,'nema_ogulin_podataka':0,'za_potvrdu':[]}, 'datum_info': info, 'datum_error': error}
    return _render_uvoz(request, godina=godina, tab=tab, import_result=last_import, portal_check={'items': [], 'errors': []})

@router.post('/nadmetanja/{nadmetanje_id}/paket-lokalno')
def paket_lokalno(
    request: Request,
    nadmetanje_id: int,
    godina: int = Form(...),
    tab: str = Form('prodano'),
    paket_path: str = Form(''),
    confirm_overwrite: bool = Form(False),
):
    error = None
    info = None
    try:
        info = import_local_paket(_data_dir(request), nadmetanje_id, paket_path.strip(), confirm_overwrite=confirm_overwrite)
    except Exception as exc:
        error = str(exc)
    last_import = {'results': [], 'summary': {'uvezeno':0,'preskoceno':0,'greska':0,'nema_ogulin_podataka':0,'za_potvrdu':[]}, 'paket_info': info, 'paket_error': error}
    return _render_uvoz(request, godina=godina, tab=tab, import_result=last_import, portal_check={'items': [], 'errors': []})


@router.post('/nadmetanja/{nadmetanje_id}/paket-url')
def paket_url(
    request: Request,
    nadmetanje_id: int,
    godina: int = Form(...),
    tab: str = Form('prodano'),
    paket_url_value: str = Form(''),
    username: str = Form(''),
    password: str = Form(''),
    confirm_overwrite: bool = Form(False),
):
    error = None
    info = None
    try:
        info = download_paket_url(
            _data_dir(request),
            nadmetanje_id,
            paket_url_value.strip(),
            confirm_overwrite=confirm_overwrite,
            username=username.strip() or None,
            password=password or None,
        )
    except Exception as exc:
        error = str(exc)
    finally:
        password = ''  # do not retain
    last_import = {'results': [], 'summary': {'uvezeno':0,'preskoceno':0,'greska':0,'nema_ogulin_podataka':0,'za_potvrdu':[]}, 'paket_info': info, 'paket_error': error}
    return _render_uvoz(request, godina=godina, tab=tab, import_result=last_import, portal_check={'items': [], 'errors': []})


@router.post('/nadmetanja/{nadmetanje_id}/paket-portal')
def paket_portal(
    request: Request,
    nadmetanje_id: int,
    godina: int = Form(...),
    tab: str = Form('prodano'),
    username: str = Form(''),
    password: str = Form(''),
    usp: str = Form('UŠP OGULIN'),
    confirm_overwrite: bool = Form(False),
    grupa_id: int | None = Form(None),
):
    error = None
    info = None
    try:
        if not username.strip() or not password:
            raise ValueError('Korisničko ime i lozinka su obavezni za prijavu na portal.')
        info = download_paketi_s_portala(
            _data_dir(request),
            nadmetanje_id,
            username=username.strip(),
            password=password,
            usp=usp.strip() or 'UŠP OGULIN',
            confirm_overwrite=confirm_overwrite,
            grupa_id=grupa_id,
        )
    except Exception as exc:
        error = str(exc)
    finally:
        password = ''  # do not retain
    last_import = {'results': [], 'summary': {'uvezeno':0,'preskoceno':0,'greska':0,'nema_ogulin_podataka':0,'za_potvrdu':[]}, 'paket_info': info, 'paket_error': error}
    return _render_uvoz(request, godina=godina, tab=tab, import_result=last_import, portal_check={'items': [], 'errors': []})


def _render_paketi_veze(request: Request, nadmetanje_id: int, *, godina: int | None = None, poruka: str | None = None, greska: str | None = None):
    data_dir = _data_dir(request)
    overview = get_veze_overview(data_dir, nadmetanje_id)
    selected_year = godina or datetime.now().year
    # also suggest? no, explicit action
    return templates.TemplateResponse(
        request,
        "paketi_veze.html",
        {
            "selected_year": selected_year,
            "nadmetanje_id": nadmetanje_id,
            "overview": overview,
            "izracun_statusi": overview.get("izracun_statusi"),
            "izracun_razlozi": overview.get("izracun_razlozi"),
            "poruka": poruka,
            "greska": greska,
        },
    )


@router.get("/nadmetanja/{nadmetanje_id}/paketi", response_class=HTMLResponse)
def paketi_veze_page(request: Request, nadmetanje_id: int, godina: int | None = None, poruka: str | None = None, greska: str | None = None):
    return _render_paketi_veze(request, nadmetanje_id, godina=godina, poruka=poruka, greska=greska)


@router.post("/nadmetanja/{nadmetanje_id}/paketi/predlozi")
def paketi_predlozi(request: Request, nadmetanje_id: int, godina: int = Form(...)):
    poruka = greska = None
    try:
        res = predlozi_veze_za_nadmetanje(_data_dir(request), nadmetanje_id)
        poruka = f"Prijedlozi azurirani: {res['kreirano']} veza, konflikata/nerijesenih: {res['konflikti']}, paketa bez kandidata: {res.get('paketi_bez_kandidata',0)}."
    except Exception as exc:
        greska = str(exc)
    return _render_paketi_veze(request, nadmetanje_id, godina=godina, poruka=poruka, greska=greska)


@router.post("/nadmetanja/{nadmetanje_id}/paketi/potvrdi")
def paketi_potvrdi(request: Request, nadmetanje_id: int, veza_id: int = Form(...), godina: int = Form(...)):
    poruka = greska = None
    try:
        potvrdi_paket_vezu(_data_dir(request), int(veza_id), potvrdio="korisnik")
        poruka = "Veza potvrdena."
    except Exception as exc:
        greska = str(exc)
    return _render_paketi_veze(request, nadmetanje_id, godina=godina, poruka=poruka, greska=greska)


@router.post("/nadmetanja/{nadmetanje_id}/paketi/razvezi")
def paketi_razvezi(request: Request, nadmetanje_id: int, veza_id: int = Form(...), godina: int = Form(...)):
    poruka = greska = None
    try:
        razvezi_paket_vezu(_data_dir(request), int(veza_id), razlog="rucno_razvezano")
        poruka = "Veza razvezana."
    except Exception as exc:
        greska = str(exc)
    return _render_paketi_veze(request, nadmetanje_id, godina=godina, poruka=poruka, greska=greska)


@router.post("/nadmetanja/{nadmetanje_id}/paketi/rucno")
def paketi_rucno(request: Request, nadmetanje_id: int, paket_id: int = Form(...), grupa_id: int = Form(...), godina: int = Form(...)):
    poruka = greska = None
    try:
        rucno_povezi_paket_grupu(_data_dir(request), int(paket_id), int(grupa_id), potvrdio="korisnik")
        poruka = "Rucna veza potvrdena."
    except Exception as exc:
        greska = str(exc)
    return _render_paketi_veze(request, nadmetanje_id, godina=godina, poruka=poruka, greska=greska)

@router.post("/nadmetanja/{nadmetanje_id}/paketi/izracunaj")
def paketi_izracunaj(
    request: Request,
    nadmetanje_id: int,
    grupa_id: int = Form(...),
    godina: int = Form(...),
    potvrdi_prepis_rucnog: str | None = Form(None),
    potvrdi_preracun: str | None = Form(None),
):
    poruka = greska = None
    try:
        potvrda = potvrdi_prepis_rucnog == "da" or potvrdi_preracun == "da"
        res = izracunaj_grupu_id_iz_paketa(
            _data_dir(request),
            int(grupa_id),
            force_rucno=potvrdi_prepis_rucnog == "da",
            potvrdi_zastarjelo=potvrda,
        )
        if res.get("preskoceno_zastarjelo"):
            razlog = f" ({res['zastarjelo_razlog']})" if res.get("zastarjelo_razlog") else ""
            greska = (
                f"Grupa {grupa_id}: ulaz je zastario{razlog}. Označite potvrdu preračuna; "
                "ručni iznos nije prepisan."
            )
        elif res["status"] == "izracunato":
            poruka = f"Grupa {grupa_id} izracunata: {res['vrijednost_ps']:.2f} EUR."
        elif res.get("preskoceno_rucno"):
            greska = (
                f"Grupa {grupa_id}: status rucno, rucni iznos {res.get('rucna_vrijednost_ps')} EUR "
                f"nije prepisan. Oznaci potvrdu za prepis. Napomena: {res.get('razlog') or 'nema'}"
            )
        else:
            kod = res.get("razlog") or "greska"
            detalji = "; ".join(
                f"{u.get('kod')}: {u.get('opis')}"
                for u in (res.get("razlozi") or [])
                if u.get("opis")
            )
            status = res.get("status") or "nepoznato"
            greska = f"Grupa {grupa_id}: status {status}, primarni razlog {kod}" + (
                f"; uzroci: {detalji}." if detalji else "."
            )
    except Exception as exc:
        greska = str(exc)
    return _render_paketi_veze(request, nadmetanje_id, godina=godina, poruka=poruka, greska=greska)


@router.post("/nadmetanja/{nadmetanje_id}/paketi/rucna-vrijednost")
def paketi_rucna_vrijednost(
    request: Request,
    nadmetanje_id: int,
    grupa_id: int = Form(...),
    godina: int = Form(...),
    vrijednost_ps: str | None = Form(None),
    razlog: str | None = Form(None),
):
    poruka = greska = None
    try:
        res = postavi_rucnu_vrijednost(
            _data_dir(request),
            int(grupa_id),
            vrijednost_ps=vrijednost_ps,
            razlog=razlog or "",
            potvrdio=getpass.getuser(),
        )
        poruka = (
            f"Grupa {grupa_id}: ručni iznos {res['vrijednost_ps']:.2f} EUR spremljen "
            f"({res['rucno_potvrdio']}, {res['rucno_potvrdeno_at']})."
        )
    except Exception as exc:
        greska = str(exc)
    return _render_paketi_veze(request, nadmetanje_id, godina=godina, poruka=poruka, greska=greska)


@router.post("/nadmetanja/{nadmetanje_id}/paketi/ukloni-rucnu")
def paketi_ukloni_rucnu(
    request: Request,
    nadmetanje_id: int,
    grupa_id: int = Form(...),
    godina: int = Form(...),
    potvrdi_povratak: str | None = Form(None),
):
    poruka = greska = None
    if potvrdi_povratak != "da":
        greska = "Potvrdite povratak na automatski izračun."
    else:
        try:
            res = ukloni_rucnu_vrijednost(
                _data_dir(request), int(grupa_id), potvrdio=getpass.getuser()
            )
            if res["status"] == "izracunato":
                poruka = (
                    f"Grupa {grupa_id}: ručna korekcija uklonjena, "
                    f"izračunato {res['vrijednost_ps']:.2f} EUR."
                )
            else:
                poruka = (
                    f"Grupa {grupa_id}: ručna korekcija uklonjena; status {res['status']} "
                    f"({res.get('razlog') or 'bez razloga'})."
                )
        except Exception as exc:
            greska = str(exc)
    return _render_paketi_veze(request, nadmetanje_id, godina=godina, poruka=poruka, greska=greska)


@router.post("/nadmetanja/{nadmetanje_id}/paketi/odluka-cijene")
def paketi_odluka_cijene(
    request: Request,
    nadmetanje_id: int,
    grupa_id: int = Form(...),
    paket_stavka_id: int = Form(...),
    cjenik_stavka_id: int = Form(...),
    godina: int = Form(...),
):
    poruka = greska = None
    try:
        res = potvrdi_odabir_cjenika(
            _data_dir(request),
            nadmetanje_id=int(nadmetanje_id),
            grupa_id=int(grupa_id),
            paket_stavka_id=int(paket_stavka_id),
            cjenik_stavka_id=int(cjenik_stavka_id),
        )
        if res["status"] == "izracunato":
            poruka = (
                f"Odabir spremljen; grupa {grupa_id} izracunata: "
                f"{res['vrijednost_ps']:.2f} EUR."
            )
        else:
            poruka = (
                f"Odabir spremljen za stavku; grupa {grupa_id} i dalje nije izracunata "
                f"({res.get('razlog') or 'greska'})."
            )
    except Exception as exc:
        greska = str(exc)
    return _render_paketi_veze(request, nadmetanje_id, godina=godina, poruka=poruka, greska=greska)


@router.post("/nadmetanja/{nadmetanje_id}/paketi/ucitaj-rekapitulaciju")
def paketi_ucitaj_rekapitulaciju(
    request: Request,
    nadmetanje_id: int,
    paket_id: int = Form(...),
    godina: int = Form(...),
    confirm_overwrite: bool = Form(False),
):
    poruka = greska = None
    try:
        res = ucitaj_rekapitulaciju_za_paket(
            _data_dir(request),
            int(paket_id),
            confirm_overwrite=confirm_overwrite,
        )
        poruka = f"Rekapitulacija ucitana ({res['broj_stavki']} stavki, {res.get('ukupna_kolicina_m3') or 0:.2f} m3): {Path(res['datoteka']).name}."
        if res.get("izvorni_zbroj_m3") is not None:
            poruka += f" Izvorni zbroj: {res['izvorni_zbroj_m3']:.2f} m3."
        if res.get('upozorenja'):
            poruka += " Upozorenja: " + " | ".join(res['upozorenja'])
    except Exception as exc:
        greska = str(exc)
    return _render_paketi_veze(request, nadmetanje_id, godina=godina, poruka=poruka, greska=greska)

