---
title: 'Uvoz iz lokalnih datoteka, spremanje PDF-ova i neprodano odvojeno'
type: 'feature'
created: '2026-12-11'
status: 'in-review'
route: 'dispatch'
baseline_commit: 'bc398bc1a4538b5d327b7d418ed7fb2f2eeff860'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/planning-artifacts/architecture/architecture-bmad-2026-12-09/ARCHITECTURE-SPINE.md'
  - '{project-root}/_bmad-output/implementation-artifacts/epic-1-context.md'
  - '{project-root}/_bmad-output/planning-artifacts/prds/prd-nadmetanja-ogulin-2026-12-09/prd.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Operater ima lokalne PDF objave/zapisnike, ali nema toka koji ih prepoznaje, sprema i upisuje u bazu; nema odvojenog prikaza prodanog i neprodanog.

**Approach:** Dodati `services/local_import_service` koji skenira mapu, uparuje objava+zapisnik po godini/broju, poziva pure parser, kopira PDF-ove u `data_dir/pdfs/<godina>/<broj>/` i u jednoj transakciji upisuje dnevnik + prodane/neprodane grupe. Web UI dobiva formu za lokalni uvoz, sažetak i tabove Prodano/Neprodano; ponovni uvoz traži eksplicitnu potvrdu.

## Boundaries & Constraints

**Always:**
- Parser ostaje pure; samo import servis piše u DB (AR-1/AR-3).
- Bez potvrde ne mijenjati postojeće podatke (FR-4/FR-6).
- Potvrđeni re-import: jedna transakcija, zamjena parser-izvedenih zapisa tog nadmetanja; ručna polja (franko/napomena) se zadržavaju (AD-3/AD-4).
- Nema Ogulin podataka => status `nema_ogulin_podataka`, bez lažnih grupa (FR-5).
- Greška parsiranja/spremanja => status/poruka vidljivi; bez djelomično spremljenih krivih podataka (NFR-5).

**Never:**
- Ne brisati podatke drugih nadmetanja.
- Ne dodavati portal fetch (Story 1.4).

## Acceptance Criteria

- Given lokalna mapa s parom objava+zapisnik, when pokrene uvoz, then PDF-ovi su kopirani u `data_dir/pdfs/<godina>/<broj>/`, Ogulin podaci upisani, sažetak prikazuje uspješno/preskočeno/neuspjelo.
- Given uspješan uvoz, when korisnik otvori rezultate, then prodane grupe su u glavnom popisu, neprodane u tabu "Neprodano".
- Given postojeće nadmetanje, when ponovni uvoz bez potvrde, then podaci ostaju nepromijenjeni i UI traži potvrdu.
- Given potvrđen ponovni uvoz, when se sprema, then parser-izvedeni zapisi tog nadmetanja su zamijenjeni transakcijski, ručna polja sačuvana.
- Given nadmetanje bez Ogulin sekcije/podataka, when uvoz završi, then status `nema_ogulin_podataka` i nema prodanih/neprodanih zapisa.

</frozen-after-approval>

## Implementation Notes

- `app/storage/repo.py`: dodani repo helperi + `commit=False` za transakcijsku kompoziciju (rješava deferred iz Story 1.1).
- `app/storage/pdf_store.py`: kopiranje PDF-a u kanonski folder.
- `app/services/local_import_service.py`: scan/pariranje parova, import s potvrdom, transakcije, očuvanje ručnih polja, sažetak.
- `app/web/routes.py` + `app/web/templates/index.html`: forma za lokalni uvoz, sažetak, tabovi Prodano/Neprodano.
- `tests/test_local_import.py`: happy path, 2026-29 neprodano, potvrda re-importa, očuvanje ručnih polja, missing pair, parse greška ne kvari druge.

## Verification

- `python -m pytest -q tests` (27 passed)
