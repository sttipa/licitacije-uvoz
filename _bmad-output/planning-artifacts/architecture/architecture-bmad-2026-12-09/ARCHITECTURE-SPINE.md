---
name: 'Nadmetanja Ogulin - prikupljanje zapisnika i analiza'
type: architecture-spine
purpose: build-substrate
altitude: feature
paradigm: 'Modularni monolit (slojevito: web -> services -> parser/storage), lokalna web aplikacija'
scope: 'Uvoz PDF objava/zapisnika HŠ (portal + lokalne datoteke), normalizacija podataka za UŠP Ogulin, SQLite baza po godini, dashboard/analize/izvoz, baza ponuditelja.'
status: draft
created: '2026-12-09'
updated: '2026-12-14'
binds: [FR-1, FR-2, FR-3, FR-4, FR-5, FR-6, FR-7, FR-8, FR-9, FR-10, FR-11, FR-12, FR-13, FR-14, FR-15, FR-16, FR-17, FR-18, FR-19]
sources:
  - '_bmad-output/planning-artifacts/prds/prd-nadmetanja-ogulin-2026-12-09/prd.md'
companions: []
---

# Architecture Spine — Nadmetanja Ogulin

## Design Paradigm

Modularni monolit, slojevita ovisnost u jednom procesu (FastAPI app). Sloj parser je čist (pure funkcije, bez DB/HTTP/UI) i jedini smije interpretirati PDF; services orkestriraju uvoz/izračune/izvoz; storage je jedini vlasnik SQLite sheme i upisa; web (FastAPI rute + Jinja2 predlošci) samo poziva servise i renderira. Ovo omogućuje lokalni v1 i kasnije ugrađivanje kao FastAPI router/modul u postojeći `pracenje-dispozicija` bez prepisivanja domene.

```mermaid
flowchart TD
    WEB[Web UI\nFastAPI routes + Jinja2] --> SVC[Services\nimport/analytics/export]
    SVC --> PARSER[Parser\nobjava/zapisnik PDF -> normalized records]
    SVC --> STORE[Storage/Repo\nSQLite + PDF files]
    SVC --> FETCH[Fetcher\nportal hrsume.hr / local folder]
    STORE --> DB[(SQLite\nlocal file)]
    STORE --> FILES[(Lokalni PDF folder)]
    FETCH --> FILES
```

## Invariants & Rules

### AD-1 — Parser je jedini izvor interpretacije PDF-a
- **Binds:** FR-2, FR-3, FR-5, FR-7, FR-8, FR-12, FR-13
- **Prevents:** dva modula različito parsiraju isti zapisnik/objavu; UI/DB “pogađaju” vrijednosti; krivi redovi bez traga.
- **Rule:** `parser/` prima putanju/bytes PDF-a i vraća normalizirane zapise + upozorenja; nema pristup DB-u, mreži ni globalnom stanju. Uvoz u bazu radi isključivo `services/import_service` nad parser izlazom. Svaka parserska promjena mora proći fixture testove (min. 2026-42, 2026-29) s očekivanim izlazom.

### AD-2 — Točnost > automatika; neuspjeh je vidljiv
- **Binds:** FR-1, FR-2, FR-3, FR-4, SM-C1
- **Prevents:** tiho pogrešan uvoz, djelomično spremljeni krivi podaci, “uspjeh” bez provjere.
- **Rule:** Ako parser ne može pouzdano identificirati nadmetanje, UŠP Ogulin sekciju, ključ grupe ili obavezno polje (RB, količina, početna, postotak/izlicitirano za prodanu grupu), uvoz tog nadmetanja završava statusom `greška` s porukom; ne sprema se parcijalni rezultat. Statusi dnevnika uvoza su samo: `uvezeno | nema_ogulin_podataka | greska | preskoceno`.

