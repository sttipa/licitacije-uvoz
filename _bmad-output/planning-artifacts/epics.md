---
status: final
stepsCompleted: ["step-01-validate-prerequisites","step-02-design-epics","step-03-create-stories","step-04-final-validation"]
inputDocuments:
  - "_bmad-output/planning-artifacts/prds/prd-nadmetanja-ogulin-2026-12-09/prd.md"
  - "_bmad-output/planning-artifacts/architecture/architecture-bmad-2026-12-09/ARCHITECTURE-SPINE.md"
---

# BMAD - Epic Breakdown

## Overview

This document provides the complete epic and story breakdown for BMAD (Nadmetanja Ogulin), decomposing the requirements from the PRD and Architecture requirements into implementable stories. UX design dokument nije priložen.

## Requirements Inventory

### Functional Requirements

FR-1: Sustav pri pokretanju može provjeriti portal nadmetanja (nadmetanja.hrsume.hr) i prikazati Nadmetanja koja nisu evidentirana u Dnevniku uvoza.
FR-2: Korisnik može odabrati Nadmetanje i pokrenuti uvoz s portala; sustav preuzima relevantne PDF dokumente (min. Zapisnik, po potrebi Objava), sprema ih lokalno i kreira/ažurira zapise Grupe i Dnevnik uvoza.
FR-3: Korisnik može odabrati lokalnu mapu/datoteke Objava i Zapisnik PDF-ova za povijesni uvoz; sustav prepoznaje broj/godinu Nadmetanja i prikazuje broj uspješnih/preskočenih/neuspjelih.
FR-4: Sustav vodi Dnevnik uvoza po Nadmetanju (identifikator, godina, datum provjere, status: uvezeno/nema_ogulin_podataka/greska/preskoceno, lokalna putanja PDF-ova, napomena); već uvezeno se ne uvozi ponovno bez izričite akcije.
FR-5: Uvoz uzima samo podatke za UŠP Ogulin; ako Nadmetanje nema Ogulin sekciju, Dnevnik bilježi "nema Ogulin podataka".
FR-6: Korisnik može ponovno pokrenuti uvoz za postojeće Nadmetanje uz potvrdu prije zamjene; ponovni uvoz ne briše podatke drugih Nadmetanja.
FR-7: Za Grupu s ponudama sustav sprema jednu Pobjedničku ponudu (najveći postotak iznad Početne cijene); tie razrješava prvi red u Zapisniku (ranije predana ponuda).
FR-8: Sustav sprema/prikazuje polja prodane Grupe: Nadmetanje (broj/godina/datum), RB grupe, šumarija, mjesto prodaje, stovarište/GJ/odjel/odsjek, vrsta drva, KDS, količina (m3/t), početna vrijednost EUR, početna EUR/m3, % iznad početne, izlicitirana vrijednost EUR, izlicitirano EUR/m3, naziv kupca, OIB kupca. Ključ: (broj nadmetanja + RB grupe + šumarija). Početna EUR/m3 = početna/količina.
FR-9: Korisnik može po Grupi unijeti Franko šumsku cestu (ukupno) i napomenu; app računa Franko EUR/m3 = franko ukupno/količina i Plaćeno više = izlicitirano ukupno - franko ukupno (kad je franko unesen). Ručna polja preživljavaju ponovni uvoz.
FR-10: OIB kupca nije zadano vidljiv u standardnom tabličnom pregledu; dostupan je na detalju/postavci.
FR-11: Neprodane Ogulin grupe prikazuju se u zasebnom tabu/pogledu "Neprodano", odvojeno od prodanih.
FR-12: Za neprodanu Grupu (nema ponude) sustav sprema: Nadmetanje, RB grupe, šumarija, mjesto prodaje, stovarište/GJ/odjel/odsjek, vrsta drva, KDS, količina, početna vrijednost/cijena, status "nema ponude", napomenu.
FR-13: Sustav pri uvozu dodaje/ažurira ponuditelje u jedinstvenu bazu (ključ OIB/ekvivalent); baza sadrži naziv i OIB.
FR-14: Korisnik može pretraživati ponuditelje abecedno i po unosu nekoliko znakova (brz rezultat).
FR-15: Dashboard prikazuje odabranu godinu (zadano tekuća); promjena godine filtrira podatke; nova godina prazna, stare dostupne.
FR-16: Analitički pregledi agregirani po: šumarija, vrsta drva, sortiment/KDS, kupac; prikazuju količinu, ukupnu početnu vrijednost, ukupno izlicitirano, ukupno franko (kad uneseno), ukupno plaćeno više (kad uneseno).
FR-17: Korisnik može filtrirati tablične preglede (godina, nadmetanje, šumarija, vrsta drva, KDS/sortiment, kupac, status) i vidjeti/urediti napomenu; napomena uključena u izvoz.
FR-18: (Opcionalno v1) Sustav može prikazati jednostavan grafički sažetak za odabrani pregled.
FR-19: Korisnik može izvesti trenutačno filtrirani pregled u Excel; izvoz sadrži stupce pregleda, poštuje filtre/godinu, pokriva SVE-stupce (bez "Otprema DA" i bez "ponavljano na nad. br.").

