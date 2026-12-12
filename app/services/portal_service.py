from __future__ import annotations

import re
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import httpx

from app.services.local_import_service import import_local_folder
from app.storage.db import get_connection, init_db
from app.storage.repo import get_nadmetanje_by_key, insert_nadmetanje_log

PORTAL_BASE = "https://nadmetanja.hrsume.hr/"
DEFAULT_TIMEOUT = 15.0
USER_AGENT = "licitacije-ogulin/1.0"

_AUCTION_HREF_RE = re.compile(
    r'href="(?P<href>[^"]*(?:prikaz|javnipoziv)\.asp\?kljucnaRijec=(?P<key>[^"&]+))"[^>]*>\s*(?P<title>[^<]+)',
    re.IGNORECASE,
)
_PDF_HREF_RE = re.compile(
    r'href="(?P<href>[^"]+\.pdf)"[^>]*>(?P<text>.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
_BROJ_RE = re.compile(r"\b(20\d{2})\s*[-/]\s*(\d{1,3})\b")
_TITLE_BROJ_RE = re.compile(r"BROJ\s+(20\d{2})\s*[-/]\s*(\d{1,3})", re.IGNORECASE)


def _clean_text(value: str) -> str:
    text = re.sub(r"<[^>]+>", " ", value)
    text = text.replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def _client(client: httpx.Client | None = None) -> tuple[httpx.Client, bool]:
    if client is not None:
        return client, False
    return (
        httpx.Client(
            timeout=DEFAULT_TIMEOUT,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        ),
        True,
    )


def parse_portal_list(html: str, base_url: str = PORTAL_BASE) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for m in _AUCTION_HREF_RE.finditer(html):
        key = m.group("key").strip()
        title = _clean_text(m.group("title"))
        if not key or key in seen:
            continue
        # samo javna nadmetanja drva
        if "drazba" not in key.lower():
            continue
        seen.add(key)
        broj_match = _TITLE_BROJ_RE.search(title) or _BROJ_RE.search(title) or _BROJ_RE.search(key)
        godina = int(broj_match.group(1)) if broj_match else None
        broj = str(int(broj_match.group(2))) if broj_match else None
        items.append(
            {
                "key": key,
                "title": title,
                "url": urljoin(base_url, m.group("href")),
                "godina": godina,
                "broj_nadmetanja": broj,
            }
        )
    return items


def _classify_pdf(href: str, text: str) -> str | None:
    hay = f"{href} {text}".lower()
    if "zapisnik" in hay:
        return "zapisnik"
    if "objav" in hay:
        return "objava"
    return None


def parse_prikaz_page(html: str, page_url: str) -> dict[str, Any]:
    objava_url = None
    zapisnik_url = None
    broj = None
    godina = None
    for m in _PDF_HREF_RE.finditer(html):
        href = m.group("href").strip()
        text = _clean_text(m.group("text"))
        full = urljoin(page_url, href)
        kind = _classify_pdf(href, text)
        if kind == "objava" and objava_url is None:
            objava_url = full
        elif kind == "zapisnik" and zapisnik_url is None:
            zapisnik_url = full
        bm = _BROJ_RE.search(href) or _BROJ_RE.search(text)
        if bm:
            godina = int(bm.group(1))
            broj = str(int(bm.group(2)))
    return {
        "objava_url": objava_url,
        "zapisnik_url": zapisnik_url,
        "godina": godina,
        "broj_nadmetanja": broj,
    }


def fetch_new_auctions(
    data_dir: str | Path = "data",
    *,
    client: httpx.Client | None = None,
    base_url: str = PORTAL_BASE,
) -> dict[str, Any]:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    http, owns = _client(client)
    try:
        pages = [base_url, urljoin(base_url, "indexArhivaNadmetanja.asp")]
        candidates: list[dict[str, Any]] = []
        errors: list[str] = []
        seen_keys: set[str] = set()
        fetched_any_page = False
        for page_url in pages:
            try:
                resp = http.get(page_url)
                resp.raise_for_status()
            except Exception as exc:  # noqa: BLE001
                if page_url == base_url:
                    errors.append(f"Provjera portala nije uspjela ({page_url}): {exc}")
                continue
            fetched_any_page = True
            for item in parse_portal_list(resp.text, base_url=page_url):
                if item["key"] in seen_keys:
                    continue
                seen_keys.add(item["key"])
                candidates.append(item)

        if not fetched_any_page:
            return {"items": [], "errors": errors}

        new_items: list[dict[str, Any]] = []
        for item in candidates:
            godina_hint = item.get("godina")
            broj_hint = item.get("broj_nadmetanja")
            if godina_hint and broj_hint:
                existing = get_nadmetanje_by_key(conn, int(godina_hint), str(broj_hint))
                if existing and existing["status"] not in {"greska"}:
                    continue
            try:
                page = http.get(item["url"])
                page.raise_for_status()
                details = parse_prikaz_page(page.text, item["url"])
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{item.get('title') or item.get('key')}: {exc}")
                continue
            godina = details.get("godina") or godina_hint
            broj = details.get("broj_nadmetanja") or broj_hint
            item_out = {**item, **details, "godina": godina, "broj_nadmetanja": broj}
            if not godina or not broj:
                continue
            existing = get_nadmetanje_by_key(conn, int(godina), str(broj))
            if existing and existing["status"] != "greska":
                continue
            if not item_out.get("objava_url") or not item_out.get("zapisnik_url"):
                item_out["status"] = "nije_spremno"
                item_out["poruka"] = "Nedostaje objava ili zapisnik PDF."
            else:
                item_out["status"] = "novo"
                item_out["poruka"] = ""
            new_items.append(item_out)
        return {"items": new_items, "errors": errors}
    finally:
        conn.close()
        if owns:
            http.close()


def _download_pdf(http: httpx.Client, url: str, dest: Path) -> Path:
    resp = http.get(url)
    resp.raise_for_status()
    content = resp.content
    if not content.startswith(b"%PDF"):
        raise ValueError(f"Preuzeti sadržaj nije PDF: {url}")
    dest.write_bytes(content)
    return dest


def _log_error(data_dir: str | Path, godina: int, broj: str, poruka: str) -> None:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        existing = get_nadmetanje_by_key(conn, int(godina), str(broj))
        record = {
            "godina": int(godina),
            "broj_nadmetanja": str(broj),
            "datum_nadmetanja": None,
            "datum_provjere": datetime.now().isoformat(timespec="seconds"),
            "status": "greska",
            "pdf_objava_putanja": None,
            "pdf_zapisnik_putanja": None,
            "napomena": poruka,
        }
        if existing:
            from app.storage.repo import delete_parsed_records, update_nadmetanje_log

            update_nadmetanje_log(conn, int(existing["id"]), record, commit=False)
            delete_parsed_records(conn, int(existing["id"]), commit=False)
        else:
            insert_nadmetanje_log(conn, record, commit=False)
        conn.commit()
    except Exception:
        conn.rollback()
    finally:
        conn.close()


def import_portal_auction(
    key: str,
    data_dir: str | Path = "data",
    *,
    client: httpx.Client | None = None,
    base_url: str = PORTAL_BASE,
    confirm_overwrite: bool = False,
) -> dict[str, Any]:
    http, owns = _client(client)
    try:
        page_url = urljoin(base_url, f"prikaz.asp?kljucnaRijec={key}")
        try:
            page = http.get(page_url)
            page.raise_for_status()
            details = parse_prikaz_page(page.text, page_url)
        except Exception as exc:  # noqa: BLE001
            return {
                "results": [
                    {
                        "godina": None,
                        "broj_nadmetanja": key,
                        "status": "greska",
                        "poruka": f"Ne mogu dohvatiti nadmetanje s portala: {exc}",
                    }
                ],
                "summary": {"uvezeno": 0, "preskoceno": 0, "greska": 1, "nema_ogulin_podataka": 0, "za_potvrdu": []},
            }

        objava_url = details.get("objava_url")
        zapisnik_url = details.get("zapisnik_url")
        godina = details.get("godina")
        broj = details.get("broj_nadmetanja")
        db_path = init_db(data_dir)
        conn = get_connection(db_path)
        try:
            existing = get_nadmetanje_by_key(conn, int(godina), str(broj)) if godina and broj else None
        finally:
            conn.close()

        if not objava_url or not zapisnik_url or not godina or not broj:
            poruka = "Nije pronađena objava i/ili zapisnik PDF na portalu."
            if godina and broj and not existing:
                _log_error(data_dir, int(godina), str(broj), poruka)
            return {
                "results": [
                    {
                        "godina": godina,
                        "broj_nadmetanja": broj or key,
                        "status": "greska",
                        "poruka": poruka if not existing else f"{poruka} Postojeći podaci nisu mijenjani.",
                    }
                ],
                "summary": {"uvezeno": 0, "preskoceno": 0, "greska": 1, "nema_ogulin_podataka": 0, "za_potvrdu": []},
            }

        if existing and not confirm_overwrite and existing["status"] != "greska":
            return {
                "results": [
                    {
                        "godina": int(godina),
                        "broj_nadmetanja": str(broj),
                        "status": "preskoceno",
                        "poruka": "Nadmetanje već postoji; potreban je ponovni uvoz s potvrdom.",
                    }
                ],
                "summary": {
                    "uvezeno": 0,
                    "preskoceno": 1,
                    "greska": 0,
                    "nema_ogulin_podataka": 0,
                    "za_potvrdu": [{"godina": int(godina), "broj_nadmetanja": str(broj)}],
                },
            }

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            objava_name = f"Objava {godina}-{broj}.pdf"
            zapisnik_name = f"Zapisnik {godina}-{broj}.pdf"
            try:
                _download_pdf(http, objava_url, tmp_dir / objava_name)
                _download_pdf(http, zapisnik_url, tmp_dir / zapisnik_name)
            except Exception as exc:  # noqa: BLE001
                poruka = f"Preuzimanje s portala nije uspjelo: {exc}"
                if not existing:
                    _log_error(data_dir, int(godina), str(broj), poruka)
                else:
                    poruka = f"{poruka} Postojeći podaci nisu mijenjani."
                return {
                    "results": [
                        {
                            "godina": int(godina),
                            "broj_nadmetanja": str(broj),
                            "status": "greska",
                            "poruka": poruka,
                        }
                    ],
                    "summary": {"uvezeno": 0, "preskoceno": 0, "greska": 1, "nema_ogulin_podataka": 0, "za_potvrdu": []},
                }

            return import_local_folder(tmp_dir, data_dir=data_dir, confirm_overwrite=confirm_overwrite)
    finally:
        if owns:
            http.close()
