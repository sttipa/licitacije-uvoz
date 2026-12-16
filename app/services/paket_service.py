from __future__ import annotations

import hashlib
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from app.storage.db import get_connection, init_db
from app.storage.repo import get_nadmetanje_by_key, list_paketi, upsert_paket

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
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            name = info.filename
            if not name or name.endswith("/"):
                continue
            target = (dest_dir / name).resolve()
            if not str(target).startswith(str(dest_dir.resolve())):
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