### NonFunctional Requirements

NFR-1: Točnost parsiranja je prioritet #1 — pogrešno parsirani redovi su neprihvatljivi (SM-C1).
NFR-2: Korisnik može uvesti novo nadmetanje (Ogulin) u < 2 minute bez ručnog prepisivanja (SM-1).
NFR-3: Ručna polja (franko, napomena) ne smiju se izgubiti pri ponovnom uvozu.
NFR-4: Lokalni single-user rad u v1 (bez auth).
NFR-5: Neuspjeh parsiranja je vidljiv; nema tihog djelomičnog uvoza krivih podataka.
NFR-6: Sekundarno: rješenje mora biti lako ugradivo u postojeći `pracenje-dispozicija` (FastAPI/Jinja2) bez prepisivanja domene.

### Additional Requirements

- AR-1: Stack A odabran: Python 3.12 + FastAPI + Jinja2 (SSR) + SQLite (lokalni file) + openpyxl + httpx; kompatibilno s `C:\VSCode\pracenje-dispozicija` (fastapi/jinja2/uvicorn/openpyxl).
- AR-2: Modularni monolit, slojevito: web/routes -> services -> parser/storage. Parser je čist (pure, bez DB/UI/HTTP) i jedini interpretira PDF; services orkestriraju; storage vlasnik SQLite sheme/upisa.
- AR-3: Parser pokriven fixture testovima (min. 2026-42 zapisnik+objava, 2026-29 neprodano) s očekivanim normaliziranim izlazom; parserska promjena mora proći fixture.
- AR-4: Kanonski ključ grupe (godina, broj_nadmetanja, rb_grupa, sumarija); ponovni uvoz transakcijski zamjenjuje parser-izvedene zapise, ali ne briše ručna polja.
- AR-5: Lokalni `data_dir` za SQLite DB i PDF pohranu (`data_dir/pdfs/<godina>/<broj_nadmetanja>/`).
- AR-6: Normalizacija HR formata brojeva/datuma/postotaka (`1.234,56`, `10%`).
- AR-7: Statusi dnevnika ograničeni na: uvezeno, nema_ogulin_podataka, greska, preskoceno.
- AR-8: Domena (parser/services/storage) ne ovisi o FastAPI/Jinja2; web sloj tanak router (integracijski šav).

### UX Design Requirements

Nema UX design dokumenta (nema bmad-ux DESIGN.md/EXPERIENCE.md para). UI zahtjevi pokriveni FR-15/16/17 (intuitivan dashboard, odvojeni tab Neprodano, filteri, pretraga) i NFR-4.

### FR Coverage Map

FR1: Epic 1 - Provjera novih nadmetanja na otvorenje
FR2: Epic 1 - Uvoz s portala i spremanje PDF-ova
FR3: Epic 1 - Povijesni uvoz iz lokalnih datoteka
FR4: Epic 1 - Dnevnik uvoza
FR5: Epic 1 - Filtar samo UŠP Ogulin
FR6: Epic 1 - Ponovni uvoz uz potvrdu
FR7: Epic 1 - Pobjednička ponuda (max %, tie prvi red)
FR8: Epic 1 - Polja prodane grupe i ključ
FR9: Epic 2 - Ručni franko/napomena i izračuni
FR10: Epic 2 - OIB skriven po defaultu
FR11: Epic 1 - Odvojeni prikaz neprodanih
FR12: Epic 1 - Podaci neprodane grupe
FR13: Epic 1 - Jedinstvena baza ponuditelja
FR14: Epic 2 - Pretraga ponuditelja
FR15: Epic 2 - Dashboard po godini
FR16: Epic 2 - Analitički pregledi
FR17: Epic 2 - Filteri i napomena
FR18: Epic 2 - Jednostavan graf (opcionalno)
FR19: Epic 2 - Izvoz u Excel