### AD-3 — Kanonski ključ grupe i idempotentan uvoz
- **Binds:** FR-4, FR-6, FR-7, FR-8, FR-11, FR-12
- **Prevents:** duplikati iste grupe, prepisivanje pogrešnog retka, kolizije između nadmetanja/godina.
- **Rule:** Kanonski ključ grupe je `(godina, broj_nadmetanja, rb_grupa, sumarija)`. Prodane i neprodane grupe spremaju se u odvojene tablice ali dijele isti ključni prostor po nadmetanju. Ponovni uvoz istog nadmetanja je eksplicitna akcija: u jednoj DB transakciji zamjenjuje parser-izvedene zapise tog nadmetanja (prodane/neprodane/ponuditelje-veze), ali ne briše ručna polja iz AD-4.

### AD-4 — Vrijednost na p.s. ima provenijenciju; ručni override je vlasništvo korisnika
- **Binds:** FR-6, FR-9, FR-17; u inkrementu Cjenika i FR-20..FR-33
- **Prevents:** gubitak ručnog unosa pri ponovnom uvozu/preračunu; automatski izračun koji tiho prepisuje ručni override; dvostruko zbrajanje Grupa s više stavki; vrijednost bez traga.
- **Rule:** `franko_sumska_cesta_ukupno` je grupni iznos s provenijencijom `izracunato` ili `rucno`, uz status i trag; `napomena` je ručno polje. Automatski izračun puni samo `izracunato`; ručni override se ne prepisuje bez izričitog dijaloga. `franko_eur_m3` i `placeno_vise` izvode se pri čitanju i ne spremaju kao izvor istine. Re-import ne smije izgubiti ručni override; grupni iznos agregira se jednom po Grupi, ne po stavci.

### AD-5 — Jedan pobjednik po prodanoj grupi
- **Binds:** FR-7, FR-8, SM-2
- **Prevents:** višestruki “pobjednici”, proizvoljan odabir kod tie-a.
- **Rule:** Grupa s ponudama daje točno 1 zapis pobjednika. Pobjednik = maksimalni `posto_iznad_pocetne`; tie razrješava redoslijed u zapisniku (prvi/najviši red = ranije predana ponuda, kako je potvrđeno). Neprodana grupa (nema ponude) ne smije imati pobjednički zapis.

### AD-6 — Ogulin-only i godišnji kontekst
- **Binds:** FR-1, FR-5, FR-11, FR-15
- **Prevents:** miješanje drugih UŠP-ova, miješanje godina, “zagađenje” nove godine starim podacima.
- **Rule:** Uvoz persisitira samo retke UŠP Ogulin. Svi upiti/UI imaju eksplicitni `godina` filter; zadana godina je tekuća. Nova godina nema prenesenih poslovnih zapisa (samo mogu postojati ponuditelji kao globalni šifarnik).

### AD-7 — Integracijski šav za `pracenje-dispozicija`
- **Binds:** ograničenje korisnika, buduća integracija
- **Prevents:** v1 rješenje koje se ne može ugraditi bez prepisivanja.
- **Rule:** Domeni (parser/services/storage) ne ovise o FastAPI/Jinja2 objektima. Web sloj je tanak router; storage koristi SQLite datoteku u konfigurabilnom `data_dir`. Nema importa iz `pracenje-dispozicija` u v1. [ASSUMPTION: ugrađivanje će biti mountanjem routera + dijeljenjem config obrasca, ne zajedničkim DB-om u v1.]

## Consistency Conventions

| Concern | Convention |
| --- | --- |
| Naming | DB tablice/kolone: snake_case hrvatski domenski nazivi (`nadmetanje`, `rb_grupa`, `sumarija`, `kolicina_m3`, `pocetna_eur_m3`, `posto_iznad_pocetne`, `izlicitirano_ukupno_eur`). Python moduli snake_case. |
| ID / ključ | Primarni poslovni ključ grupe: `(godina, broj_nadmetanja, rb_grupa, sumarija)`. Interni `id` INTEGER PK dozvoljen, ali se ne koristi kao vanjski identitet. |
| Datumi/brojevi | Datum uvoza ISO `YYYY-MM-DD HH:MM`; godina integer; novac/količina/postotak kao decimalni broj (točka u kodu, prikaz HR po potrebi). Parser normalizira HR formate (`1.234,56`, `10%`). |
| Statusi | Dnevnik uvoza: `uvezeno`, `nema_ogulin_podataka`, `greska`, `preskoceno`. Grupa: `prodano` / `neprodano_nema_ponude`. |
| PDF pohrana | Lokalno pod `data_dir/pdfs/<godina>/<broj_nadmetanja>/` s izvornim imenom; putanja se bilježi u `dokumenti`/dnevnik. |
| Greške | Parser vraća strukturirane greške; import service ih mapira u korisničku poruku i status dnevnika. Bez tihog swallow-a. |
| Auth | Nema auth u v1 (lokalni single-user). [ASSUMPTION: lokalno pokretanje.] |

