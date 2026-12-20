"""Adapter za prijavu i preuzimanje paketa s prodaja.hrsume.hr.

Prijava i kolačići sesije žive samo u memoriji tijekom jednog preuzimanja.
Lozinka se ne sprema i ne vraća u rezultatima.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from html import unescape
from pathlib import PurePath

import httpx

BASE = "https://prodaja.hrsume.hr"
LOGIN_URL = BASE + "/Prijava"
PAGE_URL = BASE + "/Drazbe/KolicineUSP"
ROWS_URL = BASE + "/Drazbe/GetKolicineUSP/"
FILE_URL = BASE + "/Drazbe/PreuzmiDatoteku/"
UA = "licitacije-ogulin/1.0"
DEFAULT_TIMEOUT = 30.0
DEFAULT_USP = "UŠP OGULIN"


class PortalProdajaError(Exception):
    """Greška pri radu s portalom prodaja.hrsume.hr."""

    def __init__(self, message: str, *, kind: str = "prijava") -> None:
        super().__init__(message)
        self.kind = kind


@dataclass(frozen=True)
class PaketFile:
    row_id: int
    naziv: str
    partija: str | None = None
    kolicina_m3: float | None = None


def _norm(value: str | None) -> str:
    text = str(value or "").replace("đ", "d").replace("Đ", "d")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "", text.casefold())


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", value))).strip()


def _options_from(html: str, select_id: str) -> dict[str, str]:
    match = re.search(
        rf'<select[^>]*id="{re.escape(select_id)}".*?</select>',
        html,
        re.S | re.I,
    )
    if not match:
        return {}
    result: dict[str, str] = {}
    for opt in re.finditer(
        r'<option[^>]*value="([^"]*)"[^>]*>(.*?)</option>',
        match.group(0),
        re.S | re.I,
    ):
        result[_clean(opt.group(2))] = opt.group(1)
    return result


def _pick(
    options: dict[str, str],
    query: str | None,
    default: str | None = None,
    *,
    godina: int | None = None,
) -> str | None:
    """Pick an option label for *query*, constrained to *godina* when supplied.

    The reference helper falls back to ``datetime.now().year`` and substring
    matching, which can select another year's tender. For an auction identified
    by year + number we never want that: an exact match is required, otherwise
    the caller reports "not found" instead of downloading wrong data.
    """
    query = query or default
    if not query:
        return None
    wanted = _norm(query)
    for label in options:
        if _norm(label) == wanted:
            return label
    if godina is None:
        return None
    short = str(query).strip().split("-")[-1]
    candidate = _norm(f"{int(godina)}-{short}")
    for label in options:
        if _norm(label) == candidate:
            return label
    return None


def _safe_name(value: str | None, fallback: str) -> str:
    name = PurePath(str(value or "").replace("\\", "/")).name
    name = re.sub(r'[<>:"/\\|?*]', "_", name).strip()
    return name or f"{fallback}.zip"


def client(*, timeout: float = DEFAULT_TIMEOUT) -> httpx.Client:
    return httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": UA})


def login(http: httpx.Client, username: str, password: str) -> None:
    response = http.post(
        LOGIN_URL,
        data={"username": username, "password": password, "rememberMe": "false"},
        headers={"User-Agent": UA},
        follow_redirects=True,
        timeout=DEFAULT_TIMEOUT,
    )
    response.raise_for_status()
    if "/Prijava" in str(response.url):
        raise PortalProdajaError("Prijava nije uspjela (korisničko ime i/ili lozinka nisu ispravni).")
    page = http.get(PAGE_URL, headers={"User-Agent": UA}, follow_redirects=True, timeout=DEFAULT_TIMEOUT)
    page.raise_for_status()
    if "/Prijava" in str(page.url) or "Prijava u sustav" in page.text:
        raise PortalProdajaError("Prijava nije uspjela (korisničko ime i/ili lozinka nisu ispravni).")


def list_paket_files(
    http: httpx.Client,
    *,
    godina: int,
    broj_nadmetanja: str,
    usp: str = DEFAULT_USP,
) -> list[PaketFile]:
    page = http.get(PAGE_URL, headers={"User-Agent": UA}, follow_redirects=True, timeout=DEFAULT_TIMEOUT)
    page.raise_for_status()
    if "/Prijava" in str(page.url) or "Prijava u sustav" in page.text:
        raise PortalProdajaError("Sesija nije prijavljena.", kind="sesija")
    pozivi = _options_from(page.text, "poziv")
    uspovi = _options_from(page.text, "uspid")
    tender_query = f"{int(godina)}-{str(broj_nadmetanja).strip()}"
    tender_label = _pick(pozivi, tender_query, godina=godina)
    usp_label = _pick(uspovi, usp, default=DEFAULT_USP)
    if not tender_label:
        dostupno = ", ".join(list(pozivi)[:8]) or "nema dostupnih nadmetanja"
        raise PortalProdajaError(
            f"Nadmetanje {tender_query} nije pronađeno na portalu. Dostupno: {dostupno}",
            kind="nadmetanje",
        )
    if not usp_label:
        dostupno = ", ".join(list(uspovi)[:8]) or "nema dostupnih UŠP-ova"
        raise PortalProdajaError(f"UŠP '{usp}' nije pronađen na portalu. Dostupno: {dostupno}", kind="usp")

    payload = {"pozivid": int(pozivi[tender_label]), "uspid": int(uspovi[usp_label])}
    rows_resp = http.post(
        ROWS_URL,
        json=payload,
        headers={"User-Agent": UA, "Content-Type": "application/json; charset=utf-8"},
        follow_redirects=True,
        timeout=DEFAULT_TIMEOUT,
    )
    rows_resp.raise_for_status()
    try:
        rows = rows_resp.json()
    except ValueError as exc:
        raise PortalProdajaError("Portal je vratio neočekivan odgovor (nije JSON).", kind="odgovor") from exc
    if not isinstance(rows, list):
        raise PortalProdajaError("Portal je vratio neočekivan popis paketa.", kind="odgovor")

    files: list[PaketFile] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if not row.get("DatotekaPostoji") or not row.get("DatotekaNaziv"):
            continue
        row_id = row.get("ID")
        if row_id is None:
            continue
        try:
            kolicina = float(row["Kolicina"]) if row.get("Kolicina") is not None else None
        except (TypeError, ValueError):
            kolicina = None
        files.append(
            PaketFile(
                row_id=int(row_id),
                naziv=_safe_name(str(row.get("DatotekaNaziv")), str(row_id)),
                partija=str(row.get("PartijaText") or "").strip() or None,
                kolicina_m3=kolicina,
            )
        )
    return files


def download_paket_file(http: httpx.Client, row_id: int) -> bytes:
    response = http.get(
        FILE_URL + str(int(row_id)),
        headers={"User-Agent": UA},
        follow_redirects=True,
        timeout=120.0,
    )
    response.raise_for_status()
    content = response.content
    if len(content) < 4 or content[:2] != b"PK":
        raise PortalProdajaError("Preuzeti sadržaj nije valjana ZIP arhiva.", kind="zip")
    return content
