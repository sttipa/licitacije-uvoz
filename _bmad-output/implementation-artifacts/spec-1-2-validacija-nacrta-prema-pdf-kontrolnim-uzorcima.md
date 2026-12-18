---
title: 'Story 1.2: Validacija nacrta prema PDF kontrolnim uzorcima'
type: 'feature'
created: '2026-12-15'
status: 'done'
route: 'dispatch'
review_loop_iteration: 1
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

- Verifikacija (2026-12-15, review loop 1): `python -m pytest tests/test_cjenik_validacija.py -q` => prolaz; puni diff je sužen na Story 1.2 jer je `baseline_commit` zastario.
- AC/I-O pokrivenost: HAPPY_VALID/MISMATCH/WRONG_DBF/OCR_PAGE/BAD_PDF i "aktivna nepromijenjena" pokriveni testovima u `tests/test_cjenik_validacija.py`; servis sprema rezultate po uzorku, postavlja `validirana` samo kad svi prolaze, inače `nacrt`, i ne dira aktivnu verziju.
- PDF adapter: tekst (`pdfplumber`/`pypdf`) pa OCR (`RapidOCR`/`onnxruntime`) za slikovne stranice; greške PDF/OCR mapiraju se u jasan `CjenikError` i spremaju kao pad po svakom uzorku.
- Odluka iz reviewa: bez fallbacka po atributima — ako ID uzorka nije pročitan, uzorak pada; PDF izvor mora biti unutar `import_file` ili `data_dir`; kopija PDF-a koristi prefiks `validacija_` kod kolizije imena s DBF-om; status se ponovno provjerava unutar transakcije.

## Spec Change Log

- 2026-12-17 (review loop 1): uklonjen fallback po vrsta/sortiment/razred/cijena kad PDF ne vrati ID; dodano ograničenje izvora PDF-a na `import_file`/`data_dir`, sigurna kopija kod kolizije imena, ponovna provjera statusa u transakciji i trajni zapis pada pri PDF/OCR greški. Izbaceni su mrtvi parser helperi i mojibake u porukama. KEEP: tekst-prvo pa OCR, rezultati po uzorku s očekivano/stvarno, `validirana` samo kad svi prolaze, aktivna verzija nepromijenjena, PDF SHA-256 i metapodaci.

## Review Triage Log

