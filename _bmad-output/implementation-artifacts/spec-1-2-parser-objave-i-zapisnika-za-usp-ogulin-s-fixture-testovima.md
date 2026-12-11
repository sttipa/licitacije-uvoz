---
title: 'Parser objave i zapisnika za UŠP Ogulin s fixture testovima'
type: 'feature'
created: '2026-12-09'
status: 'in-review'
route: 'dispatch'
baseline_commit: 'df2c90f160a27687226b1222598d36a3355b84d9'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/planning-artifacts/architecture/architecture-bmad-2026-12-09/ARCHITECTURE-SPINE.md'
  - '{project-root}/_bmad-output/implementation-artifacts/epic-1-context.md'
  - '{project-root}/_bmad-output/planning-artifacts/prds/prd-nadmetanja-ogulin-2026-12-09/prd.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Nema parsera koji iz PDF objave/zapisnika izvlači podatke za UŠP Ogulin; bez toga uvoz bi bio ručni i sklon krivim redovima.

**Approach:** Implementirati čisti `app/parser` modul (bez DB/UI/HTTP) koji pomoću pdfplumber čita tablice objave i zapisnika, filtrira samo UŠP Ogulin, normalizira HR brojeve/datume/postotke, određuje pobjednika (max % iznad početne, tie=prvi red u zapisniku) i vraća strukturirani rezultat ili eksplicitnu grešku. Dodati pytest fixture testove nad stvarnim PDF-ovima 2026-42 i 2026-29.

## Boundaries & Constraints

**Always:**
- Parser je pure: ulaz putanje/bytes PDF-ova, izlaz normalizirani dict/dataclass + upozorenja; bez DB/HTTP/FastAPI importa.
- Uzimati samo retke UŠP Ogulin (FR-5).
- Pobjednik = najveći `posto_iznad_pocetne`; tie = prvi red u zapisniku (FR-7).
- Neprodano = grupa iz objave bez ponude u zapisniku (FR-11). 2026-29: zapisnik ne sadrži Ogulin ponude => sve 3 Ogulin grupe neprodane.
- HR normalizacija: `1.234,56`, `10%`, `1,11%` -> float; `pocetna_eur_m3 = pocetna_eur / kolicina_m3` kad kolicina > 0.
- Na nečitljiv/nekompletan ulaz (nema Ogulin sekcije u objavi kad se očekuje, nedostaju obavezna polja, neparsirabilni brojevi) dignuti `ParseError` bez djelomičnog rezultata (NFR-1/5).

**Never:**
- Ne pisati u DB, ne spremati PDF-ove, ne raditi web/portal.
- Ne pogađati podatke; ne “uspjeti” s djelomičnim krivim izlazom.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Objava 2026-42 | PDF objave | 15 Ogulin grupa; polja rb/šumarija/mjesto/vrsta/KDS/GJ-odsjek/količina/početna/početna_m3 | ParseError ako nedostaje obavezno polje |
| Zapisnik 2026-42 | PDF zapisnika | Ogulin ponude + pobjednici; grupa 7 tie 1,00% -> prvi red (MPS-67); grupa 8/9 pobjednik BRANAL 45,46%; grupe bez ponude označive | ParseError na neparsirabilni red |
| Objava+zapisnik 2026-29 | PDFovi | 3 Ogulin grupe iz objave, 0 ponuda u zapisniku => sve neprodane | Nema tihog pada |
| Neočekivan PDF | prazno/bez tablice | ParseError | nema parcijalnog rezultata |

</frozen-after-approval>

## Code Map

