# Epic 1 Context: Pouzdan uvoz i evidencija nadmetanja

<!-- Compiled from planning artifacts. Edit freely. Regenerate with compile-epic-context if planning docs change. -->

## Goal

Omogućiti operateru UŠP Ogulin da pouzdano uveze javna nadmetanja Hrvatskih šuma (portal ili lokalne PDF datoteke), uz automatsko parsiranje samo Ogulin podataka, spremanje izvornog PDF-a, dnevnik uvoza i odvojen prikaz prodanih (pobjednik) i neprodanih grupa. Točnost parsiranja je prioritet broj 1: krivi redovi su neprihvatljivi, a greške moraju biti vidljive bez tihog djelomičnog uvoza.

## Stories

- Story 1.1: Temelj aplikacije, SQLite baza i dnevnik uvoza
- Story 1.2: Parser objave i zapisnika za UŠP Ogulin s fixture testovima
- Story 1.3: Uvoz iz lokalnih datoteka, spremanje PDF-ova i neprodano odvojeno
- Story 1.4: Provjera portala i uvoz novog nadmetanja

## Requirements & Constraints

- Obuhvat samo UŠP Ogulin; drugi UŠP-ovi se ignoriraju. Ako nadmetanje nema Ogulin sekciju, dnevnik bilježi `nema_ogulin_podataka`.
- Dnevnik uvoza po nadmetanju: identifikator, godina, datum provjere, status (`uvezeno|nema_ogulin_podataka|greska|preskoceno`), lokalna putanja PDF-ova, napomena. Već uvezeno ne uvoziti ponovno bez izričite potvrde.
- Uvoz s portala (`https://nadmetanja.hrsume.hr/`) i iz lokalnih PDF-ova (povijesni backfill). Preuzeti/izvorni PDF-ovi spremaju se lokalno.
- Prodana grupa: sprema se samo pobjednička ponuda (najveći % iznad početne). Tie-break: prvi red u zapisniku (ranije predana ponuda).
- Ključ grupe: (`godina`, `broj_nadmetanja`, `rb_grupa`, `sumarija`). Idempotentan ponovni uvoz: eksplicitna potvrda; u transakciji zamjenjuje parser-izvedene zapise tog nadmetanja, ne dira druge nadmetanja.
- Neprodano = grupa nema ponude; prikaz odvojeno (tab "Neprodano"), ne u glavnom prodanom popisu.
- Polja prodane grupe: broj/godina/datum nadmetanja, RB, šumarija, mjesto prodaje, stovarište/GJ/odjel/odsjek, vrsta drva, KDS, količina m3/t, početna EUR, početna EUR/m3, % iznad početne, izlicitirano EUR, izlicitirano EUR/m3, kupac, OIB kupca. Početna EUR/m3 = početna/količina (količina>0).
- Ponuditelji: jedinstvena baza (ključ OIB/ekvivalent), naziv+OIB.
- Ručna polja (franko ukupno, napomena) ne smiju se izgubiti pri ponovnom uvozu (relevantno za Story 1.3/2.1; model mora to podržati).
- NFR: točnost parsiranja #1; uvoz <2 min; vidljivi neuspjesi bez djelomičnog spremanja krivih podataka; lokalni single-user; kasnija ugradivost u `pracenje-dispozicija`.

## Technical Decisions

- Stack: Python 3.12 + FastAPI + Jinja2 (SSR) + SQLite (lokalni file) + openpyxl + httpx. Lokalno verificirano: fastapi 0.115.6, uvicorn 0.34.0, jinja2 3.1.5, openpyxl 3.1.5, pypdf 5.3.0, pdfplumber 0.11.10, httpx 0.28.1.
- Modularni monolit: `web/` (FastAPI rute+Jinja2, tanak) -> `services/` (import/analytics/export) -> `parser/` (pure, bez DB/UI/HTTP) + `storage/` (SQLite repo + pdf store). `domain/` za modele/ključeve/status bez I/O.
- Parser je jedini izvor interpretacije PDF-a; vraća normalizirane zapise + upozorenja. Samo `services/import_service` piše u DB.
- PDF pohrana: `data_dir/pdfs/<godina>/<broj_nadmetanja>/` (izvorno ime). `data_dir` konfigurabilan.
- Statusi ograničeni na dopušteni skup. HR normalizacija brojeva/datuma/postotaka (`1.234,56`, `10%`).
- Integracijski šav: domena ne ovisi o FastAPI/Jinja2; bez importa iz `pracenje-dispozicija`.

## UX & Interaction Patterns

- Dashboard godine (zadana tekuća) s indikatorom novih neobrađenih nadmetanja i ulazom za uvoz.
- Odvojeni tab/pogled "Neprodano" za grupe bez ponude.
- Dnevnik uvoza vidljiv (status, datum, PDF putanja/napomena). Greške parsiranja prikazane jasno korisniku.
- OIB kupca zadano skriven u tablici (detalj/postavka kasnije).

## Cross-Story Dependencies

- Story 1.1 uspostavlja skeleton, DB/storage konvencije i dnevnik; Story 1.2 gradi parser s fixtureima (ne ovisi o webu); Story 1.3 spaja lokalni uvoz+spremanje+UI prikaz prodano/neprodano; Story 1.4 dodaje portal fetch na postojeći import servis.
- Fixturei obavezni: `2026-42` (objava+zapisnik, Ogulin sekcija, ponude/pobjednik) i `2026-29` (neprodano/nema ponude).
