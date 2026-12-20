from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.adapters.portal_prodaja import (
    LOGIN_URL,
    FILE_URL,
    PAGE_URL,
    ROWS_URL,
    PortalProdajaError,
    _pick,
    download_paket_file,
)
from app.services.paket_service import download_paketi_s_portala
from app.storage.db import get_connection, init_db

PAGE_HTML = """<!doctype html><html><body>
<select id="poziv">
  <option value="101">2026-42</option>
  <option value="102">2026-43</option>
</select>
<select id="uspid">
  <option value="7">UŠP OGULIN</option>
  <option value="9">UŠP ĐAKOVO</option>
</select>
</body></html>"""


def _zip_bytes() -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("rekapitulacija.xlsx", "test")
    return stream.getvalue()


def _create_auction(data_dir: Path, *, number: str = "42") -> int:
    conn = get_connection(init_db(data_dir))
    try:
        nadmetanje_id = conn.execute(
            """INSERT INTO nadmetanja(godina,broj_nadmetanja,datum_nadmetanja,datum_provjere,status)
               VALUES(2026,?,'2026-04-15','2026-01-01','uvezeno')""",
            (number,),
        ).lastrowid
        conn.commit()
        return int(nadmetanje_id)
    finally:
        conn.close()


def _portal_client(
    *,
    rows: list[dict],
    archive: bytes,
    login_ok: bool = True,
    download_status: int = 200,
    download_body: bytes | None = None,
) -> httpx.Client:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(url)
        if url == LOGIN_URL:
            if not login_ok:
                return httpx.Response(200, text="Prijava u sustav", request=request)
            return httpx.Response(
                302,
                headers={"Location": PAGE_URL},
                request=request,
            )
        if url == PAGE_URL:
            return httpx.Response(200, text=PAGE_HTML, request=request)
        if url == ROWS_URL:
            payload = json.loads(request.content)
            assert payload == {"pozivid": 101, "uspid": 7}
            return httpx.Response(200, json=rows, request=request)
        if url.startswith(FILE_URL):
            body = archive if download_body is None else download_body
            return httpx.Response(download_status, content=body, request=request)
        return httpx.Response(404, request=request)

    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


def _rows() -> list[dict]:
    return [
        {
            "ID": 501,
            "DatotekaPostoji": True,
            "DatotekaNaziv": "Grupa-7-Ogulin.zip",
            "PartijaText": "7",
            "Kolicina": 2.0,
        },
        {
            "ID": 502,
            "DatotekaPostoji": True,
            "DatotekaNaziv": "Grupa-8-Ogulin.zip",
            "PartijaText": "8",
            "Kolicina": 3.0,
        },
    ]


def test_adapter_normalizes_diacritics_when_picking_options():
    options = {"UŠP ĐAKOVO": "9", "UŠP OGULIN": "7"}
    assert _pick(options, "usp dakovo") == "UŠP ĐAKOVO"
    assert _pick(options, "UŠP OGULIN") == "UŠP OGULIN"
    assert _pick(options, "2026-42") is None


def test_login_rejects_failed_authentication():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="Prijava u sustav", request=request)

    with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True) as client:
        from app.adapters.portal_prodaja import login

        with pytest.raises(PortalProdajaError, match="Prijava nije uspjela"):
            login(client, "user", "password")


def test_download_rejects_non_zip_content():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not a zip", request=request)

    with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True) as client:
        with pytest.raises(PortalProdajaError, match="nije valjana ZIP arhiva"):
            download_paket_file(client, 501)