## Epic List

### Epic 1: Pouzdan uvoz i evidencija nadmetanja
Korisnik može provjeriti nova nadmetanja, uvesti PDF-ove (portal ili lokalna mapa), a sustav pouzdano parsira samo UŠP Ogulin, sprema PDF-ove/dnevnik i prikazuje prodane (pobjednik) i neprodane grupe odvojeno.
**FRs covered:** FR1, FR2, FR3, FR4, FR5, FR6, FR7, FR8, FR11, FR12, FR13

### Epic 2: Dovršetak podataka, analize i izvoz
Korisnik može upisati franko/napomenu (bez gubitka pri re-importu), pretražiti ponuditelje, analizirati godinu po šumarijama/vrstama/sortimentima/kupcima, filtrirati i izvesti Excel.
**FRs covered:** FR9, FR10, FR14, FR15, FR16, FR17, FR18, FR19

## Epic 1: Pouzdan uvoz i evidencija nadmetanja

Korisnik može provjeriti nova nadmetanja, uvesti PDF-ove (portal ili lokalna mapa), a sustav pouzdano parsira samo UŠP Ogulin, sprema PDF-ove/dnevnik i prikazuje prodane (pobjednik) i neprodane grupe odvojeno.

### Story 1.1: Temelj aplikacije, SQLite baza i dnevnik uvoza

As a operater UŠP Ogulin,
I want pokrenuti lokalnu web aplikaciju s bazom i dnevnikom uvoza,
So that imam pouzdano mjesto gdje se spremaju podaci i vidi se što je već obrađeno.

**Acceptance Criteria:**

**Given** prazno lokalno okruženje (nema postojeće baze)
**When** korisnik pokrene aplikaciju
**Then** aplikacija kreira/koristi lokalni SQLite u konfigurabilnom `data_dir` i prikazuje dashboard/prazan dnevnik uvoza
**And** struktura baze podržava entitete: nadmetanja/dnevnik uvoza, dokumenti (PDF), grupe_prodane, grupe_neprodane, ponuditelji.

**Given** postojeći zapis u dnevniku uvoza
**When** korisnik otvori dnevnik
**Then** vidi identifikator nadmetanja, godinu, datum provjere, status (`uvezeno`, `nema_ogulin_podataka`, `greska`, `preskoceno`), putanju PDF-a i napomenu
**And** ne postoji drugi status izvan dopuštenog skupa.

**Given** arhitektura projekta
**When** developer pregleda strukturu
**Then** postoje odvojeni moduli `web/`, `services/`, `parser/`, `storage/`, `domain/` te `tests/` i domena ne ovisi o FastAPI/Jinja2 objektima (AR-1, AR-2, AR-5, AR-7, AR-8).

### Story 1.2: Parser objave i zapisnika za UŠP Ogulin s fixture testovima

As a operater UŠP Ogulin,
I want da sustav pouzdano pročita objavu i zapisnik nadmetanja,
So that se podaci ne prepisuju ručno i nema krivih redaka.

**Acceptance Criteria:**

**Given** fixture PDF-ovi 2026-42 (objava + zapisnik) i 2026-29 (slučaj neprodano/nema ponude)
**When** se pokrenu parser testovi
**Then** parser vraća očekivani normalizirani izlaz (nadmetanje, Ogulin grupe, ponude/pobjednik, neprodane grupe, ponuditelji) i testovi prolaze (AR-3).

**Given** zapisnik s više ponuda za istu grupu
**When** parser određuje pobjednika
**Then** odabire ponudu s najvećim postotkom iznad početne cijene; kod istog najvećeg postotka odabire prvi red u zapisniku (ranije predana ponuda) (FR-7).

**Given** PDF s podacima više UŠP-ova
**When** parser obrađuje dokument
**Then** u rezultat ulaze samo retci UŠP Ogulin (FR-5).

**Given** grupu s ponudom i grupu bez ponude
**When** parser normalizira rezultat
**Then** prodana grupa ima jedan pobjednički zapis s poljima (RB, šumarija, mjesto prodaje, stovarište/GJ/odjel/odsjek, vrsta drva, KDS, količina, početna vrijednost/cijena, %, izlicitirano, kupac, OIB), a neprodana se označava statusom "nema ponude" (FR-8, FR-11, FR-12).

**Given** HR format brojeva/postotaka (`1.234,56`, `10%`)
**When** parser normalizira vrijednosti
**Then** postoci i iznosi su ispravno pretvoreni u numeričke vrijednosti i početna EUR/m3 = početna/količina (kad je količina > 0) (AR-6, FR-8).

