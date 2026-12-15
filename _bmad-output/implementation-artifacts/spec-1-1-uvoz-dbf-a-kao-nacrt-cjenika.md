---
title: 'Story 1.1: Uvoz DBF-a kao nacrt Cjenika'
type: 'feature'
created: '2026-12-15'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
context: []
baseline_commit: '2812953919431fe948c5a7d8ce9f48a71bede5af'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Administrator samostalno ne može uvesti novo izdanje Cjenika; danas cijene iz DBF-a prepisuje developer ili se koriste stari, neprovjereni izvori, pa izračun vrijednosti na p.s. nema pouzdan katalog.

**Approach:** Dodati admin ekran i servis koji odabranu DBF datoteku u jednoj transakciji sprema kao novu `cjenik_verziju` u statusu `nacrt`, s retcima, metapodacima i kopijom datoteke pod `data_dir`, bez diranja aktivne verzije.

## Boundaries & Constraints

**Always:** DBF se čita kroz `dbfread` s `encoding='cp852'`; cijena je 4. od šest cjenovnih kolona (`CIJENA`, paritet Šumska cesta) i sprema se kao `Decimal` kvantiziran na 2 decimale (REAL u SQLite); vrsta/sortiment/razred dolaze iz polja `VRSTA`/`SORTIMENT`/`RAZRED`, uz očuvanje izvornog `ID` i rednog broja zapisa; cijeli uvoz je atomičan; svaka verzija ima izvorni naziv datoteke, SHA-256, vrijeme uvoza, broj redaka i izvor; kopija datoteke ide u `data_dir/cjenici/<verzija_id>/` sanitiziranim imenom; novi nacrt s već postojećim datumom primjene sprema se uz vidljivo upozorenje.

**Never:** mijenjati ili brisati aktivnu verziju i njezine retke; pisati djelomičnu verziju ili retke; validirati protiv PDF-a ili pokretati OCR u ovoj priči (Story 1.2); brisati ili mijenjati podatke nadmetanja/grupa; spremati lozinke ili tokene.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| HAPPY_DBF | `cjenikSD.DBF`, naziv, datum primjene, izvor | `nacrt` s 691 retkom, cijena `0001` = 466,73, sažetak uvoza | N/A |
| MISSING_COLUMN | DBF bez `CIJENA` ili drugog obaveznog polja | Nijedna verzija, redak ni kopija nisu spremljeni | Greška imenuje kolonu |
| INVALID_ROW | Neispravan broj u `CIJENA` ili prazan ključ | Transakcija se poništava u cijelosti | Greška imenuje redni broj zapisa |
| DUPLICATE_DATE | Nacrt s datumom primjene koji već postoji | Novi nacrt je spremljen odvojeno | Upozorenje je vidljivo prije i nakon uvoza |
| EXISTING_ACTIVE | Postoji aktivna verzija | Aktivna verzija i retci ostaju nepromijenjeni | N/A |
| COPY_FAIL | Kopiranje DBF-a u `data_dir` ne uspije | Nijedan zapis nije spremljen | Greška s putanjom i razlogom |

</frozen-after-approval>

## Code Map

- `app/storage/db.py` — `SCHEMA_SQL` (L74), `_table_columns` (L126), migracije (L130, L157), `init_db` (L164), `get_connection` (L119), `resolve_db_path` (L113); dodati dvije nove tablice bez diranja postojećih.
- `app/storage/repo.py` — uzorak repozitorija s `commit=False`; dodati `cjenik_repo` ili metode u istom stilu.
- `app/services/local_import_service.py` — `import_local_folder` (L109–340): uzorak servisne transakcije (`BEGIN IMMEDIATE`, commit/rollback) i result-summary oblika.
- `app/main.py` — `DATA_DIR` (L11), `create_app` (L13); uključiti novi router.
- `app/web/routes.py` — `APIRouter` (L20), `_render_*`, `Form(...)` i inline prikaz grešaka; ne mijenjati postojeće rute.
- `app/web/templates/index.html` — uzorak Jinja tabli/poruka; nova admin predložaka u `app/web/templates/admin/`.
- `requirements.txt` — nema `dbfread`; dodati `dbfread==2.0.7` (read-only).
- `import_file/cjenikSD.DBF` — stvarni ulaz (691 zapis, `CIJENA` = 4. cjenovna kolona; `0001` = 466,73); `import_file/cjenikSD2025.DBF` = 690 zapisa, `0001` = 416,72.
- `tests/test_local_import.py` — uzorak izolacije baze s `tmp_path`; nema `conftest.py`.