def test_portal_download_saves_all_packages_with_source_hash_and_timestamp(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id = _create_auction(data_dir)
    archive = _zip_bytes()
    client = _portal_client(rows=_rows(), archive=archive)

    result = download_paketi_s_portala(
        data_dir,
        nadmetanje_id,
        username="operater",
        password="jednokratna-lozinka",
        client=client,
    )

    assert result["status"] == "preuzet"
    assert result["pronadeno"] == 2
    assert result["preuzeto"] == 2
    assert result["preskoceno"] == 0
    assert result["gresaka"] == 0
    assert {p["naziv"] for p in result["paketi"]} == {
        "Grupa-7-Ogulin.zip", "Grupa-8-Ogulin.zip",
    }

    package_dir = data_dir / "paketi" / "2026-42"
    assert not list(package_dir.glob("*.tmp"))
    conn = get_connection(init_db(data_dir))
    try:
        rows = conn.execute(
            "SELECT naziv,izvor,status,lokalna_putanja,sha256,velicina_b,preuzet_at,napomena FROM paketi "
            "WHERE nadmetanje_id=? AND izvor='portal' ORDER BY naziv",
            (nadmetanje_id,),
        ).fetchall()
    finally:
        conn.close()
    assert len(rows) == 2
    for row in rows:
        assert row["status"] == "preuzet"
        assert row["izvor"] == "portal"
        assert row["sha256"]
        assert row["velicina_b"] == len(archive)
        assert row["preuzet_at"]
        assert Path(row["lokalna_putanja"]).is_file()
        assert "raspakirano_datoteka=1" in row["napomena"]
    assert "jednokratna-lozinka" not in str([dict(row) for row in rows])
    assert "operater" not in str([dict(row) for row in rows])


def test_portal_without_available_packages_returns_nema_paketa(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id = _create_auction(data_dir)
    client = _portal_client(rows=[], archive=_zip_bytes())

    result = download_paketi_s_portala(
        data_dir, nadmetanje_id, username="operater", password="tajna", client=client,
    )

    assert result["status"] == "nema_paketa"
    assert result["pronadeno"] == 0
    assert result["preuzeto"] == 0
    assert "nijedan dostupan paket" in result["poruka"]
    assert not list((data_dir / "paketi" / "2026-42").glob("*.zip"))


def test_portal_existing_package_is_skipped_with_visible_reason(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id = _create_auction(data_dir)
    archive = _zip_bytes()

    first = download_paketi_s_portala(
        data_dir, nadmetanje_id, username="operater", password="tajna",
        client=_portal_client(rows=_rows(), archive=archive),
    )
    assert first["preuzeto"] == 2

    second = download_paketi_s_portala(
        data_dir, nadmetanje_id, username="operater", password="tajna",
        client=_portal_client(rows=_rows(), archive=archive),
    )

    assert second["status"] == "preskoceno"
    assert second["preuzeto"] == 0
    assert second["preskoceno"] == 2
    assert len(second["preskoceni"]) == 2
    for skipped in second["preskoceni"]:
        assert skipped["naziv"]
        assert "potvrda" in skipped["razlog"]


def test_portal_login_failure_records_greska_without_partial_file(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id = _create_auction(data_dir)
    client = _portal_client(rows=_rows(), archive=_zip_bytes(), login_ok=False)

    result = download_paketi_s_portala(
        data_dir, nadmetanje_id, username="operater", password="jednokratna-lozinka", client=client,
    )

    assert result["status"] == "greska"
    assert "Prijava nije uspjela" in result["greske"][0]["razlog"]
    assert not list((data_dir / "paketi" / "2026-42").glob("*.tmp"))
    assert not list((data_dir / "paketi" / "2026-42").glob("*.zip"))
    conn = get_connection(init_db(data_dir))
    try:
        record = conn.execute(
            "SELECT status,napomena,lokalna_putanja FROM paketi WHERE naziv='portal-prijava'"
        ).fetchone()
    finally:
        conn.close()
    assert record["status"] == "greska"
    assert record["lokalna_putanja"] is None
    assert "jednokratna-lozinka" not in record["napomena"]


def test_portal_bad_zip_records_error_and_removes_temp_file(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id = _create_auction(data_dir)
    client = _portal_client(
        rows=_rows()[:1],
        archive=_zip_bytes(),
        download_status=200,
        download_body=b"not a zip",
    )

    result = download_paketi_s_portala(
        data_dir, nadmetanje_id, username="operater", password="tajna", client=client,
    )

    assert result["status"] == "greska"
    assert result["preuzeto"] == 0
    assert result["gresaka"] == 1
    assert "ZIP" in result["greske"][0]["razlog"]
    package_dir = data_dir / "paketi" / "2026-42"
    assert not list(package_dir.glob("*.tmp"))
    assert not list(package_dir.glob("*.zip"))


def test_portal_route_renders_counts_reasons_and_never_echoes_password(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    nadmetanje_id = _create_auction(data_dir)
    captured: dict[str, str] = {}

    def fake_download(*args, **kwargs):
        captured["password"] = kwargs.get("password", "")
        return {
            "status": "djelomicno",
            "nadmetanje_id": nadmetanje_id,
            "pronadeno": 2,
            "preuzeto": 1,
            "preskoceno": 1,
            "gresaka": 0,
            "paketi": [],
            "preuzeti": [],
            "preskoceni": [{"naziv": "Grupa-8.zip", "razlog": "Paket već postoji; potrebna potvrda za zamjenu."}],
            "greske": [],
        }

    monkeypatch.setattr("app.web.routes.download_paketi_s_portala", fake_download)
    app = FastAPI()
    app.state.data_dir = str(data_dir)
    from app.web.routes import router

    app.include_router(router)
    response = TestClient(app).post(
        f"/nadmetanja/{nadmetanje_id}/paket-portal",
        data={
            "godina": "2026",
            "tab": "prodano",
            "username": "operater",
            "password": "jednokratna-lozinka",
            "usp": "UŠP OGULIN",
        },
    )

    assert response.status_code == 200
    assert "Pronađeno: 2, preuzeto: 1, preskočeno: 1" in response.text
    assert "Grupa-8.zip" in response.text
    assert "potrebna potvrda za zamjenu" in response.text
    assert "jednokratna-lozinka" not in response.text
    assert captured["password"] == "jednokratna-lozinka"


def _create_group(data_dir: Path, nadmetanje_id: int, *, rb: int = 7, sumarija: str = "Ogulin") -> int:
    conn = get_connection(init_db(data_dir))
    try:
        gid = conn.execute(
            "INSERT INTO grupe_prodane(nadmetanje_id,rb_grupa,sumarija) VALUES(?,?,?)",
            (int(nadmetanje_id), int(rb), sumarija),
        ).lastrowid
        conn.commit()
        return int(gid)
    finally:
        conn.close()


def _portal_client_ex(
    *,
    rows: list[dict],
    bodies: dict[int, bytes] | None = None,
    default_body: bytes | None = None,
    login_ok: bool = True,
    fail_login_with: Exception | None = None,
) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == LOGIN_URL:
            if fail_login_with is not None:
                raise fail_login_with
            if not login_ok:
                return httpx.Response(200, text="Prijava u sustav", request=request)
            return httpx.Response(302, headers={"Location": PAGE_URL}, request=request)
        if url == PAGE_URL:
            return httpx.Response(200, text=PAGE_HTML, request=request)
        if url == ROWS_URL:
            return httpx.Response(200, json=rows, request=request)
        if url.startswith(FILE_URL):
            rid = int(url.rsplit("/", 1)[-1])
            if bodies is not None and rid in bodies:
                return httpx.Response(200, content=bodies[rid], request=request)
            body = default_body if default_body is not None else _zip_bytes()
            return httpx.Response(200, content=body, request=request)
        return httpx.Response(404, request=request)

    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


def _other_zip_bytes() -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("druga_datoteka.xlsx", "nova verzija")
    return stream.getvalue()


def test_portal_confirm_overwrite_replaces_existing_package(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id = _create_auction(data_dir)
    rows = _rows()[:1]

    first = download_paketi_s_portala(
        data_dir, nadmetanje_id, username="operater", password="tajna",
        client=_portal_client_ex(rows=rows, default_body=_zip_bytes()),
    )
    assert first["preuzeto"] == 1
    dest = data_dir / "paketi" / "2026-42" / "Grupa-7-Ogulin.zip"
    assert dest.is_file()

    replacement = _other_zip_bytes()
    second = download_paketi_s_portala(
        data_dir, nadmetanje_id, username="operater", password="tajna",
        confirm_overwrite=True,
        client=_portal_client_ex(rows=rows, default_body=replacement),
    )

    assert second["status"] == "preuzet"
    assert second["preuzeto"] == 1
    assert second["preskoceno"] == 0
    assert dest.read_bytes() == replacement


def test_portal_partial_success_continues_after_bad_package(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id = _create_auction(data_dir)

    result = download_paketi_s_portala(
        data_dir, nadmetanje_id, username="operater", password="tajna",
        client=_portal_client_ex(
            rows=_rows(),
            bodies={501: b"not a zip", 502: _zip_bytes()},
        ),
    )

    assert result["status"] == "djelomicno"
    assert result["pronadeno"] == 2
    assert result["preuzeto"] == 1
    assert result["gresaka"] == 1
    assert [p["naziv"] for p in result["preuzeti"]] == ["Grupa-8-Ogulin.zip"]
    assert [p["naziv"] for p in result["greske"]] == ["Grupa-7-Ogulin.zip"]
    assert (data_dir / "paketi" / "2026-42" / "Grupa-8-Ogulin.zip").is_file()


def test_portal_grupa_id_downloads_only_matching_package(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id = _create_auction(data_dir)
    group_id = _create_group(data_dir, nadmetanje_id, rb=7)

    result = download_paketi_s_portala(
        data_dir, nadmetanje_id, username="operater", password="tajna",
        grupa_id=group_id,
        client=_portal_client(rows=_rows(), archive=_zip_bytes()),
    )

    assert result["status"] == "preuzet"
    assert result["grupa_id"] == group_id
    assert result["pronadeno"] == 1
    assert result["preuzeto"] == 1
    assert [p["naziv"] for p in result["paketi"]] == ["Grupa-7-Ogulin.zip"]
    conn = get_connection(init_db(data_dir))
    try:
        row = conn.execute(
            "SELECT grupa_id FROM paketi WHERE nadmetanje_id=? AND izvor='portal' AND naziv='Grupa-7-Ogulin.zip'",
            (nadmetanje_id,),
        ).fetchone()
    finally:
        conn.close()
    assert row["grupa_id"] == group_id


def test_portal_no_matching_package_for_group_sets_status_in_db(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id = _create_auction(data_dir)
    group_id = _create_group(data_dir, nadmetanje_id, rb=99)

    result = download_paketi_s_portala(
        data_dir, nadmetanje_id, username="operater", password="tajna",
        grupa_id=group_id,
        client=_portal_client(rows=_rows(), archive=_zip_bytes()),
    )

    assert result["status"] == "nema_paketa"
    assert "grupu RB 99" in result["poruka"]
    conn = get_connection(init_db(data_dir))
    try:
        row = conn.execute(
            "SELECT status,razlog FROM izracun_rezultat WHERE grupa_id=?", (group_id,)
        ).fetchone()
    finally:
        conn.close()
    assert row is not None
    assert row["status"] == "nije_izracunato"
    assert row["razlog"] == "nema_paketa"


def test_portal_login_failure_sets_group_status_greska(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id = _create_auction(data_dir)
    group_id = _create_group(data_dir, nadmetanje_id, rb=7)

    result = download_paketi_s_portala(
        data_dir, nadmetanje_id, username="operater", password="tajna",
        grupa_id=group_id,
        client=_portal_client_ex(rows=_rows(), login_ok=False),
    )

    assert result["status"] == "greska"
    conn = get_connection(init_db(data_dir))
    try:
        row = conn.execute(
            "SELECT status,razlog FROM izracun_rezultat WHERE grupa_id=?", (group_id,)
        ).fetchone()
    finally:
        conn.close()
    assert row is not None
    assert row["status"] == "nije_izracunato"
    assert row["razlog"] == "greska"


def test_portal_rejects_pk_prefixed_but_invalid_zip(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id = _create_auction(data_dir)

    result = download_paketi_s_portala(
        data_dir, nadmetanje_id, username="operater", password="tajna",
        client=_portal_client_ex(rows=_rows()[:1], bodies={501: b"PK" + b"\x00" * 64}),
    )

    assert result["status"] == "greska"
    assert "valjana ZIP arhiva" in result["greske"][0]["razlog"]
    package_dir = data_dir / "paketi" / "2026-42"
    assert not list(package_dir.glob("*.zip"))
    assert not list(package_dir.glob("*.tmp"))


def test_portal_duplicate_names_get_unique_suffixes(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id = _create_auction(data_dir)
    rows = [
        {"ID": 501, "DatotekaPostoji": True, "DatotekaNaziv": "Isti.zip", "PartijaText": "7", "Kolicina": 2.0},
        {"ID": 502, "DatotekaPostoji": True, "DatotekaNaziv": "Isti.zip", "PartijaText": "8", "Kolicina": 3.0},
    ]

    result = download_paketi_s_portala(
        data_dir, nadmetanje_id, username="operater", password="tajna",
        client=_portal_client_ex(rows=rows, default_body=_zip_bytes()),
    )

    assert result["status"] == "preuzet"
    assert result["preuzeto"] == 2
    assert {p["naziv"] for p in result["preuzeti"]} == {"Isti.zip", "Isti-502.zip"}


def test_portal_retries_previously_failed_package_without_confirm(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id = _create_auction(data_dir)
    rows = _rows()[:1]

    first = download_paketi_s_portala(
        data_dir, nadmetanje_id, username="operater", password="tajna",
        client=_portal_client_ex(rows=rows, bodies={501: b"not a zip"}),
    )
    assert first["status"] == "greska"

    second = download_paketi_s_portala(
        data_dir, nadmetanje_id, username="operater", password="tajna",
        client=_portal_client_ex(rows=rows, bodies={501: _zip_bytes()}),
    )

    assert second["status"] == "preuzet"
    assert second["preuzeto"] == 1
    assert second["preskoceno"] == 0


def test_portal_failed_overwrite_restores_previous_package(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    nadmetanje_id = _create_auction(data_dir)
    rows = _rows()[:1]

    download_paketi_s_portala(
        data_dir, nadmetanje_id, username="operater", password="tajna",
        client=_portal_client_ex(rows=rows, default_body=_zip_bytes()),
    )
    dest = data_dir / "paketi" / "2026-42" / "Grupa-7-Ogulin.zip"
    original_bytes = dest.read_bytes()
    conn = get_connection(init_db(data_dir))
    try:
        original_hash = conn.execute(
            "SELECT sha256 FROM paketi WHERE nadmetanje_id=? AND naziv='Grupa-7-Ogulin.zip' AND izvor='portal'",
            (nadmetanje_id,),
        ).fetchone()["sha256"]
    finally:
        conn.close()

    original_replace = Path.replace
    calls = {"n": 0}

    def flaky_replace(self, target):
        calls["n"] += 1
        if calls["n"] == 3:
            raise OSError("simulirana greška diska")
        return original_replace(self, target)

    monkeypatch.setattr(Path, "replace", flaky_replace)
    second = download_paketi_s_portala(
        data_dir, nadmetanje_id, username="operater", password="tajna",
        confirm_overwrite=True,
        client=_portal_client_ex(rows=rows, default_body=_other_zip_bytes()),
    )

    assert second["status"] == "greska"
    assert dest.read_bytes() == original_bytes
    conn = get_connection(init_db(data_dir))
    try:
        row = conn.execute(
            "SELECT status,sha256 FROM paketi WHERE nadmetanje_id=? AND naziv='Grupa-7-Ogulin.zip' AND izvor='portal'",
            (nadmetanje_id,),
        ).fetchone()
    finally:
        conn.close()
    assert row["status"] == "preuzet"
    assert row["sha256"] == original_hash


def test_portal_http_error_records_structured_greska(tmp_path):
    data_dir = tmp_path / "data"
    nadmetanje_id = _create_auction(data_dir)

    result = download_paketi_s_portala(
        data_dir, nadmetanje_id, username="operater", password="tajna",
        client=_portal_client_ex(rows=_rows(), fail_login_with=httpx.ConnectError("veza odbijena")),
    )

    assert result["status"] == "greska"
    assert result["gresaka"] == 1
    assert "veza odbijena" in result["greske"][0]["razlog"]
    assert not list((data_dir / "paketi" / "2026-42").glob("*.zip"))


def test_portal_route_forwards_grupa_id_and_confirm_overwrite(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    nadmetanje_id = _create_auction(data_dir)
    captured: dict[str, object] = {}

    def fake_download(*args, **kwargs):
        captured.update(kwargs)
        return {
            "status": "preuzet", "nadmetanje_id": nadmetanje_id, "grupa_id": kwargs.get("grupa_id"),
            "pronadeno": 1, "preuzeto": 1, "preskoceno": 0, "gresaka": 0,
            "paketi": [], "preuzeti": [], "preskoceni": [], "greske": [],
        }

    monkeypatch.setattr("app.web.routes.download_paketi_s_portala", fake_download)
    app = FastAPI()
    app.state.data_dir = str(data_dir)
    from app.web.routes import router

    app.include_router(router)
    response = TestClient(app).post(
        f"/nadmetanja/{nadmetanje_id}/paket-portal",
        data={
            "godina": "2026", "tab": "prodano", "username": "operater",
            "password": "jednokratna-lozinka", "usp": "UŠP OGULIN",
            "grupa_id": "7", "confirm_overwrite": "1",
        },
    )

    assert response.status_code == 200
    assert captured["grupa_id"] == 7
    assert captured["confirm_overwrite"] is True
