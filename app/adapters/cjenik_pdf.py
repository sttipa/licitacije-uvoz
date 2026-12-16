from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from pypdf import PdfReader

CIJENA_RE = re.compile(r"(?<!\d)(\d{1,3}(?:[.,]\d{3})*[.,]\d{2})(?!\d)")
SIFRA_TOKEN_RE = re.compile(r"\b([A-Za-z0-9]{3,4})\b")


class PdfCjenikError(Exception):
    pass


@dataclass(frozen=True)
class PdfSample:
    sifra: str
    vrsta: str | None
    sortiment: str | None
    razred: str | None
    cijena: Decimal
    izvor: str
    cijene: tuple[Decimal, ...] = ()


def _norm_decimal(value: str) -> Decimal:
    cleaned = value.strip().replace(" ", "")
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    else:
        cleaned = cleaned.replace(",", ".")
    try:
        broj = Decimal(cleaned)
    except InvalidOperation as exc:
        raise PdfCjenikError(f"Neispravna cijena u PDF-u: {value!r}") from exc
    return broj.quantize(Decimal("0.01"))


def _norm_sifra(token: str) -> str | None:
    t = token.strip().upper().replace("O", "0").replace("Q", "0").replace("S", "5").replace("B", "8").replace("I", "1").replace("L", "1")
    if not re.fullmatch(r"\d{3,4}", t):
        return None
    return t.zfill(4)


def _extract_text_pdfplumber(pdf_path: Path) -> list[str]:
    try:
        import pdfplumber
    except Exception:
        return []
    texts: list[str] = []
    try:
        with pdfplumber.open(str(pdf_path)) as pdf:
            for page in pdf.pages:
                texts.append(page.extract_text() or "")
    except Exception:
        return texts
    return texts


def _extract_text_pypdf(pdf_path: Path) -> list[str]:
    try:
        reader = PdfReader(str(pdf_path))
    except Exception as exc:
        raise PdfCjenikError(f"Ne mogu otvoriti PDF: {exc}") from exc
    out = []
    for page in reader.pages:
        try:
            out.append(page.extract_text() or "")
        except Exception:
            out.append("")
    return out


def _ocr_page_images(pdf_path: Path, page_indexes: list[int] | None = None) -> list[str]:
    try:
        from rapidocr_onnxruntime import RapidOCR
    except Exception as exc:
        raise PdfCjenikError(f"OCR nije dostupan: {exc}") from exc
    try:
        reader = PdfReader(str(pdf_path))
    except Exception as exc:
        raise PdfCjenikError(f"Ne mogu otvoriti PDF za OCR: {exc}") from exc
    try:
        ocr = RapidOCR()
    except Exception as exc:
        raise PdfCjenikError(f"OCR inicijalizacija nije uspjela: {exc}") from exc

    texts: list[str] = []
    total = len(reader.pages)
    indexes = page_indexes if page_indexes is not None else list(range(total))
    index_set = set(indexes)
    for i, page in enumerate(reader.pages):
        if i not in index_set:
            texts.append("")
            continue
        images = list(getattr(page, "images", []))
        if not images:
            texts.append("")
            continue
        page_lines: list[str] = []
        for image in images:
            try:
                result, _ = ocr(image.data)
            except Exception as exc:
                raise PdfCjenikError(f"OCR citanje stranice nije uspjelo: {exc}") from exc
            if not result:
                continue
            rows: dict[int, list[tuple[float, str]]] = {}
            for box, text, _conf in result:
                try:
                    y = int(round(float(box[0][1]) / 10.0) * 10)
                    x = float(box[0][0])
                except Exception:
                    y, x = 0, 0.0
                rows.setdefault(y, []).append((x, str(text).strip()))
            for y in sorted(rows):
                row_text = " ".join(t for _x, t in sorted(rows[y]) if t)
                if row_text:
                    page_lines.append(row_text)
        texts.append("\n".join(page_lines))
    # keep length aligned to pages
    if len(texts) < total:
        texts.extend([""] * (total - len(texts)))
    return texts


