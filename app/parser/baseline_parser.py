from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from openpyxl import load_workbook


class BaselineParseError(Exception):
    """Excel baseline se ne može pouzdano pročitati."""


@dataclass
class BaselineGroupa:
    nadmetanje: str
    rb_grupa: int
    vrijednost: float
    broj_redaka: int
    sumarija: str | None = None


@dataclass
class BaselineRezultat:
    godina: int
    izvorni_naziv: str
    ukupni_iznos: float
    deklarirani_ukupni_iznos: float | None
    broj_grupa: int
    broj_redaka: int
    grupe: dict[tuple[str, int, str | None], BaselineGroupa]
    upozorenja: list[str] = field(default_factory=list)


_NADM_RE = re.compile(r"(?<!\d)(20\d{2}|\d{2})\s*[-/]\s*(\d+)(?!\d)")
_PLAIN_RE = re.compile(r"^\s*0*(\d{1,3})\s*$")


def _norm_header(value: Any) -> str:
    return "".join(str(value or "").lower().split())


def _to_float(value: Any) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        text = str(value).strip().replace(" ", "")
        if "," in text and "." in text:
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", ".")
        return float(Decimal(text))
    except (InvalidOperation, ValueError):
        return None


def _norm_sumarija(value: Any) -> str | None:
    text = " ".join(str(value or "").split()).strip().casefold()
    return text or None


def _norm_nadmetanje(value: Any, godina: int) -> str | None:
    text = str(value or "").strip()
    match = _NADM_RE.search(text)
    if match:
        godina_nadmetanja = int(match.group(1))
        if godina_nadmetanja < 100:
            godina_nadmetanja += 2000
        if godina_nadmetanja != int(godina):
            return None
        return str(int(match.group(2)))
    match = _PLAIN_RE.match(text)
    return str(int(match.group(1))) if match else None


def _lociraj_stupce(row: tuple[Any, ...]) -> dict[str, int]:
    indeksi: dict[str, int] = {}
    for i, value in enumerate(row[:20]):
        norm = _norm_header(value)
        if not norm:
            continue
        if "nadm" in norm and "br" in norm and "datum" not in norm and "nadm" not in indeksi:
            indeksi["nadm"] = i
        elif (norm == "r.br.grupe" or (norm.startswith("r.br") and "grupe" in norm)) and "rb" not in indeksi:
            indeksi["rb"] = i
        elif "vrijednost" in norm and "p.s." in norm and "/m3" not in norm and "vrijednost" not in indeksi:
            indeksi["vrijednost"] = i
        elif "šumarija" in norm and "sumarija" not in indeksi:
            indeksi["sumarija"] = i
    return indeksi


