from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.adapters.cjenik_dbf import read_dbf
from app.services.cjenik_service import CjenikError, import_draft, validate_draft
from app.storage.db import get_connection, init_db
from app.storage.repo import get_cjenik_verzija, insert_cjenik_stavka, insert_cjenik_verzija, list_cjenik_validacija_rezultati, update_cjenik_verzija_status

IMPORT = Path(__file__).resolve().parents[1] / "import_file"
REAL_DBF = IMPORT / "cjenikSD.DBF"
REAL_PDF_TRAVANJ = next(IMPORT.glob("*travanj*2026*.pdf"))
REAL_PDF_LISTOPAD = next(IMPORT.glob("*listopad*2025*.pdf"))
REAL_DBF_LISTOPAD = IMPORT / "cjenikSD_listopad_2025.DBF"
REAL_DBF_2025 = IMPORT / "cjenikSD2025.DBF"

SAMPLE_IDS = ["0711","0714","0716","0717","0718","0719","0720","0721","0722","0723","0724","0735","0532","0533","0534","0535","0536","0537","0538","0539","0540","0556"]


def _otvori(data_dir: Path):
    return get_connection(init_db(data_dir))


def _seed_nacrt(data_dir: Path, dbf_path: Path = REAL_DBF, datum="2026-04-01"):
    return import_draft(dbf_path, "Test cjenik", datum, "Test izvor", data_dir)


def _fake_pdf_rows_from_dbf(dbf_path: Path, *, mutate_sifra: str | None = None, mutate_cijena=None):
    from app.adapters.cjenik_pdf import PdfSample
    podaci = read_dbf(dbf_path)
    rows = []
    for s in podaci.stavke:
        if str(s.sifra).zfill(4) not in SAMPLE_IDS:
            continue
        cijena = s.cijena
        if mutate_sifra and str(s.sifra).zfill(4) == mutate_sifra:
            cijena = mutate_cijena
        rows.append(PdfSample(
            sifra=str(s.sifra).zfill(4), vrsta=s.vrsta, sortiment=s.sortiment, razred=s.razred,
            cijena=cijena, izvor="text", cijene=(cijena,),
        ))
    return rows


