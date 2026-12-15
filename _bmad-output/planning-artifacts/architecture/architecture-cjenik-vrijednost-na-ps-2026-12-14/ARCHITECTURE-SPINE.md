---
name: 'Cjenik — automatska vrijednost na p.s.'
type: architecture-spine
purpose: build-substrate
altitude: feature
paradigm: 'Modularni monolit, slojevito: web -> services -> domain/parser/adapters/storage'
scope: 'Inkrement nad postojećim alatom UŠP Ogulin: administratorski uvoz i verzioniranje Cjenika, preuzimanje Paketa, uparivanje Paket↔Grupa, izračun grupne Vrijednosti na p.s. iz Rekapitulacije, status/trag, ručni override, pokrivenost i agregacije.'
status: draft
created: '2026-12-14'
updated: '2026-12-14'
binds: [FR-20, FR-21, FR-22, FR-23, FR-24, FR-25, FR-26, FR-27, FR-28, FR-29, FR-30, FR-31, FR-32, FR-33]
sources:
  - '_bmad-output/planning-artifacts/prds/prd-cjenik-vrijednost-na-ps-2026-12-13/prd.md'
  - '_bmad-output/planning-artifacts/architecture/architecture-bmad-2026-12-09/ARCHITECTURE-SPINE.md'
companions: []
---

# Architecture Spine — Cjenik / Vrijednost na p.s.

## Design Paradigm

Inkrement proširuje postojeći modularni monolit, ne uvodi novi servis ni drugi proces. Postojeći slojevi ostaju: `web` je tanak FastAPI/Jinja2 sloj, `services` orkestriraju, `parser` je čist i jedini interpretira PDF, `storage` je jedini vlasnik SQLite sheme i upisa.

Novi dio je **valuation potdomena** s jasnim granicama:

- `domain/valuation` je čist: statusi, razlozi, novac/zaokruživanje, `PriceResolver`, scoring uparivanja i eksplicitne alias tablice. Nema DB, mreže ni UI.
- `parser/recap_parser` je jedini parser Rekapitulacije; vraća normalizirane retke i upozorenja, ne cijene i ne piše u bazu.
- `adapters` izoliraju vanjski svijet: DBF čitač, PDF/OCR validator Cjenika, portal `prodaja.hrsume.hr`, lokalna mapa Paketa.
- `services` spajaju parser/adapters/domain/storage: `cjenik_service`, `paket_service`, `valuation_service`, `backfill_service`, `valuation_query`.
- `storage` dobiva nove tablice i repo funkcije; agregacije čitaju grupnu tablicu, ne per-row legacy stupac.

Ključna granica: **Cjenik se validira pri uvozu, a cijena se resolva po retku Rekapitulacije pri izračunu.** Uvoz Cjenika ne zna za Grupe; izračun ne mijenja Cjenik. Paket i Rekapitulacija su odvojeni artefakti; njihov spoj je eksplicitna, potvrđena veza.

```mermaid
flowchart TD
    WEB[Web UI\nFastAPI + Jinja2] --> AS[Cjenik service\nadmin import/activate]
    WEB --> VS[Valuation services\ncalculate/backfill/query]
    AS --> CI[Cjenik importer]
    CI --> DBF[DBF adapter]
    CI --> PDF[PDF/OCR control adapter]
    AS --> CR[Cjenik repo]
    VS --> PR[PriceResolver\npure domain]
    PR --> CR
    VS --> RP[Recap parser\ntext first, OCR fallback]
    VS --> PM[Paket matcher\npure scoring]
    PM --> PKR[Paket repo]
    VS --> VR[Valuation repo\nstate + JSON events]
    VS --> PA[Portal adapter\nprodaja.hrsume.hr]
    VS --> LF[Local folder adapter]
    PA --> FILES[(data_dir/paketi)]
    LF --> FILES
    CR --> DB[(SQLite)]
    PKR --> DB
    VR --> DB
```

## Inherited Invariants

Matični AD-1..AD-7 iz `architecture-bmad-2026-12-09` ostaju binding. Child ih ne prepisuje; pojašnjava primjenu:

