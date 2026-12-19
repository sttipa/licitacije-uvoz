---
title: 'Story 4.3: Excel regresijska usporedba'
type: 'feature'
created: '2026-12-19'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/implementation-artifacts/epic-4-context.md'
story_key: '4-3-excel-regresijska-usporedba'
---

## Intent

Omogućiti operateru usporedbu završenog backfill runa s Excel analizom kao regresijskom referencom, uz vidljive razlike i objašnjenja bez izmjene produkcijskih rezultata.

## Boundaries & Constraints

- Baseline se prihvaća kao `.xlsx` ili `.xlsm`, s listom `SVE` i prepoznatljivim stupcima za Nadmetanje, RB Grupe i Vrijednost na p.s.; Šumarija se koristi ako postoji.
- Baseline se pohranjuje zasebno od podataka izračuna, u datoteci imenovanoj prema SHA-256. Metapodaci se spremaju tek nakon uspješne validacije, a hash se provjerava prije upotrebe.
- Identitet Grupe u usporedbi je Nadmetanje + RB Grupe + Šumarija. Baseline bez Šumarije se koristi samo kada podudaranje nije dvosmisleno.
- Uspoređuju se samo završeni backfill runovi. Grupe sa statusima koji nemaju vrijednost, uključujući neizračunate, pogrešne i preskočene, nisu nula i prikazuju se izdvojeno.
- Baseline vrijednosti nikad se ne upisuju u rezultate izračuna. Cijeli zbroj Excela prikazuje se kao referenca; usporedni zbrojevi koriste samo zajedničke Grupe.
- Automatska odstupanja ostaju vidljiva i označena kao objašnjiva ili neobjašnjiva; ručne vrijednosti prikazuju razlog, a razrada sadrži stavke i događaje Grupe.
- Nečitljiv ili nedostajući baseline prikazuje jasnu grešku, bez uspješne prazne usporedbe.

## I/O & Edge-Case Matrix

| Scenario | Expected behavior |
|----------|-------------------|
| Valjan baseline | Datoteka se parsira, SHA-256 i metapodaci se spremaju, baseline je označen kao regresijska referenca |
| Nečitljiva datoteka ili nepotpun iznos Grupe | Učitavanje se odbija jasnom porukom; postojeća referenca ostaje nepromijenjena |
| Baseline datoteka kasnije nestane ili se promijeni | Usporedba se odbija uz poruku o ponovnom učitavanju |
| Nema baselinea ili završenog runa | Stranica prikazuje razlog; ne prikazuje lažnu razliku |
| Završeni run i baseline postoje | Prikazuju se iznosi, apsolutna i relativna razlika te broj uspoređenih Grupa |
| Grupa nije izračunata, pala je ili je preskočena | Grupa se ne tretira kao nula i prikazuje se među izostavljenima |
| Grupa postoji samo na jednoj strani | Izdvojena je kao Grupa bez baselinea ili izostavljena iz usporedbe |
| Više Grupa dijeli Nadmetanje i RB, a baseline nema Šumariju | Baseline se ne pridjeljuje dvosmislenim Grupama |
| Korisnik uključi samo razlike ili odabere klasifikaciju | Prikazane Grupe se filtriraju, ukupni KPI-jevi zadržavaju puni usporedni skup |

## Implementation

- `app/parser/baseline_parser.py`: validacija Excel lista i zaglavlja, normalizacija broja Nadmetanja i Šumarije, lokalizirani iznosi, grupiranje redaka i provjera deklariranog ukupnog iznosa.
- `app/storage/db.py` i `app/storage/repo.py`: metapodaci jedne baseline reference po godini.
- `app/services/regresija_service.py`: hash-verzionirano spremanje i provjera baselinea, usporedba samo završenog runa, sigurno uparivanje Grupa, zbrojevi, klasifikacija i izostavljene/nepodudarne Grupe.
- `app/web/routes/__init__.py`: prikaz `/regresija` i upload `/regresija/baseline`; greške učitavanja zadržavaju prednost pred greškama usporedbe.
- `app/web/templates/regresija.html` i `app/web/templates/backfill.html`: navigacija, oznaka regresijske reference, KPI-jevi, filtri i detaljna razrada.
- `tests/test_story_4_3.py`: testovi parsera, integriteta i zamjene baselinea, usporedbe, dvosmislenog uparivanja te HTTP stranica i uploada.

## Acceptance Criteria

- Given postoji završeni backfill i učitan Excel baseline, when korisnik otvori regresijsku usporedbu, then vidi iznos backfilla, baseline iznos, apsolutnu i relativnu razliku te broj uključenih Grupa.
- Given baseline predstavlja povijesnu Excel analizu, when se prikaže usporedba, then jasno je označen kao regresijska referenca, ne kao produkcijski izvor, i backfill ga ne prepisuje.
- Given postoje razlike po Grupama, when korisnik pregleda detalj, then vidi iznose, status izračuna, klasifikaciju, objašnjenje i može filtrirati samo Grupe s razlikom.
- Given Grupa nije izračunata ili nema uporabljiv iznos, when se računa usporedba, then nije tretirana kao nula i prikazana je odvojeno.
- Given baseline nedostaje ili nije čitljiv, when korisnik otvori ili učita usporedbu, then dobiva jasnu grešku, bez lažne razlike ili praznog uspjeha.
- Given usporedba je prikazana, when korisnik pregleda odstupanje, then ono ostaje vidljivo i objašnjivo kroz status ili razradu; sustav ga ne prihvaća automatski niti skriva.

## Verification

- `python -m pytest -q tests/test_story_4_3.py` — 13 passed
- `python -m pytest -q --ignore=_bmad` — 162 passed
- `git diff --check` — clean
