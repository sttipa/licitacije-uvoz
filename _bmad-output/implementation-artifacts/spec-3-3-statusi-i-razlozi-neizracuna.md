---
title: 'Story 3.3: Statusi i razlozi neizracuna'
type: 'feature'
created: '2026-12-18'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/implementation-artifacts/epic-3-context.md'
baseline_commit: '2a3deafa4ab0d25e6e0fc45d86f2cd8d2ff2b65c'
story_key: '3-3-statusi-i-razlozi-neizra?una'
---

<frozen-after-approval reason="human-owned intent - do not modify unless human renegotiates">

## Intent

**Problem:** Izracun (legacy i paket) vraca tehnicke statuse/razloge koji nisu uskladeni s ugovorom Story 3.3, pa korisnik ne vidi jedinstveni status Grupe, dopustive kodove razloga niti pokrivenost po statusu/razlogu.
**Approach:** Normalizirati izlaz i pohranu izracuna na tri grupna statusa (`izracunato`, `rucno`, `nije_izracunato`) i dopusteni skup kodova razloga, uz deterministicki primarni razlog i prikaz svih uzroka; dashboard prikazuje broj po statusu/razlogu bez laznih suma.

## Boundaries & Constraints

**Always:** Grupa ima tocno jedan status iz skupa `izracunato|rucno|nije_izracunato`; razlog koristi samo dopustene kodove `nema_paketa,nema_para,nema_cijene,nema_cjenika_za_datum,nema_datuma_nadmetanja,nerijesen_konflikt,nerijesena_vrsta,greska`; `izracunato` => razlog prazan + iznos prisutan; `rucno` => razlog/napomena obavezna + iznos prisutan; `nije_izracunato` => razlog obavezan + iznos nije dio zbroja; sve uzroke biljeziti, primarni deterministicki; idempotentnost i transakcijska zamjena ostaju; ne izmisljavati nove kodove; ne pisati nulu kao zamjenu.
**Never:** Ne uvoditi globalno ucenje/mapiranje, ne mijenjati cjenik/paket podatke, ne dirati Story 3.4/3.5/3.6 tokove osim minimalnog prikaza/status ugovora, ne dodavati auth/vanjske servise.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| HAPPY_IZRACUNATO | Stavka ima jednoznacnu cijenu | status `izracunato`, razlog prazan, iznos prisutan | N/A |
| RUCNO | rucna vrijednost zakljucana | status `rucno`, razlog/napomena prisutna, iznos prisutan, auto ne prepisuje bez potvrde | N/A |
| NIJE_IZRACUNATO | nema cjenika/paketa/cijene/konflikt/nerijesena vrsta/greska | status `nije_izracunato`, primarni kod + svi uzroci, vrijednost NULL | bez nule |
| VISE_UZROKA | vise stavaka s razlicitim uzrocima | svi uzroci spremljeni/prikazani; primarni po prioritetu | N/A |
| DASHBOARD | postoje neizracunate grupe | broj po statusu i razlogu; zbroj ukljucuje samo izracunate/rucne iznose (ne nulu za neizracunato) | N/A |

**Decisions (human-approved):**
- Primarni razlog (deterministicki prioritet): `nema_datuma_nadmetanja > nema_cjenika_za_datum > nema_paketa > nema_para > nerijesena_vrsta > nema_cijene > nerijesen_konflikt > greska`.
- Mapiranje kodova: nema potvr?ene veze paket?grupa = `nema_para`; potvr?ena veza postoji ali paket nema u?itanih stavki = `nema_paketa`; tehni?ki status `nema_stavki` se ne koristi kao grupni kod razloga.

</frozen-after-approval>

## Code Map

