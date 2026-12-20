from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from app.adapters.portal_prodaja import (
    DEFAULT_USP,
    PortalProdajaError,
    download_paket_file,
    list_paket_files,
    login,
)
from app.domain.models import IZRACUN_RAZLOGI, IZRACUN_STATUSES
from app.services.izracun_service import _map_sortiment, _map_vrsta
from app.storage.db import get_connection, init_db
from app.storage.repo import (
    delete_paket_grupa_veza,
    delete_paket_stavke,
    get_nadmetanje_by_key,
    parse_izracun_razlozi,
    get_paket,
    get_potvrdena_veza_za_grupu,
    get_potvrdena_veza_za_paket,
    insert_izracun_dogadaj,
    insert_paket_grupa_veza_dogadaj,
    list_izracun_dogadaji,
    list_paket_grupa_veze,
    list_paket_grupa_veza_dogadaji,
    list_paket_stavke,
    list_paketi,
    list_prodane_grupe_za_nadmetanje,
    list_potvrdene_veze_za_nadmetanje,
    replace_paket_stavke,
    upsert_paket,
    upsert_paket_grupa_veza,
    update_paket_grupa_veza_status,
    upsert_izracun_rezultat,
)

DEFAULT_TIMEOUT = 30.0


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_name(name: str) -> str:
    safe = "".join(c for c in name if c.isalnum() or c in " ._-()").strip().replace(" ", "_")
    return safe or "paket.zip"