| ID | Naslijeđeno pravilo | Primjena u ovom inkrementu |
| --- | --- | --- |
| AD-1 | Parser je jedini izvor interpretacije PDF-a. | `parser/recap_parser` jedini čita Rekapitulaciju. PDF Cjenika čita `adapters/cjenik_pdf` samo za validaciju kontrolnih uzoraka; ne piše u bazu i ne računa vrijednost. |
| AD-2 | Točnost > automatika; neuspjeh je vidljiv. | Svaki nepouzdan redak blokira automatski ukupni iznos Grupe; Grupa dobiva `nije_izracunato` i razlog. Skupna obrada se nastavlja. |
| AD-3 | Kanonski ključ Grupe i idempotentan uvoz. | Sve nove tablice koriste `(godina, broj_nadmetanja, rb_grupa, sumarija)`. Ponovni izračun je idempotentan po tom ključu. |
| AD-4 | Vrijednost ima provenijenciju; ručni override je vlasništvo korisnika. | Grupni iznos je jedan red u `grupe_vrijednost` s provenijencijom, statusom i tragom. Ručni override se ne prepisuje tiho; `franko_eur_m3` i `placeno_vise` se izvode pri čitanju. |
| AD-5 | Jedan pobjednik po prodanoj Grupi. | Vrijednost se veže samo na prodanu Grupu s točno jednim pobjednikom; neprodane Grupe se ne obrađuju. |
| AD-6 | Ogulin-only i godišnji kontekst. | Backfill obuhvaća samo prodane Grupe 2026.; svi upiti imaju `godina` filter; neprodane i druge godine se ne diraju. |
| AD-7 | Integracijski šav za `pracenje-dispozicija`. | Novi domain/parser/storage ne ovise o FastAPI/Jinja2 objektima; `data_dir` je konfigurabilan; admin i valuation rute su montažni routeri. |

## Invariants & Rules

### AD-8 — Cjenik je verzionirani, validirani katalog; aktivna verzija je immutable

- **Binds:** FR-20, FR-21
- **Prevents:** uređivanje aktivnih cijena “u mjestu”; dvije aktivne verzije za isti datum; tihi fallback na stariji Cjenik; aktivaciju DBF-a koji ne odgovara službenom PDF-u.
- **Rule:** Cjenik se sprema kao `cjenik_verzija` (`nacrt` → `validirana` → `aktivna` → `povucena`) i pripadajuće `cjenik_stavka`. Uvoz je transakcijski: DBF se čita adapterom, a fiksni kontrolni uzorci uspoređuju se sa službenim PDF-om. Ako uzorci ne odgovaraju, verzija ostaje `nacrt` s greškom i ne može se aktivirati. Aktivna verzija se ne mijenja; novo izdanje je nova verzija. Za isti `datum_primjene` dopuštena je najviše jedna `aktivna` verzija. Cijena se čita isključivo iz aktivne verzije s najnovijim `datum_primjene <= datum_otvaranja`; ako takve nema, nema fallbacka. U v1 Cjenik uvozi samo Administrator kroz odvojeni admin ekran; nema auth, pa je granica lokalni pristup, ne uloga u bazi. Službeni PDF se sprema uz verziju za reviziju.
- **Posebno:** paritet je **Šumska cesta**; cijena je 4. od 6 cjenovnih kolona DBF-a. `cjenikSD_listopad_2025.DBF` je poznato pogrešno označena datoteka i mora pasti validaciju ili biti eksplicitno blokirana.

### AD-9 — Cijena se resolva deterministički po retku, bez nagađanja

