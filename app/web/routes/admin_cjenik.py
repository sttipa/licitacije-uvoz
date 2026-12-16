from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.services.cjenik_service import (
    CjenikError,
    DUPLICAT_UPOZORENJE,
    activate_version,
    get_cjenik_detalj,
    get_cjenik_pregled,
    import_draft,
    provjeri_duplicirani_datum,
    validate_draft,
)

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent.parent / "templates"))


def _data_dir(request: Request) -> str:
    return str(getattr(request.app.state, "data_dir", "data"))


def _datum_upozorenje(data_dir: str, datum_primjene: str) -> str | None:
    if not datum_primjene.strip():
        return None
    postojece = provjeri_duplicirani_datum(data_dir, datum_primjene.strip())
    if not postojece:
        return None
    return f"{DUPLICAT_UPOZORENJE} Postojećih verzija: {len(postojece)}."


def _render(
    request: Request,
    *,
    result: dict | None = None,
    validation: dict | None = None,
    activation: dict | None = None,
    error: str | None = None,
    datum_primjene: str = "",
    naziv: str = "",
    izvor: str = "",
    dbf_path: str = "",
):
    data_dir = _data_dir(request)
    return templates.TemplateResponse(
        request,
        "admin/cjenik.html",
        {
            "active_page": "cjenik",
            "verzije": get_cjenik_pregled(data_dir)["verzije"],
            "detalj": None,
            "result": result,
            "validation": validation,
            "activation": activation,
            "error": error,
            "datum_upozorenje": _datum_upozorenje(data_dir, datum_primjene),
            "datum_primjene": datum_primjene,
            "naziv": naziv,
            "izvor": izvor,
            "dbf_path": dbf_path,
        },
    )


@router.get("/admin/cjenik", response_class=HTMLResponse)
def admin_cjenik_page(request: Request, datum_primjene: str = ""):
    return _render(request, datum_primjene=datum_primjene)


@router.get("/admin/cjenik/{verzija_id}", response_class=HTMLResponse)
def admin_cjenik_detalj(request: Request, verzija_id: int):
    detalj = get_cjenik_detalj(_data_dir(request), verzija_id)
    if detalj is None:
        detalj = {"verzija": None, "stavke": [], "validacija": [], "aktivacije": []}
    return templates.TemplateResponse(
        request,
        "admin/cjenik.html",
        {
            "active_page": "cjenik",
            "verzije": get_cjenik_pregled(_data_dir(request))["verzije"],
            "detalj": detalj,
            "result": None,
            "validation": None,
            "activation": None,
            "error": None,
            "datum_upozorenje": None,
            "datum_primjene": "",
            "naziv": "",
            "izvor": "",
            "dbf_path": "",
        },
    )


@router.post("/admin/cjenik/{verzija_id}/validate", response_class=HTMLResponse)
def admin_cjenik_validate(request: Request, verzija_id: int, pdf_path: str = Form("")):
    data_dir = _data_dir(request)
    try:
        if not pdf_path.strip():
            raise CjenikError("Nedostaje PDF datoteka za validaciju.")
        validation = validate_draft(data_dir, verzija_id, pdf_path.strip())
        error = None
    except CjenikError as exc:
        validation = None
        error = str(exc)
    detalj = get_cjenik_detalj(data_dir, verzija_id)
    if detalj is None:
        detalj = {"verzija": None, "stavke": [], "validacija": [], "aktivacije": []}
    return templates.TemplateResponse(
        request,
        "admin/cjenik.html",
        {
            "active_page": "cjenik",
            "verzije": get_cjenik_pregled(data_dir)["verzije"],
            "detalj": detalj,
            "result": None,
            "validation": validation,
            "activation": None,
            "error": error,
            "datum_upozorenje": None,
            "datum_primjene": "",
            "naziv": "",
            "izvor": "",
            "dbf_path": "",
        },
    )


@router.post("/admin/cjenik/import", response_class=HTMLResponse)
def admin_cjenik_import(
    request: Request,
    dbf_path: str = Form(""),
    datoteka: str = Form(""),
    naziv: str = Form(""),
    datum_primjene: str = Form(""),
    izvor: str = Form(""),
):
    source = dbf_path.strip() or datoteka.strip()
    try:
        if not source or not naziv.strip() or not datum_primjene.strip() or not izvor.strip():
            raise CjenikError("Nedostaje DBF datoteka, naziv, datum primjene ili izvor.")
        result = import_draft(
            source,
            naziv.strip(),
            datum_primjene.strip(),
            izvor.strip(),
            data_dir=_data_dir(request),
        )
    except CjenikError as exc:
        return _render(
            request,
            error=str(exc),
            datum_primjene=datum_primjene,
            naziv=naziv,
            izvor=izvor,
            dbf_path=source,
        )
    return _render(request, result=result, datum_primjene=datum_primjene)


@router.post("/admin/cjenik/{verzija_id}/activate", response_class=HTMLResponse)
def admin_cjenik_activate(request: Request, verzija_id: int):
    data_dir = _data_dir(request)
    try:
        activation = activate_version(data_dir, verzija_id)
        error = None
    except CjenikError as exc:
        activation = None
        error = str(exc)
    detalj = get_cjenik_detalj(data_dir, verzija_id)
    if detalj is None:
        detalj = {"verzija": None, "stavke": [], "validacija": [], "aktivacije": []}
    return templates.TemplateResponse(
        request,
        "admin/cjenik.html",
        {
            "active_page": "cjenik",
            "verzije": get_cjenik_pregled(data_dir)["verzije"],
            "detalj": detalj,
            "result": None,
            "validation": None,
            "activation": activation,
            "error": error,
            "datum_upozorenje": None,
            "datum_primjene": "",
            "naziv": "",
            "izvor": "",
            "dbf_path": "",
        },
    )
