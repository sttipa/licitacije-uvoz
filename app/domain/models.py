from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class ImportStatus(str, Enum):
    UVEZENO = "uvezeno"
    NEMA_OGULIN_PODATAKA = "nema_ogulin_podataka"
    GRESKA = "greska"
    PRESKOCENO = "preskoceno"


ALLOWED_STATUSES = {s.value for s in ImportStatus}


def validate_status(value: str) -> str:
    if value not in ALLOWED_STATUSES:
        raise ValueError(f"Neispravan status: {value!r}. Dopušteno: {sorted(ALLOWED_STATUSES)}")
    return value


IZRACUN_STATUSES = ("izracunato", "rucno", "nije_izracunato")

IZRACUN_RAZLOGI = (
    "nema_paketa",
    "nema_para",
    "nema_cijene",
    "nema_cjenika_za_datum",
    "nema_datuma_nadmetanja",
    "nerijesen_konflikt",
    "nerijesena_vrsta",
    "greska",
)

IZRACUN_RAZLOG_PRIORITET = (
    "nema_datuma_nadmetanja",
    "nema_cjenika_za_datum",
    "nema_paketa",
    "nema_para",
    "nerijesena_vrsta",
    "nema_cijene",
    "nerijesen_konflikt",
    "greska",
)


def odaberi_primarni_razlog(kodovi: list[str]) -> str:
    nepoznati = [kod for kod in kodovi if kod not in IZRACUN_RAZLOGI]
    if nepoznati:
        raise ValueError(f"Nedopusteni kodovi razloga: {nepoznati}")
    for kod in IZRACUN_RAZLOG_PRIORITET:
        if kod in kodovi:
            return kod
    raise ValueError("Nedostaje dopusteni razlog za neizracunatu grupu.")


@dataclass(frozen=True)
class GroupKey:
    godina: int
    broj_nadmetanja: str
    rb_grupa: int
    sumarija: str


@dataclass
class NadmetanjeLog:
    id: Optional[int]
    godina: int
    broj_nadmetanja: str
    datum_nadmetanja: Optional[str]
    datum_provjere: str
    status: str
    pdf_objava_putanja: Optional[str] = None
    pdf_zapisnik_putanja: Optional[str] = None
    napomena: Optional[str] = None
