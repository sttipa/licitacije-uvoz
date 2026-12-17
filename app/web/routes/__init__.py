from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.services.import_log_service import get_import_log
from app.services.local_import_service import (
    get_dashboard_data,
    get_groups_overview,
    import_local_folder,
    save_franko,
    save_odustajanje,
)
from app.services.izracun_service import izracunaj_godinu, izracunaj_grupu_id_iz_paketa
from app.services.portal_service import fetch_new_auctions, import_portal_auction, fetch_datum_otvaranja_for_nadmetanje
from app.services.paket_service import (
    download_paket_url,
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

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))


def _data_dir(request: Request) -> str:
    return str(getattr(request.app.state, "data_dir", "data"))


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
):
    selected_year = godina or datetime.now().year
    data = get_dashboard_data(
        data_dir=_data_dir(request),
        godina=selected_year,
        sumarija=sumarija or None,
        kupac=kupac or None,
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
            "tab": tab if tab in {"prodano", "neprodano"} else "prodano",
            "active_page": "grupe",
            "import_result": None,
            "source_dir": "",
            "portal_check": None,
            "summary": None,
            "filters": data["filters"],
            "options": data["options"],
            "dashboard": data["dashboard"],
        },
    )


def _render_pivot(request: Request, *, godina: int | None = None, sumarija: str = "", kupac: str = ""):
    selected_year = godina or datetime.now().year
    data = get_dashboard_data(
        data_dir=_data_dir(request),
        godina=selected_year,
        sumarija=sumarija or None,
        kupac=kupac or None,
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
            "tab": "prodano",
            "active_page": "dashboard",
            "import_result": None,
            "source_dir": "",
            "portal_check": None,
            "summary": None,
            "filters": data["filters"],
            "options": data["options"],
            "dashboard": data["dashboard"],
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
):
    return _render_grupe(request, godina=godina, tab=tab, sumarija=sumarija, kupac=kupac)


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard_page(request: Request, godina: int | None = None, sumarija: str = "", kupac: str = ""):
    return _render_pivot(request, godina=godina, sumarija=sumarija, kupac=kupac)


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
    params = f"?godina={godina}&tab={tab}&sumarija={sumarija}&kupac={kupac}"
    return RedirectResponse(url=target + params, status_code=303)


@router.post("/izracun/pokreni")
def pokreni_izracun(
    request: Request,
    godina: int = Form(...),
    sumarija: str = Form(""),
    kupac: str = Form(""),
):
    izracunaj_godinu(_data_dir(request), godina)
    return RedirectResponse(url=f"/dashboard?godina={godina}&sumarija={sumarija}&kupac={kupac}", status_code=303)


@router.post("/grupe/odustajanje")
def grupe_odustajanje(
    request: Request,
    grupa_id: int = Form(...),
    odustao: str = Form("1"),
    godina: int = Form(...),
    tab: str = Form("prodano"),
    sumarija: str = Form(""),
    kupac: str = Form(""),
    next_page: str = Form("grupe"),
):
    save_odustajanje(_data_dir(request), grupa_id, odustao == "1")
    target = "/dashboard" if next_page == "dashboard" else "/grupe"
    params = f"?godina={godina}&tab={tab}&sumarija={sumarija}&kupac={kupac}"
    return RedirectResponse(url=target + params, status_code=303)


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
        status = 'ok' if odabir['status'] == 'ok' else 'nema_cjenika_za_datum'
        conn.execute('UPDATE nadmetanja SET cjenik_status=? WHERE id=?', (status, int(nadmetanje_id)))
        if old_datum and str(old_datum)[:10] != str(info['datum_otvaranja'])[:10]:
            conn.execute(
                '''
                UPDATE izracun_rezultat
                SET status='zastarjelo', razlog='Datum otvaranja promijenjen; pokrenite preracun.'
                WHERE grupa_id IN (SELECT id FROM grupe_prodane WHERE nadmetanje_id=?)
                  AND status='izracunato'
                ''',
                (int(nadmetanje_id),),
            )
        conn.commit()
        info['cjenik_status'] = status
        info['cjenik'] = odabir.get('verzija')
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
):
    poruka = greska = None
    try:
        res = izracunaj_grupu_id_iz_paketa(
            _data_dir(request), int(grupa_id), force_rucno=potvrdi_prepis_rucnog == "da"
        )
        if res["status"] == "izracunato":
            poruka = f"Grupa {grupa_id} izracunata: {res['vrijednost_ps']:.2f} EUR."
        elif res.get("preskoceno_rucno"):
            greska = f"Grupa {grupa_id}: rucni iznos {res.get('rucna_vrijednost_ps')} EUR nije prepisan. Oznaci potvrdu za prepis."
        else:
            greska = f"Grupa {grupa_id}: {res['status']} - {res.get('razlog') or 'nema razloga'}"
    except Exception as exc:
        greska = str(exc)
    return _render_paketi_veze(request, nadmetanje_id, godina=godina, poruka=poruka, greska=greska)


@router.post("/nadmetanja/{nadmetanje_id}/paketi/ucitaj-rekapitulaciju")
def paketi_ucitaj_rekapitulaciju(request: Request, nadmetanje_id: int, paket_id: int = Form(...), godina: int = Form(...)):
    poruka = greska = None
    try:
        res = ucitaj_rekapitulaciju_za_paket(_data_dir(request), int(paket_id))
        poruka = f"Rekapitulacija ucitana ({res['broj_stavki']} stavki, {res.get('ukupna_kolicina_m3') or 0:.2f} m3): {Path(res['datoteka']).name}."
        if res.get('upozorenja'):
            poruka += " Upozorenja: " + " | ".join(res['upozorenja'])
    except Exception as exc:
        greska = str(exc)
    return _render_paketi_veze(request, nadmetanje_id, godina=godina, poruka=poruka, greska=greska)