def _parse_line(line: str, wanted: set[str]) -> PdfSample | None:
    raw = " ".join(line.split())
    if not raw:
        return None
    tokens = SIFRA_TOKEN_RE.findall(raw)
    sifra = None
    for tok in tokens:
        ns = _norm_sifra(tok)
        if ns in wanted:
            sifra = ns
            break
    if sifra is None:
        return None
    prices = CIJENA_RE.findall(raw)
    if not prices:
        return None
    cijena = _norm_decimal(prices[-1])

    vrsta = sortiment = razred = None
    upper_tokens = [t.upper() for t in re.findall(r"\b[A-Za-z0-9]{1,4}\b", raw)]
    two = [t for t in upper_tokens if re.fullmatch(r"\d{2}", t)]
    one = [t for t in upper_tokens if re.fullmatch(r"[A-Z]", t) and t not in {"F", "L", "I", "M", "A", "B", "C", "D"}]
    # prefer A/B/C/D as razred but exclude when ambiguous; collect separately
    razredi = [t for t in upper_tokens if re.fullmatch(r"[ABCD]", t)]
    if len(two) >= 2:
        vrsta, sortiment = two[0], two[1]
    if razredi:
        # pick razred token that appears after sortiment token position heuristically: last A-D before prices
        razred = razredi[-1]
    return PdfSample(sifra=sifra, vrsta=vrsta, sortiment=sortiment, razred=razred, cijena=cijena, izvor="text")


def _parse_samples_from_text(text: str, wanted: set[str]) -> dict[str, PdfSample]:
    found: dict[str, PdfSample] = {}
    for raw_line in text.splitlines():
        sample = _parse_line(raw_line, wanted)
        if sample is None or sample.sifra in found:
            continue
        found[sample.sifra] = sample
    return found


def _all_texts(pdf_path: Path) -> list[tuple[str, str]]:
    texts = _extract_text_pdfplumber(pdf_path)
    if not any(t.strip() for t in texts):
        texts = _extract_text_pypdf(pdf_path)
    out = [("text", t) for t in texts if t and t.strip()]
    missing_text = not out
    # always also try OCR when there are image-heavy pages; caller decides
    return out


def extract_rows(pdf_path: str | Path, *, use_ocr: bool = True) -> list[PdfSample]:
    path = Path(pdf_path)
    if not path.is_file():
        raise PdfCjenikError(f"PDF datoteka ne postoji: {path}")
    rows: list[PdfSample] = []
    texts = [t for _, t in _all_texts(path)]
    for text in texts:
        for raw_line in text.splitlines():
            row = _parse_any_line(raw_line)
            if row is not None:
                rows.append(row)
    if use_ocr:
        ocr_texts = _ocr_page_images(path)
        for text in ocr_texts:
            for raw_line in text.splitlines():
                row = _parse_any_line(raw_line)
                if row is not None:
                    row = PdfSample(row.sifra, row.vrsta, row.sortiment, row.razred, row.cijena, "ocr")
                    rows.append(row)
    return rows


def _parse_any_line(line: str) -> PdfSample | None:
    raw = " ".join(line.split())
    if not raw:
        return None
    prices = CIJENA_RE.findall(raw)
    if not prices:
        return None
    tokens = SIFRA_TOKEN_RE.findall(raw)
    sifra = None
    for tok in tokens:
        ns = _norm_sifra(tok)
        if ns:
            sifra = ns
            break
    if sifra is None:
        return None
    cijene = tuple(_norm_decimal(p) for p in prices)
    cijena = cijene[-1]
    upper_tokens = [t.upper() for t in re.findall(r"\b[A-Za-z0-9]{1,4}\b", raw)]
    two = [t for t in upper_tokens if re.fullmatch(r"\d{2}", t)]
    razredi = [t for t in upper_tokens if re.fullmatch(r"[ABCD]", t)]
    vrsta = sortiment = razred = None
    if len(two) >= 2:
        vrsta, sortiment = two[0], two[1]
    if razredi:
        razred = razredi[-1]
    return PdfSample(sifra=sifra, vrsta=vrsta, sortiment=sortiment, razred=razred, cijena=cijena, izvor="text", cijene=cijene)

def extract_control_samples(pdf_path: str | Path, sample_ids: list[str]) -> list[PdfSample]:
    path = Path(pdf_path)
    if not path.is_file():
        raise PdfCjenikError(f"PDF datoteka ne postoji: {path}")
    wanted = {str(s).strip().zfill(4) for s in sample_ids}
    found: dict[str, PdfSample] = {}

    for row in extract_rows(path, use_ocr=False):
        if row.sifra in wanted and row.sifra not in found:
            found[row.sifra] = row

    missing = wanted - set(found)
    if missing:
        for row in extract_rows(path, use_ocr=True):
            if row.sifra in wanted and row.sifra not in found:
                found[row.sifra] = row

    result: list[PdfSample] = []
    for sid in sample_ids:
        key = str(sid).strip().zfill(4)
        if key in found:
            result.append(found[key])
    return result
