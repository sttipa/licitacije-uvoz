"""Normalizacija hrvatskih brojeva, postotaka i datuma.

Sve funkcije su ciste (bez I/O) i vracaju ``None`` kad ulaz nije moguce
pretvoriti, tako da ih pozivatelj moze pretvoriti u ``ParseError``.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Optional


def clean_text(value: Optional[str]) -> str:
    """Ukloni suvisne razmake i neprelamajuce razmake."""
    if value is None:
        return ""
    value = value.replace("\u00a0", " ")
    value = re.sub(r"[ \t]+", " ", value)
    return value.strip()


def collapse(value: Optional[str]) -> str:
    """Spoji vise redaka u jedan redak s jednim razmakom."""
    return clean_text(" ".join((value or "").split("\n")))


def multiline(words) -> str:
    """Sastavi tekst stupca cuvajuci prijelome redaka (kao u PDF-u).

    ``words`` je lista ``(x0, top, x1, text)`` tupleova.
    """
    if not words:
        return ""
    ordered = sorted(words, key=lambda w: (round(w[1] / 2), w[0]))
    lines: list[str] = []
    current_y = None
    current: list[str] = []
    for word in ordered:
        y = round(word[1] / 2)
        if current_y is None or y == current_y:
            current.append(word[3])
            current_y = y
        else:
            lines.append(" ".join(current))
            current = [word[3]]
            current_y = y
    if current:
        lines.append(" ".join(current))
    return "\n".join(lines)


def parse_hr_number(value: Optional[str]) -> Optional[float]:
    """Pretvori HR format broja (``1.234,56``) u ``float``.

    Tocka je separator tisućica, zarez je decimalni separator. Vraca
    ``None`` ako ulaz nije broj.
    """
    if value is None:
        return None
    text = str(value).strip().replace("\u00a0", "").replace(" ", "")
    if not text:
        return None
    text = text.replace(".", "").replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def parse_hr_percent(value: Optional[str]) -> Optional[float]:
    """Pretvori postotak (``10%``, ``1,11%``) u ``float`` bez znaka ``%``."""
    if value is None:
        return None
    text = str(value).strip().replace("%", "")
    return parse_hr_number(text)


def parse_hr_date(value: Optional[str]) -> Optional[date]:
    """Pretvori datum ``DD.MM.YYYY`` u ``datetime.date``."""
    if value is None:
        return None
    match = re.fullmatch(r"\s*(\d{1,2})\.(\d{1,2})\.(\d{4})\.?\s*", str(value))
    if not match:
        return None
    day, month, year = (int(part) for part in match.groups())
    try:
        return date(year, month, day)
    except ValueError:
        return None
