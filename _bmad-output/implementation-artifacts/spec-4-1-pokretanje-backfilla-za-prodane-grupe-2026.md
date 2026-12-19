---
title: 'Story 4.1: Pokretanje backfilla za prodane Grupe 2026'
type: 'feature'
created: '2026-12-19'
status: 'review'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/implementation-artifacts/epic-4-context.md'
story_key: '4-1-pokretanje-backfilla-za-prodane-grupe-2026'
---

## Intent

Omogućiti operateru UŠP Ogulin da pokrene skupni izračun Vrijednosti na p.s. za sve prodane Grupe 2026. ili za jedno Nadmetanje, uz pregled opsega prije potvrde, sigurnu obradu po Grupi i izvještaj vezan uz konkretni `backfill_run`.

## Boundaries & Constraints

- Pregled (`get_backfill_preview`) je read-only; prije izričite potvrde ne nastaje nijedan `backfill_run`, `izracun_rezultat` ni događaj.
- Opseg su sve prodane Grupe odabrane godine (ili samo odabrano Nadmetanje); neprodane Grupe nisu u opsegu i njihov broj se prikazuje i u izvještaju (`parametri.neprodano_izvan_opsega`).
- Odustale Grupe ostaju u pregledu, ali se obrađuju kao `preskoceno` i ne dobivaju rezultat.
- Svaka Grupa ima najviše jedan aktualni `izracun_rezultat` (`UNIQUE (grupa_id)`) i razradu u `izracun_stavka`; rezultat, ishod runa i brojači spremaju se u jednoj transakciji po Grupi.
- Izračun koristi potvrđenu vezu s Paketom (`izracunaj_grupu_iz_paketa`) kada ona postoji, inače legacy ulaz Grupe (`izracunaj_grupu`). Ručni iznos se ne prepisuje.
- Four legacy per-row values (`grupe_prodane.franko_sumska_cesta_ukupno`) migriraju se u novi model kao `status='rucno'` s `rucna_vrijednost_ps`, dok se izračunata vrijednost zadržava u `automatska_vrijednost_ps`; izvorni stupac ostaje read-only i ne zbraja se u ukupni iznos dvaput.
- Greška jedne Grupe ne prekida run: bilježi se `greska` događaj i red u `backfill_run_grupa`, ostale Grupe se obrađuju.
- Ponovno pokretanje istog opsega stvara novi run, ali ne duplicira `izracun_rezultat` zapise; već obrađene Grupe u istom runu se preskaču.

## I/O & Edge-Case Matrix

| Scenario | Expected behavior |
|----------|-------------------|
| Otvaranje pregleda za 2026. | 534 prodane, 129 neprodanih, 4 stare vrijednosti, 4 odustale; bez ikakvih promjena u bazi |
| Bez potvrde pokretanja | `ValueError`; nema novog runa |
| Potvrđen run cijele godine | `backfill_run` status `u_toku` → `zavrsen`, parametri opsega, vrijeme početka i završetka |
| Odabir jednog Nadmetanja | U runu su samo Grupe tog Nadmetanja; ostale ostaju nepromijenjene |
| Grupa s potvrđenom vezom Paketa | Izračun iz rekapitulacije, uz razradu stavki |
| Grupa s 4 stare vrijednosti | Status `rucno`, stari iznos kao ručni, automatski iznos u tragu, događaj `migracija`, izvorni stupac netaknut |
| Odustala Grupa | `preskoceno` s razlogom `odustao`, bez rezultata |
| Neprodana Grupa | Izvan opsega, navedena u pregledu i izvještaju |
| Jedna Grupa puca | `broj_gresaka=1`, ostale Grupe obrađene, run `zavrsen` |
| Ponovno pokretanje | Novi run, jedan aktualni rezultat po Grupi, konzistentna povijest |

## Implementation

- Add `backfill_run` and `backfill_run_grupa` tables with index in `app/storage/db.py`.
- Add scope, run and outcome repository helpers in `app/storage/repo.py`.
- Add `app/services/backfill_service.py` with `get_backfill_preview`, `pokreni_backfill`, `get_backfill_izvjestaj` and `list_backfill_izvjestaji`; reuse existing calculation and trace writers.
- Add `/backfill`, `/backfill/pregled`, `/backfill/pokreni` and `/backfill/{run_id}` routes in `app/web/routes/__init__.py`.
- Add `app/web/templates/backfill.html` and a navigation link in `index.html`.
- Verify all eight acceptance criteria with `tests/test_story_4_1.py`.

## Acceptance Criteria

- Given the user opens backfill and selects 2026 and the sold-group scope, then the preview shows 534 sold groups, 129 unsold groups out of scope and 4 existing old values to migrate, and nothing is changed before confirmation.
- Given the user selects one Nadmetanje and starts the run, then only sold groups of that Nadmetanje are processed and all other groups remain unchanged.
- Given the user confirms the start, then a `backfill_run` with status `u_toku`, scope parameters and start time is created and groups are processed one by one in separate transactions.
- Given a group finishes, then its current value record and item breakdown are saved and already processed groups are not recalculated.
- Given the 4 old per-row values, then they are migrated into the new model and recalculated through the same calculation, remain read-only and are not counted twice.
- Given an unsold group, then it is not processed or changed and its exclusion is stated in the report.
- Given the run finishes, then the report shows processed count, `izracunato`/`rucno`/`nije_izracunato`, reasons, total amount, duration and error count, tied to the concrete `backfill_run`.
- Given one group fails, then other groups stay processed and the error is visible in the report without stopping the run.

## Verification

- `python -m pytest tests/test_story_4_1.py -q` — 9 passed
- `python -m pytest tests/ -q` — 139 passed
