from __future__ import annotations

import re
from zipfile import BadZipFile
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException


class RecapParseError(Exception):
    pass


@dataclass
class PaketStavka:
    rb: int | None
    redni_broj: int
    vrsta_drva: str | None
    sortiment: str | None
    razred: str | None
    kolicina_m3: float | None
    jedinica: str | None
    izvorni_tekst: str
    napomena: str | None = None


@dataclass
class RecapParseResult:
    stavke: list[PaketStavka]
    ukupna_kolicina_m3: float | None = None
    izvorni_zbroj_m3: float | None = None
    upozorenja: list[str] = field(default_factory=list)


_QTY_RE = re.compile(r"(?<!\d)(\d{1,4}(?:[.,]\d{1,3})?)(?!\d)")
_RB_RE = re.compile(r"^\s*(\d{1,3})\b")


def _to_float(v: Any) -> float | None:
    if v is None or str(v).strip() == "":
        return None
    try:
        return float(Decimal(str(v).strip().replace(" ", "").replace(",", ".")))
    except (InvalidOperation, ValueError):
        return None


def _norm(s: Any) -> str | None:
    t = " ".join(str(s or "").replace("\n", " ").split()).strip()
    return t or None


def _looks_like_header(cells: list[str]) -> bool:
    line = " ".join(cells).lower()
    return ("vrsta" in line and ("koli" in line or "m3" in line or "m?" in line)) or ("sortiment" in line and "koli" in line)


def _parse_xlsx(path: Path) -> RecapParseResult:
    try:
        wb = load_workbook(path, data_only=True)
    except (BadZipFile, InvalidFileException, OSError, ValueError) as exc:
        raise RecapParseError(f"Rekapitulacija nije čitljiva ({path.name}): {exc}") from exc
    stavke: list[PaketStavka] = []
    warnings: list[str] = []
    izvorni_zbroj = None
    for ws in wb.worksheets:
        header = None
        col: dict[str, int] = {}
        for row in ws.iter_rows():
            values = [c.value for c in row]
            if not any(v is not None and str(v).strip() != "" for v in values):
                continue
            cells = [str(v).strip() if v is not None else "" for v in values]
            joined = " ".join(cells).lower()
            if header is None and _looks_like_header(cells):
                header = cells
                for i, h in enumerate(cells):
                    hl = h.lower()
                    if hl in {"rb", "r.br", "rbr", "red.br."} or "r.br" in hl or hl == "redni broj":
                        col["rb"] = i
                    elif "vrsta" in hl:
                        col["vrsta"] = i
                    elif "sortiment" in hl or "kds" in hl:
                        col["sortiment"] = i
                    elif "razred" in hl or "klas" in hl:
                        col["razred"] = i
                    elif "koli" in hl or "m3" in hl or "m?" in hl:
                        col["kolicina"] = i
                    elif "jed" in hl:
                        col["jedinica"] = i
                continue
            if "ukup" in joined:
                nums = [_to_float(v) for v in values if _to_float(v) is not None]
                if nums:
                    izvorni_zbroj = float(nums[-1])
                continue
            qty = None
            if "kolicina" in col and col["kolicina"] < len(values):
                qty = _to_float(values[col["kolicina"]])
            if qty is None:
                nums_idx = [(i, _to_float(v)) for i, v in enumerate(values) if _to_float(v) is not None]
                if nums_idx:
                    qty = nums_idx[-1][1]
            vrsta = _norm(values[col["vrsta"]]) if "vrsta" in col and col["vrsta"] < len(values) else None
            sort = _norm(values[col["sortiment"]]) if "sortiment" in col and col["sortiment"] < len(values) else None
            razred = _norm(values[col["razred"]]) if "razred" in col and col["razred"] < len(values) else None
            rb = None
            if "rb" in col and col["rb"] < len(values):
                rbv = _to_float(values[col["rb"]])
                rb = int(rbv) if rbv is not None else None
            if vrsta is None and sort is None:
                continue
            stavke.append(PaketStavka(
                rb=rb, redni_broj=len(stavke) + 1, vrsta_drva=vrsta, sortiment=sort, razred=razred,
                kolicina_m3=qty, jedinica="m3" if qty is not None else None,
                izvorni_tekst=" | ".join(c for c in cells if c),
            ))
        if stavke:
            break
    if not stavke:
        raise RecapParseError("Rekapitulacija nije prona?ena ili nema ?itljivih stavki.")
    total = sum(s.kolicina_m3 for s in stavke if s.kolicina_m3 is not None)
    if izvorni_zbroj is not None and abs(total - izvorni_zbroj) > 0.05:
        warnings.append(f"Neslaganje zbroja: izvorni={izvorni_zbroj:.2f} m3, izra?unati={total:.2f} m3.")
    return RecapParseResult(stavke=stavke, ukupna_kolicina_m3=round(total, 4), izvorni_zbroj_m3=izvorni_zbroj, upozorenja=warnings)


