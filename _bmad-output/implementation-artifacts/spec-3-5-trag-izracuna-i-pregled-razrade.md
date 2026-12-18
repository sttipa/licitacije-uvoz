---
title: 'Story 3.5: Trag izracuna i pregled razrade'
type: 'feature'
created: '2026-12-18'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/implementation-artifacts/epic-3-context.md'
story_key: '3-5-trag-izracuna-i-pregled-razrade'
---

## Intent

Omoguciti provjeru kako je iznos Grupe dobiven i pregled prethodnih izracuna/preracuna. Svaki spremljeni rezultat mora imati pripadajuci nepromjenjivi snapshot događaja kako bi se mogla pratiti promjena iznosa, statusa, razloga i razrade.

## Boundaries & Constraints

- Aktualni izracun i pripadajuci događaj spremaju se u istoj SQLite transakciji.
- Događaji su append-only kroz aplikacijski tok; svaki biljezi izvor, vrijeme i snapshot rezultata/stavki.
- Prvi rezultat je `izracun`, svaki sljedeci pokušaj `preracun`; neocekivana iznimka biljezi `greska` i dalje se propagira pozivatelju.
- Postojeci izracuni pri migraciji dobivaju jedan pocetni `migracija` događaj; ponovna inicijalizacija ne duplicira taj događaj.
- Pregled je read-only i pokazuje izvorni redak Paketa, cjenik i datum primjene, odabranu cjenovnu stavku, kolicinu, cijenu, formulu, rezultat te povijest događaja.
- Ne mijenjati izracunsku logiku, Cjenik, Paket niti pravila rucnog odabira iz Storyja 3.4.

## I/O & Edge-Case Matrix

| Scenario | Expected behavior |
|----------|-------------------|
| Prvi uspjesan ili blokiran izracun | Spremiti `izracun` snapshot zajedno s aktualnim rezultatom |
| Ponovni izracun | Sacuvati novi `preracun` snapshot i prethodni status/iznos |
| Neocekivana iznimka tijekom izracuna | Spremiti `greska` događaj, zatim ponovno podici iznimku |
| Stari zapis bez događaja | Pri migraciji napraviti jedan pocetni snapshot |
| Izracunata stavka | Prikazati cijeli lanac do cjenovne stavke i izraz `kolicina × cijena = iznos` |
| Nerijesena stavka | Prikazati status/uzrok i mogucnost odluke iz Storyja 3.4 |

## Implementation

- Add `izracun_dogadaj` with JSON snapshots and per-group ordered reads.
- Persist calculation and recalculation events in the same transaction as result and breakdown updates.
- Backfill pre-existing results exactly once during DB initialization.
- Enrich the package/group detail view with source line, price-list version/date, selected price row, formula and event history.
- Verify event order, rollback/error logging, one-time migration and rendered detail view.

## Acceptance Criteria

- Given a group calculation, when the result is committed, then its event snapshot is committed in the same transaction.
- Given repeated calculations, then the current result stays unique and every attempt remains visible in chronological history.
- Given an older database with results but no events, initialization records a single migration snapshot per group.
- Given a calculated package group, the user can inspect source, cjenik version/date, selected price row, formula and amount without editing source data.
- Errors remain visible to the caller and create a `greska` event when the group is known.

## Verification

- `python -m pytest tests/test_izracun.py -q` — 39 passed
- `python -m pytest tests/test_storage.py tests/test_portal_import.py tests/test_portal_parse.py -q` — 12 passed
- `python -m pytest -q --ignore=_bmad` — 106 passed