- **Binds:** FR-24, FR-26
- **Prevents:** cijena “po vrsti Grupe” kod Grupa s više vrsta; tihi odabir između naziva i šifre; globalno pamćenje vrste; automatsko prihvaćanje GLUHAĆA.
- **Rule:** `PriceResolver` prima normalizirani redak (vrsta, sortiment, razred, količina) i aktivnu `cjenik_verzija`. Redoslijed je: točan `(vrsta, sortiment, razred)`; jedinstveni class-less redak za sortiment; eksplicitni alias iz kodom verzionirane tablice; inače `nerijeseno`. Trupci zahtijevaju razred; Ostali sortimenti koriste jedinstvenu cijenu sortimenta. Ako postoji više kandidata ili konflikt naziv/šifra, rezultat je `konflikt` i korisnik bira; odabir vrijedi za taj redak/Grupu, ne globalno. GLUHAĆ se može ponuditi kao kandidat `Javor ostali – ACER sp. (07)` samo uz potvrdu. Alias tablica je eksplicitna i testirana; nema učenja ni fuzzy automatskog mapiranja. Rezultat je `PriceResolution` (`status`, `cjenik_stavka_id`, `cijena_eur_m3`, `nacin`, `napomena`) i nikad ne vraća “približnu” cijenu.
- **Class-less pravilo:** class-less cijena je dopuštena samo ako je jedini redak za taj sortiment; ako postoji i razredna i class-less cijena, ili više class-less redaka, rezultat je `konflikt`.

### AD-10 — Paket i Grupa se spajaju samo potvrđenom, jednom vezom

- **Binds:** FR-22, FR-23
- **Prevents:** automatski izračun na temelju sličnog naziva; dvostruko korištenje istog Paketa/Grupe; gubitak potvrde pri ponovnom preuzimanju; spremanje portala lozinke.
- **Rule:** `PortalProdajaClient` i `LocalPaketAdapter` dijele isti interface. Porta login koristi korisničke podatke samo u memoriji; lozinka se ne sprema na disk ni u log. ZIP se sprema pod `data_dir/paketi/...` uz SHA-256. Jedan ZIP = jedan `paket`; `paket_stavka` je razrada. Matcher predlaže par po ukupnoj količini i normaliziranom nazivu; jedinstven pogodak je `predlozeno`, ali se izračun ne pokreće bez korisničke potvrde. Više kandidata, ista količina ili nesklad količine daju `konflikt`; korisnik bira, a nesklad se bilježi u trag. Potvrđena veza je jedinstvena obostrano: jedan `paket_id` i jedan `grupa_kljuc` mogu imati najviše jednu `potvrdjeno` vezu. Grupa bez potvrde je `nije_izracunato` s razlogom `nema_para`; Paket bez potvrde ostaje vidljiv kao neiskorišten. Ponovno preuzimanje je samo izričita akcija; postojeći ZIP se reusea.

### AD-11 — Datum otvaranja je ulaz u odabir Cjenika i mora se dohvatiti prije izračuna

- **Binds:** FR-21
- **Prevents:** odabir Cjenika “po godini” ili “po rednom broju”; računanje sa starijim Cjenikom jer datum nije poznat; tihu promjenu Cjenika nakon promjene datuma.
- **Rule:** `PortalProdajaClient` dohvaća Datum otvaranja iz arhive portala i `paket_service`/`cjenik_service` ga sprema uz Nadmetanje u `datum_nadmetanja` (ISO datum). Odabir je deterministički: aktivna `cjenik_verzija` s najvećim `datum_primjene <= datum_nadmetanja`. Ako datum nedostaje, Grupe dobivaju `nema_datuma_nadmetanja`; ako Cjenik ne postoji, `nema_cjenika_za_datum`. Promjena datuma ne mijenja povijesne izračune sama od sebe; zahtijeva izričit preračun i bilježi event. Ako portal ne vrati datum, izračun za to Nadmetanje je blokiran, ne “pogađa” se.

### AD-12 — Vrijednost je grupni agregat s razradom; trag je append-only

