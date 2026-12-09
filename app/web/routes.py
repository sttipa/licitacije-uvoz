from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.services.import_log_service import get_import_log

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request, godina: int | None = None):
    selected_year = godina or datetime.now().year
    logs = get_import_log(godina=selected_year)
    all_logs = get_import_log(godina=None)
    years = sorted({row["godina"] for row in all_logs} | {selected_year}, reverse=True)
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "selected_year": selected_year,
            "years": years,
            "logs": logs,
        },
    )
