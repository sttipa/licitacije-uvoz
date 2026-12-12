from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.services.import_log_service import get_import_log
from app.services.local_import_service import get_groups_overview, import_local_folder
from app.services.portal_service import fetch_new_auctions, import_portal_auction

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))


def _data_dir(request: Request) -> str:
    return str(getattr(request.app.state, "data_dir", "data"))


def _render_dashboard(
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
    all_logs = get_import_log(data_dir=_data_dir(request), godina=None)
    years = sorted({row["godina"] for row in all_logs} | {selected_year}, reverse=True)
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
            "import_result": import_result,
            "source_dir": source_dir,
            "portal_check": portal_check,
            "summary": summary,
        },
    )


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request, godina: int | None = None, tab: str = "prodano"):
    return _render_dashboard(request, godina=godina, tab=tab)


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
    return _render_dashboard(
        request,
        godina=godina,
        tab=tab,
        import_result=result,
        source_dir=source_dir,
    )


@router.post("/portal/provjeri", response_class=HTMLResponse)
def portal_provjeri(
    request: Request,
    godina: int = Form(...),
    tab: str = Form("prodano"),
):
    portal_check = fetch_new_auctions(data_dir=_data_dir(request))
    return _render_dashboard(request, godina=godina, tab=tab, portal_check=portal_check)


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
    return _render_dashboard(request, godina=godina, tab=tab, import_result=result)