- **Binds:** FR-24, FR-25, FR-27, FR-28
- **Prevents:** dvostruko zbrajanje Grupa s više stavki; gubitak starog iznosa pri preračunu; ručni override koji nestaje; razrada koja postane drugi izvor istine.
- **Rule:** `grupe_vrijednost` ima jedan red po kanonskom ključu Grupe. Nosivi stupac je `franko_sumska_cesta_ukupno` (grupni iznos u EUR), uz `provenijencija` (`izracunato`/`rucno`), `status`, `razlog`, `cjenik_verzija_id`, `paket_id`, `razlog_rucne_korekcije`, `os_korisnik`, `azurirano_u`. `grupe_vrijednost_stavke` je read-only razrada: redak Rekapitulacije, količina, cijena, iznos retka, `cjenik_stavka_id`, način resolvanja. Redak se zaokružuje na 2 decimale, grupni iznos je zbroj zaokruženih redaka. Ručna korekcija mijenja samo grupni iznos; stavke ostaju zadnja izračunata razrada. Svaki izračun, preračun, ručna korekcija, migracija, promjena para i promjena Cjenika piše append-only JSON event u `grupe_vrijednost_dogadaji` (`payload_json`), u istoj transakciji kao trenutno stanje; eventi se ne ažuriraju ni brišu. Postojeće 4 per-row vrijednosti migriraju se kao `migracija` event i zatim se preračunavaju; legacy per-row stupac `grupe_prodane.franko_sumska_cesta_ukupno` postaje read-only migracijski ulaz i više se ne piše. `franko_eur_m3` i `placeno_vise` izvode se pri čitanju; ne spremaju se kao izvor istine. Negativno `placeno_vise` je dopušteno i ne blokira izračun. Ako preračun odstupa od ručnog iznosa, bez izbora korisnika ne mijenja se ništa.

### AD-13 — Backfill je eksplicitna, prekidiva i ponovljiva operacija

- **Binds:** FR-29, FR-30
- **Prevents:** automatsko pokretanje tijekom uvoza; prekid cijelog posla zbog jedne Grupe; ponovno računanje već gotovih Grupa; skrivene razlike prema Excelu.
- **Rule:** Izračun je zasebna korisnička akcija. Skupni obuhvat je isključivo prodane Grupe 2026. (trenutačno 534); 129 neprodanih se ne dira. Prije izračuna radi se preflight: datumi, aktivni Cjenici, Paketi, potvrđeni parovi. `backfill_run` bilježi parametre, brojeve po statusu, trajanje i ukupni iznos. Obrada ide Grupa-po-Grupa u zasebnoj transakciji (trenutno stanje + event); greška jedne Grupe ne poništava ostale. Ponovni run preskače `izracunato`/`rucno` osim uz izričit `--recalculate`; ručni override se i tada štiti dijalogom. Run je prekidiv i nastavlja se bez ponovne obrade dovršenih Grupa. Na kraju se uspoređuje ukupni iznos s Excel baselineom ~2.386.629,87 EUR; razlike se klasificiraju kao objašnjive/neobjašnjive, ali Excel nikad ne prepisuje izračun.

### AD-14 — Dashboard, filteri i Excel koriste isti read model

- **Binds:** FR-31, FR-32, FR-33
- **Prevents:** dashboard i Excel računaju različito; neizračunate Grupe se tretiraju kao nula; grupni iznos se zbraja po stavci; filter mijenja status.
- **Rule:** `valuation_query` je jedini read model za Pokrivenost, Vrijednost na p.s. i Plaćeno više. Spaja `grupe_prodane` i `grupe_vrijednost` po kanonskom ključu, agregira samo `izracunato`/`rucno`, i to **jednom po Grupi**. Neizračunate Grupe se izostavljaju iz zbroja, ali se broje u pokrivenosti i prikazuje se njihov ukupni Izlicitirano. Filteri (nadmetanje, šumarija, vrsta, sortiment/KDS, kupac, godina, status) samo čitaju; ne mijenjaju status ni ručne vrijednosti. Excel izvoz koristi isti model i dodaje metapodatke: Cjenik/verziju, Status, Razlog, napomenu ručne korekcije; poštuje sakrivanje OIB-a.

### AD-15 — Artefakti su unutar `data_dir`, s hashom i bez tajni