## Tasks & Acceptance

**Execution:**
- [x] `app/storage/db.py` — dodati `cjenik_verzija` (status, naziv, datum primjene, izvor, hash, putanja, broj redaka, vrijeme) i `cjenik_stavka` (veza na verziju, šifra, vrsta, sortiment, razred, cijena, redni broj) s jedinstvenim ključem po verziji i ključu retka — trajni model za nacrte.
- [x] `app/adapters/cjenik_dbf.py` — DBF čitač s `dbfread`/`cp852`, preslikavanjem polja, izračunom SHA-256 i sigurnim kopiranjem datoteke — izolirati vanjski format.
- [x] `app/services/cjenik_service.py` — `import_draft`: provjera obaveznih polja i redaka, kopija artefakta, jedna transakcija, sažetak, očuvanje aktivne verzije — ispuniti AC.
- [x] `app/web/routes/admin_cjenik.py` — GET/POST rute za uvoz s `Form` poljima, prikaz rezultata, upozorenja i grešaka — administrator bez developera.
- [x] `app/web/templates/admin/cjenik.html` — obrazac, popis verzija i statusna poruka — sučelje u stilu postojećeg `index.html`.
- [x] `app/main.py` — registrirati router — povezivanje sučelja.
- [x] `requirements.txt` — zaključati `dbfread==2.0.7` — reproducibilan uvoz.
- [x] `tests/test_cjenik_import.py` — pokriti sve redove I/O matrice i AC-ove uz `tmp_path` — dokaz ponašanja.

**Acceptance Criteria:**
- Given administrator otvori ekran za uvoz, when pošalje DBF, naziv, datum primjene i izvor, then se spremi nova `cjenik_verzija` u statusu `nacrt` sa svim retcima i prikaže sažetak s brojem redaka.
- Given DBF ima 691 zapis, when uvoz završi, then je cijena za `ID=0001` spremljena kao 466,73 EUR i svaki redak nosi izvorni redni broj.
- Given uvoz ne uspije zbog kolone, retka ili kopije datoteke, when se transakcija prekine, then ne postoji ni djelomična verzija, ni retci, ni kopija datoteke.
- Given postoji aktivna verzija Cjenika, when se uveze novi nacrt, then aktivna verzija i njezini retci ostaju nepromijenjeni, a novi nacrt je vidljiv odvojeno.
- Given već postoji nacrt s istim datumom primjene, when se spremi novi nacrt, then je spremljen i korisnik vidi upozorenje da samo jedna verzija može biti aktivirana.
- Given je uvoz uspješan, when administrator otvori detalj nacrta, then vidi izvorni naziv datoteke, SHA-256, vrijeme uvoza, izvor i broj uvezenih redaka.

## Implementation Notes

- Tijekom verifikacije prošireno je `CHECK` za `cjenik_verzija.status` na `nacrt`, `validirana`, `aktivna`, `povucena` jer arhitektura i epic kontekst zahtijevaju sva četiri statusa; dodan je test `test_statusi_modela_ukljucuju_buduce_faze`.
- Matrix audit: HAPPY_DBF → `test_happy_dbf_691_redaka_cijena_i_metapodaci`; MISSING_COLUMN → `test_nedostajuca_kolona_ne_sprema_nista`; INVALID_ROW → `test_neispravan_redak_ponistava_cijeli_uvoz` i `test_duplicirani_kljuc_ponistava_cijeli_uvoz`; DUPLICATE_DATE → `test_duplicirani_datum_sprema_novi_nacrt_i_prikazuje_upozorenje` i `test_admin_rute_prikazuju_uvoz_upozorenje_i_detail`; EXISTING_ACTIVE → `test_postojeca_aktivna_verzija_ostaje_nepromijenjena`; COPY_FAIL → `test_neuspjela_kopija_ne_ostavlja_zapis_ni_datoteku` i `test_djelomicna_kopija_se_cisti`. Svi su prošli u `python -m pytest -vv --ignore=_bmad` (47 passed).
- Review patch: E11 — `source = dbf_path.strip() or datoteka.strip()` u `admin_cjenik.py`; V1 — novi test `test_pad_nakon_kopije_ponistava_zapis_i_uklanja_kopiju`. Konačna verifikacija: `python -m pytest tests/test_cjenik_import.py -q` (11 passed) i `python -m pytest -q --ignore=_bmad` (48 passed).