## Stack

| Name | Version |
| --- | --- |
| Python | 3.12.x (lokalno verificirano: 3.12.10) |
| FastAPI | 0.115.x (lokalno: 0.115.6) [ASSUMPTION: potvrditi current stable prije implementacije] |
| Uvicorn | 0.34.x (lokalno: 0.34.0) [ASSUMPTION] |
| Jinja2 | 3.1.x (lokalno: 3.1.5) [ASSUMPTION] |
| SQLite | 3.x (stdlib `sqlite3`) |
| pypdf / pdfplumber | 5.3.0 / 0.11.10 (lokalno) [ASSUMPTION: odabrati jedan primarni parser po fixturama] |
| openpyxl | 3.1.5 (lokalno) |
| httpx | 0.28.1 (lokalno) |
| pytest | lokalno prisutan [ASSUMPTION: verzija potvrditi pri setupu] |

## Structural Seed

```text
nadmetanja-ogulin/
  app/
    web/            # FastAPI rute, Jinja2 templates, static
    services/       # import_service, analytics_service, export_service
    parser/         # objava_parser, zapisnik_parser, normalize, fixtures helpers
    storage/        # sqlite repo, migrations/init, pdf_store
    domain/         # modeli/statusi/ključevi (bez I/O)
  tests/
    fixtures/       # 2026-42, 2026-29 PDF + expected JSON
    parser/
    services/
  data/             # sqlite.db + pdfs/ (lokalno, gitignored)
  main.py
  requirements.txt
```

## Capability -> Architecture Map

| Capability / Area | Lives in | Governed by |
| --- | --- | --- |
| Provjera portala / preuzimanje PDF (FR-1,2) | `services/fetcher` + `storage/pdf_store` | AD-2, AD-6, AD-7 |
| Lokalni batch uvoz (FR-3) | `services/import_service` + `parser` | AD-1, AD-2, AD-3 |
| Dnevnik uvoza (FR-4) | `storage` + `web` | AD-2, AD-3 |
| Ogulin filter + neprodano/prodano (FR-5,11,12) | `parser` + `storage` | AD-1, AD-5, AD-6 |
| Pobjednik/tie (FR-7,8) | `parser` + `domain` | AD-1, AD-5 |
| Ručni franko/napomena (FR-9,17) | `web` + `services` + `storage` | AD-4 |
| Ponuditelji pretraga (FR-13,14) | `storage` + `web` | AD-3, AD-6 |
| Dashboard/analize/filteri (FR-15,16,17,18) | `services/analytics_service` + `web` | AD-4, AD-6 |
| Excel izvoz (FR-19) | `services/export_service` | AD-4, AD-6 |

## Deferred

- Izbor primarnog PDF parsera (pypdf vs pdfplumber) — odlučiti po fixture točnosti na 2026-42/2026-29. [ASSUMPTION]
- Točan format HŠ URL-a/listinga za “sljedeće nadmetanje” i robusnost scrapera — potvrditi na više primjera.
- Konačan redoslijed Excel stupaca prema starom SVE (bez Otprema DA/ponavljano) — uskladiti na prvom exportu.
- Embedding u `pracenje-dispozicija` (mount routera, auth, zajednički deploy) — eksplicitno odgođeno.
- Automatski raspored (petak 18:00) — v2.
- Automatski izračun franko šumske ceste iz cjenika — preuzet u inkrement `architecture-cjenik-vrijednost-na-ps-2026-12-14`.