**Given** nečitljiv/neočekivan PDF ili nedostaju obavezna polja
**When** parser pokuša obradu
**Then** vraća strukturiranu grešku bez djelomičnog "uspješnog" rezultata (NFR-1, NFR-5).

### Story 1.3: Uvoz iz lokalnih datoteka, spremanje PDF-ova i neprodano odvojeno

As a operater UŠP Ogulin,
I want uvesti stare i nove objave/zapisnike iz lokalne mape,
So that mogu napuniti bazu povijesnim podacima i vidjeti prodano i neprodano odvojeno.

**Acceptance Criteria:**

**Given** korisnik odabere lokalnu mapu/datoteke s objavama i zapisnicima
**When** pokrene uvoz
**Then** sustav prepozna broj/godinu nadmetanja, spremi PDF-ove lokalno pod `data_dir/pdfs/<godina>/<broj_nadmetanja>/`, uveze Ogulin podatke i prikaže sažetak (uspješno/preskočeno/neuspjelo) (FR-3, FR-4, AR-5).

**Given** uspješan uvoz nadmetanja
**When** korisnik otvori rezultate
**Then** prodane grupe su prikazane u glavnom popisu, a neprodane grupe (nema ponude) u zasebnom tabu "Neprodano" (FR-11, FR-12).

**Given** nadmetanje već postoji u dnevniku
**When** korisnik pokuša ponovni uvoz
**Then** sustav traži izričitu potvrdu; bez potvrde ne mijenja podatke (FR-4, FR-6).

**Given** potvrđen ponovni uvoz
**When** sustav sprema rezultat
**Then** u jednoj transakciji zamjenjuje parser-izvedene zapise tog nadmetanja (prodane/neprodane/veze ponuditelja) i ne briše podatke drugih nadmetanja (AR-4, FR-6).

**Given** nadmetanje bez Ogulin sekcije/podataka
**When** uvoz završi
**Then** dnevnik bilježi status `nema_ogulin_podataka` i nema lažnih prodanih/neprodanih zapisa (FR-5).

### Story 1.4: Provjera portala i uvoz novog nadmetanja

As a operater UŠP Ogulin,
I want da aplikacija pri otvoranju provjeri portal HŠ i ponudi novi zapisnik za uvoz,
So that nakon petka brzo preuzmem novo nadmetanje bez ručnog traženja.

**Acceptance Criteria:**

**Given** korisnik otvori aplikaciju
**When** se pokrene provjera portala `nadmetanja.hrsume.hr`
**Then** aplikacija prikaže nadmetanja koja nisu u dnevniku uvoza (ili poruku da nema novih) (FR-1).

**Given** korisnik odabere neobrađeno nadmetanje
**When** pokrene uvoz s portala
**Then** sustav preuzme relevantne PDF-ove (min. zapisnik, po potrebi objavu), spremi ih lokalno, parsira Ogulin podatke i upiše dnevnik/rezultat (FR-2, FR-4).

**Given** preuzimanje ili parsiranje ne uspije
**When** uvoz završi
**Then** status je `greska` s vidljivom porukom, bez djelomično spremljenih krivih podataka (NFR-5, AR-2).

**Given** nadmetanje je već evidentirano
**When** se provjera portala izvrši
**Then** zapis se ne duplicira u dnevniku (FR-1, FR-4).

## Epic 2: Dovršetak podataka, analize i izvoz

Korisnik može upisati franko/napomenu (bez gubitka pri re-importu), pretražiti ponuditelje, analizirati godinu po šumarijama/vrstama/sortimentima/kupcima, filtrirati i izvesti Excel.

### Story 2.1: Ručni unos franko/napomena i zaštita podataka

As a operater UŠP Ogulin,
I want upisati franko šumsku cestu i napomenu po grupi,
So that mogu izračunati plaćeno više i voditi potpune bilješke.

**Acceptance Criteria:**

**Given** prodana grupa s izlicitiranom vrijednošću i količinom
**When** korisnik unese Franko šumsku cestu (ukupno) i napomenu
**Then** sustav spremi ručna polja, izračuna `franko EUR/m3 = franko ukupno / količina` (količina > 0) i `plaćeno više = izlicitirano ukupno - franko ukupno` (FR-9).

**Given** franko nije unesen
**When** korisnik gleda pregled
**Then** polje "plaćeno više" ostaje prazno/neizračunato, bez pogrešnih nula (FR-9).