def parse_baseline(path: str | Path, godina: int) -> BaselineRezultat:
    """Čita Excel baseline Izračun_LIC_ANALIZA (list SVE).

    Retci sa sažetkom (UKUPNO) ne ulaze u zbroj po Grupama. Vrijednost po Grupi
    je zbroj svih njezinih redaka stupca „Vrijednost na p.s.”.
    """
    putanja = Path(path)
    try:
        workbook = load_workbook(putanja, data_only=True, read_only=True)
    except Exception as exc:
        raise BaselineParseError(f"Excel baseline nije čitljiv: {exc}") from exc

    try:
        sheet = next(
            (ws for ws in workbook.worksheets if _norm_header(ws.title) == "sve"),
            None,
        )
        if sheet is None:
            dostupni = ", ".join(ws.title for ws in workbook.worksheets) or "nema listova"
            raise BaselineParseError(
                f"Excel baseline nema list 'SVE' (dostupni: {dostupni})."
            )

        header_row = None
        indeksi: dict[str, int] = {}
        for broj_retka, row in enumerate(
            sheet.iter_rows(min_row=1, max_row=min(sheet.max_row, 15), max_col=20, values_only=True),
            1,
        ):
            kandidati = _lociraj_stupce(row)
            if {"nadm", "rb", "vrijednost"} <= set(kandidati):
                header_row, indeksi = broj_retka, kandidati
                break
        if header_row is None:
            raise BaselineParseError(
                "Excel baseline nema prepoznatljive stupce 'Nadm. Br.', 'R.BR. Grupe' "
                "i 'Vrijednost na p.s.' na listu 'SVE'."
            )

        grupe: dict[tuple[str, int, str | None], BaselineGroupa] = {}
        ukupni_iznos = 0.0
        deklarirani: float | None = None
        broj_redaka = 0
        upozorenja: list[str] = []

        for broj_retka, row in enumerate(
            sheet.iter_rows(min_row=header_row + 1, max_col=20, values_only=True),
            header_row + 1,
        ):
            def vrijednost_stupca(kod: str) -> Any:
                i = indeksi[kod]
                return row[i] if i < len(row) else None

            rb_raw = vrijednost_stupca("rb")
            nadm_raw = vrijednost_stupca("nadm")
            iznos_raw = vrijednost_stupca("vrijednost")
            if iznos_raw is None or str(iznos_raw).strip() == "":
                continue
            tekst = " ".join(str(x or "") for x in row[:10]).lower()
            if "ukupn" in tekst or str(rb_raw or "").strip() in {"", "0", "0.0"}:
                if "sveukupn" in tekst:
                    iznos = _to_float(iznos_raw)
                    if iznos is None:
                        raise BaselineParseError(
                            f"Retak {broj_retka}: nevažeći deklarirani ukupni iznos '{iznos_raw}'."
                        )
                    if deklarirani is None:
                        deklarirani = round(iznos, 2)
                continue

            nadmetanje = _norm_nadmetanje(nadm_raw, godina)
            if nadmetanje is None:
                upozorenja.append(f"Retak {broj_retka}: nadmetanje '{nadm_raw}' nije iz godine {godina}.")
                continue
            try:
                rb_decimal = Decimal(str(rb_raw).strip())
                if rb_decimal != rb_decimal.to_integral_value():
                    raise ValueError
                rb = int(rb_decimal)
            except (InvalidOperation, TypeError, ValueError):
                upozorenja.append(f"Retak {broj_retka}: nevažeći RB grupe '{rb_raw}'.")
                continue

            iznos = _to_float(iznos_raw)
            if iznos is None:
                raise BaselineParseError(
                    f"Retak {broj_retka}: nevažeći iznos na p.s. '{iznos_raw}'."
                )
            sumarija_raw = (
                vrijednost_stupca("sumarija") if "sumarija" in indeksi else None
            )
            sumarija = _norm_sumarija(sumarija_raw)
            kljuc = (nadmetanje, rb, sumarija)
            postojece = grupe.get(kljuc)
            if postojece is None:
                grupe[kljuc] = BaselineGroupa(
                    nadmetanje=nadmetanje,
                    rb_grupa=rb,
                    vrijednost=round(iznos, 2),
                    broj_redaka=1,
                    sumarija=sumarija,
                )
            else:
                postojece.vrijednost = round(postojece.vrijednost + iznos, 2)
                postojece.broj_redaka += 1
            ukupni_iznos += iznos
            broj_redaka += 1

        if not grupe:
            raise BaselineParseError(
                "Excel baseline nema nijedne Grupe s vrijednošću na p.s. za traženu godinu."
            )
        if deklarirani is not None and abs(deklarirani - round(ukupni_iznos, 2)) > 0.05:
            upozorenja.append(
                f"Zbroj redaka ({round(ukupni_iznos, 2):.2f} EUR) ne slaže se s "
                f"deklariranim ukupnim iznosom ({deklarirani:.2f} EUR)."
            )

        return BaselineRezultat(
            godina=int(godina),
            izvorni_naziv=putanja.name,
            ukupni_iznos=round(ukupni_iznos, 2),
            deklarirani_ukupni_iznos=deklarirani,
            broj_grupa=len(grupe),
            broj_redaka=broj_redaka,
            grupe=grupe,
            upozorenja=upozorenja[:20],
        )
    except BaselineParseError:
        raise
    except Exception as exc:
        raise BaselineParseError(f"Excel baseline nije čitljiv: {exc}") from exc
    finally:
        workbook.close()
