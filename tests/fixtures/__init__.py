"""Putanje do stvarnih fixture PDF-ova za parser testove.

PDF-ovi se ne kopiraju u repozitorij; testovi ih citaju s poznate lokalne
putanje. Putanju je moguce prebrisati varijablom okoline ``LIC_FIXTURE_DIR``.
Ako datoteka ne postoji, test se preskace (skip).
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

FIXTURE_DIR = Path(
    os.environ.get(
        "LIC_FIXTURE_DIR",
        r"C:\VSCode\1_PROJEKTI\LIC_AUTOMATIKA\OBJAVE_I_REZULTATI",
    )
)

OBJAVA_2026_42 = "02 Objava javnog nadmetanja za prodaju drvnih sortimenata broj 2026-42.pdf"
OBJAVA_2026_29 = "02 Objava javnog nadmetanja za prodaju drvnih sortimenata broj 2026-29.pdf"
OBJAVA_2026_06 = "02 Objava javnog nadmetanja za prodaju drvnih sortimenata broj 2026-06.pdf"
OBJAVA_2026_20 = "02 Objava javnog nadmetanja za prodaju drvnih sortimenata broj 2026-20.pdf"
OBJAVA_2026_15 = "02 Objava javnog nadmetanja za prodaju drvnih sortimenata broj 2026-15.pdf"
IZMJENA_2026_15 = "04 Izmjena Objave Javnog nadmetanja za prodaju drvnih sortimenata broj 2026-15.pdf"
ZAPISNIK_2026_42 = (
    "03_Zapisnik o otvaranju ponuda i odabiru najpovoljnijih ponuditelja "
    "na Javnom nadmetanju broj 2026-42.pdf"
)
ZAPISNIK_2026_29 = (
    "03_Zapisnik o otvaranju ponuda i odabiru najpovoljnijih ponuditelja "
    "na javnom nadmetanju broj 2026-29.pdf"
)
ZAPISNIK_2026_06 = (
    "03_Zapisnik o otvaranju ponuda i odabiru najpovoljnijih ponuditelja "
    "na Javnom nadmetanju broj 2026-06.pdf"
)
ZAPISNIK_2026_20 = (
    "03_Zapisnik o otvaranju ponuda i odabiru najpovoljnijih ponuditelja "
    "na Javnom nadmetanju broj 2026-20.pdf"
)
ZAPISNIK_2026_15 = (
    "03_Zapisnik o otvaranju ponuda i odabiru najpovoljnijih ponuditelja "
    "na Javnom nadmetanju broj 2026-15.pdf"
)


def fixture_path(name: str) -> str:
    path = FIXTURE_DIR / name
    if not path.is_file():
        pytest.skip(f"Fixture PDF nije pronaden: {path}")
    return str(path)