- **Binds:** FR-20, FR-22
- **Prevents:** putanje izvan `data_dir`, path traversal iz ZIP-a, prepisivanje izvornika, lozinke/Tokeni u bazi ili logu, nekontrolirano čišćenje.
- **Rule:** Svi uvezeni artefakti (DBF, PDF Cjenika, ZIP Paketa, izvučeni PDF Rekapitulacije) spremaju se isključivo pod konfiguriranim `data_dir` s relativnom putanjom u bazi. Imena se sanitiziraju; ZIP se ekstraktira samo u vlastiti potpisani direktorij i provjerava da putanja ostaje unutar njega. Svaki artefakt dobiva SHA-256; ponovni uvoz istog hasha je no-op ili izričita zamjena. Porta lozinka i session tokeni su samo u memoriji i ne logiraju se. Brisanje/čišćenje je eksplicitna administratorska akcija, nikad automatsko.

## Consistency Conventions

| Concern | Convention |
| --- | --- |
| Naming | Nove tablice/kolone: snake_case hrvatski domenski nazivi. Nove tablice: `cjenik_verzija`, `cjenik_stavka`, `paket`, `paket_stavka`, `paket_grupa_veza`, `grupe_vrijednost`, `grupe_vrijednost_stavke`, `grupe_vrijednost_dogadaji`, `backfill_run`. Python moduli snake_case. |
| Group key | Kanonski ključ je isti kao u matičnom AD-3: `(godina, broj_nadmetanja, rb_grupa, sumarija)`. Interni `id` je dozvoljen, ali se ne koristi kao vanjski identitet. |
| Cjenik key | `cjenik_stavka` je jedinstven po `(cjenik_verzija_id, vrsta_norm, sortiment_norm, razred_norm)`; `razred_norm` može biti prazan za class-less cijenu. Čuva se i izvorni naziv/šifra. |
| Money | Izračun isključivo `Decimal`; `ROUND_HALF_UP` na 2 decimale po retku; grupni iznos je zbroj zaokruženih redaka. U SQLite se novac sprema kao REAL EUR nakon kvantizacije; nikad se ne računa floatom. Količina je m³, cijena EUR/m³. |
| Derived values | `franko_eur_m3 = franko_sumska_cesta_ukupno / kolicina_m3` (guard za 0); `placeno_vise = izlicitirano_ukupno_eur - franko_sumska_cesta_ukupno`. Ne spremaju se kao izvor istine. Negativno `placeno_vise` je dopušteno. |
| Statusi (DB) | `izracunato`, `rucno`, `nije_izracunato`. UI prikazuje „Izračunato“, „Ručno“, „Nije izračunato“. |
| Razlozi (DB) | `nema_paketa`, `nema_para`, `nema_cijene`, `nema_cjenika_za_datum`, `nema_datuma_nadmetanja`, `nerijesen_konflikt`, `nerijesena_vrsta`, `greska`. UI ima hrvatske labele; kodovi su stabilni. |
| Cjenik statusi | `nacrt`, `validirana`, `aktivna`, `povucena`. Samo `aktivna` ulazi u izračun. |
| Pair statusi | `predlozeno`, `potvrdjeno`, `konflikt`, `odbijeno`. Samo `potvrdjeno` ulazi u izračun. |
| Datumi | Poslovni datumi ISO `YYYY-MM-DD`; timestampovi `YYYY-MM-DD HH:MM:SS`; svi prikazi po potrebi HR format. |
| Trace JSON | Stabilni ključevi: `event_id`, `tip`, `grupa_kljuc`, `vrijeme`, `os_korisnik`, `izvor`, `cjenik_verzija_id`, `paket_id`, `stari_iznos`, `novi_iznos`, `razlog`, `detalji`. `tip` je jedno od `izracun`, `preracun`, `rucna_korekcija`, `migracija`, `paket_povezan`, `cjenik_promijenjen`, `greska`. |
| File storage | `data_dir/cjenici/<verzija_id>/`, `data_dir/paketi/<godina>/<broj_nadmetanja>/<paket_id>/`; u bazi relativna putanja + SHA-256. Originalno ime se čuva kao metadata, ne kao putanja. |
| Greške | Strukturirano `{code, message, grupa_kljuc?, redak?}`. Nema tihog `except: pass`; svaka greška Grupe ide u status/event i u izvještaj backfilla. |
| Auth | Nema auth u v1; admin i valuation rute su lokalne. Porta lozinka se ne sprema. [ASSUMPTION: lokalni single-user deployment.] |
| Testovi | Fixture testovi za Cjenik (oba PDF-a/DBF-a), Rekapitulaciju, Paket match, ručni override, agregacije i Excel regresiju. Kontrolni uzorci Cjenika su fiksni i testirani. |

