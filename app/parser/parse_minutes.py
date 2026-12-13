"""Parsiranje zapisnika o otvaranju ponuda za UŠP Ogulin.

Cita PDF zapisnika pomoću pdfplumbera (koordinate rijeci), izdvaja Ogulin
ponude i odabire pobjednika: najveci ``posto_iznad_pocetne``, a kod
izjednacenja prvi red u zapisniku (FR-7). Grupa bez valjane ponude ostaje
bez pobjednika (neprodano, FR-11).
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pdfplumber

from app.parser.models import Bid, MinutesGroup, ParseError, Winner
from app.parser.normalize import clean_text, parse_hr_number, parse_hr_percent

ZAP_SECTION = "OGULIN"

NAME_STOP_TOKENS = {
    "ŠUMARIJA",
    "MJESTO",
    "PRODAJE",
    "STOVARIŠTE",
    "NAZIV",
    "KUPCA",
    "OIB",
    "PONUDA",
    "PONUDITELJ",
    "REDNI",
    "KN",
}

Word = Tuple[float, float, float, str]


def _page_lines(page) -> Dict[int, List[Word]]:
    lines: Dict[int, List[Word]] = {}
    for w in page.extract_words():
        word: Word = (w["x0"], w["top"], w["x1"], w["text"])
        lines.setdefault(round(word[1] / 3), []).append(word)
    return lines


def _center(word: Word) -> float:
    return (word[0] + word[2]) / 2.0


def _money(token: Optional[str]) -> Optional[float]:
    """Strogo prepoznaj brojcani token (izbjegava npr. '2.' iz zaglavlja)."""
    text = (token or "").strip().replace("%", "").replace("\u00a0", "")
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})*(?:,\d+)?", text) or re.fullmatch(
        r"\d+(?:,\d+)?", text
    ):
        return parse_hr_number(text)
    return None


def _is_oib(token: Optional[str]) -> bool:
    text = (token or "").strip()
    return bool(
        re.fullmatch(r"(?:\d{7,15}|SI\d{8}|IT\d{11}|[A-Z]{2}\d{6,})", text)
    )


def _num_in(words: List[Word], low: float, high: float) -> Optional[float]:
    for word in sorted(words, key=lambda w: w[0]):
        if low <= _center(word) < high:
            value = _money(word[3])
            if value is not None:
                return value
    return None


def _section_of(words: List[Word]) -> Optional[str]:
    if len(words) != 1:
        return None
    word = words[0]
    if word[0] >= 45:
        return None
    text = word[3].strip()
    if len(text) >= 3 and re.fullmatch(r"[A-ZČĆŽŠĐ]+", text):
        return text
    return None


def select_winner(bids: List[Bid]) -> Optional[Winner]:
    """Odaberi pobjednika: najveci postotak, tie = prvi red u zapisniku."""
    valid = [bid for bid in bids if bid.posto_iznad_pocetne is not None]
    if not valid:
        return None
    best = max(bid.posto_iznad_pocetne for bid in valid)
    for bid in valid:
        if bid.posto_iznad_pocetne == best:
            return Winner(
                naziv_kupca=bid.naziv_kupca,
                oib=bid.oib,
                posto_iznad_pocetne=bid.posto_iznad_pocetne,
                isklicna_eur_m3=bid.isklicna_eur_m3,
                ponudena_vrijednost_eur=bid.ponudena_vrijednost_eur,
            )
    return None


def _extract_groups(pdf_path: str) -> Tuple[List[dict], List[str]]:
    warnings: List[str] = []
    groups: List[dict] = []
    in_ogulin = False
    current: Optional[dict] = None

    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            lines = _page_lines(page)
            for key in sorted(lines):
                words = lines[key]
                section = _section_of(words)
                if section is not None:
                    if current is not None:
                        groups.append(current)
                        current = None
                    in_ogulin = section == ZAP_SECTION
                    continue
                if not in_ogulin:
                    continue
                ordered = sorted(words, key=lambda w: w[0])
                first = ordered[0]
                if first[0] < 70 and re.fullmatch(r"\d{1,4}", first[3]):
                    kolicina = _num_in(words, 525, 575)
                    if kolicina is not None:
                        if current is not None:
                            groups.append(current)
                        current = {
                            "rb": int(first[3]),
                            "sumarija": clean_text(
                                " ".join(
                                    w[3] for w in ordered if 70 <= _center(w) < 120
                                )
                            ),
                            "mjesto": clean_text(
                                " ".join(
                                    w[3] for w in ordered if 155 <= _center(w) < 245
                                )
                            ),
                            "vrsta": clean_text(
                                " ".join(
                                    w[3] for w in ordered if 425 <= _center(w) < 470
                                )
                            ),
                            "kolicina": kolicina,
                            "bids_raw": [],
                            "name_buffer": [],
                        }
                        continue
                if current is None:
                    continue
                oib_word = None
                for word in ordered:
                    if 288 <= _center(word) < 360 and _is_oib(word[3]):
                        oib_word = word
                        break
                if oib_word is not None:
                    line_name = clean_text(
                        " ".join(w[3] for w in ordered if 70 <= _center(w) < 290)
                    )
                    parts = [part for part in current.get("name_buffer", []) if part]
                    if line_name:
                        parts.append(line_name)
                    current["name_buffer"] = []
                    current["bids_raw"].append(
                        {
                            "naziv_kupca": clean_text(" ".join(parts)),
                            "oib": oib_word[3].strip(),
                            "posto": _num_in(words, 370, 412),
                            "isklicna": _num_in(words, 448, 482),
                            "ponudena": _num_in(words, 515, 570),
                        }
                    )
                else:
                    posto = _num_in(words, 370, 412)
                    isklicna = _num_in(words, 448, 482)
                    ponudena = _num_in(words, 515, 570)
                    name_text = clean_text(
                        " ".join(w[3] for w in ordered if 70 <= _center(w) < 290)
                    )
                    name_tokens = set(re.findall(r"[A-ZČĆŽŠĐ]+", name_text.upper()))
                    # Naziv kupca se u zapisniku moze prelomiti u vise redaka
                    # (iznad i/ili ispod retka s OIB-om). Prepoznajemo ga po
                    # pocetku u koloni naziva (x0 < 120), odsutnosti iznosa i
                    # odsutnosti zaglavlja tablice.
                    if (
                        name_text
                        and ordered[0][0] < 120
                        and posto is None
                        and isklicna is None
                        and ponudena is None
                        and not (name_tokens & NAME_STOP_TOKENS)
                    ):
                        if current["bids_raw"]:
                            bid = current["bids_raw"][-1]
                            bid["naziv_kupca"] = clean_text(
                                f"{bid['naziv_kupca']} {name_text}"
                            )
                        else:
                            current["name_buffer"].append(name_text)
                    elif current["bids_raw"]:
                        bid = current["bids_raw"][-1]
                        if bid["ponudena"] is None:
                            bid["ponudena"] = ponudena
                        if bid["isklicna"] is None:
                            bid["isklicna"] = isklicna
                        if bid["posto"] is None:
                            bid["posto"] = posto
    if current is not None:
        groups.append(current)
    return groups, warnings


def parse_zapisnik(pdf_path: str) -> List[MinutesGroup]:
    """Parsiraj zapisnik i vrati grupe UŠP Ogulin s ponudama i pobjednicima.

    Zapisnik bez Ogulin sekcije je valjan ulaz i vraca praznu listu (sve grupe
    iz objave su tada neprodane). Dize ``ParseError`` ako PDF nije citljiv ili
    ako neka ponuda ima neparsirabilni postotak.
    """
    path = Path(pdf_path)
    if not path.is_file():
        raise ParseError(f"PDF zapisnika ne postoji: {pdf_path}")

    try:
        raw_groups, warnings = _extract_groups(str(path))
    except ParseError:
        raise
    except Exception as exc:  # noqa: BLE001 - pdfplumber/lojni format
        raise ParseError(f"Ne mogu procitati PDF zapisnika {pdf_path}: {exc}") from exc

    groups: List[MinutesGroup] = []
    for raw in raw_groups:
        bids: List[Bid] = []
        for raw_bid in raw["bids_raw"]:
            posto = raw_bid["posto"]
            if posto is None:
                raise ParseError(
                    f"Zapisnik {path.name}: grupa {raw['rb']} ponuda "
                    f"{raw_bid['naziv_kupca']!r} nema parsirabilni postotak."
                )
            bids.append(
                Bid(
                    naziv_kupca=raw_bid["naziv_kupca"],
                    oib=raw_bid["oib"],
                    posto_iznad_pocetne=posto,
                    isklicna_eur_m3=raw_bid["isklicna"],
                    ponudena_vrijednost_eur=raw_bid["ponudena"],
                )
            )
        group = MinutesGroup(
            rb=raw["rb"],
            sumarija=raw["sumarija"],
            mjesto_prodaje=raw["mjesto"],
            vrsta_drva=raw["vrsta"],
            kolicina_m3=raw["kolicina"],
            bids=bids,
        )
        group.winner = select_winner(bids)
        groups.append(group)
    return groups