- `app/services/izracun_service.py` -- legacy (`izracunaj_grupu`/`izracunaj_godinu`) i paket (`izracunaj_grupu_iz_paketa`/`izracunaj_grupu_id_iz_paketa`); vraca nedopustene grupne statuse (`nema_cjenika_za_datum` kao status, `nema_stavki`) i gubi vise uzroka. Ovdje normalizirati.
- `app/storage/repo.py` -- `upsert_izracun_rezultat`, `replace_izracun_stavke`, `get_izracun_za_grupu`, `list_prodane_*` (nose `izracun_status/izracun_razlog`); dodati citanje/prikaz svih uzroka bez promjene semantike zbroja.
- `app/storage/db.py` -- shema `izracun_rezultat`/`izracun_stavka`; dodati minimalni stupac za sve uzroke (`razlozi_json`) uz sigurnu migraciju.
- `app/web/routes/__init__.py` -- `/izracun/pokreni`, `/nadmetanja/{id}/paketi/izracunaj` i dashboard context; poruke moraju reflektirati normalizirani status/primarni razlog.
- `app/web/templates/paketi_veze.html` -- prikaz statusa/primarnog razloga i detalj svih uzroka po grupi/stavkama.
- `app/web/templates/index.html` -- dashboard: broj po statusu i razlogu; zbroj bez neizracunatih.
- `app/services/dashboard_service.py` -- agregacija pokrivenosti; dodati brojace po statusu/primarnom razlogu, ne ukljucivati NULL vrijednosti kao nulu.
- `tests/test_izracun.py` -- postojece 13 testova; prosiriti za AC status/razlog ugovor i vise uzroka.

## Tasks & Acceptance

**Execution:**
- [x] `app/services/izracun_service.py` -- normalizirati grupni status/razlog kodove, primarni prioritet i sve uzroke; uskladiti legacy i paket putanju.
- [x] `app/storage/db.py` -- dodati `razlozi_json` stupac uz sigurnu migraciju.
- [x] `app/storage/repo.py` -- spremati/citati primarni razlog + sve uzroke; ne mijenjati sumiranje.
- [x] `app/services/dashboard_service.py` -- izracunati broj po statusu i razlogu.
- [x] `app/web/routes/__init__.py` -- proslijediti agregate/detalje u template.
- [x] `app/web/templates/index.html` -- prikazati pokrivenost po statusu/razlogu.
- [x] `app/web/templates/paketi_veze.html` -- prikazati primarni razlog i detalj svih uzroka/stavki.
- [x] `tests/test_izracun.py` -- dodati testove za dopustene kodove, multi-uzrok prioritet, prazno/obavezno polje razlog i dashboard agregate.

**Acceptance Criteria:**
- Given zavrsen izracun, when otvorim Grupu, then status je tocno jedan od `izracunato|rucno|nije_izracunato` i svaka neizracunata stavka ima status+razlog.
- Given status `nije_izracunato`, then razlog je dopusteni kod, iznos nije u zbroju, a grupa se broji kao neizracunata.
- Given vise uzroka, then svi su vidljivi i primarni je deterministicki.
- Given dashboard, then vidi broj po statusu i razlogu bez lazne nule.

## Implementation Notes

- Normalizirani grupni statusi na `izracunato|rucno|nije_izracunato`; dopu?teni kodovi razloga centralizirani u `app/domain/models.py` (`odaberi_primarni_razlog`).
- Legacy i paket putanja vra?aju `razlozi` (svi uzroci) + primarni `razlog`; mapiranje: nema potvr?ene veze=`nema_para`, potvr?ena veza bez stavki=`nema_paketa`, bez datuma=`nema_datuma_nadmetanja`, bez cjenika=`nema_cjenika_za_datum`.
- DB migracija: `razlozi_json` u `izracun_rezultat` (additive). Repo sprema/parsira JSON, ne mijenja sumiranje.
- Dashboard prikazuje broj po statusu i primarnom razlogu; ukupna vrijednost izra?una je `None` kad nema izra?unatih/rucnih iznosa (ne 0).
- Verifikacija: `python -m pytest tests/test_izracun.py -q` (30 passed), `python -m pytest -q --ignore=_bmad` (97 passed).

## Spec Change Log

## Review Triage Log

## Verification

**Commands:**
- `python -m pytest tests/test_izracun.py -q` -- expected: pass
- `python -m pytest -q --ignore=_bmad` -- expected: pass (note: local_import tests slow)

**Manual checks (if no CLI):**
- Pokrenuti izracun na grupi bez cjenika/paketa i potvrditi status `nije_izracunato`, dopusteni kod i detalj uzroka.
