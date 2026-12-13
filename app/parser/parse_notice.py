"""Parsiranje objave javnog nadmetanja za UŠP Ogulin.

Cita PDF objave pomoću pdfplumbera (koordinate rijeci) i vraca samo retke
UŠP Ogulin (FR-5). Svaki nepotpun ili necitljiv red rezultira ``ParseError``
bez djelomicnog rezultata.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Tuple

import pdfplumber

from app.parser.models import NoticeGroup, ParseError
from app.parser.normalize import clean_text, multiline, parse_hr_number

COLS: Tuple[Tuple[str, float, float], ...] = (
    ("rb", 0, 70),
    ("sumarija", 70, 120),
    ("mjesto", 120, 200),
    ("vrsta", 200, 245),
    ("kds", 245, 285),
    ("naziv", 285, 420),
    ("kolicina", 420, 460),
    ("isklicna", 460, 518),
    ("pocetna", 518, 9999),
)

HEADER_TOKENS = (
    "Šumarija",
    "Količina",
    "Isklična",
    "Početna",
    "Grupa",
    "vrijed",
    "RBr",
)

HDR_TOKENS = (
    "Grupa",
    "Šumarija",
    "Mjesto",
    "Vrsta",
    "KDS",
    "Naziv",
    "Količina",
    "Isklična",
    "Početna",
    "RBr",
    "UŠP",
    "POPIS",
)

Word = Tuple[float, float, float, str]


def _page_lines(page) -> Dict[int, List[Word]]:
    lines: Dict[int, List[Word]] = {}
    for w in page.extract_words():
        word: Word = (w["x0"], w["top"], w["x1"], w["text"])
        lines.setdefault(round(word[1] / 3), []).append(word)
    return lines


def _col_of(word: Word) -> str:
    center = (word[0] + word[2]) / 2.0
    for name, low, high in COLS:
        if low <= center < high:
            return name
    return "other"


def _line_text(words: List[Word]) -> str:
    return " ".join(w[3] for w in sorted(words, key=lambda t: t[0]))


def _parse_ogulin_page(page, warnings: List[str]) -> List[dict]:
    lines = _page_lines(page)
    keys = sorted(lines)

    def ltext(key: int) -> str:
        return _line_text(lines[key])

    sec_start = None
    sec_end = 10 ** 9
    for key in keys:
        text = ltext(key).upper()
        if "OGULIN" in text and "UŠP" in text:
            sec_start = key
        elif sec_start is not None and text.startswith("UŠP") and "OGULIN" not in text:
            sec_end = key
            break
    if sec_start is None:
        return []

    header_end = None
    total_key = 10 ** 9
    for key in keys:
        if key < sec_start:
            continue
        text = ltext(key)
        if any(token in text for token in HEADER_TOKENS):
            header_end = key
        if "UKUPNA KOLI" in text.upper():
            total_key = key
            break
    if header_end is None:
        header_end = sec_start
    sec_end = min(sec_end, total_key)
    data_start = header_end + 1

    anchors: List[int] = []
    for key in keys:
        if key < data_start or key >= sec_end:
            continue
        text = ltext(key)
        if any(token in text for token in HDR_TOKENS):
            continue
        words = lines[key]
        rbr = [w for w in words if _col_of(w) == "rb" and re.fullmatch(r"\d+", w[3])]
        if (
            rbr
            and any(_col_of(w) == "kolicina" for w in words)
            and any(_col_of(w) == "isklicna" for w in words)
            and any(_col_of(w) == "pocetna" for w in words)
        ):
            anchors.append(key)

    if total_key == 10 ** 9 and anchors:
        warnings.append(
            "Nije pronaden red 'UKUPNA KOLICINA - USP' na ovoj stranici "
            "(moguce vise stranica / skenirano)."
        )

    anchor_set = set(anchors)
    buckets = {anchor: {name: [] for name, _, _ in COLS} for anchor in anchors}
    skip_tokens = HDR_TOKENS + ("UKUPNA",)
    for key in keys:
        if key < data_start or key >= sec_end:
            continue
        if key in anchor_set:
            anchor = key
        else:
            text = ltext(key)
            if any(token in text for token in skip_tokens):
                continue
            if not anchors:
                continue
            # Prelomljeni tekst (npr. KDS 'Ogrjevn / o drvo I / klasa') moze
            # biti iznad ili ispod maticnog retka, pa svaku liniju pridruzujemo
            # vertikalno najblizem retku s brojcanim podacima.
            anchor = min(anchors, key=lambda a: (abs(a - key), a))
        for word in lines[key]:
            col = _col_of(word)
            if col in buckets[anchor]:
                buckets[anchor][col].append(word)

    rows: List[dict] = []
    for anchor in anchors:
        bucket = buckets[anchor]

        def numcol(name: str):
            selected = sorted(
                [w for w in lines[anchor] if _col_of(w) == name], key=lambda w: w[0]
            )
            return parse_hr_number("".join(w[3] for w in selected))

        rbr_words = sorted(
            [w for w in bucket["rb"] if re.fullmatch(r"\d+", w[3])],
            key=lambda w: (round(w[1]), w[0]),
        )
        if not rbr_words:
            continue
        rows.append(
            {
                "rb": int(rbr_words[0][3]),
                "sumarija": clean_text(
                    " ".join(w[3] for w in sorted(bucket["sumarija"], key=lambda w: w[0]))
                ),
                "mjesto": clean_text(
                    " ".join(w[3] for w in sorted(bucket["mjesto"], key=lambda w: w[0]))
                ),
                "vrsta": clean_text(multiline(bucket["vrsta"])),
                "kds": clean_text(multiline(bucket["kds"])),
                "naziv": clean_text(
                    " ".join(
                        w[3]
                        for w in sorted(bucket["naziv"], key=lambda w: (round(w[1] / 2), w[0]))
                    )
                ),
                "kolicina": numcol("kolicina"),
                "isklicna": numcol("isklicna"),
                "pocetna": numcol("pocetna"),
            }
        )
    return rows


def parse_objava(pdf_path: str) -> List[NoticeGroup]:
    """Parsiraj objavu i vrati grupe UŠP Ogulin.

    Dize ``ParseError`` ako PDF nije citljiv, ako nema Ogulin sekcije ili ako
    neka grupa ima nepotpune/nesipravne obavezne brojcane podatke.
    """
    path = Path(pdf_path)
    if not path.is_file():
        raise ParseError(f"PDF objave ne postoji: {pdf_path}")

    warnings: List[str] = []
    raw_rows: List[dict] = []
    try:
        with pdfplumber.open(str(path)) as pdf:
            for page in pdf.pages:
                text = page.extract_text() or ""
                if "OGULIN" not in text.upper():
                    continue
                raw_rows.extend(_parse_ogulin_page(page, warnings))
    except ParseError:
        raise
    except Exception as exc:  # noqa: BLE001 - pdfplumber/lojni format
        raise ParseError(f"Ne mogu procitati PDF objave {pdf_path}: {exc}") from exc

    if not raw_rows:
        raise ParseError(
            f"U objavi {path.name} nije pronađena ni jedna UŠP Ogulin grupa."
        )

    groups: List[NoticeGroup] = []
    for row in raw_rows:
        label = f"grupa {row['rb']}"
        kolicina = row["kolicina"]
        isklicna = row["isklicna"]
        pocetna = row["pocetna"]
        if kolicina is None or isklicna is None or pocetna is None:
            raise ParseError(
                f"Objava {path.name}: {label} ima nepotpune brojcane podatke "
                f"(kolicina={kolicina!r}, isklicna={isklicna!r}, pocetna={pocetna!r})."
            )
        if kolicina <= 0:
            raise ParseError(
                f"Objava {path.name}: {label} ima neispravnu količinu {kolicina!r}."
            )
        groups.append(
            NoticeGroup(
                rb=row["rb"],
                sumarija=row["sumarija"],
                mjesto_prodaje=row["mjesto"],
                vrsta_drva=row["vrsta"],
                kds=row["kds"],
                naziv_stovarista=row["naziv"],
                kolicina_m3=kolicina,
                isklicna_eur_m3=isklicna,
                pocetna_eur=pocetna,
                pocetna_eur_m3=round(pocetna / kolicina, 2),
            )
        )
    return groups
