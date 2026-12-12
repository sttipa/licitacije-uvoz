---
title: 'Provjera portala i uvoz novog nadmetanja'
type: 'feature'
created: '2026-12-11'
status: 'in-review'
route: 'dispatch'
baseline_commit: 'c6501366f279db2721e639d4424ca139dc681bb1'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/implementation-artifacts/epic-1-context.md'
---

<frozen-after-approval reason="human-owned intent - do not modify unless human renegotiates">

## Intent

**Problem:** Operater mora ručno tražiti nove zapisnike na portalu HŠ; bez provjere portala novi rezultati se lako propuste.

**Approach:** Dodati portal servis (httpx + parsiranje HTML-a) koji pronalazi nadmetanja na `nadmetanja.hrsume.hr`, filtrira ona kojih nema u dnevniku i po odabiru preuzima objavu+zapisnik PDF u privremenu mapu pa ih uvozi kroz postojeći lokalni import pipeline. Dashboard prikazuje nove/grešku i gumb za provjeru/uvoz.

## Boundaries & Constraints

**Always:**
- Parser pure; DB upis samo kroz postojeći import/storage sloj (AD-1/AR-3).
- Preuzeti PDF-ovi se spremaju u `data_dir/pdfs/<godina>/<broj>/`.
- Neuspjeh preuzimanja/parsiranja => status `greska` s vidljivom porukom, bez djelomično spremljenih krivih podataka (NFR-5).
- Ne duplicirati već evidentirana nadmetanja (FR-1/FR-4).
- httpx timeout; nedostupnost portala prikazati kao poruku.

**Never:**
- Ne mijenjati parser.
- Ne uvoditi zakazano pokretanje.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Portal ima nova nadmetanja | linkovi na prikaz.asp, dnevnik prazan | lista novih (godina/broj) | prazno => "nema novih" |
| Uvoz s portala | odabrano nadmetanje s objavom+zapisnikom | PDF-ovi preuzeti+spremljeni, podaci uvezeni | status greška + poruka |
| Download/parse fail | 404/loš PDF | `greska`, nema parcijalnih grupa | poruka vidljiva |
| Već evidentirano | ključ u DB | ne prikazati kao novo | bez duplikata |
| Portal nedostupan | timeout/HTTP error | dashboard renderira poruku greške | bez rušenja |

</frozen-after-approval>

## Code Map

- `app/services/portal_service.py` (new) -- fetch/parse portala, download PDF-ova, import preko lokalnog pipelinea.
- `app/services/local_import_service.py` (reuse) -- `import_local_folder` za upis.
- `app/storage/pdf_store.py` (reuse) -- kanonska pohrana.
- `app/web/routes.py` (edit) -- prikaz novih i POST provjera/uvoz.
- `app/web/templates/index.html` (edit) -- sekcija Portal.
- `tests/test_portal_import.py` (new) -- mock httpx testovi.

## Tasks & Acceptance

**Execution:**
- [ ] `app/services/portal_service.py` -- fetch/parse/download/import.
- [ ] `app/web/routes.py`, `app/web/templates/index.html` -- UI provjere i uvoza.
- [ ] `tests/test_portal_import.py` -- mockirani testovi.

**Acceptance Criteria:**
- Given nadmetanja na portalu kojih nema u dnevniku, when pokrene provjera, then prikažu se kao nova.
- Given odabrano novo nadmetanje, when uvoz s portala, then PDF-ovi spremljeni lokalno i podaci uvezeni.
- Given download/parse fail, when uvoz završi, then status greška i nema djelomičnih krivih podataka.
- Given već evidentirano nadmetanje, when provjera, then nije duplicirano/prikazano kao novo.

## Implementation Notes

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `python -m pytest -q tests`