**Given** grupa ima ručno uneseni franko/napomenu
**When** korisnik pokrene ponovni uvoz istog nadmetanja
**Then** ručna polja ostaju sačuvana nakon re-importa (NFR-3, AR-4).

**Given** standardni tablični pregled
**When** korisnik gleda prodane grupe
**Then** OIB kupca nije zadano prikazan, ali je dostupan na detalju/postavci (FR-10).

### Story 2.2: Dashboard godine, filteri i baza ponuditelja

As a operater UŠP Ogulin,
I want otvoriti dashboard po godini i brzo filtrirati/provjeriti ponuditelje,
So that odmah vidim stanje tekuće godine i pronađem tražene podatke.

**Acceptance Criteria:**

**Given** postoje podaci za više godina
**When** korisnik promijeni godinu na dashboardu
**Then** prikazuju se samo podaci odabrane godine; zadana je tekuća godina (FR-15).

**Given** nova godina bez uvezenih podataka
**When** korisnik odabere tu godinu
**Then** prikaz je prazan (bez prenesenih poslovnih zapisa) dok se ne uvezu podaci (FR-15).

**Given** tablični pregled prodanih grupa
**When** korisnik primijeni filtere (nadmetanje, šumarija, vrsta drva, KDS/sortiment, kupac, status)
**Then** pregled prikazuje samo odgovarajuće retke i filteri se mogu kombinirati (FR-17).

**Given** baza ponuditelja iz uvezenih zapisnika
**When** korisnik upiše nekoliko znakova naziva
**Then** lista se brzo filtrira i prikazuje abecedno; isti OIB postoji samo jednom (FR-13, FR-14).

**Given** odvojeni tab "Neprodano"
**When** korisnik otvori tab
**Then** vidi samo neprodane Ogulin grupe odabrane godine, odvojeno od prodanih (FR-11).

### Story 2.3: Analitički pregledi i jednostavan graf

As a operater UŠP Ogulin,
I want analitičke preglede po šumarijama, vrstama/sortimentima i kupcima,
So that mogu usporediti količine i novčani učinak nadmetanja.

**Acceptance Criteria:**

**Given** uvezeni podaci prodanih grupa
**When** korisnik odabere pregled po šumariji / vrsti drva / sortimentu(KDS) / kupcu
**Then** sustav prikazuje agregate: količina, ukupna početna vrijednost, ukupno izlicitirano, ukupno franko (kad uneseno), ukupno plaćeno više (kad uneseno) (FR-16).

**Given** franko nije unesen za dio redaka
**When** se računa agregat
**Then** "ukupno franko" i "ukupno plaćeno više" računaju se samo nad redcima s unesenim frankom i prikaz je nedvosmislen (bez lažnih nula) (FR-9, FR-16).

**Given** odabrani analitički pregled
**When** korisnik uključi grafički sažetak
**Then** prikaže se jednostavan graf (npr. stupci po odabranoj dimenziji) koji odgovara aktivnim filtrima; ako graf nije implementiran u v1, tablični pregled i dalje zadovoljava sve preostale kriterije priče (FR-18).

### Story 2.4: Excel izvoz filtriranog pregleda

As a operater UŠP Ogulin,
I want izvesti trenutno filtrirani pregled u Excel,
So that podatke mogu dijeliti i dalje obrađivati izvan aplikacije.

**Acceptance Criteria:**

**Given** korisnik je na filtriranom pregledu (godina/filteri)
**When** odabere izvoz u Excel
**Then** preuzme .xlsx datoteku koja sadrži samo podatke vidljive prema aktivnim filtrima i odabranoj godini (FR-19).

**Given** izvoz prodanih grupa
**When** korisnik otvori Excel
**Then** stupci pokrivaju SVE ekvivalent bez "Otprema DA" i bez "ponavljano na nad. br.": Nadmetanje, RB grupe, šumarija, mjesto prodaje, vrsta drva, KDS, GJ/odjel-odsjek, količina, početna vrijednost, početna EUR/m3, postotak, izlicitirana vrijednost, izlicitirano EUR/m3, franko ukupno, franko EUR/m3, najviša ponuda/kupac, OIB, napomena, status/neprodano (FR-19).

**Given** ručna polja (franko, napomena) su unesena
**When** se generira izvoz
**Then** izvezene vrijednosti odgovaraju vrijednostima u aplikaciji (uključujući izračunate EUR/m3 i plaćeno više gdje je primjenjivo) (FR-9, FR-17, FR-19).