def _parse_pdf(path: Path) -> RecapParseResult:
    try:
        import pdfplumber
    except Exception as exc:
        raise RecapParseError(f"PDF parser nije dostupan: {exc}") from exc
    stavke: list[PaketStavka] = []
    warnings: list[str] = []
    izvorni_zbroj = None
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            tables = page.extract_tables() or []
            for table in tables:
                header = None
                col: dict[str, int] = {}
                for row in table:
                    cells = [(_norm(c) or "") for c in (row or [])]
                    if not any(cells):
                        continue
                    joined = " ".join(cells).lower()
                    if header is None and _looks_like_header(cells):
                        header = cells
                        for i, h in enumerate(cells):
                            hl = h.lower()
                            if "r.br" in hl or hl == "rb" or "redni" in hl:
                                col["rb"] = i
                            elif "vrsta" in hl:
                                col["vrsta"] = i
                            elif "sortiment" in hl or "kds" in hl:
                                col["sortiment"] = i
                            elif "razred" in hl or "klas" in hl:
                                col["razred"] = i
                            elif "koli" in hl or "m3" in hl or "m?" in hl or "neto" in hl:
                                col["kolicina"] = i
                        continue
                    if "ukup" in joined:
                        nums = [_to_float(c) for c in cells if _to_float(c) is not None]
                        if nums:
                            izvorni_zbroj = float(nums[-1])
                        continue
                    if header is None:
                        continue
                    qty = _to_float(cells[col["kolicina"]]) if "kolicina" in col and col["kolicina"] < len(cells) else None
                    if qty is None:
                        nums = [_to_float(c) for c in cells if _to_float(c) is not None]
                        qty = nums[-1] if nums else None
                    vrsta = _norm(cells[col["vrsta"]]) if "vrsta" in col and col["vrsta"] < len(cells) else None
                    sort = _norm(cells[col["sortiment"]]) if "sortiment" in col and col["sortiment"] < len(cells) else None
                    razred = _norm(cells[col["razred"]]) if "razred" in col and col["razred"] < len(cells) else None
                    rbv = _to_float(cells[col["rb"]]) if "rb" in col and col["rb"] < len(cells) else None
                    rb = int(rbv) if rbv is not None else None
                    if vrsta is None and sort is None:
                        continue
                    stavke.append(PaketStavka(
                        rb=rb, redni_broj=len(stavke) + 1, vrsta_drva=vrsta, sortiment=sort, razred=razred,
                        kolicina_m3=qty, jedinica="m3" if qty is not None else None,
                        izvorni_tekst=" | ".join(c for c in cells if c),
                    ))
            if stavke:
                break
        if not stavke:
            for page in pdf.pages:
                text = page.extract_text() or ""
                for line in text.splitlines():
                    line = line.strip()
                    if not line or len(line) < 5:
                        continue
                    if "ukup" in line.lower():
                        nums = [_to_float(x.group(1)) for x in _QTY_RE.finditer(line)]
                        if nums:
                            izvorni_zbroj = float(nums[-1])
                        continue
                    m = _RB_RE.match(line)
                    nums = [_to_float(x.group(1)) for x in _QTY_RE.finditer(line)]
                    if m and nums:
                        rb = int(m.group(1))
                        qty = float(nums[-1])
                        rest = line[m.end():].strip()
                        stavke.append(PaketStavka(
                            rb=rb, redni_broj=len(stavke)+1, vrsta_drva=rest[:60] or None,
                            sortiment=None, razred=None, kolicina_m3=qty, jedinica="m3",
                            izvorni_tekst=line,
                        ))
    if not stavke:
        raise RecapParseError("Nije prona?ena rekapitulacija u PDF-u (nema ?itljive tablice/stavki).")
    total = sum(s.kolicina_m3 for s in stavke if s.kolicina_m3 is not None)
    if izvorni_zbroj is not None and abs(total - izvorni_zbroj) > 0.05:
        warnings.append(f"Neslaganje zbroja: izvorni={izvorni_zbroj:.2f} m3, izra?unati={total:.2f} m3.")
    return RecapParseResult(stavke=stavke, ukupna_kolicina_m3=round(total, 4), izvorni_zbroj_m3=izvorni_zbroj, upozorenja=warnings)


def parse_rekapitulacija(path: str | Path) -> RecapParseResult:
    p = Path(path)
    if not p.exists():
        raise RecapParseError(f"Datoteka ne postoji: {p}")
    suffix = p.suffix.lower()
    if suffix in {".xlsx", ".xlsm"}:
        return _parse_xlsx(p)
    if suffix == ".pdf":
        return _parse_pdf(p)
    raise RecapParseError(f"Nepodr?an format rekapitulacije: {p.suffix}")