## Stack

| Name | Version |
| --- | --- |
| Python | 3.12.x (lokalno verificirano: 3.12.10) |
| FastAPI | 0.115.x (lokalno: 0.115.6) |
| Uvicorn | 0.34.x (lokalno: 0.34.0) |
| Jinja2 | 3.1.x (lokalno: 3.1.5) |
| SQLite | 3.x (stdlib `sqlite3`) |
| httpx | 0.28.1 (lokalno) |
| pypdf / pdfplumber | 5.3.0 / 0.11.10 (lokalno; postojeći parent parseri) |
| PyMuPDF | 2.1 lokalno (latest 2.2); import `pymupdf`; render/text za Rekapitulaciju i validaciju Cjenika |
| OCR | `rapidocr` 3.10.1 + `onnxruntime` (maintained, Python 3.12); adapter mapira `result.boxes`/`result.txts`; legacy `rapidocr_onnxruntime==1.4.4` samo kao fallback ako integracijski fixture ne prođe [ASSUMPTION: instalirati i potvrditi adapter prije implementacije] |
| DBF | `dbfread` 2.0.7 (abandoned, pinned, read-only; wrapper + fixture testovi) |
| openpyxl | 3.1.5 (lokalno) |
| pytest | 8.3.4 (lokalno) |

**Napomena o OCR-u:** `rapidocr_onnxruntime` je unmaintained i deklarira Python `<3.13`; lokalno je 1.4.4 i postojeći `lic_cjenik.py` ga koristi. Novi kod koristi maintained `rapidocr` 3.10.1 s tankim adapterom; ako se API ili točnost ne poklope na fiksnim uzorcima, privremeno se pina legacy 1.4.4. Odluka se potvrđuje testom, ne pretpostavkom.

## Structural Seed

```text
licitacije-uvoz/
  app/
    domain/
      valuation/          # statusi, razlozi, money, PriceResolver, matcher scoring, aliasi
    parser/
      recap_parser.py     # jedini parser Rekapitulacije; text-first, OCR fallback
    adapters/
      cjenik_dbf.py       # DBF -> normalizirani cjenik retci
      cjenik_pdf.py       # PDF tekst/OCR za kontrolne uzorke
      portal_prodaja.py   # login, datum otvaranja, lista, ZIP download
      paket_folder.py     # lokalna mapa fallback
    services/
      cjenik_service.py   # import, validacija, aktivacija, odabir po datumu
      paket_service.py    # download, ekstrakcija, predlaganje/potvrda para
      valuation_service.py# izracun Grupe, konflikt, rucna korekcija
      backfill_service.py # skupni run, resume, Excel regresija
      valuation_query.py  # jedini read model za dashboard/filtere/izvoz
    storage/
      cjenik_repo.py
      paket_repo.py
      valuation_repo.py   # state + append-only JSON events
      migrations/
    web/
      routes/admin_cjenik.py
      routes/valuation.py
      templates/admin/cjenik_*.html
      templates/valuation/*.html
  tests/
    fixtures/cjenici/{listopad_2025,travanj_2026}/
    fixtures/recap/
    fixtures/paketi/
    domain/
    parser/
    services/
    storage/
  data/
    cjenici/
    paketi/
```

Postojeći `app/parser/parse_auction.py`, `app/services/local_import_service.py`, `app/services/dashboard_service.py`, `app/storage/db.py` i `app/web/*` ostaju; novi moduli se dodaju, a dashboard/export se preusmjeravaju na `valuation_query`. Nema prepisivanja parent domena.

