"""Tipovi i greske parsera objave/zapisnika UŠP Ogulin.

Modul je cist: sadrzi samo dataclassove i ``ParseError`` te nema ovisnosti
o bazi, webu ili PDF bibliotekama.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional


class ParseError(Exception):
    """Greška pri parsiranju PDF-a (nečitljiv ili nekompletan ulaz)."""


@dataclass
class NoticeGroup:
    """Jedna grupa iz objave javnog nadmetanja (UŠP Ogulin)."""

    rb: int
    sumarija: str
    mjesto_prodaje: str
    vrsta_drva: str
    kds: str
    naziv_stovarista: str
    kolicina_m3: float
    isklicna_eur_m3: float
    pocetna_eur: float
    pocetna_eur_m3: Optional[float] = None


@dataclass
class Bid:
    """Jedna ponuda iz zapisnika."""

    naziv_kupca: str
    oib: str
    posto_iznad_pocetne: float
    isklicna_eur_m3: Optional[float] = None
    ponudena_vrijednost_eur: Optional[float] = None


@dataclass
class Winner:
    """Odabrani (najbolji) ponuditelj za grupu."""

    naziv_kupca: str
    oib: str
    posto_iznad_pocetne: float
    isklicna_eur_m3: Optional[float] = None
    ponudena_vrijednost_eur: Optional[float] = None


@dataclass
class MinutesGroup:
    """Jedna grupa iz zapisnika o otvaranju ponuda (UŠP Ogulin)."""

    rb: int
    sumarija: str
    mjesto_prodaje: str
    vrsta_drva: str
    kolicina_m3: float
    bids: List[Bid] = field(default_factory=list)
    winner: Optional[Winner] = None


@dataclass
class ParsedLine:
    """Jedna linija drveta iz objave, uparena sa svojom linijom u zapisniku."""

    notice: NoticeGroup
    minutes: Optional[MinutesGroup] = None
    winner: Optional[Winner] = None
    izlicitirano_eur: Optional[float] = None


@dataclass
class AuctionParseResult:
    """Spojeni rezultat parsiranja objave i zapisnika jednog nadmetanja."""

    broj_nadmetanja: Optional[int]
    notice_groups: List[NoticeGroup]
    minutes_groups: List[MinutesGroup]
    prodano: List[MinutesGroup]
    neprodano: List[NoticeGroup]
    warnings: List[str] = field(default_factory=list)
    lines: List[ParsedLine] = field(default_factory=list)
