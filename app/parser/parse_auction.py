"""Spojeno parsiranje objave i zapisnika jednog nadmetanja."""
from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional

from app.parser.models import (
    AuctionParseResult,
    MinutesGroup,
    NoticeGroup,
    ParsedLine,
)
from app.parser.parse_minutes import parse_zapisnik
from app.parser.parse_notice import parse_objava


def _tender_number(pdf_path: str) -> int | None:
    match = re.search(r"2026-(\d+)\.pdf$", Path(pdf_path).name, re.IGNORECASE)
    return int(match.group(1)) if match else None


def _norm(value: str | None) -> str:
    return re.sub(r"\s+", " ", (value or "")).strip().upper()


def _match_lines(
    notice_groups: List[NoticeGroup],
    minutes_groups: List[MinutesGroup],
    warnings: List[str],
) -> List[ParsedLine]:
    """Upari linije objave i zapisnika.

    Grupa (``rb``) u stvarnim zapisnicima moze sadrzavati vise linija drveta
    (npr. BUKVA + GRAB pod istim RB-om), a zapisnik ponekad vise linija objave
    spoji u jedan red (kolicina = zbroj). Uparivanje radi po
    (RB, sumarija, vrsta drva), uz kontrolirani fallback po RB-u.
    """
    by_full: Dict[tuple[int, str, str], List[MinutesGroup]] = defaultdict(list)
    by_rb_vrsta: Dict[tuple[int, str], List[MinutesGroup]] = defaultdict(list)
    by_rb: Dict[int, List[MinutesGroup]] = defaultdict(list)
    for group in minutes_groups:
        by_full[(group.rb, _norm(group.sumarija), _norm(group.vrsta_drva))].append(group)
        by_rb_vrsta[(group.rb, _norm(group.vrsta_drva))].append(group)
        by_rb[group.rb].append(group)

    used: set[int] = set()

    def take(bucket, key, kolicina: float) -> Optional[MinutesGroup]:
        candidates = [g for g in bucket.get(key, []) if id(g) not in used]
        if not candidates:
            return None
        exact = next(
            (g for g in candidates if g.kolicina_m3 is not None and abs(g.kolicina_m3 - kolicina) < 0.01),
            None,
        )
        group = exact or candidates[0]
        used.add(id(group))
        return group

    matched: Dict[int, MinutesGroup] = {}
    pending: List[NoticeGroup] = []
    for notice in notice_groups:
        minutes = take(
            by_full,
            (notice.rb, _norm(notice.sumarija), _norm(notice.vrsta_drva)),
            notice.kolicina_m3,
        )
        if minutes is None:
            minutes = take(by_rb_vrsta, (notice.rb, _norm(notice.vrsta_drva)), notice.kolicina_m3)
        if minutes is None:
            pending.append(notice)
        else:
            matched[id(notice)] = minutes

    # Zapisnik je mozda spojio vise linija objave (ista kolicina kao zbroj).
    still_pending: List[NoticeGroup] = []
    pending_key: Dict[tuple[int, str], List[NoticeGroup]] = defaultdict(list)
    for notice in pending:
        pending_key[(notice.rb, _norm(notice.sumarija))].append(notice)
    for (rb, sumarija), notices in pending_key.items():
        merged = False
        if len(notices) >= 2:
            candidates = [
                g for g in by_rb.get(rb, []) if id(g) not in used and _norm(g.sumarija) == sumarija
            ]
            total = sum(n.kolicina_m3 or 0 for n in notices)
            for group in candidates:
                if group.kolicina_m3 is not None and abs(total - group.kolicina_m3) <= 0.05:
                    used.add(id(group))
                    for notice in notices:
                        matched[id(notice)] = group
                    warnings.append(
                        f"Grupa {rb} ({sumarija}): {len(notices)} linija objave spojeno "
                        f"u jednu liniju zapisnika ({group.kolicina_m3} m3)."
                    )
                    merged = True
                    break
        if not merged:
            still_pending.extend(notices)

    pending_by_rb: Dict[int, List[NoticeGroup]] = defaultdict(list)
    for notice in still_pending:
        pending_by_rb[notice.rb].append(notice)
    for rb, notices in pending_by_rb.items():
        remaining = [g for g in by_rb.get(rb, []) if id(g) not in used]
        if remaining and len(remaining) == len(notices):
            for notice, minutes in zip(notices, remaining):
                used.add(id(minutes))
                matched[id(notice)] = minutes
                warnings.append(
                    f"Grupa {rb}: linija objave '{notice.vrsta_drva}' uparena po RB-u "
                    f"s linijom zapisnika '{minutes.vrsta_drva}'."
                )
        elif remaining:
            warnings.append(
                f"Grupa {rb}: {len(notices)} linija objave bez para u zapisniku "
                f"({len(remaining)} neuparenih linija zapisnika)."
            )

    notice_rbs = {group.rb for group in notice_groups}
    for group in minutes_groups:
        if id(group) not in used and group.rb not in notice_rbs:
            warnings.append(f"Zapisnik grupa {group.rb} nema odgovarajucu grupu u objavi.")

    # Izlicitirani iznos po liniji; kod spojenih linija raspodijeli se po kolicini.
    shares: Dict[int, float] = {}
    notices_by_minutes: Dict[int, List[NoticeGroup]] = defaultdict(list)
    for notice in notice_groups:
        minutes = matched.get(id(notice))
        if minutes is not None and minutes.winner is not None:
            notices_by_minutes[id(minutes)].append(notice)
    by_id = {id(g): g for g in minutes_groups}
    for minutes_id, notices in notices_by_minutes.items():
        minutes = by_id[minutes_id]
        winner = minutes.winner
        total = winner.ponudena_vrijednost_eur if winner is not None else None
        if total is None and winner is not None and winner.isklicna_eur_m3 is not None:
            total = round(winner.isklicna_eur_m3 * (minutes.kolicina_m3 or 0), 2)
        if total is None:
            continue
        if len(notices) == 1:
            shares[id(notices[0])] = total
            continue
        base = sum(n.kolicina_m3 or 0 for n in notices)
        accumulated = 0.0
        for index, notice in enumerate(notices):
            if index < len(notices) - 1 and base:
                share = round(total * (notice.kolicina_m3 or 0) / base, 2)
                accumulated += share
            else:
                share = round(total - accumulated, 2)
            shares[id(notice)] = share

    lines: List[ParsedLine] = []
    for notice in notice_groups:
        minutes = matched.get(id(notice))
        lines.append(
            ParsedLine(
                notice=notice,
                minutes=minutes,
                winner=minutes.winner if minutes is not None else None,
                izlicitirano_eur=shares.get(id(notice)),
            )
        )
    return lines


def parse_auction(objava_path: str, zapisnik_path: str) -> AuctionParseResult:
    """Parsiraj objavu i zapisnik te odvoji prodane od neprodanih linija.

    Linija je neprodana kad u zapisniku nema pridruzenu liniju ili ta linija
    nema pobjednika (FR-11). Linije povezujemo po (RB, sumarija, vrsta drva)
    jer jedan RB u Ogulinu moze sadrzavati vise vrsta drva.
    """
    notice_groups: List[NoticeGroup] = parse_objava(objava_path)
    minutes_groups: List[MinutesGroup] = parse_zapisnik(zapisnik_path)

    warnings: List[str] = []
    lines = _match_lines(notice_groups, minutes_groups, warnings)

    prodano: List[MinutesGroup] = [
        line.minutes for line in lines if line.winner is not None and line.minutes is not None
    ]
    neprodano: List[NoticeGroup] = [line.notice for line in lines if line.winner is None]

    return AuctionParseResult(
        broj_nadmetanja=_tender_number(objava_path),
        notice_groups=notice_groups,
        minutes_groups=minutes_groups,
        prodano=prodano,
        neprodano=neprodano,
        warnings=warnings,
        lines=lines,
    )