def _safe_extract_zip(zip_path: Path, dest_dir: Path) -> list[str]:
    extracted: list[str] = []
    dest_dir.mkdir(parents=True, exist_ok=True)
    resolved_root = dest_dir.resolve()
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            name = info.filename
            if not name or name.endswith("/"):
                continue
            target = (resolved_root / name).resolve()
            try:
                target.relative_to(resolved_root)
            except ValueError:
                raise ValueError(f"ZIP zapis izlazi iz ciljanog direktorija: {name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, target.open("wb") as out:
                shutil.copyfileobj(src, out)
            extracted.append(str(target))
    return extracted


def _paket_dir(data_dir: str | Path, godina: int, broj: str) -> Path:
    p = Path(data_dir) / "paketi" / f"{godina}-{broj}"
    p.mkdir(parents=True, exist_ok=True)
    return p


def import_local_paket(
    data_dir: str | Path,
    nadmetanje_id: int,
    source_path: str | Path,
    *,
    confirm_overwrite: bool = False,
) -> dict[str, Any]:
    src = Path(source_path)
    if not src.is_file():
        raise ValueError(f"Paket ne postoji: {src}")
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        nad = conn.execute("SELECT * FROM nadmetanja WHERE id=?", (int(nadmetanje_id),)).fetchone()
        if nad is None:
            raise ValueError("Nadmetanje ne postoji.")
        nad = dict(nad)
        dest_dir = _paket_dir(data_dir, int(nad["godina"]), str(nad["broj_nadmetanja"]))
        dest = dest_dir / _safe_name(src.name)
        existing = conn.execute(
            "SELECT * FROM paketi WHERE nadmetanje_id=? AND naziv=? AND izvor='lokalno'",
            (int(nadmetanje_id), dest.name),
        ).fetchone()
        if existing and not confirm_overwrite:
            return {"status": "preskoceno", "poruka": "Paket ve? postoji; potrebna potvrda za zamjenu.", "naziv": dest.name}
        tmp = dest.with_suffix(dest.suffix + ".tmp")
        shutil.copy2(src, tmp)
        tmp.replace(dest)
        extracted = []
        if dest.suffix.lower() == ".zip":
            extract_dir = dest_dir / dest.stem
            if extract_dir.exists() and confirm_overwrite:
                shutil.rmtree(extract_dir)
            extracted = _safe_extract_zip(dest, extract_dir)
        rec = {
            "nadmetanje_id": int(nadmetanje_id),
            "grupa_id": None,
            "naziv": dest.name,
            "izvor": "lokalno",
            "status": "preuzet",
            "lokalna_putanja": str(dest),
            "sha256": _sha256(dest),
            "velicina_b": dest.stat().st_size,
            "preuzet_at": datetime.now().isoformat(timespec="seconds"),
            "napomena": f"Izvorna putanja: {src}; raspakirano_datoteka={len(extracted)}",
        }
        upsert_paket(conn, rec, commit=True)
        return {"status": "preuzet", "paket": rec, "raspakirano": len(extracted)}
    finally:
        conn.close()


def download_paket_url(
    data_dir: str | Path,
    nadmetanje_id: int,
    url: str,
    *,
    confirm_overwrite: bool = False,
    username: str | None = None,
    password: str | None = None,
) -> dict[str, Any]:
    # password is used only for this request and never persisted
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        nad = conn.execute("SELECT * FROM nadmetanja WHERE id=?", (int(nadmetanje_id),)).fetchone()
        if nad is None:
            raise ValueError("Nadmetanje ne postoji.")
        nad = dict(nad)
        name = _safe_name(Path(url.split("?")[0]).name or f"paket-{nadmetanje_id}.bin")
        dest_dir = _paket_dir(data_dir, int(nad["godina"]), str(nad["broj_nadmetanja"]))
        dest = dest_dir / name
        existing = conn.execute(
            "SELECT * FROM paketi WHERE nadmetanje_id=? AND naziv=? AND izvor='portal'",
            (int(nadmetanje_id), dest.name),
        ).fetchone()
        if existing and not confirm_overwrite:
            return {"status": "preskoceno", "poruka": "Paket ve? postoji; potrebna potvrda za zamjenu.", "naziv": dest.name}
        auth = (username, password) if username and password else None
        with httpx.Client(timeout=DEFAULT_TIMEOUT, follow_redirects=True, auth=auth) as client:
            resp = client.get(url)
            resp.raise_for_status()
            content = resp.content
        if len(content) < 4:
            raise ValueError("Preuzeti sadr?aj je prazan ili neispravan.")
        tmp = dest.with_suffix(dest.suffix + ".tmp")
        tmp.write_bytes(content)
        tmp.replace(dest)
        extracted = []
        if zipfile.is_zipfile(dest):
            extract_dir = dest_dir / dest.stem
            if extract_dir.exists() and confirm_overwrite:
                shutil.rmtree(extract_dir)
            extracted = _safe_extract_zip(dest, extract_dir)
        rec = {
            "nadmetanje_id": int(nadmetanje_id),
            "grupa_id": None,
            "naziv": dest.name,
            "izvor": "portal",
            "status": "preuzet",
            "lokalna_putanja": str(dest),
            "sha256": _sha256(dest),
            "velicina_b": dest.stat().st_size,
            "preuzet_at": datetime.now().isoformat(timespec="seconds"),
            "napomena": f"URL: {url}; raspakirano_datoteka={len(extracted)}",
        }
        upsert_paket(conn, rec, commit=True)
        return {"status": "preuzet", "paket": rec, "raspakirano": len(extracted)}
    except Exception as exc:
        try:
            upsert_paket(conn, {
                "nadmetanje_id": int(nadmetanje_id), "grupa_id": None, "naziv": name if 'name' in locals() else 'paket',
                "izvor": "portal", "status": "greska", "lokalna_putanja": None, "sha256": None,
                "velicina_b": None, "preuzet_at": datetime.now().isoformat(timespec="seconds"),
                "napomena": str(exc),
            }, commit=True)
        except Exception:
            pass
        raise
    finally:
        conn.close()


def _paket_matches_grupa(paket: Any, grupa: dict[str, Any]) -> bool:
    """Pravilo odabira paketa za grupu: partija/RB grupe mora biti u paketu."""
    rb = str(grupa.get("rb_grupa") or "").strip()
    if not rb:
        return False
    partija = str(getattr(paket, "partija", "") or "").strip()
    if partija == rb or partija.endswith("-" + rb):
        return True
    return rb in _extract_numbers(str(getattr(paket, "naziv", "") or ""))


def _oznaci_grupe_bez_paketa(
    conn: sqlite3.Connection,
    *,
    nadmetanje_id: int,
    grupa_id: int | None,
    kod: str,
    razlog: str,
) -> None:
    """AC4: grupa dobiva status nije_izracunato s razlogom, bez diranja izračunatih."""
    if grupa_id is not None:
        ciljne = [dict(r) for r in conn.execute(
            "SELECT id FROM grupe_prodane WHERE id=? AND nadmetanje_id=?",
            (int(grupa_id), int(nadmetanje_id)),
        ).fetchall()]
    else:
        ciljne = list_prodane_grupe_za_nadmetanje(conn, int(nadmetanje_id))
    if not ciljne:
        return
    sada = datetime.now().isoformat(timespec="seconds")
    promijenjeno = 0
    for grupa in ciljne:
        gid = int(grupa["id"])
        prethodno = conn.execute(
            "SELECT status FROM izracun_rezultat WHERE grupa_id=?", (gid,)
        ).fetchone()
        if prethodno and str(prethodno["status"]) in ("izracunato", "rucno"):
            continue
        upsert_izracun_rezultat(conn, {
            "grupa_id": gid,
            "status": "nije_izracunato",
            "razlog": kod,
            "razlozi": [{"kod": kod, "opis": razlog}],
            "izracunato_at": sada,
            "stavke": [],
        }, commit=False)
        insert_izracun_dogadaj(conn, grupa_id=gid, vrsta="izracun", dogodilo_at=sada,
                               podaci={"izvor": "portal", "novo": {"status": "nije_izracunato", "razlog": kod}},
                               commit=False)
        promijenjeno += 1
    if promijenjeno:
        conn.commit()


def download_paketi_s_portala(
    data_dir: str | Path,
    nadmetanje_id: int,
    *,
    username: str,
    password: str,
    usp: str = DEFAULT_USP,
    confirm_overwrite: bool = False,
    grupa_id: int | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Prijavi se na prodaja.hrsume.hr i preuzmi pakete nadmetanja.

    Ako je ``grupa_id`` zadan, preuzimaju se samo paketi čija partija/RB
    odgovara toj grupi. Lozinka postoji samo u ovom pozivu: ne sprema se u
    bazu, datoteke ni poruke. HTTP klijent se zatvara nakon preuzimanja.
    """
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    owns_client = client is None
    http = client or httpx.Client(timeout=DEFAULT_TIMEOUT, follow_redirects=True)
    found: list[dict[str, Any]] = []
    downloaded: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    try:
        nad = conn.execute("SELECT * FROM nadmetanja WHERE id=?", (int(nadmetanje_id),)).fetchone()
        if nad is None:
            raise ValueError("Nadmetanje ne postoji.")
        nad = dict(nad)
        godina = int(nad["godina"])
        broj = str(nad["broj_nadmetanja"])
        dest_dir = _paket_dir(data_dir, godina, broj)

        grupa: dict[str, Any] | None = None
        if grupa_id is not None:
            grow = conn.execute(
                "SELECT * FROM grupe_prodane WHERE id=? AND nadmetanje_id=?",
                (int(grupa_id), int(nadmetanje_id)),
            ).fetchone()
            if grow is None:
                raise ValueError("Grupa ne postoji u ovom nadmetanju.")
            grupa = dict(grow)

        login(http, username, password)
        paketi = list_paket_files(http, godina=godina, broj_nadmetanja=broj, usp=usp)
        if grupa is not None:
            paketi = [p for p in paketi if _paket_matches_grupa(p, grupa)]
        found = [
            {
                "naziv": p.naziv,
                "partija": p.partija,
                "kolicina_m3": p.kolicina_m3,
                "row_id": p.row_id,
            }
            for p in paketi
        ]
        if not paketi:
            reason = (
                f"nema Paketa: portal za grupu RB {grupa['rb_grupa']} nije pronašao dostupan paket."
                if grupa is not None
                else "nema Paketa: portal za ovo nadmetanje nije pronašao nijedan dostupan paket."
            )
            _oznaci_grupe_bez_paketa(conn, nadmetanje_id=int(nadmetanje_id), grupa_id=grupa_id,
                                     kod="nema_paketa", razlog=reason)
            return {
                "status": "nema_paketa",
                "poruka": reason,
                "nadmetanje_id": int(nadmetanje_id),
                "grupa_id": grupa_id,
                "pronadeno": 0,
                "preuzeto": 0,
                "preskoceno": 0,
                "gresaka": 0,
                "paketi": [],
                "preuzeti": [],
                "preskoceni": [],
                "greske": [],
            }

        seen_names: set[str] = set()
        for paket in paketi:
            name = _safe_name(paket.naziv)
            if name in seen_names:
                stem, suffix = Path(name).stem, Path(name).suffix
                name = f"{stem}-{paket.row_id}{suffix}"
            seen_names.add(name)
            dest = dest_dir / name
            row = {
                "naziv": dest.name,
                "partija": paket.partija,
                "kolicina_m3": paket.kolicina_m3,
            }
            existing = conn.execute(
                "SELECT * FROM paketi WHERE nadmetanje_id=? AND naziv=? AND izvor='portal'",
                (int(nadmetanje_id), dest.name),
            ).fetchone()
            # Privremena greška nije potvrđeni paket: smije se pokušati ponovno.
            if existing and str(existing["status"]) != "greska" and not confirm_overwrite:
                skipped.append({**row, "razlog": "Paket već postoji; potrebna potvrda za zamjenu."})
                continue
            tmp = dest.with_suffix(dest.suffix + ".tmp")
            extract_tmp = dest_dir / f".{dest.stem}-extract-{paket.row_id}"
            backup_zip: Path | None = None
            backup_extract: Path | None = None
            try:
                content = download_paket_file(http, paket.row_id)
                if len(content) < 4:
                    raise ValueError("Preuzeti sadržaj je prazan ili neispravan.")
                tmp.write_bytes(content)
                if not zipfile.is_zipfile(tmp):
                    raise ValueError("Preuzeti sadržaj nije valjana ZIP arhiva.")
                extract_dir = dest_dir / dest.stem
                if extract_tmp.exists():
                    shutil.rmtree(extract_tmp)
                extracted = _safe_extract_zip(tmp, extract_tmp)

                # Atomarna zamjena: stari ZIP i raspakirani sadržaj ostaju netaknuti
                # dok novi sadržaj nije potpuno preuzet i raspakiran.
                if dest.exists():
                    backup_zip = dest.with_suffix(dest.suffix + ".bak")
                    if backup_zip.exists():
                        backup_zip.unlink()
                    dest.replace(backup_zip)
                if extract_dir.exists():
                    backup_extract = extract_dir.with_name(extract_dir.name + ".bak")
                    if backup_extract.exists():
                        shutil.rmtree(backup_extract)
                    extract_dir.replace(backup_extract)
                tmp.replace(dest)
                extract_tmp.replace(extract_dir)
                if backup_zip is not None and backup_zip.exists():
                    backup_zip.unlink()
                if backup_extract is not None and backup_extract.exists():
                    shutil.rmtree(backup_extract)

                rec = {
                    "nadmetanje_id": int(nadmetanje_id),
                    "grupa_id": (existing["grupa_id"] if existing else None) or (grupa_id if grupa else None),
                    "naziv": dest.name,
                    "izvor": "portal",
                    "status": "preuzet",
                    "lokalna_putanja": str(dest),
                    "sha256": _sha256(dest),
                    "velicina_b": dest.stat().st_size,
                    "preuzet_at": datetime.now().isoformat(timespec="seconds"),
                    "napomena": (
                        f"ID retka portala: {paket.row_id}"
                        + (f"; partija: {paket.partija}" if paket.partija else "")
                        + f"; raspakirano_datoteka={len(extracted)}"
                    ),
                }
                upsert_paket(conn, rec, commit=True)
                if paket.kolicina_m3 is not None:
                    conn.execute(
                        "UPDATE paketi SET kolicina_m3=? WHERE nadmetanje_id=? AND naziv=? AND izvor='portal'",
                        (paket.kolicina_m3, int(nadmetanje_id), dest.name),
                    )
                    conn.commit()
                downloaded.append({**row, "paket": rec, "raspakirano": len(extracted)})
            except Exception as exc:  # jedan paket ne prekida ostale
                # Rollback zamjene prije bilježenja greške.
                if backup_extract is not None and backup_extract.exists():
                    if extract_dir.exists():
                        shutil.rmtree(extract_dir)
                    backup_extract.replace(extract_dir)
                if backup_zip is not None and backup_zip.exists():
                    if dest.exists():
                        dest.unlink()
                    backup_zip.replace(dest)
                if tmp.exists():
                    tmp.unlink()
                if extract_tmp.exists():
                    shutil.rmtree(extract_tmp)
                reason = str(exc)
                errors.append({**row, "razlog": reason})
                # Ne prepisuj ispravan zapis ako je preuzimanje već jednom uspjelo.
                if not (existing and str(existing["status"]) == "preuzet" and dest.exists()):
                    upsert_paket(conn, {
                        "nadmetanje_id": int(nadmetanje_id),
                        "grupa_id": existing["grupa_id"] if existing else (grupa_id if grupa else None),
                        "naziv": dest.name,
                        "izvor": "portal",
                        "status": "greska",
                        "lokalna_putanja": None,
                        "sha256": None,
                        "velicina_b": None,
                        "preuzet_at": datetime.now().isoformat(timespec="seconds"),
                        "napomena": reason,
                    }, commit=True)

        if errors and not downloaded:
            status = "greska"
        elif downloaded and errors:
            status = "djelomicno"
        elif downloaded:
            status = "preuzet"
        else:
            status = "preskoceno"
        if status in ("greska", "nema_paketa"):
            _oznaci_grupe_bez_paketa(conn, nadmetanje_id=int(nadmetanje_id), grupa_id=grupa_id,
                                     kod=status, razlog=errors[0]["razlog"] if errors else "nema Paketa")
        return {
            "status": status,
            "nadmetanje_id": int(nadmetanje_id),
            "grupa_id": grupa_id,
            "pronadeno": len(paketi),
            "preuzeto": len(downloaded),
            "preskoceno": len(skipped),
            "gresaka": len(errors),
            "paketi": found,
            "preuzeti": downloaded,
            "preskoceni": skipped,
            "greske": errors,
        }
    except (PortalProdajaError, httpx.HTTPError) as exc:
        reason = str(exc)
        kind = getattr(exc, "kind", "greska")
        upsert_paket(conn, {
            "nadmetanje_id": int(nadmetanje_id), "grupa_id": grupa_id, "naziv": f"portal-{kind}",
            "izvor": "portal", "status": "greska", "lokalna_putanja": None, "sha256": None,
            "velicina_b": None, "preuzet_at": datetime.now().isoformat(timespec="seconds"),
            "napomena": reason,
        }, commit=True)
        _oznaci_grupe_bez_paketa(conn, nadmetanje_id=int(nadmetanje_id), grupa_id=grupa_id,
                                 kod="greska", razlog=reason)
        return {
            "status": "greska",
            "poruka": reason,
            "nadmetanje_id": int(nadmetanje_id),
            "grupa_id": grupa_id,
            "pronadeno": len(found),
            "preuzeto": 0,
            "preskoceno": 0,
            "gresaka": 1,
            "paketi": found,
            "preuzeti": [],
            "preskoceni": [],
            "greske": [{"razlog": reason}],
        }
    finally:
        if owns_client:
            http.close()
        conn.close()


def get_paketi_for_logs(data_dir: str | Path, nadmetanje_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        out: dict[int, list[dict[str, Any]]] = {}
        for nid in nadmetanje_ids:
            out[int(nid)] = list_paketi(conn, int(nid))
        return out
    finally:
        conn.close()


def _norm_text(s: str | None) -> str:
    return " ".join(str(s or "").upper().replace("_", " ").replace("-", " ").split())


def _token_set(s: str | None) -> set[str]:
    raw = _norm_text(s)
    return {t for t in "".join(ch if ch.isalnum() or ch.isspace() else " " for ch in raw).split() if len(t) >= 2}


def _extract_numbers(s: str | None) -> set[str]:
    return set(__import__("re").findall(r"\d+(?:[.,]\d+)?", str(s or "")))


def _score_pair(paket: dict[str, Any], grupa: dict[str, Any]) -> tuple[int, list[str]]:
    score = 0
    reasons: list[str] = []
    p_name = str(paket.get("naziv") or "")
    p_tokens = _token_set(p_name)
    p_nums = _extract_numbers(p_name)
    g_tokens = _token_set(grupa.get("sumarija"))
    g_vrsta = _token_set(grupa.get("vrsta_drva"))
    pk = paket.get("kolicina_m3")
    gk = grupa.get("kolicina_m3")
    if pk is not None and gk is not None:
        try:
            diff = abs(float(pk) - float(gk))
            if diff <= 0.01:
                score += 100
                reasons.append(f"kolicina_ista={float(gk):.2f}")
            elif diff <= 1.0:
                score += 40
                reasons.append(f"kolicina_blizu diff={diff:.2f}")
            else:
                reasons.append(f"kolicina_razlicita paket={float(pk):.2f} grupa={float(gk):.2f}")
        except Exception:
            pass
    rb = str(grupa.get("rb_grupa") or "")
    if rb and rb in p_nums:
        score += 25
        reasons.append(f"rb_u_nazivu={rb}")
    common = (p_tokens & g_tokens) - {"GRUPA", "PAKET", "ZIP", "PDF", "XLSX"}
    if common:
        score += min(20, 5 * len(common))
        reasons.append("sumarija_tokeni=" + ",".join(sorted(common)[:4]))
    common_v = (p_tokens & g_vrsta) - {"DRVO"}
    if common_v:
        score += min(10, 5 * len(common_v))
        reasons.append("vrsta_tokeni=" + ",".join(sorted(common_v)[:3]))
    return score, reasons


def predlozi_veze_za_nadmetanje(data_dir: str | Path, nadmetanje_id: int) -> dict[str, Any]:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    created = 0
    conflicts = 0
    bez = 0
    try:
        paketi = [p for p in list_paketi(conn, int(nadmetanje_id)) if p.get("status") == "preuzet"]
        grupe = list_prodane_grupe_za_nadmetanje(conn, int(nadmetanje_id))
        confirmed = list_potvrdene_veze_za_nadmetanje(conn, int(nadmetanje_id))
        confirmed_paketi = {int(v["paket_id"]) for v in confirmed}
        confirmed_grupe = {int(v["grupa_id"]) for v in confirmed}
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute("BEGIN IMMEDIATE")
        for paket in paketi:
            pid = int(paket["id"])
            if pid in confirmed_paketi:
                continue
            scored: list[tuple[int, dict[str, Any], list[str]]] = []
            for g in grupe:
                gid = int(g["id"])
                if gid in confirmed_grupe:
                    continue
                score, reasons = _score_pair(paket, g)
                if score > 0:
                    scored.append((score, g, reasons))
            scored.sort(key=lambda x: (-x[0], int(x[1].get("rb_grupa") or 0), int(x[1]["id"])))
            if not scored:
                bez += 1
                continue
            top_score = scored[0][0]
            top = [s for s in scored if s[0] == top_score]
            if len(top) > 1:
                for score, g, reasons in top[:5]:
                    upsert_paket_grupa_veza(conn, {
                        "paket_id": pid, "grupa_id": int(g["id"]), "status": "nerijesen",
                        "izvor": paket.get("izvor") or "heuristika", "razlog": f"vise_kandidata score={score}; " + "; ".join(reasons),
                        "potvrdio": None, "potvrdeno_at": None, "kreirano_at": now,
                    }, commit=False)
                    created += 1
                conflicts += 1
                continue
            score, g, reasons = top[0]
            pk = paket.get("kolicina_m3")
            gk = g.get("kolicina_m3")
            qty_mismatch = pk is not None and gk is not None and abs(float(pk) - float(gk)) > 1.0
            status = "konflikt" if qty_mismatch else "predlozeno"
            razlog = ("nesklad_kolicine; " if qty_mismatch else "") + f"score={score}; " + "; ".join(reasons)
            upsert_paket_grupa_veza(conn, {
                "paket_id": pid, "grupa_id": int(g["id"]), "status": status,
                "izvor": paket.get("izvor") or "heuristika", "razlog": razlog,
                "potvrdio": None, "potvrdeno_at": None, "kreirano_at": now,
            }, commit=False)
            created += 1
            if status == "konflikt":
                conflicts += 1
        conn.commit()
        return {"nadmetanje_id": int(nadmetanje_id), "kreirano": created, "konflikti": conflicts, "paketi_bez_kandidata": bez}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def potvrdi_paket_vezu(data_dir: str | Path, veza_id: int, *, potvrdio: str = "korisnik") -> dict[str, Any]:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """SELECT v.*, p.nadmetanje_id, p.naziv AS paket_naziv
            FROM paket_grupa_veza v JOIN paketi p ON p.id=v.paket_id WHERE v.id=?""",
            (int(veza_id),),
        ).fetchone()
        if row is None:
            raise ValueError("Veza ne postoji.")
        veza = dict(row)
        paket_id = int(veza["paket_id"])
        grupa_id = int(veza["grupa_id"])
        existing_paket = get_potvrdena_veza_za_paket(conn, paket_id)
        if existing_paket and int(existing_paket["id"]) != int(veza_id):
            raise ValueError(f"Paket je vec povezan s drugom grupom (veza #{existing_paket['id']}). Prvo razvezite.")
        existing_grupa = get_potvrdena_veza_za_grupu(conn, grupa_id)
        if existing_grupa and int(existing_grupa["id"]) != int(veza_id):
            raise ValueError(f"Grupa je vec povezana s drugim paketom (veza #{existing_grupa['id']}). Prvo razvezite.")
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute("BEGIN IMMEDIATE")
        update_paket_grupa_veza_status(conn, int(veza_id), status="potvrdjeno", razlog=veza.get("razlog"), potvrdio=potvrdio, potvrdeno_at=now, commit=False)
        insert_paket_grupa_veza_dogadaj(
            conn,
            veza_id=int(veza_id),
            status="potvrdjeno",
            izvor=str(veza.get("izvor") or "sustav"),
            razlog=veza.get("razlog"),
            potvrdio=potvrdio,
            dogodilo_at=now,
        )
        conn.execute(
            "UPDATE paket_grupa_veza SET status='odbijeno', razlog=COALESCE(razlog,'') || '; zamijenjeno_potvrdom' WHERE paket_id=? AND id<>? AND status IN ('predlozeno','nerijesen','konflikt')",
            (paket_id, int(veza_id)),
        )
        conn.execute(
            "UPDATE paket_grupa_veza SET status='odbijeno', razlog=COALESCE(razlog,'') || '; zamijenjeno_potvrdom' WHERE grupa_id=? AND id<>? AND status IN ('predlozeno','nerijesen','konflikt')",
            (grupa_id, int(veza_id)),
        )
        conn.execute("UPDATE paketi SET grupa_id=? WHERE id=?", (grupa_id, paket_id))
        conn.commit()
        return {"status": "potvrdjeno", "veza_id": int(veza_id), "paket_id": paket_id, "grupa_id": grupa_id}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def razvezi_paket_vezu(
    data_dir: str | Path,
    veza_id: int,
    *,
    razlog: str = "rucno_razvezano",
    potvrdio: str = "korisnik",
) -> dict[str, Any]:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM paket_grupa_veza WHERE id=?", (int(veza_id),)).fetchone()
        if row is None:
            raise ValueError("Veza ne postoji.")
        veza = dict(row)
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute("BEGIN IMMEDIATE")
        update_paket_grupa_veza_status(conn, int(veza_id), status="odbijeno", razlog=razlog, potvrdio=None, potvrdeno_at=None, commit=False)
        insert_paket_grupa_veza_dogadaj(
            conn,
            veza_id=int(veza_id),
            status="odbijeno",
            izvor=str(veza.get("izvor") or "sustav"),
            razlog=razlog,
            potvrdio=potvrdio,
            dogodilo_at=now,
        )
        conn.execute("UPDATE paketi SET grupa_id=NULL WHERE id=? AND grupa_id=?", (int(veza["paket_id"]), int(veza["grupa_id"])))
        conn.commit()
        return {"status": "odbijeno", "veza_id": int(veza_id)}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_veze_overview(data_dir: str | Path, nadmetanje_id: int) -> dict[str, Any]:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        nadmetanje_row = conn.execute(
            """
            SELECT id,godina,broj_nadmetanja,datum_otvaranja,datum_otvaranja_izvor,
                   datum_otvaranja_dohvaceno_at,cjenik_status
            FROM nadmetanja WHERE id=?
            """,
            (int(nadmetanje_id),),
        ).fetchone()
        nadmetanje = dict(nadmetanje_row) if nadmetanje_row else None
        if nadmetanje and nadmetanje.get("datum_otvaranja"):
            nadmetanje["cjenik"] = conn.execute(
                """
                SELECT id,naziv,datum_primjene
                FROM cjenik_verzija
                WHERE status='aktivna' AND datum_primjene<=?
                ORDER BY datum_primjene DESC,id DESC
                LIMIT 1
                """,
                (str(nadmetanje["datum_otvaranja"])[:10],),
            ).fetchone()
            nadmetanje["cjenik"] = dict(nadmetanje["cjenik"]) if nadmetanje["cjenik"] else None
        elif nadmetanje:
            nadmetanje["cjenik"] = None
        paketi = list_paketi(conn, int(nadmetanje_id))
        veze = list_paket_grupa_veze(conn, int(nadmetanje_id))
        grupe = list_prodane_grupe_za_nadmetanje(conn, int(nadmetanje_id))
        confirmed_grupe = {int(v["grupa_id"]) for v in veze if v.get("status") == "potvrdjeno"}
        confirmed_paketi = {int(v["paket_id"]) for v in veze if v.get("status") == "potvrdjeno"}
        for p in paketi:
            stavke = list_paket_stavke(conn, int(p["id"]))
            upozorenja_json = p.get("rekap_upozorenja_json")
            p["broj_stavki"] = len(stavke)
            p["rekapitulacija"] = {
                "stavke": stavke,
                "broj_stavki": len(stavke),
                "ukupna_kolicina_m3": p.get("kolicina_m3"),
                "izvorni_zbroj_m3": p.get("rekap_izvorni_zbroj_m3"),
                "upozorenja": json.loads(upozorenja_json) if upozorenja_json else [],
                "sazetak_po_vrstama": [],
            }
            po_vrstama: dict[str, dict[str, Any]] = {}
            for stavka in stavke:
                vrsta = str(stavka.get("vrsta_drva") or "Nepoznata vrsta")
                sazetak = po_vrstama.setdefault(
                    vrsta,
                    {"vrsta_drva": vrsta, "broj_stavki": 0, "kolicina_m3": 0.0},
                )
                sazetak["broj_stavki"] += 1
                if stavka.get("kolicina_m3") is not None:
                    sazetak["kolicina_m3"] += float(stavka["kolicina_m3"])
            p["rekapitulacija"]["sazetak_po_vrstama"] = list(po_vrstama.values())
        for veza in veze:
            veza["dogadaji"] = list_paket_grupa_veza_dogadaji(conn, int(veza["id"]))
        potvrdene_grupe_rows = [g for g in grupe if int(g["id"]) in confirmed_grupe]
        izracuni: dict[int, dict[str, Any] | None] = {}
        for g in potvrdene_grupe_rows:
            try:
                veza = get_potvrdena_veza_za_grupu(conn, int(g["id"]))
                row = conn.execute(
                    "SELECT id, status, vrijednost_ps, razlog, razlozi_json, izracunato_at, cjenik_verzija_id, "
                    "rucna_vrijednost_ps, automatska_vrijednost_ps, automatski_status, automatski_razlog, "
                    "zastarjelo, zastarjelo_razlog, rucno_potvrdio, rucno_potvrdeno_at "
                    "FROM izracun_rezultat WHERE grupa_id=?",
                    (int(g["id"]),),
                ).fetchone()
                izracun = dict(row) if row else None
                if izracun:
                    datum = str(g.get("datum_nadmetanja") or "")[:10]
                    aktivni_cjenik = conn.execute(
                        """
                        SELECT id FROM cjenik_verzija
                        WHERE status='aktivna' AND datum_primjene<=?
                        ORDER BY datum_primjene DESC, id DESC LIMIT 1
                        """,
                        (datum,),
                    ).fetchone() if datum else None
                    verzija_opcija_id = int(aktivni_cjenik["id"]) if aktivni_cjenik else None
                    izracun["razlozi"] = parse_izracun_razlozi(izracun.get("razlozi_json"))
                    izracun["stavke"] = [
                        dict(s) for s in conn.execute(
                            "SELECT rb, vrsta_drva, kds, razred, kolicina_m3, cijena_ps, vrijednost, status, razlog, cjenik_stavka_sifra "
                            "FROM izracun_stavka WHERE rezultat_id=? ORDER BY rb",
                            (int(izracun["id"]),),
                        ).fetchall()
                    ]
                    izracun["cjenik"] = (
                        dict(conn.execute(
                            "SELECT id, naziv, datum_primjene FROM cjenik_verzija WHERE id=?",
                            (int(izracun["cjenik_verzija_id"]),),
                        ).fetchone())
                        if izracun.get("cjenik_verzija_id") else None
                    )
                    paket_stavke = (
                        list_paket_stavke(conn, int(veza["paket_id"])) if veza else []
                    )
                    paket_stavke_po_rb = {
                        int(s["redni_broj"]): s for s in paket_stavke
                    }
                    for stavka in izracun["stavke"]:
                        paket_stavka = paket_stavke_po_rb.get(int(stavka["rb"]))
                        stavka["izvor_paket"] = paket_stavka
                        if (
                            izracun.get("cjenik_verzija_id")
                            and stavka.get("cjenik_stavka_sifra")
                        ):
                            cijena = conn.execute(
                                """
                                SELECT id, sifra, vrsta, sortiment, razred, cijena
                                FROM cjenik_stavka
                                WHERE verzija_id=? AND sifra=?
                                """,
                                (
                                    int(izracun["cjenik_verzija_id"]),
                                    str(stavka["cjenik_stavka_sifra"]),
                                ),
                            ).fetchone()
                            stavka["cjenik_stavka"] = dict(cijena) if cijena else None
                        else:
                            stavka["cjenik_stavka"] = None
                        if stavka["status"] not in {"konflikt", "nerijeseno"}:
                            continue
                        if not paket_stavka:
                            continue
                        stavka["paket_stavka_id"] = int(paket_stavka["id"])
                        verzija_id = verzija_opcija_id
                        if not verzija_id:
                            continue
                        cijene = [
                            dict(c) for c in conn.execute(
                                """
                                SELECT id, sifra, vrsta, sortiment, razred, cijena
                                FROM cjenik_stavka WHERE verzija_id=?
                                ORDER BY redni_broj, id
                                """,
                                (int(verzija_id),),
                            ).fetchall()
                        ]
                        vrsta = _map_vrsta(paket_stavka.get("vrsta_drva"))
                        sortiment = _map_sortiment(paket_stavka.get("sortiment"))
                        candidates = [
                            c for c in cijene
                            if (not vrsta or str(c["vrsta"]) == vrsta)
                            and (not sortiment or str(c["sortiment"]) == sortiment)
                        ]
                        stavka["cjenik_opcije"] = candidates or cijene
                        selected = conn.execute(
                            """
                            SELECT cjenik_stavka_id
                            FROM izracun_odluka_stavka
                            WHERE grupa_id=? AND paket_stavka_id=? AND cjenik_verzija_id=?
                            """,
                            (int(g["id"]), int(paket_stavka["id"]), int(verzija_id)),
                        ).fetchone()
                        stavka["odabrana_cjenik_stavka_id"] = (
                            int(selected["cjenik_stavka_id"]) if selected else None
                        )
                    izracun["dogadaji"] = list_izracun_dogadaji(conn, int(g["id"]))
                    for dogadaj in izracun["dogadaji"]:
                        novo = dogadaj["podaci"].get("novo") or {}
                        verzija_id = novo.get("cjenik_verzija_id")
                        if verzija_id:
                            cjenik_dogadaja = conn.execute(
                                "SELECT id, naziv, datum_primjene FROM cjenik_verzija WHERE id=?",
                                (int(verzija_id),),
                            ).fetchone()
                            dogadaj["cjenik"] = dict(cjenik_dogadaja) if cjenik_dogadaja else None
                        else:
                            dogadaj["cjenik"] = None
                        for stavka in novo.get("stavke") or []:
                            sifra = stavka.get("cjenik_stavka_sifra")
                            if not verzija_id or not sifra:
                                continue
                            cijena = conn.execute(
                                """
                                SELECT sifra, vrsta, sortiment, razred, cijena
                                FROM cjenik_stavka WHERE verzija_id=? AND sifra=?
                                """,
                                (int(verzija_id), str(sifra)),
                            ).fetchone()
                            stavka["cjenik_stavka"] = dict(cijena) if cijena else None
                izracuni[int(g["id"])] = izracun
            except Exception as exc:
                raise RuntimeError(
                    f"Neuspjelo učitavanje razrade i traga izračuna za grupu {g['id']}."
                ) from exc
        status_counts = {status: 0 for status in IZRACUN_STATUSES}
        razlog_counts = {kod: 0 for kod in IZRACUN_RAZLOGI}
        for izracun in izracuni.values():
            if not izracun:
                continue
            status = izracun.get("status")
            if status in status_counts:
                status_counts[status] += 1
            if status == "nije_izracunato" and izracun.get("razlog") in razlog_counts:
                razlog_counts[izracun["razlog"]] += 1
        return {
            "nadmetanje": nadmetanje,
            "paketi": paketi,
            "veze": veze,
            "grupe": grupe,
            "nepovezane_grupe": [g for g in grupe if int(g["id"]) not in confirmed_grupe],
            "nepovezani_paketi": [p for p in paketi if int(p["id"]) not in confirmed_paketi],
            "potvrdene_grupe": potvrdene_grupe_rows,
            "izracuni": izracuni,
            "izracun_statusi": status_counts,
            "izracun_razlozi": razlog_counts,
        }
    finally:
        conn.close()


def rucno_povezi_paket_grupu(data_dir: str | Path, paket_id: int, grupa_id: int, *, potvrdio: str = "korisnik") -> dict[str, Any]:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        paket = get_paket(conn, int(paket_id))
        if paket is None:
            raise ValueError("Paket ne postoji.")
        existing_paket = get_potvrdena_veza_za_paket(conn, int(paket_id))
        if existing_paket:
            raise ValueError(f"Paket je vec povezan (veza #{existing_paket['id']}). Prvo razvezite.")
        existing_grupa = get_potvrdena_veza_za_grupu(conn, int(grupa_id))
        if existing_grupa:
            raise ValueError(f"Grupa je vec povezana (veza #{existing_grupa['id']}). Prvo razvezite.")
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute("BEGIN IMMEDIATE")
        veza_id = upsert_paket_grupa_veza(conn, {
            "paket_id": int(paket_id), "grupa_id": int(grupa_id), "status": "potvrdjeno",
            "izvor": "rucno", "razlog": "rucni_odabir", "potvrdio": potvrdio, "potvrdeno_at": now, "kreirano_at": now,
        }, commit=False)
        insert_paket_grupa_veza_dogadaj(
            conn,
            veza_id=int(veza_id),
            status="potvrdjeno",
            izvor="rucno",
            razlog="rucni_odabir",
            potvrdio=potvrdio,
            dogodilo_at=now,
        )
        conn.execute(
            "UPDATE paket_grupa_veza SET status='odbijeno', razlog=COALESCE(razlog,'') || '; zamijenjeno_potvrdom' WHERE paket_id=? AND id<>? AND status IN ('predlozeno','nerijesen','konflikt')",
            (int(paket_id), int(veza_id)),
        )
        conn.execute(
            "UPDATE paket_grupa_veza SET status='odbijeno', razlog=COALESCE(razlog,'') || '; zamijenjeno_potvrdom' WHERE grupa_id=? AND id<>? AND status IN ('predlozeno','nerijesen','konflikt')",
            (int(grupa_id), int(veza_id)),
        )
        conn.execute("UPDATE paketi SET grupa_id=? WHERE id=?", (int(grupa_id), int(paket_id)))
        conn.commit()
        return {"status": "potvrdjeno", "veza_id": veza_id}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _find_rekapitulacija_file(paket: dict[str, Any]) -> Path | None:
    lokalna = str(paket.get("lokalna_putanja") or "")
    if not lokalna:
        return None
    p = Path(lokalna)
    candidates: list[Path] = []
    if p.is_file():
        # extracted siblings/folder
        folder = p.with_suffix("")
        if folder.is_dir():
            candidates.extend([x for x in folder.rglob("*") if x.is_file()])
        candidates.append(p)
    elif p.is_dir():
        candidates.extend([x for x in p.rglob("*") if x.is_file()])
    # prefer recap-like names and spreadsheet/pdf
    def score(x: Path) -> tuple[int, int]:
        name = x.name.lower()
        s = 0
        if "rekap" in name:
            s += 100
        if "paket" in name:
            s += 10
        if x.suffix.lower() in {".xlsx", ".xlsm"}:
            s += 30
        elif x.suffix.lower() == ".pdf":
            s += 20
        return (-s, len(name))
    good = [x for x in candidates if x.suffix.lower() in {".xlsx", ".xlsm", ".pdf"}]
    if not good:
        return None
    good.sort(key=score)
    return good[0]


def ucitaj_rekapitulaciju_za_paket(
    data_dir: str | Path,
    paket_id: int,
    *,
    confirm_overwrite: bool = False,
) -> dict[str, Any]:
    from app.parser.recap_parser import RecapParseError, parse_rekapitulacija

    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        paket = get_paket(conn, int(paket_id))
        if paket is None:
            raise ValueError("Paket ne postoji.")
        if paket.get("status") != "preuzet":
            raise ValueError("Rekapitulaciju je moguće učitati samo iz preuzetog Paketa.")
        veza = get_potvrdena_veza_za_paket(conn, int(paket_id))
        if veza is None:
            raise ValueError("Paket nema potvrđenu vezu s Grupom.")
        prethodni_broj_stavki = int(
            conn.execute(
                "SELECT COUNT(*) FROM paket_stavka WHERE paket_id=?",
                (int(paket_id),),
            ).fetchone()[0]
        )
        if prethodni_broj_stavki and not confirm_overwrite:
            raise ValueError("Paket već ima učitane stavke; za zamjenu je potrebna izričita potvrda.")
        rec_path = _find_rekapitulacija_file(paket)
        if rec_path is None:
            raise RecapParseError("U paketu nije prona?ena datoteka rekapitulacije (.xlsx/.pdf).")
        result = parse_rekapitulacija(rec_path)
        rows = [
            {
                "rb": s.rb,
                "redni_broj": s.redni_broj,
                "vrsta_drva": s.vrsta_drva,
                "sortiment": s.sortiment,
                "razred": s.razred,
                "kolicina_m3": s.kolicina_m3,
                "jedinica": s.jedinica,
                "izvorni_tekst": s.izvorni_tekst,
                "napomena": s.napomena,
            }
            for s in result.stavke
        ]
        conn.execute("BEGIN IMMEDIATE")
        replace_paket_stavke(conn, int(paket_id), rows, commit=False)
        conn.execute(
            """
            UPDATE paketi
            SET kolicina_m3=?, rekap_izvorni_zbroj_m3=?, rekap_upozorenja_json=?
            WHERE id=?
            """,
            (
                result.ukupna_kolicina_m3,
                result.izvorni_zbroj_m3,
                json.dumps(result.upozorenja, ensure_ascii=False),
                int(paket_id),
            ),
        )
        if prethodni_broj_stavki:
            conn.execute(
                """
                UPDATE izracun_rezultat
                SET zastarjelo=1, zastarjelo_razlog='Rekapitulacija Paketa je zamijenjena; pokrenite preračun.'
                WHERE grupa_id=? AND status IN ('izracunato','rucno')
                """,
                (int(veza["grupa_id"]),),
            )
        conn.commit()
        return {
            "paket_id": int(paket_id),
            "datoteka": str(rec_path),
            "broj_stavki": len(rows),
            "ukupna_kolicina_m3": result.ukupna_kolicina_m3,
            "izvorni_zbroj_m3": result.izvorni_zbroj_m3,
            "upozorenja": result.upozorenja,
        }
    finally:
        conn.close()


def get_rekapitulacija_overview(data_dir: str | Path, paket_id: int) -> dict[str, Any]:
    db_path = init_db(data_dir)
    conn = get_connection(db_path)
    try:
        paket = get_paket(conn, int(paket_id))
        if paket is None:
            raise ValueError("Paket ne postoji.")
        stavke = list_paket_stavke(conn, int(paket_id))
        return {"paket": paket, "stavke": stavke}
    finally:
        conn.close()
