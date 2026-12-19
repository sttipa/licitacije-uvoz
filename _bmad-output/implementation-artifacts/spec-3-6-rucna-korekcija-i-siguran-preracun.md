---
title: 'Story 3.6: Ručna korekcija i siguran preračun'
type: 'feature'
created: '2026-12-19'
status: 'review'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/implementation-artifacts/epic-3-context.md'
story_key: '3-6-rucna-korekcija-i-siguran-preračun'
---

## Intent

Omogućiti operateru UŠP Ogulin da ručno korigira Vrijednost na p.s. bilo koje Grupe uz obavezan razlog, uz transparentnu povijest i zaštitu od tihe zamjene pri preračunu. Ručni iznos vrijedi za Grupu, ne mijenja Cjenik ni Paket, a svaka promjena ulaza (datum otvaranja, Cjenik, rekapitulacija Paketa) označava izračun zastarjelim i traži izričitu potvrdu preračuna.

## Boundaries & Constraints

- Ručni iznos i razlog spremaju se u `izracun_rezultat` (`status='rucno'`, `rucna_vrijednost_ps`, `razlog`, `rucno_potvrdio`, `rucno_potvrdeno_at`) u istoj transakciji kao i događaj `rucna_korekcija`.
- Razlog je obavezan (ne prazan nakon trimiranja); iznos je nenegativni broj zaokružen na 2 decimale.
- Postoji najviše jedan aktualni zapis po Grupi (`UNIQUE (grupa_id)`); povijest je append-only u `izracun_dogadaj`.
- Ručni unos zadržava postojeću razradu (`izracun_stavka`); Cjenik, Paket i njegove stavke ostaju nepromijenjeni.
- Zastarjelost je neovisna o statusu (`zastarjelo` + `zastarjelo_razlog`); ne prepisuje status izračuna niti ručni iznos.
- Preračun zastarjelog izračuna bez potvrde (`potvrdi_preracun`) ne mijenja zapis; potvrda prepisa ručnog iznosa (`potvrdi_prepis_rucnog`) zasebna je korisnička odluka.
- Uklanjanje ručne korekcije traži izričitu potvrdu i ponovno izračunava Grupu iz trenutnih ulaza; događaj uklanjanja ostaje u povijesti.
- Događaj `cjenik_promijenjen` bilježi verziju, datum primjene i prethodni ručni/automatski iznos.

## I/O & Edge-Case Matrix

| Scenario | Expected behavior |
|----------|-------------------|
| Korisnik unese iznos i razlog | Status `rucno`, iznos koristi se kao vrijednost Grupe, spremaju se korisnik i vrijeme |
| Prazan razlog / negativan ili nebrojeni iznos | `ValueError`; zapis ostaje nepromijenjen |
| Promjena datuma otvaranja | Izračun se označava zastarjelim, status i iznos ostaju |
| Aktivacija novog cjenika | Zastarjeli su izračuni grupa čiji datum nadmetanja pokriva novi datum primjene; upisuje se `cjenik_promijenjen` |
| Zamjena rekapitulacije Paketa | Izračun se označava zastarjelim; potrebna je izričita potvrda zamjene stavki |
| Preračun zastarjelog izračuna bez potvrde | Ne sprema se novi rezultat; korisnik dobiva poruku o potvrdi |
| Preračun uz potvrdu | Spremi se novi rezultat i `preracun`; prethodni ručni i automatski iznosi ostaju u snapshotu |
| Uklanjanje ručne korekcije | Status prelazi na izračunato/nije izračunato prema ulazima; događaj `rucna_korekcija` s akcijom `uklanjanje` |
| Ponovljeno uklanjanje | `ValueError` jer Grupa više nema ručnu korekciju |

## Implementation

- Add `postavi_rucnu_vrijednost()` and `ukloni_rucnu_vrijednost()` in `app/services/izracun_service.py`; extend the trace writer with event type, extra payload and optional preservation of calculation rows.
- Extend `izracunaj_grupu_id_iz_paketa()` with `potvrdi_zastarjelo` guard and persist previous manual/automatic values in event snapshots.
- Extend `activate_version()` in `app/services/cjenik_service.py` to mark affected results stale and record `cjenik_promijenjen` events in the activation transaction.
- Add `rucno_potvrdio` / `rucno_potvrdeno_at` columns with migration in `app/storage/db.py` and persist them in `upsert_izracun_rezultat()`.
- Add web routes for manual entry and removal, and a stale-recalculation confirmation in `app/web/routes/__init__.py`.
- Show manual value, confirmer, history, stale warning and confirmation controls in `app/web/templates/paketi_veze.html` and `app/web/templates/admin/cjenik.html`.
- Verify all six acceptance criteria with `tests/test_story_3_6.py`.

## Acceptance Criteria

- Given a group, when the user enters a manual amount and a mandatory reason and confirms, then status is `rucno`, the manual EUR amount, reason, OS user and time are saved, and the group value uses the manual amount.
- Given a `rucno` group, when the date, Cjenik or Paket changes, then the calculation is marked stale and an explicit recalculation confirmation is required; the manual amount is not overwritten without a user decision.
- Given the user confirms recalculation after an input change, then a new result and a recalculation event are saved and the previous manual and automatic amounts remain in history.
- Given the user removes the manual correction and confirms the return, then the group is recalculated from current inputs and the removal event remains in history.
- Given repeated recalculations of the same group, then at most one current result exists and no duplicated totals are created.
- Given a saved manual correction, when the user inspects the Cjenik and Paket, then their data is unchanged and the correction is visible only on the group value with its reason trail.

## Verification

- `python -m pytest tests/test_story_3_6.py -q` — 8 passed
- `python -m pytest tests/ -q` — 130 passed
- `python -m compileall -q app tests` — clean