- B1 — `false` — nije defekt Story 1.2: `git log 93254e3..HEAD` pokazuje da aktivaciju, pakete i portal donose kasniji commitovi; zastarjeli `baseline_commit` je uzrok preširokog diffa, ne kod.
- B2 — `medium` — `validate_draft` provjerava status na `app/services/cjenik_service.py:192`, ali `BEGIN IMMEDIATE` tek na `:288` bez ponovne provjere; `activate_version` na `:357-364` pokazuje ispravan obrazac.
- B3 — `high` — `copy_artifact` na `app/services/cjenik_service.py:289` piše sanitizirani basename prije kontrole kolizije na `:290`, pa PDF istog imena može prepisati DBF artefakt.
- B4 — `medium` — `app/services/cjenik_service.py:204-231` za missing ID kreira `PdfSample` s traženom šifrom po atributima; `tests/test_cjenik_validacija.py:389-405` potvrđuje prolaz bez dokazanog ID-a, iako Design Notes kažu "Usporedba je po ID-u".
- B5 — `medium` — `[210-231]` uzima prvi red s istom vrstom/sortimentom/razredom/cijenom i `break`; ambivalentni redovi ne bilježe konflikt.
- B6 — `low` — `app/adapters/cjenik_pdf.py:243-251` i `app/services/cjenik_service.py:199-208` ponavljaju tekst/OCR cijelog PDF-a umjesto samo preostalih uzoraka; kašnjenje je razvojno/performansno.
- B7 — `low` — `app/adapters/cjenik_pdf.py:181` računa neiskorišteni `missing_text`, a `_parse_line`/`_parse_samples_from_text` na `:134-173` više ne koristi `extract_rows`; mrtvi kod otežava održavanje parsera.
- B8 — `medium` — greška PDF/OCR na `app/services/cjenik_service.py:198-210` izbacuje iznimku prije upisa rezultata, pa nema spremljenog pada ni jasne poruke u revizijskom tragu.
- B9 — `medium` — korisničke poruke na `app/services/cjenik_service.py:249,258,262,266,334` sadrže mojibake `?` umjesto hrvatskih slova, što krši AC "jasna greška".
- B10 — `medium` — `app/web/routes/admin_cjenik.py:101-106` prosljeđuje proizvoljni `pdf_path`, a servis na `app/services/cjenik_service.py:181-183` provjerava samo `is_file()`; spec ne određuje dopušteni izvor PDF-a.
- B11 — `false` — `app/web/templates/admin/cjenik.html:69-71,160-164` prikazuje naziv, SHA-256, putanju i vrijeme validacije; tvrdnja da se metapodaci ne prikazuju ne stoji.
- B12 — `low` — `tests/test_cjenik_validacija.py:251,276,284` i `:307,332,340` dupliciraju tri testa; duplikate je donio commit `2cfda27`, ne Story 1.2.
- E1 — `high` — isto ponašanje kao B3: `app/services/cjenik_service.py:289` kopira PDF prije nego što `:290-298` pokuša izbjeći koliziju imena s DBF-om.
- E2 — `false` — u grani `Path(pdf_path).resolve() == target.resolve()` na `app/services/cjenik_service.py:293` ne dolazi do prepisivanja DBF-a; izvor je već ciljna datoteka.
- E3 — `false` — `app/services/cjenik_service.py:269-271` uspoređuje DBF cijenu sa skupom svih pročitanih cijena (`pdf.cijene`), ne s jednom "zadnjom" cijenom.
- E4 — `medium` — isto ponašanje kao B5: prvi podudarni red u `app/services/cjenik_service.py:219-231` može validirati više različitih uzoraka bez otkrivanja ambigviteta.
- E5 — `low` — isto ponašanje kao B6: `extract_control_samples` na `app/adapters/cjenik_pdf.py:243-251` OCR-a cijeli PDF, a `validate_draft` zatim ponovno zove `extract_rows(use_ocr=True)`.
- V1 — `high` — potvrđeno reproducijom: `copy_artifact` na `app/adapters/cjenik_dbf.py:131-148` mijenja sadržaj odredišta istog imena, pa validacija PDF-om imena `cjenik.DBF` uništava DBF artefakt prije kontrole kolizije u `app/services/cjenik_service.py:289-298`.
- Rezolucija čovjeka (2026-12-17): ukloniti fallback po atributima, ograničiti putanju PDF-a, popraviti i Story 1.2. B4/E4/B8/B10/B2/B3/E1/V1/B7/B9 idu u patch; B6/E5 i B12 idu u `deferred-work.md`; B1/E2/E3/B11 ostaju odbijene.

## Design Notes

Kontrolni uzorci su ID-evi: `0711,0714,0716-0724,0735,0532-0540,0556` (bukva trupci/ogrjevno, jela trupci/ogrjevno; uključuju razrede A/B/C). PDF-ovi imaju tekst prve stranice, ali cjenovne tablice su slikovne stranice; adapter pokušava `extract_text()`, zatim izvuče sliku stranice (`pypdf`) i OCR-a (`RapidOCR`). Usporedba je po ID-u: DBF (vrsta/sortiment/razred/cijena) mora odgovarati vrijednosti pročitanoj iz PDF-a; bez pročitanog ID-a uzorak pada i ne nadomješta se podudarnošću atributa. Za buduća izdanja ista lista se uspoređuje protiv novog PDF-a.

## Verification

**Commands:**
- `python -m pytest tests/test_cjenik_validacija.py -q` -- 16 passed (4.33s)
- `python -m pytest -q --ignore=_bmad` -- 80 passed (237.34s)
- `python -m py_compile app/services/cjenik_service.py app/adapters/cjenik_pdf.py tests/test_cjenik_validacija.py` -- COMPILE_OK

**Manual checks (if no CLI):**
- Validirati travanj 2026 nacrt + travanj PDF (prolaz) i krivi listopad DBF + listopad PDF (pad).
