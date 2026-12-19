---
title: 'Story 5.3: Excel izvoz s metapodacima izračuna'
type: 'feature'
created: '2026-12-19'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/planning-artifacts/epics-cjenik-vrijednost-na-ps-2026-12-14/epics.md'
story_key: '5-3-excel-izvoz-s-metapodacima-izračuna'
---

## Intent

Izvesti iste filtrirane Grupe i agregate s dashboarda u Excel, uključujući metapodatke potrebne za tumačenje izračuna.

## Boundaries & Constraints

- Izvoz poziva isti filtrirani read model kao dashboard i sadrži listove `Sažetak` i `Grupe`.
- Sažetak sadrži vrijeme izvoza, godinu, aktivne filtere, pokrivenost, broj neobrađenih Grupa i agregate.
- Redak Grupe sadrži identifikaciju, prodajne iznose, status, razlog, razradu razloga, iznos na p.s., plaćeno više gdje postoji te verziju i datum primjene cjenika gdje postoje.
- Neobrađene Grupe imaju status i razlog, ali prazan iznos i ne ulaze u financijske zbrojeve.
- OIB nije među izvezenim poljima.
- Tekst koji može biti protumačen kao Excel formula izvozi se kao tekst.

## I/O & Edge-Case Matrix

| Scenario | Expected behavior |
|----------|-------------------|
| Izvoz s aktivnim filterima | Iste Grupe i zbrojevi kao filtrirani dashboard |
| Ručno obrađena Grupa | Status `rucno`, ručni iznos i razlog korekcije |
| Neobrađena Grupa | Status/razlog su prisutni, a vrijednost i plaćeno više su prazni |
| Grupa ima vezu na cjenik | Izvoze se identifikator, naziv i datum primjene verzije |
| Tekst počinje znakom formule | Vrijednost se sprema kao običan tekst |
| Kupac ima OIB | OIB se ne pojavljuje ni u jednom listu |

## Implementation

- `app/storage/repo.py`: verzija cjenika i ručni iznos dostupni u read modelu.
- `app/services/dashboard_export_service.py`: workbook sa sažetkom i filtriranim redovima, sigurnim tekstualnim ćelijama i bez OIB-a.
- `app/web/routes/__init__.py`: `/dashboard/izvoz.xlsx` koristi iste query filtere.
- `app/web/templates/index.html`: poveznica za izvoz uz aktivnu filtraciju.
- `tests/test_story_5_2_5_3.py`: podudarnost skupa, iznosa, statusa, verzije cjenika, izostavljanje OIB-a i formula injection zaštita.

## Acceptance Criteria

- Given korisnik ima aktivne filtere, when preuzme Excel, then izvoz sadrži iste Grupe i agregate kao dashboard.
- Given izvoz sadrži obrađene Grupe, when se otvori, then ručni status/razlog i iznos te „Plaćeno više” postoje gdje su primjenjivi.
- Given Grupa nije obrađena, when se izveze, then iznos je prazan i Grupa ne utječe na financijske agregate.
- Given postoji verzija cjenika, when se izveze izračun, then njezin identifikator, naziv i datum primjene su dostupni.
- Given postoje podaci kupca, when se otvori workbook, then OIB nije izvezen.
- Given tekstualna vrijednost počinje znakom formule, when se otvori workbook, then ćelija je tekst, a ne formula.

## Verification

- `python -m pytest -q tests/test_story_5_1.py tests/test_story_5_2_5_3.py` — 5 passed
- `python -m pytest -q --ignore=_bmad` — 167 passed
- `python -m compileall -q app tests` — clean
- `git diff --check` — clean