def test_happy_valid_real_dbf_pdf_sets_validirana_and_keeps_active(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    # existing active version must remain unchanged
    conn = _otvori(data_dir)
    try:
        aktivna_id = insert_cjenik_verzija(conn, {
            "status": "aktivna", "naziv": "Aktivni", "datum_primjene": "2025-01-01", "izvor": "stari",
            "sha256": "abc", "izvorni_naziv_datoteke": "stari.DBF", "datoteka_putanja": "x",
            "broj_redaka": 1, "uvezeno_at": "2025-01-01T00:00:00",
        }, commit=True)
        insert_cjenik_stavka(conn, aktivna_id, {"sifra":"0001","vrsta":"01","sortiment":"03","razred":"A","cijena":1.0,"redni_broj":1}, commit=True)
        aktivna_before = dict(conn.execute("SELECT * FROM cjenik_verzija WHERE id=?", (aktivna_id,)).fetchone())
    finally:
        conn.close()

    nacrt = _seed_nacrt(data_dir, REAL_DBF)

    # avoid slow 36-page OCR by returning deterministic rows matching real DBF
    monkeypatch.setattr("app.adapters.cjenik_pdf.extract_rows", lambda path, use_ocr=True: _fake_pdf_rows_from_dbf(REAL_DBF))

    result = validate_draft(data_dir, nacrt["verzija_id"], REAL_PDF_TRAVANJ)

    assert result["status"] == "validirana"
    assert result["broj_pad"] == 0
    assert result["broj_prolaz"] == len(SAMPLE_IDS)
    assert len(result["rezultati"]) == len(SAMPLE_IDS)
    assert all(r["prolaz"] for r in result["rezultati"])
    assert result["pdf_izvorni_naziv_datoteke"] == REAL_PDF_TRAVANJ.name
    assert result["pdf_sha256"] == hashlib.sha256(REAL_PDF_TRAVANJ.read_bytes()).hexdigest()
    assert Path(result["pdf_putanja"]).is_file()

    conn = _otvori(data_dir)
    try:
        aktivna_after = dict(conn.execute("SELECT * FROM cjenik_verzija WHERE id=?", (aktivna_id,)).fetchone())
        verzija = get_cjenik_verzija(conn, nacrt["verzija_id"])
        spremljeni = list_cjenik_validacija_rezultati(conn, nacrt["verzija_id"])
    finally:
        conn.close()
    assert aktivna_after == aktivna_before
    assert verzija["status"] == "validirana"
    assert verzija["pdf_sha256"] == result["pdf_sha256"]
    assert len(spremljeni) == len(SAMPLE_IDS)
    assert {r["sifra"] for r in spremljeni} == set(SAMPLE_IDS)


def test_mismatch_keeps_nacrt_and_reports_expected_actual(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    nacrt = _seed_nacrt(data_dir, REAL_DBF)

    from decimal import Decimal
    rows = _fake_pdf_rows_from_dbf(REAL_DBF, mutate_sifra="0711", mutate_cijena=Decimal("999.99"))
    monkeypatch.setattr("app.adapters.cjenik_pdf.extract_rows", lambda path, use_ocr=True: rows)

    result = validate_draft(data_dir, nacrt["verzija_id"], REAL_PDF_TRAVANJ)

    assert result["status"] == "nacrt"
    assert result["broj_pad"] >= 1
    bad = [r for r in result["rezultati"] if r["sifra"] == "0711"][0]
    assert bad["prolaz"] is False
    assert bad["cijena_dbf"] == 169.28
    assert bad["cijena_pdf"] == 999.99
    assert "cijena" in (bad["poruka"] or "")

    conn = _otvori(data_dir)
    try:
        verzija = get_cjenik_verzija(conn, nacrt["verzija_id"])
    finally:
        conn.close()
    assert verzija["status"] == "nacrt"


def test_wrong_dbf_rejected_with_explicit_reason_and_active_unchanged(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    conn = _otvori(data_dir)
    try:
        aktivna_id = insert_cjenik_verzija(conn, {
            "status": "aktivna", "naziv": "Aktivni", "datum_primjene": "2025-01-01", "izvor": "stari",
            "sha256": "abc", "izvorni_naziv_datoteke": "stari.DBF", "datoteka_putanja": "x",
            "broj_redaka": 1, "uvezeno_at": "2025-01-01T00:00:00",
        }, commit=True)
        aktivna_before = dict(conn.execute("SELECT * FROM cjenik_verzija WHERE id=?", (aktivna_id,)).fetchone())
    finally:
        conn.close()

    # wrong DBF (2025 prices) validated against listopad 2025 PDF rows
    nacrt = _seed_nacrt(data_dir, REAL_DBF_2025, datum="2025-10-01")
    monkeypatch.setattr("app.adapters.cjenik_pdf.extract_rows", lambda path, use_ocr=True: _fake_pdf_rows_from_dbf(REAL_DBF_LISTOPAD))

    result = validate_draft(data_dir, nacrt["verzija_id"], REAL_PDF_LISTOPAD)

    assert result["status"] == "nacrt"
    assert result["broj_pad"] > 0
    # explicit reason on mismatched samples
    bad = [r for r in result["rezultati"] if not r["prolaz"]]
    assert bad
    assert any("cijena" in (r["poruka"] or "").lower() for r in bad)

    conn = _otvori(data_dir)
    try:
        verzija = get_cjenik_verzija(conn, nacrt["verzija_id"])
        aktivna_after = dict(conn.execute("SELECT * FROM cjenik_verzija WHERE id=?", (aktivna_id,)).fetchone())
    finally:
        conn.close()
    assert verzija["status"] == "nacrt"
    assert aktivna_after == aktivna_before


def test_ocr_page_used_when_no_text(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    nacrt = _seed_nacrt(data_dir, REAL_DBF)

    from app.adapters.cjenik_pdf import PdfSample
    calls = {"n": 0}

    def fake_ocr(path, page_indexes=None):
        calls["n"] += 1
        # return lines for needed samples as OCR would
        lines = []
        for s in read_dbf(REAL_DBF).stavke:
            sid = str(s.sifra).zfill(4)
            if sid in SAMPLE_IDS:
                lines.append(f"{sid} {s.vrsta} {s.sortiment} {s.razred} {float(s.cijena):.2f}")
        return ["\n".join(lines)]

    # no text layer
    monkeypatch.setattr("app.adapters.cjenik_pdf._all_texts", lambda path: [])
    monkeypatch.setattr("app.adapters.cjenik_pdf._ocr_page_images", fake_ocr)

    result = validate_draft(data_dir, nacrt["verzija_id"], REAL_PDF_TRAVANJ)

    assert calls["n"] >= 1
    assert result["status"] == "validirana"
    assert result["broj_pad"] == 0


def test_bad_pdf_returns_clear_error_and_persists_failure(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    nacrt = _seed_nacrt(data_dir, REAL_DBF)
    bad_pdf = data_dir / "bad.pdf"
    bad_pdf.write_bytes(b"%PDF-1.4\nthis is not a valid pdf content")

    from app.adapters.cjenik_pdf import PdfCjenikError

    def boom(*args, **kwargs):
        raise PdfCjenikError("Ne mogu otvoriti PDF: korumpirana datoteka")

    monkeypatch.setattr("app.services.cjenik_service.extract_control_samples", boom)

    with pytest.raises(CjenikError, match="PDF"):
        validate_draft(data_dir, nacrt["verzija_id"], bad_pdf)

    conn = _otvori(data_dir)
    try:
        verzija = get_cjenik_verzija(conn, nacrt["verzija_id"])
        rez = list_cjenik_validacija_rezultati(conn, nacrt["verzija_id"])
    finally:
        conn.close()
    assert verzija["status"] == "nacrt"
    assert len(rez) == len(SAMPLE_IDS)
    assert all(r["prolaz"] == 0 for r in rez)
    assert all("korumpirana datoteka" in (r["poruka"] or "") for r in rez)


def test_ocr_failure_reports_error(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    nacrt = _seed_nacrt(data_dir, REAL_DBF)

    def ocr_fail(*args, **kwargs):
        from app.adapters.cjenik_pdf import PdfCjenikError
        raise PdfCjenikError("OCR citanje stranice nije uspjelo: test")

    monkeypatch.setattr("app.adapters.cjenik_pdf._all_texts", lambda path: [])
    monkeypatch.setattr("app.adapters.cjenik_pdf._ocr_page_images", ocr_fail)

    with pytest.raises(CjenikError, match="OCR"):
        validate_draft(data_dir, nacrt["verzija_id"], REAL_PDF_TRAVANJ)

    conn = _otvori(data_dir)
    try:
        verzija = get_cjenik_verzija(conn, nacrt["verzija_id"])
        rez = list_cjenik_validacija_rezultati(conn, nacrt["verzija_id"])
    finally:
        conn.close()
    assert verzija["status"] == "nacrt"
    assert len(rez) == len(SAMPLE_IDS)
    assert all(r["prolaz"] == 0 for r in rez)


def test_pdf_outside_allowed_roots_is_rejected(tmp_path):
    data_dir = tmp_path / "data"
    nacrt = _seed_nacrt(data_dir, REAL_DBF)
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(REAL_PDF_TRAVANJ.read_bytes())

    with pytest.raises(CjenikError, match="import_file"):
        validate_draft(data_dir, nacrt["verzija_id"], outside)


def test_validation_pdf_does_not_overwrite_dbf_artifact(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    nacrt = _seed_nacrt(data_dir, REAL_DBF)
    conn = _otvori(data_dir)
    try:
        dbf_putanja = Path(get_cjenik_verzija(conn, nacrt["verzija_id"])["datoteka_putanja"])
    finally:
        conn.close()
    dbf_bytes = dbf_putanja.read_bytes()
    pdf = data_dir / dbf_putanja.name
    pdf.write_bytes(b"%PDF-1.4\nvalidacija")

    monkeypatch.setattr(
        "app.adapters.cjenik_pdf.extract_rows",
        lambda path, use_ocr=True: _fake_pdf_rows_from_dbf(REAL_DBF),
    )

    result = validate_draft(data_dir, nacrt["verzija_id"], pdf)

    assert dbf_putanja.read_bytes() == dbf_bytes
    assert Path(result["pdf_putanja"]).name == f"validacija_{dbf_putanja.name}"
    assert Path(result["pdf_putanja"]).read_bytes().startswith(b"%PDF")


def test_status_changed_during_extraction_aborts(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    nacrt = _seed_nacrt(data_dir, REAL_DBF)

    def mutiraj_status(path, sample_ids):
        conn = _otvori(data_dir)
        try:
            update_cjenik_verzija_status(conn, nacrt["verzija_id"], "aktivna", commit=True)
        finally:
            conn.close()
        return _fake_pdf_rows_from_dbf(REAL_DBF)

    monkeypatch.setattr("app.services.cjenik_service.extract_control_samples", mutiraj_status)

    with pytest.raises(CjenikError, match="nije nacrt"):
        validate_draft(data_dir, nacrt["verzija_id"], REAL_PDF_TRAVANJ)

    conn = _otvori(data_dir)
    try:
        assert get_cjenik_verzija(conn, nacrt["verzija_id"])["status"] == "aktivna"
    finally:
        conn.close()


def test_admin_validate_route_shows_result(tmp_path, monkeypatch):
    from main import create_app

    data_dir = tmp_path / "data"
    app = create_app(data_dir=data_dir)
    client = TestClient(app)

    # import draft via service
    nacrt = import_draft(REAL_DBF, "Cjenik", "2026-04-01", "Izvor", data_dir)
    monkeypatch.setattr("app.adapters.cjenik_pdf.extract_rows", lambda path, use_ocr=True: _fake_pdf_rows_from_dbf(REAL_DBF))

    resp = client.post(f"/admin/cjenik/{nacrt['verzija_id']}/validate", data={"pdf_path": str(REAL_PDF_TRAVANJ)})
    assert resp.status_code == 200
    assert "Validacija zavrsena" in resp.text
    assert "validirana" in resp.text

    detail = client.get(f"/admin/cjenik/{nacrt['verzija_id']}")
    assert "0711" in detail.text
    assert "169.28" in detail.text

def test_activate_validirana_blocks_same_date_and_keeps_existing_active(tmp_path, monkeypatch):
    from app.services.cjenik_service import activate_version
    data_dir = tmp_path / "data"
    monkeypatch.setattr("app.adapters.cjenik_pdf.extract_rows", lambda path, use_ocr=True: _fake_pdf_rows_from_dbf(REAL_DBF))

    prvi = _seed_nacrt(data_dir, REAL_DBF, datum="2026-04-01")
    validate_draft(data_dir, prvi["verzija_id"], REAL_PDF_TRAVANJ)
    aktiviran = activate_version(data_dir, prvi["verzija_id"])
    assert aktiviran["status"] == "aktivna"

    drugi = _seed_nacrt(data_dir, REAL_DBF, datum="2026-04-01")
    validate_draft(data_dir, drugi["verzija_id"], REAL_PDF_TRAVANJ)
    with pytest.raises(CjenikError, match="isti datum primjene"):
        activate_version(data_dir, drugi["verzija_id"])

    conn = _otvori(data_dir)
    try:
        prvi_v = get_cjenik_verzija(conn, prvi["verzija_id"])
        drugi_v = get_cjenik_verzija(conn, drugi["verzija_id"])
    finally:
        conn.close()
    assert prvi_v["status"] == "aktivna"
    assert drugi_v["status"] == "validirana"


def test_cannot_activate_nacrt(tmp_path):
    from app.services.cjenik_service import activate_version
    data_dir = tmp_path / "data"
    nacrt = _seed_nacrt(data_dir, REAL_DBF)
    with pytest.raises(CjenikError, match="validirana"):
        activate_version(data_dir, nacrt["verzija_id"])


def test_odabir_cjenika_po_datumu_bez_fallbacka(tmp_path, monkeypatch):
    from app.services.cjenik_service import activate_version, odaberi_cjenik_za_datum
    data_dir = tmp_path / "data"
    monkeypatch.setattr("app.adapters.cjenik_pdf.extract_rows", lambda path, use_ocr=True: _fake_pdf_rows_from_dbf(REAL_DBF))

    stariji = _seed_nacrt(data_dir, REAL_DBF_2025, datum="2025-10-01")
    validate_draft(data_dir, stariji["verzija_id"], REAL_PDF_LISTOPAD) if False else None
    # manually validate by monkeypatching rows to self
    monkeypatch.setattr("app.adapters.cjenik_pdf.extract_rows", lambda path, use_ocr=True: _fake_pdf_rows_from_dbf(REAL_DBF_2025))
    validate_draft(data_dir, stariji["verzija_id"], REAL_PDF_LISTOPAD)
    activate_version(data_dir, stariji["verzija_id"])

    monkeypatch.setattr("app.adapters.cjenik_pdf.extract_rows", lambda path, use_ocr=True: _fake_pdf_rows_from_dbf(REAL_DBF))
    noviji = _seed_nacrt(data_dir, REAL_DBF, datum="2026-04-01")
    validate_draft(data_dir, noviji["verzija_id"], REAL_PDF_TRAVANJ)
    activate_version(data_dir, noviji["verzija_id"])

    assert odaberi_cjenik_za_datum(data_dir, "2025-09-30") is None
    assert odaberi_cjenik_za_datum(data_dir, "2025-10-01")["id"] == stariji["verzija_id"]
    assert odaberi_cjenik_za_datum(data_dir, "2026-03-31")["id"] == stariji["verzija_id"]
    assert odaberi_cjenik_za_datum(data_dir, "2026-04-01")["id"] == noviji["verzija_id"]


def test_activate_validirana_blocks_same_date_and_keeps_existing_active(tmp_path, monkeypatch):
    from app.services.cjenik_service import activate_version
    data_dir = tmp_path / "data"
    monkeypatch.setattr("app.adapters.cjenik_pdf.extract_rows", lambda path, use_ocr=True: _fake_pdf_rows_from_dbf(REAL_DBF))

    prvi = _seed_nacrt(data_dir, REAL_DBF, datum="2026-04-01")
    validate_draft(data_dir, prvi["verzija_id"], REAL_PDF_TRAVANJ)
    aktiviran = activate_version(data_dir, prvi["verzija_id"])
    assert aktiviran["status"] == "aktivna"

    drugi = _seed_nacrt(data_dir, REAL_DBF, datum="2026-04-01")
    validate_draft(data_dir, drugi["verzija_id"], REAL_PDF_TRAVANJ)
    with pytest.raises(CjenikError, match="isti datum primjene"):
        activate_version(data_dir, drugi["verzija_id"])

    conn = _otvori(data_dir)
    try:
        prvi_v = get_cjenik_verzija(conn, prvi["verzija_id"])
        drugi_v = get_cjenik_verzija(conn, drugi["verzija_id"])
    finally:
        conn.close()
    assert prvi_v["status"] == "aktivna"
    assert drugi_v["status"] == "validirana"


def test_cannot_activate_nacrt(tmp_path):
    from app.services.cjenik_service import activate_version
    data_dir = tmp_path / "data"
    nacrt = _seed_nacrt(data_dir, REAL_DBF)
    with pytest.raises(CjenikError, match="validirana"):
        activate_version(data_dir, nacrt["verzija_id"])


def test_odabir_cjenika_po_datumu_bez_fallbacka(tmp_path, monkeypatch):
    from app.services.cjenik_service import activate_version, odaberi_cjenik_za_datum
    data_dir = tmp_path / "data"
    monkeypatch.setattr("app.adapters.cjenik_pdf.extract_rows", lambda path, use_ocr=True: _fake_pdf_rows_from_dbf(REAL_DBF))

    stariji = _seed_nacrt(data_dir, REAL_DBF_2025, datum="2025-10-01")
    validate_draft(data_dir, stariji["verzija_id"], REAL_PDF_LISTOPAD) if False else None
    # manually validate by monkeypatching rows to self
    monkeypatch.setattr("app.adapters.cjenik_pdf.extract_rows", lambda path, use_ocr=True: _fake_pdf_rows_from_dbf(REAL_DBF_2025))
    validate_draft(data_dir, stariji["verzija_id"], REAL_PDF_LISTOPAD)
    activate_version(data_dir, stariji["verzija_id"])

    monkeypatch.setattr("app.adapters.cjenik_pdf.extract_rows", lambda path, use_ocr=True: _fake_pdf_rows_from_dbf(REAL_DBF))
    noviji = _seed_nacrt(data_dir, REAL_DBF, datum="2026-04-01")
    validate_draft(data_dir, noviji["verzija_id"], REAL_PDF_TRAVANJ)
    activate_version(data_dir, noviji["verzija_id"])

    assert odaberi_cjenik_za_datum(data_dir, "2025-09-30") is None
    assert odaberi_cjenik_za_datum(data_dir, "2025-10-01")["id"] == stariji["verzija_id"]
    assert odaberi_cjenik_za_datum(data_dir, "2026-03-31")["id"] == stariji["verzija_id"]
    assert odaberi_cjenik_za_datum(data_dir, "2026-04-01")["id"] == noviji["verzija_id"]


def test_missing_pdf_sample_is_reported_and_persisted(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    nacrt = _seed_nacrt(data_dir, REAL_DBF)
    rows = [r for r in _fake_pdf_rows_from_dbf(REAL_DBF) if r.sifra != "0711"]
    monkeypatch.setattr("app.adapters.cjenik_pdf.extract_rows", lambda path, use_ocr=True: rows)

    result = validate_draft(data_dir, nacrt["verzija_id"], REAL_PDF_TRAVANJ)

    assert result["status"] == "nacrt"
    missing = [r for r in result["rezultati"] if r["sifra"] == "0711"][0]
    assert missing["prolaz"] is False
    assert missing["cijena_pdf"] is None
    assert "nije prona" in (missing["poruka"] or "").lower()

    conn = _otvori(data_dir)
    try:
        verzija = get_cjenik_verzija(conn, nacrt["verzija_id"])
        spremljeni = list_cjenik_validacija_rezultati(conn, nacrt["verzija_id"])
    finally:
        conn.close()
    assert verzija["status"] == "nacrt"
    persisted = [r for r in spremljeni if r["sifra"] == "0711"][0]
    assert persisted["prolaz"] == 0
    assert persisted["cijena_pdf"] is None


def test_missing_id_is_not_recovered_by_attribute_match(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    nacrt = _seed_nacrt(data_dir, REAL_DBF)
    rows = []
    for r in _fake_pdf_rows_from_dbf(REAL_DBF):
        if r.sifra == "0711":
            from app.adapters.cjenik_pdf import PdfSample
            rows.append(PdfSample(sifra="9999", vrsta=r.vrsta, sortiment=r.sortiment, razred=r.razred, cijena=r.cijena, izvor="ocr", cijene=r.cijene))
        else:
            rows.append(r)
    monkeypatch.setattr("app.adapters.cjenik_pdf.extract_rows", lambda path, use_ocr=True: rows)

    result = validate_draft(data_dir, nacrt["verzija_id"], REAL_PDF_TRAVANJ)

    missing = [r for r in result["rezultati"] if r["sifra"] == "0711"][0]
    assert missing["prolaz"] is False
    assert "nije prona" in (missing["poruka"] or "").lower()
    assert result["status"] == "nacrt"


def test_fallback_ocr_error_is_reported(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    nacrt = _seed_nacrt(data_dir, REAL_DBF)
    from app.adapters.cjenik_pdf import PdfCjenikError

    def fake_extract(path, use_ocr=True):
        if not use_ocr:
            return [r for r in _fake_pdf_rows_from_dbf(REAL_DBF) if r.sifra != "0711"]
        raise PdfCjenikError("OCR citanje stranice nije uspjelo: fallback")

    monkeypatch.setattr("app.adapters.cjenik_pdf.extract_rows", fake_extract)

    with pytest.raises(CjenikError, match="OCR"):
        validate_draft(data_dir, nacrt["verzija_id"], REAL_PDF_TRAVANJ)

    conn = _otvori(data_dir)
    try:
        verzija = get_cjenik_verzija(conn, nacrt["verzija_id"])
    finally:
        conn.close()
    assert verzija["status"] == "nacrt"

