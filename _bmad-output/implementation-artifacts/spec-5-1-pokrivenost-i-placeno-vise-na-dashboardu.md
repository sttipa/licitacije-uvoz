---
title: 'Story 5.1: Pokrivenost i Plaćeno više na dashboardu'
type: 'feature'
created: '2026-12-19'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/implementation-artifacts/epic-4-context.md'
story_key: '5-1-pokrivenost-i-plaćeno-više-na-dashboardu'
---

## Intent

Prikazati pokrivenost izračuna i financijske zbrojeve tako da operater jasno razlikuje obrađene Grupe od prodanih Grupa koje još nemaju uporabljiv iznos.

## Boundaries & Constraints

- Obrađene su Grupe sa statusom `izracunato` ili `rucno` i uporabljivim iznosom.
- Pokrivenost prikazuje obrađene / sve prodane Grupe i postotak; neobrađene Grupe ostaju u nazivniku i broje se kao izostavljene.
- Vrijednost na p.s. zbraja samo obrađene Grupe, uključujući ručne iznose. Svaka izračunata Grupa ulazi jednom; upit ne spaja stavke Paketa.
- Plaćeno više zbraja razliku Izlicitirano − Vrijednost na p.s. samo za obrađene Grupe s poznatim Izlicitiranim iznosom. Neobrađene Grupe i iznosi bez podatka o plaćanju nisu pretpostavljeni kao nula.
- Postojeći pivot koji koristi stare ručne vrijednosti ostaje odvojen i jasno označen; ne zamjenjuje novu obrađenu Vrijednost na p.s. u KPI-jima.
- Izlicitirano na dashboardu i u popisu neobrađenih Grupa ostaje vidljivo, ali ne ulazi u Vrijednost na p.s. ni Plaćeno više dok Grupa nije obrađena.
- Klik na broj izostavljenih otvara popis filtriranih Grupa s razlogom i poveznicom na ekran za pregled/rješavanje Grupe.
- Za prazan opseg prikazuje se 0 / 0, bez postotka izračunatog dijeljenjem s nulom, i jasno prazno stanje.

## I/O & Edge-Case Matrix

| Scenario | Expected behavior |
|----------|-------------------|
| Izračunate i ručno obrađene Grupe | Broje se u pokrivenosti i njihov iznos ulazi jednom u Vrijednost na p.s. |
| Grupa nema rezultat ili nema uporabljiv iznos | Ostaje u nazivniku, broji se kao izostavljena i ne ulazi u financijske zbrojeve |
| Neobrađena Grupa ima Izlicitirano | Iznos ostaje vidljiv u Izlicitirano, ali ne ulazi u Plaćeno više |
| Obrađena Grupa nema Izlicitirano | Ulazi u pokrivenost i Vrijednost na p.s.; ne ulazi u Plaćeno više |
| Nema prodanih Grupa | Pokrivenost 0 / 0, postotak nije prikazan, vidi se prazno stanje |
| Klik na broj izostavljenih | Otvara se popis samo neobrađenih Grupa s razlogom i poveznicom za rješavanje |

## Implementation

- `app/services/dashboard_service.py`: zajednička provjera obrađenosti, pokrivenost, iznos na p.s. i Plaćeno više po obrađenim Grupama.
- `app/services/local_import_service.py`: opcionalno filtriranje samo neobrađenih Grupa uz KPI-jeve iz istog skupa.
- `app/web/routes/__init__.py`: query filter `neizracunate=1` za popis Grupa.
- `app/web/templates/index.html`: KPI-jevi s postotkom, izostavljenima, praznim stanjem i filtriranim popisom razloga/radnji.
- `tests/test_story_5_1.py`: agregacije, obrada nedostajućih vrijednosti, prazan dashboard i navigacija do Grupe.

## Acceptance Criteria

- Given korisnik otvori dashboard, when postoje prodane Grupe, then vidi obrađene / ukupno prodane Grupe i postotak, a obrađenima se broje samo `izracunato` i `rucno` s uporabljivim iznosom.
- Given postoje neizračunate Grupe, when dashboard prikazuje pokrivenost, then one su u nazivniku i broju izostavljenih, njihov Izlicitirano ostaje vidljiv, a ne ulazi u Vrijednost na p.s.
- Given postoje obrađene Grupe, when dashboard računa Vrijednost na p.s., then svaka ulazi jednom bez zbrajanja po stavkama Paketa, a ručne Grupe ulaze svojim ručnim iznosom.
- Given postoje obrađene Grupe s podatkom o Izlicitiranom iznosu, when dashboard računa Plaćeno više, then uključuje samo te obrađene Grupe i jasno navodi da neobrađene nisu uključene.
- Given nema prodanih Grupa, when korisnik otvori dashboard, then vidi pokrivenost 0 / 0 i prazno stanje bez dijeljenja s nulom.
- Given postoje neizračunate Grupe, when korisnik klikne njihov broj, then otvara se filtrirani popis s razlogom i poveznicom za otvaranje Grupe.

## Verification

- `python -m pytest -q tests/test_story_5_1.py` — 3 passed
- `python -m pytest -q --ignore=_bmad` — 165 passed
- `python -m compileall -q app tests` — clean
- `git diff --check` — clean
