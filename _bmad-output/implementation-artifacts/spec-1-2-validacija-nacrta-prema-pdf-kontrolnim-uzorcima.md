---
title: 'Story 1.2: Validacija nacrta prema PDF kontrolnim uzorcima'
type: 'feature'
created: '2026-12-15'
status: 'in-review'
route: 'dispatch'
review_loop_iteration: 0
context: []
baseline_commit: '67784c783cf02983424a333fb2b30a63a399fbe8'
story_key: '1-2-validacija-nacrta-prema-pdf-kontrolnim-uzorcima'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Nacrt Cjenika (Story 1.1) može sadržavati krive cijene ili krivo označenu DBF datoteku, a bez provjere protiv službenog PDF-a takav cjenik bi se mogao aktivirati.

**Approach:** Dodati admin akciju koja uz postojeći nacrt učita službeni PDF, usporedi fiksni skup kontrolnih uzoraka (ID + vrsta/sortiment/razred/cijena šumska cesta) iz DBF-a i PDF-a te spremi prolaz/pad po uzorku; prolaz postavlja verziju u `validirana`, pad ostavlja `nacrt`.

## Boundaries & Constraints

**Always:** Validacija radi samo nad postojećim nacrtom; PDF se kopira pod `data_dir/cjenici/<verzija_id>/` uz SHA-256 i metapodatke; tekstni sloj PDF-a je primarni, OCR (`rapidocr-onnxruntime`) samo za stranice/uzorke bez upotrebljivog teksta; svaki uzorak bilježi očekivano/stvarno i prolaz/pad; neuspjeh čitanja PDF-a/OCR-a je pad s jasnom greškom; uspješna validacija ne mijenja aktivnu verziju.

**Never:** ne aktivirati verziju (Story 1.3); ne mijenjati stavke cjenika ni aktivnu verziju; ne koristiti fuzzy mapiranje; ne dodavati auth/tokene.

**Decision:** Fiksni kontrolni uzorci (proširivi konstanta-popis): `0711, 0714, 0716, 0717, 0718, 0719, 0720, 0721, 0722, 0723, 0724, 0735, 0532, 0533, 0534, 0535, 0536, 0537, 0538, 0539, 0540, 0556`. Za svaki uzorak uspoređuju se vrsta/sortiment/razred i cijena iz DBF retka s vrijednošću iz PDF-a; novi cjenici dodaju se istim mehanizmom.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| HAPPY_VALID | Nacrt + ispravan PDF (travanj 2026/listopad 2025) | Svi uzorci prolaze, status `validirana`, rezultat po uzorku spremljen | N/A |
| MISMATCH | Nacrt + PDF kojem uzorak ne odgovara | Status `nacrt`, aktivacija nedostupna, prikaz očekivano/stvarno | Poruka navodi uzorak i razliku |
| WRONG_DBF | `cjenikSD_listopad_2025.DBF` nacrt + listopad 2025 PDF | Odbijen, status `nacrt`, eksplicitan razlog | Aktivna verzija nepromijenjena |
| OCR_PAGE | PDF stranica bez tekstnog sloja (slika) | OCR pročita uzorak, validacija se izvrši | OCR neuspjeh: pad validacije |
| BAD_PDF | Nečitljiv/korumpiran PDF | Pad validacije | Jasna greška, bez promjene statusa na `validirana` |

</frozen-after-approval>

## Code Map

- `app/services/cjenik_service.py` -- dodati `validate_draft(data_dir, verzija_id, pdf_source)`; kopija PDF-a, poziv adaptera, spremanje rezultata, status `validirana`/`nacrt` u jednoj transakciji.
- `app/adapters/cjenik_dbf.py` -- ponovo koristiti `_sha256`/`copy_artifact` obrazac (ili izdvojiti zajednički helper) bez mijenjanja DBF čitanja.
- `app/adapters/cjenik_pdf.py` (novi) -- `extract_control_samples(pdf_path, sample_ids) -> list[PdfSample]`; pdfplumber tekst prvo, pa pypdf slika + `RapidOCR()` fallback; vraća pročitane vrijednosti po ID-u.
- `app/storage/db.py` -- migracija: tablica `cjenik_validacija_rezultat` (verzija_id, sifra, vrsta, sortiment, razred, cijena_dbf, cijena_pdf, prolaz, poruka, pdf_* metapodaci po verziji ili zaseban red) / ili jednostavniji stupci+redci; zadržati postojeće tablice.
- `app/storage/repo.py` -- `insert_cjenik_validacija_rezultat(...)`, `list_cjenik_validacija_rezultati(...)`, `update_cjenik_verzija_status(...)`, `update_cjenik_verzija_pdf(...)` (`commit=False`).
- `app/web/routes/admin_cjenik.py` -- POST `/admin/cjenik/{verzija_id}/validate` (pdf_path/datoteka), prikaz rezultata/greške.
- `app/web/templates/admin/cjenik.html` -- forma validacije po nacrtu + tablica očekivano/stvarno/prolaz.
- `tests/test_cjenik_validacija.py` (novi) -- AC/matrica; koristi `import_file/*.pdf` i `*.DBF`, `tmp_path`, monkeypatch za OCR/pad.
- `requirements.txt` -- dodati `rapidocr-onnxruntime==1.4.4` (onnxruntime već prisutan).
- `import_file/Cjenik glavnih šumskih proizvoda_travanj 2026.pdf`, `..._listopad 2025.pdf`, `cjenikSD*.DBF` -- fixture ulazi.