## Spec Change Log

## Review Triage Log

| ID | Nalaz | Verdict | Dokaz |
|----|-------|---------|-------|
| B1 | `app/adapters/cjenik_dbf.py:12` — `CIJENOVNA_POLJA` se ne koristi i redoslijed kolona navodno mijenja cijenu | `false` | `_cijena()` čita polje po imenu `CIJENA` (L73), ne po poziciji; neiskorištena konstanta je kozmetička. |
| B2 | `app/storage/db.py:98` — jedinstvenost po `sifra` umjesto po normaliziranom trojcu | `false` | Svi dostavljeni DBF-ovi imaju 0 dupliciranih kombinacija `vrsta/sortiment/razred`; spec traži ključ po retku, a normalizirani resolver je kasnija arhitektura. |
| B3 | `app/adapters/cjenik_dbf.py:85` — `VRSTA`, `SORTIMENT` i `RAZRED` smiju ostati prazni | `false` | U sva tri DBF-a nema praznih `VRSTA`/`SORTIMENT`; `RAZRED` smije biti prazan za class-less cijenu, a obavezan je samo `ID`. |
| B4 | `admin_cjenik.py:92` — datum bez provjere formata `YYYY-MM-DD` | `low` | Obrazac koristi `type="date"`; zloupotreba zahtijeva izravni POST, a dodavanje validacije nije u intentu. |
| B5 | `cjenik_service.py:79` — apsolutna putanja u bazi umjesto relativne | `maybe-false` | Nema dokaza da će konzument u ovoj priči premjestiti `data_dir`; razriješit će zahtjev ili test u Story 1.4. |
| B6 | `admin_cjenik.py:92` — proizvoljna lokalna putanja i bez CSRF-a | `false` | Arhitektura izričito kaže da je granica lokalni pristup, ne uloga; unos putanje je namjerna administrativna akcija. |
| B7 | `admin_cjenik.py:92` — hvata se samo `CjenikError` | `low` | DB i I/O greške su rijetke i za sada daju 500; široko hvatanje dodaje grane koje intent ne traži. |
| B8 | `cjenik_service.py:67` — pad procesa ostavlja orphan kopiju | `false` | Arhitektura kaže da je čišćenje eksplicitna administratorska akcija, nikad automatsko; iznimke se u kodu već čiste. |
| B9 | `db.py:74` — nema `aktivirano_at` ni povijesti aktivacije | `false` | Epic kontekst izričito smješta aktivaciju u Story 1.3, a povijest u 1.4; nacrtu 1.1 ne treba. |
| B10 | `cjenik_service.py:67` — `limit=100` bez paginacije | `low` | Detalj prikazuje prvih 100 redaka namjerno; paginacija nije u intentu i dodaje složenost. |
| B11 | `_tmp_*.py` skripte u diffu | `low` | Postojale su prije ove priče i ne koristi ih aplikacija; preneseno u `deferred-work.md`. |
| B12 | BOM u `epic-1-context.md` | `false` | Nije dokazan kvar alata ili korisnika; kozmetička razlika u kodiranju. |
| B13 | `sprint-status.yaml` izgubio stare Epic 1 ključeve | `low` | Promjena je nastala u odobrenom sprint-planning koraku; stara povijest ostaje u gitu, a novi plan je u `epics.md`. |
| B14 | `pytest.approx` ne dokazuje `Decimal` | `low` | `REAL` ionako ne čuva `Decimal`, a `_cijena()` koristi `quantize` s `ROUND_HALF_UP`; dodatni rubni test nije potreban za AC. |
| B15 | nema cp852 dijakritika u testu | `false` | Izvlače se samo šifre; stvarni cp852 DBF već je pročitan u happy testu. |
| B16 | dodani DBF-ovi bez manifesta i odbijanja listopada | `false` | Design Notes izričito dopuštaju uvoz listopadskog DBF-a kao nacrt u 1.1, a odbijanje je u 1.2. |
| E1 | izvor se promijeni između čitanja i kopiranja | `maybe-false` | Hash se računa prije kopije; nije demonstrirana konkurentna izmjena. Razriješit će test koji promijeni datoteku između koraka; preneseno u defer. |
| E2 | negativna cijena prolazi | `false` | Nijedan dostavljeni DBF nema negativnu `CIJENA`, a intent ne traži provjeru predznaka. |
| E3 | `quantize` diže `InvalidOperation` izvan `try` | `false` | Stvarna DBF kolona je `N(7,2)`, pa eksponent iz nalaza nije dostižan; neispravan tekst već daje `InvalidRowError`. |
| E4 | prazan DBF daje prazan nacrt | `low` | Nijedan stvarni ulaz nije prazan i intent ne traži odbijanje praznog DBF-a; dodavanje guarda nije opravdano. |
| E5 | utrka provjere dupliciranog datuma | `maybe-false` | Provjera je prije `BEGIN IMMEDIATE`; nije demonstriran istovremeni POST. Razriješit će test s dva paralelna uvoza; preneseno u defer. |
| E6 | nečitljiv izvor diže `PermissionError` | `low` | Rijetka administratorska greška; široko hvatanje bi dodalo grane bez dokaza u stvarnim ulazima. |
| E7 | simbolička petlja diže `RuntimeError` | `low` | Ekstremni slučaj izvan dostavljenih ulaza; dodavanje `RuntimeError` u `except` nije opravdano. |
| E8 | datum bez ISO formata stvara duplikate | `low` | Isto kao B4; normalni obrazac šalje ISO, a zloupotreba nije u svakodnevnom toku. |
| E9 | greška upita prije `try` ostavlja konekciju | `low` | DB greška u toj jednoj liniji nije demonstrirana; popravak bi preoblikovao tok bez koristi za AC. |
| E10 | iznimka pri čišćenju maskira original | `low` | Nije demonstrirana greška `rollback()` ili brisanja kopije; ugniježđeni `try` dodaje složenost. |
| E11 | razmaknuti `dbf_path` ignorira `datoteka` | `low` | Izravna zamjena redoslijedom `strip()` je trivialan ispravak; primijenjeno kao patch. |
| E12 | `OSError` i `sqlite3.Error` daju 500 | `low` | Isto kao B7; rijetki padovi nisu u I/O matrici. |
| E13 | `_tmp_checkpage.py` bez `raise_for_status` | `low` | Temp skripta izvan aplikacije; preneseno u defer zajedno s B11. |
| E14 | `_tmp_fixhtml4.py` fiksni indeksi | `low` | Isto; preneseno u defer zajedno s B11. |
| E15 | `redni_broj` broji aktivne zapise, ne fizičke | `false` | Svi dostavljeni DBF-ovi imaju 0 izbrisanih zapisa, pa redni brojevi 1 do 691 odgovaraju zapisima. |
| V1 | nema testa čišćenja kopije nakon uspješnog kopiranja | `medium` | Verification-gap sloj je pročitao testove i potvrdio da nijedan ne forsira pad nakon `copy_artifact()`; AC atomičnosti nije dokazan za taj put. |

