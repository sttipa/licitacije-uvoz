---
title: 'Story 4.2: Prekid, nastavak i ponovno pokretanje bez duplikata'
type: 'feature'
created: '2026-12-19'
status: 'review'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/implementation-artifacts/epic-4-context.md'
story_key: '4-2-prekid-nastavak-i-ponovno-pokretanje-bez-duplikata'
---

## Intent

Omogućiti operateru UŠP Ogulin da sigurno prekine dugi backfill, nastavi ga iz istog opsega bez ponovne obrade već dovršenih Grupa i ponovi samo neuspjele Grupe — uz konzistentnu povijest i bez dupliciranih vrijednosti.

## Boundaries & Constraints

- Prekid se bilježi u `backfill_run.prekid_zatrazen` i `prekid_razlog`; tekuća Grupa se uvijek dovršava u svojoj transakciji prije nego što se petlja zaustavi. Status runa tada postaje `prekinut`.
- `backfill_run_grupa` s `UNIQUE (run_id, grupa_id)` izvor je istine o tome što je u runu obrađeno. Nastavak preskače svaku Grupu koja već ima red, uključujući one s greškom (za njih postoji zaseban ponovni pokušaj).
- Runovi ostavljeni u statusu `u_toku` (neočekivano zatvaranje aplikacije) automatski se pri ponovnom otvaranju backfilla označavaju kao `prekinut` s razlogom `neočekivano_zatvaranje`.
- Novi run istog opsega smije dodati nove događaje, ali ne smije duplicirati `izracun_rezultat` (`UNIQUE (grupa_id)`); aktualni zapis i povijest događaja ostaju povezani s konkretnim runom.
- Ručni iznos se nikad ne prepisuje; Grupa se u izvještaju broji kao `rucno`.
- Ponovni pokušaj zamjenjuje red neuspjele Grupe u istom runu i ne dira uspješne Grupe. Ako run nije imao sve Grupe obrađene, ostaje `prekinut` dok se ne pozove nastavak.
- Sve akcije promjene (`pokreni`, `nastavi`, `ponovi`) zahtijevaju izričitu potvrdu.

## I/O & Edge-Case Matrix

| Scenario | Expected behavior |
|----------|-------------------|
| Prekid tijekom `u_toku` | Tekuća Grupa se commitira, status `prekinut`, već obrađene Grupe ostaju, nema djelomičnih zapisa |
| Nastavak prekinutog runa | Samo Grupe bez reda u `backfill_run_grupa`; one s redom se ne diraju |
| Neočekivano zatvaranje | Run se pri ponovnom otvaranju prikazuje kao `prekinut` / `neočekivano_zatvaranje`; nastavak ne duplicira committane Grupe |
| Novi run istog opsega | Jedan aktualni `izracun_rezultat` po Grupi, novi događaj s novim `run_id` |
| Grupa sa statusom `rucno` | Iznos ostaje ručni, broji se kao `rucno`, automatski iznos ostaje u tragu |
| Ponovni pokušaj greške | Samo neuspjele Grupe; uspješne zadržavaju isti rezultat i broj događaja |
| Ponovni pokušaj na prekinutom runu | Run ostaje `prekinut` ako preostale Grupe još nisu obrađene |
| Bez potvrde | `ValueError` u servisu, odnosno jasna poruka u UI; nema promjena |

## Implementation

- `app/storage/db.py`: dodani stupci `prekid_zatrazen`, `prekid_razlog` u `backfill_run` i migracija za postojeće baze.
- `app/storage/repo.py`: prošireni `insert_backfill_run` / `update_backfill_run`, dodan `update_backfill_run_grupa`.
- `app/services/backfill_service.py`: izdvojena `_obradi_grupu` s jedinstvenom transakcijom i opcijom zamjene, dodane `zaustavi_backfill`, `nastavi_backfill`, `ponovi_greske`, `oznaci_nedovrsene_runove`, `_oznaci_nedovrsene`, `_zavrsi_run`; izvještaj nosi `moze_nastaviti` i `moze_ponoviti`.
- `app/web/routes/__init__.py`: rute `/backfill/{run_id}/zaustavi`, `/nastavi`, `/ponovi`.
- `app/web/templates/backfill.html`: gumbe za prekid, nastavak i ponovni pokušaj (po runu i po neuspjeloj Grupi) te prikaz razloga prekida.
- `tests/test_story_4_2.py`: 10 testova za svih šest AC-ova.

## Acceptance Criteria

- Given backfill je u statusu `u_toku`, when korisnik zatraži prekid, then sustav dovrši tekuću Grupu, postavi run u `prekinut` i sačuva već obrađene Grupe, a nijedna Grupa ne ostaje djelomično zapisana.
- Given run je `prekinut`, when korisnik pokrene nastavak, then obrađuje samo preostale Grupe iz istog opsega i ne obrađuje ponovno već uspješno završene.
- Given aplikacija se neočekivano zatvori tijekom obrade, when korisnik ponovno otvori backfill, then run je vidljiv kao prekinut ili nedovršen, a nastavak ne stvara duple zapise za committane Grupe.
- Given Grupa je završena u prethodnom runu, when se pokrene novi run istog opsega, then nema duplikata `izracun_rezultat`, a aktualni zapis i povijest događaja ostaju konzistentni.
- Given Grupa ima status `rucno`, when backfill je obrađuje, then ručni iznos nije prepisan i Grupa se broji kao `rucno`.
- Given Grupa je prethodno pala zbog greške, when korisnik odabere ponovni pokušaj, then se obrađuje samo ona bez utjecaja na uspješne Grupe, a rezultat ulazi u novo stanje izvještaja.

## Verification

- `python -m pytest tests/test_story_4_2.py -q` — 10 passed
- `python -m pytest tests/ -q` — 149 passed
- `python -m compileall -q app tests` — clean
- `git diff --check` — clean