## Tasks & Acceptance

**Execution:**
- [x] `app/storage/db.py` -- dodati spremi�te rezultata validacije/PDF metapodataka + migraciju -- revizijski trag.
- [x] `app/storage/repo.py` -- repo upisi/�itanja validacije i statusa (`commit=False`) -- transakcijska promjena.
- [x] `app/adapters/cjenik_pdf.py` -- ekstrakcija kontrolnih uzoraka (tekst pa OCR) -- pouzdana PDF provjera.
- [x] `app/services/cjenik_service.py` -- orkestrirati PDF kopiju, usporedbu uzoraka, spremanje rezultata, `validirana`/`nacrt` -- AC.
- [x] `app/web/routes/admin_cjenik.py` -- akcija validacije i prikaz gre�aka/rezultata -- admin tok.
- [x] `app/web/templates/admin/cjenik.html` -- forma validacije i tablica uzoraka -- vidljiv prolaz/pad.
- [x] `requirements.txt` -- pin `rapidocr-onnxruntime` -- reproducibilno.
- [x] `tests/test_cjenik_validacija.py` -- pokriti HAPPY_VALID, MISMATCH, WRONG_DBF, OCR_PAGE, BAD_PDF i "aktivna nepromijenjena" -- dokaz.

**Acceptance Criteria:**
- Given nacrt i slu�beni PDF, when pokrenem validaciju, then svaki uzorak ima o�ekivano/stvarno i prolaz/pad.
- Given svi uzorci prolaze, when validacija zavr�i, then verzija je `validirana`, aktivna verzija nepromijenjena.
- Given bilo koji uzorak ne prolazi ili PDF/OCR ne mo�e dati uzorak, when validacija zavr�i, then verzija ostaje `nacrt` s jasnom gre�kom.
- Given `cjenikSD_listopad_2025.DBF` i listopad 2025 PDF, when validacija zavr�i, then je odbijen s eksplicitnim razlogom.

## Implementation Notes

- Verifikacija (2026-12-15): `python -m pytest tests/test_cjenik_validacija.py -q` => 7 passed; `python -m pytest -q --ignore=_bmad` => 55 passed (229.59s). Puni diff ukljucuje i untracked `app/adapters/cjenik_pdf.py`, `tests/test_cjenik_validacija.py`, ovaj spec.
- AC/I-O pokrivenost: HAPPY_VALID/MISMATCH/WRONG_DBF/OCR_PAGE/BAD_PDF i "aktivna nepromijenjena" pokriveni testovima u `tests/test_cjenik_validacija.py`; servis sprema rezultate po uzorku, postavlja `validirana` samo kad svi prolaze, inace `nacrt`, i ne dira aktivnu verziju.
- PDF adapter: tekst (`pdfplumber`/`pypdf`) pa OCR fallback (`RapidOCR`/`onnxruntime`) za slikovne stranice; greske PDF/OCR se mapiraju u jasni `CjenikError`.
- Napomena/rizik za review: OCR ID tokeni na skenovima nisu pouzdani; servis radi deterministicki fallback po exact vrsta/sortiment/razred/cijena redu kad ID nije procitan (bez fuzzy mapiranja), ali treba potvrditi da je ovo prihvatljivo prema intentu. Pravi OCR prolaz na slikovnim PDF-ovima nije e2e automatiziran (test monkeypatcha OCR). Postoje sitni mojibake stringovi u `app/services/cjenik_service.py` (encoding artefakti).

## Spec Change Log

## Review Triage Log

## Design Notes

Kontrolni uzorci su ID-evi: `0711,0714,0716-0724,0735,0532-0540,0556` (bukva trupci/ogrjevno, jela trupci/ogrjevno; uključuju razrede A/B/C). PDF-ovi imaju tekst prve stranice, ali cjenovne tablice su slikovne stranice; adapter pokušava `extract_text()`, zatim izvuče sliku stranice (`pypdf`) i OCR-a (`RapidOCR`). Usporedba je po ID-u: DBF (vrsta/sortiment/razred/cijena) mora odgovarati vrijednosti pročitanoj iz PDF-a; za buduća izdanja ista lista se uspoređuje protiv novog PDF-a.

## Verification

**Commands:**
- `python -m pytest tests/test_cjenik_validacija.py -q` -- očekivano: prolaz
- `python -m pytest -q --ignore=_bmad` -- očekivano: cijeli skup prolazi

**Manual checks (if no CLI):**
- Validirati travanj 2026 nacrt + travanj PDF (prolaz) i krivi listopad DBF + listopad PDF (pad).