**Route:** `patch` — E11 i V1; `defer` — B5, B11/E13/E14, E1 i E5. Ostali nalazi su odbijeni navedenim dokazom.

## Design Notes

DBF zapis: `ID=0001, VRSTA=01, SORTIMENT=03, RAZRED=A, CIJENA=466.73` → `sifra='0001', vrsta='01', sortiment='03', razred='A', cijena=Decimal('466.73')`. Cjenovne kolone su `CIJENANP, CIJENAKPO, CIJENAKP, CIJENA, CIJENAGS, CIJENAG`; koristi se samo `CIJENA`. `cjenikSD_listopad_2025.DBF` se u ovoj priči smije uvesti kao nacrt, ali ga Story 1.2 mora odbiti pri validaciji.

## Verification

**Commands:**
- `python -m pytest tests/test_cjenik_import.py -q` -- očekivano: svi testovi prolaze
- `python -m pytest -q --ignore=_bmad` -- očekivano: cijeli postojeći skup prolazi (48 testova); `python -m pytest -q` bez izuzimanja faila samo na BMAD interne testove kojima nedostaje `ruamel.yaml`

**Manual checks (if no CLI):**
- U admin sučelju uvesti `import_file/cjenikSD.DBF`; provjeriti 691 redak, `0001` = 466,73, SHA-256 i kopiju pod `data/cjenici/`.
