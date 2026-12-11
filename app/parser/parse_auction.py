"""Spojeno parsiranje objave i zapisnika jednog nadmetanja."""
from __future__ import annotations

import re
from pathlib import Path
from typing import List

from app.parser.models import AuctionParseResult, MinutesGroup, NoticeGroup
from app.parser.parse_minutes import parse_zapisnik
from app.parser.parse_notice import parse_objava


def _tender_number(pdf_path: str) -> int | None:
    match = re.search(r"2026-(\d+)\.pdf$", Path(pdf_path).name, re.IGNORECASE)
    return int(match.group(1)) if match else None


def parse_auction(objava_path: str, zapisnik_path: str) -> AuctionParseResult:
    """Parsiraj objavu i zapisnik te odvoji prodane od neprodanih grupa.

    Grupa je neprodana kad u zapisniku nema pridruzenu grupu ili ta grupa nema
    pobjednika (FR-11). Grupe povezujemo po rednom broju grupe (``rb``).
    """
    notice_groups: List[NoticeGroup] = parse_objava(objava_path)
    minutes_groups: List[MinutesGroup] = parse_zapisnik(zapisnik_path)

    minutes_by_rb = {group.rb: group for group in minutes_groups}
    notice_rbs = {group.rb for group in notice_groups}

    prodano: List[MinutesGroup] = []
    neprodano: List[NoticeGroup] = []
    warnings: List[str] = []

    for notice in notice_groups:
        minutes = minutes_by_rb.get(notice.rb)
        if minutes is None or minutes.winner is None:
            neprodano.append(notice)
        else:
            prodano.append(minutes)

    for minutes in minutes_groups:
        if minutes.rb not in notice_rbs:
            warnings.append(
                f"Zapisnik grupa {minutes.rb} nema odgovarajucu grupu u objavi."
            )

    return AuctionParseResult(
        broj_nadmetanja=_tender_number(objava_path),
        notice_groups=notice_groups,
        minutes_groups=minutes_groups,
        prodano=prodano,
        neprodano=neprodano,
        warnings=warnings,
    )