- `app/parser/parse_notice.py` (new) -- parsiranje objave (pdfplumber tablice), ekstrakcija Ogulin sekcije, normalizacija grupa.
- `app/parser/parse_minutes.py` (new) -- parsiranje zapisnika, izdvajanje Ogulin ponuda i odabir pobjednika/tie-break.
- `app/parser/models.py` (new) -- dataclasses rezultata (NoticeGroup, Bid, Winner, AuctionParseResult) + ParseError.
- `app/parser/normalize.py` (new) -- HR broj/postotak/datum helperi.
- `app/parser/__init__.py` (edit) -- export javnog API-ja (`parse_objava`, `parse_zapisnik`, `parse_auction`).
- `tests/fixtures/` (new) -- kopije/putanje do fixture PDF-ova 2026-42 i 2026-29 (čitanje iz poznate lokalne putanje u testu; bez binarnog kopiranja u repo ako nije potrebno).
- `tests/test_parser_notice.py` (new) -- fixture test objave 2026-42/2026-29.
- `tests/test_parser_minutes.py` (new) -- fixture test zapisnika 2026-42, tie-break, neprodano 2026-29.
- `requirements.txt` (edit) -- osigurati `pdfplumber` prisutan (već jest).

## Tasks & Acceptance

**Execution:**
- [x] `app/parser/normalize.py`, `app/parser/models.py` -- HR normalizacija i tipovi/ParseError -- jedinstvena konverzija (AR-6).
- [x] `app/parser/parse_notice.py` -- izvuci Ogulin grupe iz objave 2026-42/2026-29 formata -- FR-5/FR-8.
- [x] `app/parser/parse_minutes.py` -- izvuci ponude/pobjednike, tie-break prvi red, neprodano kad nema ponude -- FR-7/FR-11/FR-13.
- [x] `app/parser/__init__.py`, `app/parser/parse_auction.py` -- čist javni API + spoj objava+zapisnik.
- [x] `tests/test_parser_notice.py`, `tests/test_parser_minutes.py`, `tests/fixtures/__init__.py` -- fixture testovi na stvarnim PDF-ovima (2026-42, 2026-29) + negativni slučaj -- NFR-1.

**Acceptance Criteria:**
- Given fixture objava 2026-42, when parser parsira, then vraća 15 Ogulin grupa s točnim ključnim poljima (rb, šumarija, vrsta, količina, početna, početna_m3).
- Given fixture zapisnik 2026-42, when parser parsira, then vraća pobjednike po grupi; grupa 7 pobjednik je najveći % (Stolarija i pilana Ratković, 23302807642, 12,99%) — u PDF-u nema tie-a; tie-break (prvi red kod istog %) pokriven sintetičkim testom.
- Given fixture objava+zapisnik 2026-29, when parser parsira, then 3 Ogulin grupe su neprodane (nema ponude).
- Given nečitljiv/bez tablice ulaz, when parser parsira, then podiže ParseError bez djelomičnog rezultata.

## Implementation Notes

- Implementiran čisti parser (`pdfplumber` words/tables): `normalize.py`, `models.py`, `parse_notice.py`, `parse_minutes.py`, `parse_auction.py`, `__init__.py`.
- Fixture testovi koriste stvarne PDF-ove iz `LIC_FIXTURE_DIR` (default `c:\VSCode\1_PROJEKTI\LIC_AUTOMATIKA\OBJAVE_I_REZULTATI`); skip ako nedostaju.
- Verifikacija: `python -m pytest tests -q` => 21 passed (uklj. 4 postojeća storage testa).
- Ručna provjera 2026-42: 15 Ogulin grupa; pobjednici 1=DRVO-M (1,11%), 7=Ratković (12,99%), 8/9=BRANAL (45,46%); ostalo neprodano. 2026-29: 3 grupe, zapisnik bez Ogulin ponuda => sve neprodano.

## Spec Change Log

- Ispravljen faktografski primjer u AC za grupu 7 (PDF nema tie 1,00%; stvarni pobjednik Ratković 12,99%). Pravilo tie-break ostaje i pokriveno sintetičkim testom.

## Review Triage Log

## Verification

**Commands:**
- `python -m pytest tests -q` -- expected: all tests pass

**Manual checks (if no CLI):**
- Ručno usporediti 1-2 retka 2026-42 s PDF-om ako test padne.