## Capability -> Architecture Map

| Capability / Area | Lives in | Governed by |
| --- | --- | --- |
| Administratorski uvoz i verzioniranje Cjenika (FR-20) | `services/cjenik_service` + `adapters/cjenik_dbf`/`cjenik_pdf` + `storage/cjenik_repo` | AD-8, AD-15 |
| Datum otvaranja i odabir Cjenika (FR-21) | `adapters/portal_prodaja` + `services/cjenik_service` + `storage` | AD-8, AD-11 |
| Prijava i preuzimanje Paketa (FR-22) | `adapters/portal_prodaja` + `adapters/paket_folder` + `services/paket_service` | AD-10, AD-15 |
| Predlaganje i potvrda Paket↔Grupa (FR-23) | `domain/valuation` matcher + `services/paket_service` + `storage/paket_repo` | AD-10 |
| Izračun po retku Rekapitulacije (FR-24) | `parser/recap_parser` + `domain/valuation/PriceResolver` + `services/valuation_service` | AD-1, AD-9, AD-12 |
| Statusi izračuna i razlozi (FR-25) | `domain/valuation` + `services/valuation_service` | AD-2, AD-12 |
| Konflikti i neriješene vrste (FR-26) | `domain/valuation/PriceResolver` + `web` | AD-9, AD-12 |
| Trag izračuna i razrada (FR-27) | `storage/valuation_repo` + `web/valuation` | AD-12 |
| Ručna korekcija i preračun (FR-28) | `services/valuation_service` + `storage/valuation_repo` | AD-4, AD-12 |
| Skupni izračun i resume (FR-29) | `services/backfill_service` | AD-13 |
| Excel baseline regresija (FR-30) | `services/backfill_service` + `services/valuation_query` | AD-13 |
| Pokrivenost na dashboardu (FR-31) | `services/valuation_query` + `web` | AD-14 |
| Filteri i agregacije (FR-32) | `services/valuation_query` | AD-14 |
| Excel izvoz s metapodacima (FR-33) | `services/export_service` + `services/valuation_query` | AD-14 |

## Deferred

- [ASSUMPTION] Fiksni kontrolni uzorci po verziji Cjenika biraju se tek na fixturama; do tada je popis uzoraka dio implementacijskog zadatka, ne spinea.
- [ASSUMPTION] Točan DDL i indeksi novih tablica (uključujući unique constraint za potvrđeni par i aktivnu verziju) finaliziraju se u implementaciji; spine veže samo nosiva pravila.
- [ASSUMPTION] Alias tablica za GLUHAĆ i eventualne druge povijesne nazive je eksplicitna kodna tablica s testovima; nema globalnog učenja.
- [ASSUMPTION] AD-9 provisionalno rješava class-less Cjenik (jedinstveni class-less redak je dopušten, inače konflikt); PRD otvoreno pitanje 4 ostaje za potvrdu.
- [ASSUMPTION] Portal endpoint za arhivu Datuma otvaranja potvrđuje se na više Nadmetanja; do tada je to adapter s vidljivom greškom, ne fallback.
- [ASSUMPTION] Legacy per-row `grupe_prodane.franko_sumska_cesta_ukupno` čisti se/umirovljuje nakon migracije i prelaska dashboarda na `grupe_vrijednost`.
- [ASSUMPTION] „Tko“ u tragu je OS korisnik; zaseban unos imena i auth odgođeni su.
- [ASSUMPTION] Negativno Plaćeno više je dopušteno i prikazuje se bez blokiranja.
- [ASSUMPTION] Jedan Paket = jedna Grupa potvrđuje se na cijelom skupu 2026.; matcher i dalje traži potvrdu, pa je rizik ograničen.
- [ASSUMPTION] 2025-46 ostaje izvan opsega v1.
- [ASSUMPTION] Ugradnja u `pracenje-dispozicija` (mount routera, auth, zajednički deploy) odgođena je; AD-7 čuva šav.
