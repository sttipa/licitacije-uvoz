---
title: 'Story 5.2: Filteri i agregacije'
type: 'feature'
created: '2026-12-19'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/planning-artifacts/epics-cjenik-vrijednost-na-ps-2026-12-14/epics.md'
story_key: '5-2-filteri-i-agregacije'
---

## Intent

Omogućiti filtriranje nadzorne ploče po zajedničkim dimenzijama i statusu izračuna, uz usklađene KPI-jeve, pivote i tablicu.

## Boundaries & Constraints

- Filteri su godina, nadmetanje, mjesto prodaje/JLS, šumarija, RB grupe, vrsta drva, KDS, kupac, status izračuna i razlog.
- Dashboard KPI-jevi, statusi, razlozi, pivoti i detaljna tablica koriste isti filtrirani skup prodanih Grupa iz `get_dashboard_data`.
- Read model ne spaja stavke Paketa te ne umnožava iznose.
- Filteri ostaju u URL-u, a akcije na dashboardu ih sačuvaju pri povratku na prikaz.
- Status `nije_izracunato` uključuje Grupe bez uporabljivog rezultata; njihov iznos ostaje prazan.
- Za `rucno` prikazuju se ručni iznos, razlog i poveznica na razradu Grupe.
- Neprodane Grupe prate kompatibilne dimenzije; filtri koji postoje samo za prodane Grupe ne prikazuju neprodane kao rezultat.
- Prazan skup prikazuje prazno stanje i nulte agregate, bez podataka izvan filtra.

## I/O & Edge-Case Matrix

| Scenario | Expected behavior |
|----------|-------------------|
| Aktivni filtri po više dimenzija | KPI-jevi, pivoti i tablica sadrže samo zajednički presjek |
| Status `nije_izracunato` | Prikazuju se samo neobrađene Grupe, s praznim iznosom, razlogom i statusom |
| Status `rucno` | Prikazuju se ručni iznosi i razlog korekcije |
| Filter ne pronalazi Grupe | Prazno stanje i nulti zbrojevi |
| Osvježavanje ili dijeljenje URL-a | Parametri filtera ostaju sačuvani |
| Uvoz/izračun iz filtriranog prikaza | Povratak zadržava aktivne filtere |

## Implementation

- `app/services/local_import_service.py`: zajedničko filtriranje redaka prije agregacije i dostupne vrijednosti filtera.
- `app/storage/repo.py`: učitavanje cjenika i ručnih iznosa bez spajanja stavki Paketa.
- `app/web/routes/__init__.py`: query filteri, URL očuvanje i read model dashboarda.
- `app/web/templates/index.html`: filter forma, status/razlog u detaljnoj tablici i poveznica na razradu Grupe.
- `tests/test_story_5_2_5_3.py`: kombinirani filteri, usklađenost agregata i prazni rezultati.

## Acceptance Criteria

- Given korisnik odabere dimenzije ili status/razlog, when se dashboard prikaže, then KPI-jevi, pivoti i tablica koriste isti filtrirani skup.
- Given korisnik filtrira po `nije_izracunato`, when se prikaže detaljna tablica, then iznos je prazan, a razlog i status su vidljivi.
- Given korisnik filtrira po `rucno`, when se prikaže detaljna tablica, then ručni iznos i razlog su vidljivi te postoji poveznica na razradu Grupe.
- Given filtri isključe sve prodane Grupe, when se dashboard prikaže, then vidi se prazno stanje i nema podataka izvan filtera.
- Given filtri su aktivni, when se stranica osvježi ili podijeli, then isti parametri i skup podataka ostaju u URL-u.

## Verification

- `python -m pytest -q tests/test_story_5_1.py tests/test_story_5_2_5_3.py` — 5 passed
- `python -m pytest -q --ignore=_bmad` — 167 passed
- `python -m compileall -q app tests` — clean
- `git diff --check` — clean
