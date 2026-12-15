---
status: final
stepsCompleted: ["step-01-validate-prerequisites", "step-02-design-epics", "step-03-create-stories", "step-04-final-validation"]
inputDocuments:
  - "_bmad-output/planning-artifacts/prds/prd-cjenik-vrijednost-na-ps-2026-12-13/prd.md"
  - "_bmad-output/planning-artifacts/architecture/architecture-cjenik-vrijednost-na-ps-2026-12-14/ARCHITECTURE-SPINE.md"
  - "_bmad-output/planning-artifacts/architecture/architecture-bmad-2026-12-09/ARCHITECTURE-SPINE.md"
---

# Cjenik → automatska vrijednost na p.s. - Epic Breakdown

## Overview

Ovaj dokument razlaže inkrement „Cjenik → automatska vrijednost na p.s.” na epice i priče. Ulazi su inkrement PRD, child architecture spine i parent architecture spine (AD-1..AD-7). UX design dokument nije priložen; UX se oslanja na postojeće ekrane i tokove iz PRD-a.

## Requirements Inventory

### Functional Requirements

FR-20: Administrator može uvesti Cjenik listopad 2025, travanj 2026 i nova službena izdanja kao odvojene verzije s datumom primjene i Stavkama cjenika na paritetu Šumska cesta; uvoz je DBF uz fiksne PDF kontrolne uzorke, službeni PDF se sprema uz verziju, aktivna verzija je immutable i nema fallbacka na stariji Cjenik.
FR-21: Sustav može dohvatiti Datum otvaranja iz arhive portala, spremiti ga uz Nadmetanje i odabrati najnoviju aktivnu verziju Cjenika čiji je datum primjene ≤ Datum otvaranja; nedostatak datuma ili Cjenika daje status Nije izračunato s odgovarajućim razlogom.
FR-22: Korisnik može unijeti pristupne podatke za `prodaja.hrsume.hr`, odabrati UŠP Ogulin i Nadmetanje te preuzeti sve dostupne Pakete; lozinka se ne sprema, prikazuju se pronađeni/preuzeti/preskočeni Paketi, a nedostatak Paketa daje razlog „nema Paketa”.
FR-23: Sustav može predložiti par Paket↔Grupa na temelju ukupne količine i naziva; veza je obostrano najviše jedna, predloženi par traži potvrdu, a duplikati količine ili nesklad količine traže izričit odabir i bilježe se u Trag.
FR-24: Sustav može za svaki redak Rekapitulacije pronaći odgovarajuću Stavku cjenika i izračunati količinu × cijenu Šumska cesta; cijena se bira po retku, Trupci po razredu, Ostali sortimenti jedinstvenom cijenom, svaki redak se zaokružuje na 2 decimale, a grupni iznos je zbroj redaka.
FR-25: Sustav može svakoj Grupi dodijeliti točno jedan Status izračuna (Izračunato / Ručno / Nije izračunato) i Razlog neizračuna; Izračunato je samo ako su svi retci pouzdano upareni i Cjenik određen, a greška jedne Grupe ne prekida obradu ostalih.
FR-26: Sustav može zaustaviti automatski izračun spornog retka i ponuditi korisniku izričit odabir za Konflikt naziv/šifra ili Neriješenu vrstu; odabir vrijedi za taj redak/Grupu, GLUHAĆ je samo prijedlog, nema globalnog pamćenja ni tihog prioriteta naziva/šifre.
FR-27: Korisnik može otvoriti razradu Vrijednosti na p.s. za Grupu i vidjeti cijeli put od Paketa, Cjenika i datuma primjene do redaka Rekapitulacije, uparenih Stavki, cijena, količina, vrijednosti redaka i ukupnog iznosa; razrada je read-only, a Trag ostaje dostupan i nakon preračuna.
FR-28: Korisnik može ručno upisati ukupnu Vrijednost na p.s. za bilo koju Grupu uz obavezan razlog; status prelazi u Ručno, spremaju se datum, razlog i OS korisnik, a preračun s različitom vrijednošću traži dijalog „zadrži ručni unos / upiši preračunato”.
FR-29: Korisnik može pokrenuti izračun za jedno Nadmetanje ili za sve prodane Grupe 2026. kojima Vrijednost na p.s. nedostaje; izračun je zasebna akcija, obuhvaća 534 prodane Grupe i ne dira 129 neprodanih, prekidiv je i nastavlja se bez ponovne obrade dovršenih Grupa.
FR-30: Sustav može usporediti rezultat skupnog izračuna s Excel baselineom za 2026. (~2.386.629,87 EUR) i prikazati razlike po Grupi klasificirane kao objašnjive ili neobjašnjive; Excel nije izvor istine i ne prepisuje izračun.
FR-31: Dashboard može prikazati Pokrivenost („vrijednost izračunata za X/Y grupa”) i Plaćeno više samo za Grupe sa statusom Izračunato ili Ručno; grupni iznos se agregira jednom po Grupi, a izostavljene Grupe se broje i prikazuju sa svojim Izlicitiranim.
FR-32: Sustav može koristiti Vrijednost na p.s. u svim postojećim filterima i agregacijama (nadmetanje, šumarija, vrsta drva, sortiment/KDS, kupac, godina); neizračunate Grupe se izostavljaju iz zbroja, ne tretiraju se kao nula, a filtar Status izračuna ne mijenja podatke.
FR-33: Korisnik može izvesti filtrirani pregled u Excel s Vrijednošću na p.s., Statusom izračuna i Razlogom neizračuna, uz verziju Cjenika, napomenu ručne korekcije i sažetak Pokrivenosti; izvoz poštuje filtere/godinu i sakriva OIB prema postojećem PRD-u.

### NonFunctional Requirements

NFR-1: Točnost ispred pokrivenosti — nijedan iznos ne smije nastati nagađanjem; sporne Grupe ostaju Nije izračunato.
NFR-2: Idempotentnost — ponovni izračun istih ulaza daje isti rezultat; ručne korekcije se ne mijenjaju bez potvrde.
NFR-3: Tragivost — svaki automatski iznos ima Trag izračuna, a svaki ručni iznos Trag ručne korekcije.
NFR-4: Sigurnost — lozinka za portal se ne sprema, pristupni podaci se ne logiraju, OIB ostaje sakriven prema postojećem PRD-u.
NFR-5: Robusnost — greška na jednoj Grupi ne prekida skupni izračun; izvještaj navodi sve razloge.
NFR-6: Performanse — skupni izračun 534 Grupe mora biti praktičan za jednokratni backfill i ponovna pokretanja; preuzimanje se preskače za postojeće Pakete.
NFR-7: Lokalnost — v1 radi lokalno, bez server integracije i bez pozadinskog servisa.

### Additional Requirements

- Nema starter templatea: inkrement se implementira u postojeći `licitacije-uvoz` (FastAPI/Jinja2/SQLite), bez novog projekta.
- Naslijeđeni parent AD-1..AD-7 su binding: parser je jedini izvor interpretacije PDF-a; točnost > automatika; kanonski ključ Grupe; vrijednost ima provenijenciju i ručni override; jedan pobjednik; Ogulin-only/godina; integracijski šav.
- AD-8: Cjenik je verzionirani, validirani katalog; aktivna verzija je immutable; jedna aktivna verzija po datumu primjene; nema fallbacka.
- AD-9: Cijena se resolva deterministički po retku; točan pogodak, jedinstveni class-less redak, eksplicitni alias, inače konflikt; bez globalnog učenja i bez tihog prioriteta.
- AD-10: Paket i Grupa se spajaju samo potvrđenom, obostrano jednom vezom; portal adapter i lokalna mapa dijele interface; lozinka se ne sprema.
- AD-11: Datum otvaranja je ulaz u odabir Cjenika i mora se dohvatiti prije izračuna; promjena datuma zahtijeva izričit preračun.
- AD-12: Vrijednost je grupni agregat s razradom; `grupe_vrijednost` (1 red po Grupi) + `grupe_vrijednost_stavke` (read-only razrada) + `grupe_vrijednost_dogadaji` (append-only JSON); stari iznosi ostaju u tragu.
- AD-13: Backfill je eksplicitan, prekidiv i ponovljiv; obrada Grupa-po-Grupa u zasebnoj transakciji; `backfill_run` bilježi parametre, statuse, trajanje i ukupni iznos.
- AD-14: Dashboard, filteri i Excel koriste isti `valuation_query` read model; grupni iznos se agregira jednom po Grupi; neizračunate Grupe se broje u pokrivenosti, ne u zbroju.
- AD-15: Svi artefakti su unutar `data_dir`, sa SHA-256 i sanitiziranim imenima; ZIP se ekstraktira sigurno; lozinke/tokeni su samo u memoriji.
- Nema auth u v1: admin i valuation rute su lokalne; „Administrator” je operativna uloga, ne sigurnosna granica; porta lozinka se ne sprema.
- Nove tablice: `cjenik_verzija`, `cjenik_stavka`, `paket`, `paket_stavka`, `paket_grupa_veza`, `grupe_vrijednost`, `grupe_vrijednost_stavke`, `grupe_vrijednost_dogadaji`, `backfill_run`.
- Kanonski ključ Grupe ostaje `(godina, broj_nadmetanja, rb_grupa, sumarija)`.
- Novac se računa `Decimal` aritmetikom i zaokružuje `ROUND_HALF_UP` na 2 decimale po retku; u SQLite se sprema REAL EUR nakon kvantizacije.
- Migracija: postojeće 4 per-row vrijednosti tretiraju se kao stari automatski/test izračun; preračunavaju se, stari iznosi ostaju u tragu; legacy per-row stupac postaje read-only migracijski ulaz.
- Cjenik: paritet Šumska cesta je 4. od 6 cjenovnih kolona DBF-a; `cjenikSD_listopad_2025.DBF` je poznato pogrešno označen i mora pasti validaciju ili biti blokiran.
- Rekapitulacija: prvo tekstualni sloj PDF-a, OCR fallback samo za skenirane stranice; fiksni kontrolni uzorci Cjenika testiraju se na oba izdanja.
- Stack: Python 3.12.10, FastAPI 0.115.6, Uvicorn 0.34.0, Jinja2 3.1.5, SQLite 3.x, httpx 0.28.1, pypdf 5.3.0/pdfplumber 0.11.10, PyMuPDF 2.1 lokalno (latest 2.2), `rapidocr` 3.10.1 + onnxruntime (legacy `rapidocr_onnxruntime==1.4.4` samo fallback), dbfread 2.0.7, openpyxl 3.1.5, pytest 8.3.4.
- Struktura: `app/domain/valuation`, `app/parser/recap_parser.py`, `app/adapters/{cjenik_dbf,cjenik_pdf,portal_prodaja,paket_folder}.py`, `app/services/{cjenik_service,paket_service,valuation_service,backfill_service,valuation_query}.py`, `app/storage/{cjenik_repo,paket_repo,valuation_repo}.py`, `app/web/routes/{admin_cjenik,valuation}.py`.
- Portali/izvori: `nadmetanja.hrsume.hr` za Datum otvaranja; `prodaja.hrsume.hr` za prijavu, popis Paketa i ZIP; lokalna mapa kao fallback za Pakete.
- Excel baseline `Izračun_LIC_ANALIZA`, list SVE (~2.386.629,87 EUR) služi samo kao regresijska kontrola.
- Nema UX dokumenta; nema novih UX-DR stavki.

### UX Design Requirements

Nema UX design dokumenta. UX se oslanja na postojeće ekrane, tokove i obrasce iz parent alata; eventualne UX promjene tretiraju se kroz priče o admin uvozu, razradi, ručnoj korekciji i dashboardu.

### FR Coverage Map

FR-20: Epic 1 - Administratorski uvoz, validacija i aktivacija Cjenika.
FR-21: Epic 2 - Dohvat Datuma otvaranja i odabir važećeg Cjenika.
FR-22: Epic 2 - Prijava na portal i preuzimanje Paketa.
FR-23: Epic 2 - Predlaganje i potvrda para Paket↔Grupa.
FR-24: Epic 3 - Izračun vrijednosti po retku Rekapitulacije.
FR-25: Epic 3 - Statusi izračuna i razlozi neizračuna.
FR-26: Epic 3 - Rješavanje konflikata i neriješenih vrsta.
FR-27: Epic 3 - Trag izračuna i pregled razrade.
FR-28: Epic 3 - Ručna korekcija i siguran preračun.
FR-29: Epic 4 - Skupni backfill i nastavljanje prekinutog izračuna.
FR-30: Epic 4 - Regresijska provjera prema Excel baselineu.
FR-31: Epic 5 - Pokrivenost i Plaćeno više na dashboardu.
FR-32: Epic 5 - Filteri i agregacije.
FR-33: Epic 5 - Excel izvoz s metapodacima izračuna.

## Epic List

### Epic 1: Administrator upravlja Cjenikom bez developera
Administrator može uvesti DBF uz PDF kontrolne uzorke, vidjeti rezultat validacije, aktivirati verziju i osigurati da starije verzije ostanu nepromijenjene. Epic daje potpuno upravljanje Cjenikom i ne ovisi o izračunu vrijednosti.
**FRs covered:** FR-20

### Epic 2: Dohvat datuma i Paketa te povezivanje s Grupama
Korisnik može dohvatiti Datum otvaranja, vidjeti važeći Cjenik, preuzeti Pakete s portala i potvrditi parove Paket↔Grupa. Epic koristi Cjenik iz Epica 1 i daje pripremljene ulaze za izračun.
**FRs covered:** FR-21, FR-22, FR-23

### Epic 3: Izračun vrijednosti po Grupi s razradom i ručnom korekcijom
Korisnik može izračunati vrijednost po svakom retku Rekapitulacije, vidjeti status i razlog, riješiti konflikt ili neriješenu vrstu, pregledati trag do stavke i sigurno unijeti ručnu korekciju. Epic zatvara pojedinačni tok od Paketa do iznosa, uz podršku za ručni override.
**FRs covered:** FR-24, FR-25, FR-26, FR-27, FR-28

### Epic 4: Skupni backfill i Excel regresija
Korisnik može pokrenuti izračun za sve prodane Grupe 2026., prekinuti i nastaviti bez ponovne obrade, dobiti izvještaj po statusu/razlogu i usporedbu s Excel baselineom. Epic je zaseban batch rizik i ne ovisi o Epicu 5.
**FRs covered:** FR-29, FR-30

### Epic 5: Pokrivenost, filteri i Excel izvoz
Korisnik može na dashboardu i u izvozu vidjeti Pokrivenost, Vrijednost na p.s. i Plaćeno više za odabrani filtar, uz jasan broj izostavljenih Grupa. Epic koristi podatke iz Epica 3; Epic 4 daje puni skup.
**FRs covered:** FR-31, FR-32, FR-33

## Epic 1: Administrator upravlja Cjenikom bez developera

Administrator može uvesti DBF uz PDF kontrolne uzorke, vidjeti rezultat validacije, aktivirati verziju i osigurati da starije verzije ostanu nepromijenjene. Epic daje potpuno upravljanje Cjenikom i ne ovisi o izračunu vrijednosti.

**FRs covered:** FR-20

### Story 1.1: Uvoz DBF-a kao nacrt Cjenika

**FRs:** FR-20

As a administrator Cjenika,
I want uvesti DBF datoteku s nazivom i datumom primjene,
So that mogu pripremiti novu verziju Cjenika bez developera i bez rizika za aktivnu verziju.

**Acceptance Criteria:**

**Given** administrator je na ekranu za uvoz Cjenika
**When** odabere DBF, unese naziv, datum primjene i izvor te potvrdi uvoz
**Then** sustav parsira DBF i sprema novu `cjenik_verzija` u statusu `nacrt`
**And** sprema retke u `cjenik_stavka` s vrstom, sortimentom, razredom i cijenom iz kolone `CIJENA` na paritetu Šumska cesta.

**Given** DBF nema obavezne kolone ili sadrži neispravne retke
**When** administrator potvrdi uvoz
**Then** sustav ne sprema djelomičnu verziju ni djelomične retke
**And** prikazuje jasnu grešku s nazivom kolone/retka koji je uzrok.

**Given** ispravan DBF
**When** uvoz završi
**Then** verzija sadrži izvorni naziv datoteke, SHA-256 hash, vrijeme uvoza i broj uvezenih redaka
**And** svaki redak ima izvorni redni broj za kasniju provjeru.

**Given** već postoji aktivna verzija Cjenika
**When** administrator uvozi novi nacrt
**Then** aktivna verzija i njezini retci ostaju nepromijenjeni
**And** novi nacrt je vidljiv odvojeno od aktivne verzije.

**Given** već postoji nacrt s istim datumom primjene
**When** administrator sprema novi nacrt
**Then** sustav dopušta spremanje nacrta uz upozorenje da se samo jedna verzija može aktivirati za taj datum.

### Story 1.2: Validacija nacrta prema PDF kontrolnim uzorcima

**FRs:** FR-20

As a administrator Cjenika,
I want provjeriti nacrt prema službenom PDF-u na fiksnim kontrolnim uzorcima,
So that znam je li DBF vjerodostojan prije nego ga aktiviram.

**Acceptance Criteria:**

**Given** postoji nacrt Cjenika i administrator učita službeni PDF
**When** pokrene validaciju
**Then** sustav usporedi fiksne kontrolne uzorke (vrsta, sortiment, razred, cijena) iz PDF-a i DBF-a
**And** spremi rezultat validacije s prolazom/padom i detaljima po uzorku.

**Given** svi kontrolni uzorci odgovaraju
**When** validacija završi
**Then** verzija prelazi u status `validirana`
**And** akcija aktivacije postaje dostupna.

**Given** barem jedan kontrolni uzorak ne odgovara
**When** validacija završi
**Then** verzija ostaje u statusu `nacrt`
**And** aktivacija je onemogućena, a ekran prikazuje očekivanu i stvarnu vrijednost za svaki nepodudarni uzorak.

**Given** DBF je poznati neispravni izvor `cjenikSD_listopad_2025.DBF`
**When** administrator pokrene validaciju
**Then** sustav odbija verziju s eksplicitnim razlogom
**And** ne dopušta aktivaciju.

**Given** PDF ima tekstni sloj
**When** validacija čita kontrolne uzorke
**Then** koristi tekstni sloj kao primarni izvor
**And** OCR koristi samo za stranice ili uzorke bez upotrebljivog tekstnog sloja.

**Given** PDF je nečitljiv ili OCR ne može pročitati kontrolni uzorak
**When** validacija završi
**Then** rezultat je pad s jasnom greškom
**And** aktivna verzija Cjenika ostaje nepromijenjena.

### Story 1.3: Aktivacija validirane verzije

**FRs:** FR-20

As a administrator Cjenika,
I want aktivirati validiranu verziju,
So that novi izračuni koriste točne cijene, a prethodne verzije ostanu nepromijenjene.

**Acceptance Criteria:**

**Given** verzija je u statusu `validirana`
**When** administrator je aktivira
**Then** verzija prelazi u status `aktivna` s vremenom aktivacije
**And** njezini retci su zaključani za izmjenu i brisanje.

**Given** za isti datum primjene već postoji aktivna verzija
**When** administrator pokuša aktivirati drugu verziju
**Then** sustav blokira aktivaciju s jasnom porukom
**And** dopušta ispravak datuma ili povlačenje nacrta bez mijenjanja postojeće aktivne verzije.

**Given** verzija je aktivirana
**When** sustav bira Cjenik za datum nadmetanja
**Then** koristi najnoviju aktivnu verziju s datumom primjene manjim ili jednakim datumu nadmetanja
**And** ne koristi stariju verziju kao tihi fallback ako važeća ne postoji.

**Given** verzija je aktivna
**When** administrator pokuša urediti ili obrisati cijenu
**Then** sustav odbija izmjenu
**And** objašnjava da se nova izdanja unose kao nova verzija.

**Given** aktivacija je uspješna
**When** administrator otvori povijest
**Then** vidi zapis o tome koja je verzija aktivirana i kada
**And** zapis ne sadrži lozinke ni druge tajne.

### Story 1.4: Pregled verzija i revizijskih artefakata

**FRs:** FR-20

As a administrator Cjenika,
I want pregledati sve verzije Cjenika i njihove artefakte,
So that mogu dokazati što je aktivno, što je validirano i zašto je neka verzija odbijena.

**Acceptance Criteria:**

**Given** administrator otvori popis Cjenika
**When** postoje verzije
**Then** vidi naziv, datum primjene, izvor, status, rezultat validacije, broj redaka te vrijeme uvoza i aktivacije
**And** aktivna verzija je vizualno jasno označena.

**Given** administrator odabere verziju
**When** otvori detalj
**Then** vidi putanje i SHA-256 hashove DBF-a i PDF-a, rezultat validacije po uzorku te broj uvezenih redaka
**And** nema mogućnosti mijenjanja zaključanih redaka.

**Given** verzija je pala validaciju
**When** administrator otvori detalj
**Then** vidi razlog pada i nepodudarne uzorke
**And** akcija aktivacije je onemogućena.

**Given** nema nijedne verzije Cjenika
**When** administrator otvori popis
**Then** vidi prazno stanje s jasnom akcijom za uvoz prve verzije.

**Given** administrator pregledava artefakte
**When** otvori detalj verzije
**Then** sustav prikazuje samo putanje unutar konfiguriranog `data_dir`
**And** ne prikazuje lozinke, tokene ni sadržaj osjetljivih konfiguracija.

## Epic 2: Dohvat datuma i Paketa te povezivanje s Grupama

Korisnik može dohvatiti Datum otvaranja, vidjeti važeći Cjenik, preuzeti Pakete s portala i potvrditi parove Paket↔Grupa. Epic koristi Cjenik iz Epica 1 i daje pripremljene ulaze za izračun.

**FRs covered:** FR-21, FR-22, FR-23

### Story 2.1: Dohvat Datuma otvaranja i odabir važećeg Cjenika

**FRs:** FR-21

As a operater UŠP Ogulin,
I want dohvatiti Datum otvaranja i vidjeti koji Cjenik vrijedi za tu Grupu,
So that znam koje cijene smiju ući u izračun i mogu prepoznati nedostajući Cjenik.

**Acceptance Criteria:**

**Given** Grupa ima poveznicu na portal nadmetanja
**When** korisnik zatraži dohvat Datuma otvaranja
**Then** sustav dohvati i spremi datum otvaranja uz izvor i vrijeme dohvata
**And** prikaže ga na detalju Grupe.

**Given** Datum otvaranja je dohvaćen
**When** sustav bira Cjenik
**Then** odabire najnoviju aktivnu verziju s datumom primjene manjim ili jednakim datumu otvaranja
**And** prikazuje naziv, datum primjene i status odabrane verzije.

**Given** nema aktivne verzije Cjenika s datumom primjene manjim ili jednakim datumu otvaranja
**When** sustav bira Cjenik
**Then** Grupa dobiva status `nema_cjenika_za_datum`
**And** sustav ne koristi stariju ni buduću verziju kao fallback.

**Given** Datum otvaranja nije moguće pročitati ili portal nije dostupan
**When** korisnik zatraži dohvat
**Then** sustav prikazuje jasnu grešku i ne upisuje izmišljeni datum
**And** Grupa ostaje bez valjanog datuma do uspješnog dohvata.

**Given** Grupa već ima izračunatu vrijednost
**When** se Datum otvaranja promijeni
**Then** postojeći izračun se označava kao zastario
**And** preračun se izvodi samo na izričitu korisničku akciju.

**Given** dohvat je završio
**When** korisnik pregleda detalj Grupe
**Then** vidi datum, izvor i odabrani Cjenik
**And** u zapisu nema lozinki ni tokena.

### Story 2.2: Prijava i preuzimanje Paketa

**FRs:** FR-22

As a operater UŠP Ogulin,
I want preuzeti sve dostupne Pakete za odabrano Nadmetanje i pojedinačni Paket za Grupu, s portala ili iz lokalne mape,
So that imam ispravan ulaz za izračun bez ručnog traženja datoteka.

**Acceptance Criteria:**

**Given** Grupa je odabrana i korisnik pokrene preuzimanje
**When** portal je dostupan i prijava uspije
**Then** sustav preuzme Paket za tu Grupu i spremi ga u `data_dir` pod sigurnim imenom
**And** zabilježi izvor `portal`, vrijeme preuzimanja, veličinu i SHA-256 hash.

**Given** odabrano Nadmetanje ima više dostupnih Paketa
**When** korisnik pokrene preuzimanje
**Then** sustav prikaže pronađene, preuzete i preskočene Pakete
**And** nijedan Paket nije preskočen bez vidljivog razloga.

**Given** korisnik unosi lozinku za portal
**When** preuzimanje završi ili ne uspije
**Then** lozinka se ne sprema u bazu, datoteke, logove ni poruke
**And** korisnik je mora ponovno unijeti za novu sesiju.

**Given** portal nije dostupan ili prijava ne uspije
**When** korisnik pokuša preuzeti Paket
**Then** Grupa dobiva status `nema_paketa` ili `greska` s jasnim razlogom
**And** ne ostaje djelomično preuzeta datoteka.

**Given** postoji lokalna mapa Paketa
**When** portal nije dostupan ili korisnik odabere lokalni izvor
**Then** sustav može koristiti Paket iz lokalne mape
**And** zabilježi izvor `lokalno` uz putanju i hash.

**Given** Paket je ZIP arhiva
**When** sustav ga raspakirava
**Then** provjerava sigurnost putanja i odbija zapise izvan ciljanog direktorija
**And** ne prepisuje postojeći potvrđeni Paket bez izričite potvrde.

**Given** preuzimanje je završilo
**When** korisnik otvori detalj Grupe
**Then** vidi status Paketa, izvor, vrijeme i hash
**And** može ponovno pokrenuti preuzimanje uz jasno označenu zamjenu postojeće datoteke.

### Story 2.3: Predlaganje i potvrda para Paket↔Grupa

**FRs:** FR-23

As a operater UŠP Ogulin,
I want da sustav predloži, a ja potvrdim vezu između Paketa i Grupe,
So that izračun koristi pravi Paket i nema dvostrukog povezivanja.

**Acceptance Criteria:**

**Given** postoji preuzeti Paket i Grupa bez potvrđene veze
**When** sustav traži kandidata
**Then** predloži Grupu na temelju ukupne količine, naziva Paketa i lokalne mape
**And** prikaže izvor prijedloga i razlog podudaranja.

**Given** postoji točno jedan vjerojatni kandidat
**When** korisnik potvrdi prijedlog
**Then** veza Paket↔Grupa dobiva status `potvrdjeno`
**And** sustav bilježi tko je potvrdio, kada i na temelju kojeg izvora.

**Given** Paket ili Grupa su već povezani s drugim parom
**When** korisnik pokuša potvrditi novu vezu
**Then** sustav blokira potvrdu i prikazuje postojeću vezu
**And** dopušta promjenu samo nakon izričitog razvezivanja uz trag.

**Given** postoji više mogućih kandidata
**When** sustav ne može odabrati jedinstveni par
**Then** veza ostaje `nerijesen` s prikazom kandidata
**And** sustav ne odabire kandidata automatski.

**Given** veza nije potvrđena
**When** sustav priprema izračun Grupe
**Then** Grupa dobiva status `nema_paketa`
**And** izračun se ne pokreće s nepotvrđenim Paketom.

**Given** korisnik ručno odabere Paket
**When** potvrdi vezu
**Then** sustav sprema izvor `rucno` i korisnikovu odluku
**And** prikazuje ju u povijesti veze.

**Given** lokalna mapa i portal daju različite kandidate
**When** sustav prikazuje prijedlog
**Then** oba izvora su vidljiva, a potvrđeni lokalni podatak ne prepisuje se bez korisničke potvrde
**And** konflikt ostaje vidljiv do rješavanja.

## Epic 3: Izračun vrijednosti po Grupi s razradom i ručnom korekcijom

Korisnik može izračunati vrijednost po svakom retku Rekapitulacije, vidjeti status i razlog, riješiti konflikt ili neriješenu vrstu, pregledati trag do stavke i sigurno unijeti ručnu korekciju. Epic zatvara pojedinačni tok od Paketa do iznosa, uz podršku za ručni override.

**FRs covered:** FR-24, FR-25, FR-26, FR-27, FR-28

### Story 3.1: Učitavanje stavki Rekapitulacije iz Paketa

**FRs:** FR-24

As a operater UŠP Ogulin,
I want vidjeti stavke Rekapitulacije iz potvrđenog Paketa,
So that mogu provjeriti da izračun koristi ispravne retke, količine i vrste.

**Acceptance Criteria:**

**Given** Grupa ima potvrđeni Paket
**When** korisnik otvori Paket ili pokrene učitavanje
**Then** sustav parsira Rekapitulaciju u `paket_stavka` retke s RB-om, vrstom, sortimentom, razredom, količinom, jedinicom i izvornim tekstom
**And** prikaže broj stavki i sažetak po vrstama.

**Given** više linija pripada istom RB-u
**When** sustav parsira Rekapitulaciju
**Then** sve linije se zadržavaju kao zasebne stavke s podrednim redoslijedom
**And** sustav ne spaja ni ne odbacuje linije samo zato što dijele RB.

**Given** Paket nije čitljiv ili nije podržan
**When** korisnik pokrene učitavanje
**Then** Grupa dobiva status `greska` s razlogom parsiranja
**And** izračun se ne pokreće nad djelomično pročitanim Paketom.

**Given** Rekapitulacija sadrži vlastite zbrojeve ili zaglavlje
**When** sustav je učita
**Then** prikazuje izvorne zbrojeve i broj stavki
**And** jasno označava neslaganje između izvornog zbroja i zbroja učitanih stavki.

**Given** Paket je već ranije učitan
**When** korisnik učita novu verziju Paketa
**Then** sustav traži izričitu potvrdu zamjene stavki
**And** postojeći izračun označava zastarjelim do ponovnog izračuna.

**Given** Grupa nema potvrđeni Paket
**When** korisnik otvori detalj
**Then** nema stavki za izračun
**And** prikazuje se razlog `nema_paketa` uz put do povezivanja Paketa.

### Story 3.2: Izračun vrijednosti po retku i po Grupi

**FRs:** FR-24

As a operater UŠP Ogulin,
I want izračunati vrijednost svakog retka i ukupnu vrijednost Grupe,
So that dobijem pouzdan iznos koji se može provjeriti i zbrojiti.

**Acceptance Criteria:**

**Given** Grupa ima učitane stavke i važeći Cjenik
**When** korisnik pokrene izračun
**Then** sustav za svaku stavku određuje cijenu determinističkim redoslijedom: točan pogodak, jedinstveni class-less redak, eksplicitni alias, konflikt
**And** sprema odabranu cijenu i izvor odluke za svaku stavku.

**Given** stavka je Trupci
**When** sustav bira cijenu
**Then** cijenu traži po razredu
**And** ne koristi cijenu drugog razreda kao zamjenu.

**Given** stavka je Ostali sortiment
**When** sustav bira cijenu
**Then** koristi jedinstvenu cijenu za taj sortiment
**And** razred ne utječe na odabir ako ga Cjenik ne razlikuje.

**Given** cijena i količina su određene
**When** sustav računa iznos retka
**Then** koristi `Decimal` i zaokružuje na 2 decimale prema `ROUND_HALF_UP`
**And** ukupni iznos Grupe je zbroj već zaokruženih iznosa redaka.

**Given** sve stavke Grupe su uspješno izračunate
**When** izračun završi
**Then** Grupa dobiva status `izracunato` i spremljeni ukupni iznos u EUR
**And** vrijednost je spremljena nakon kvantizacije na 2 decimale.

**Given** barem jedna stavka nema jednoznačnu cijenu
**When** izračun završi
**Then** Grupa ne dobiva konačni iznos
**And** dobiva status `nije_izracunato` s razlogom, bez zamjene cijene nulom.

**Given** postoji jedinstveni class-less redak
**When** sustav bira cijenu
**Then** koristi ga i označava izvor `classless`
**And** u tragu je vidljivo da je primijenjeno privremeno class-less pravilo.

**Given** postoji eksplicitni alias
**When** sustav bira cijenu
**Then** primjenjuje alias i bilježi njegov identifikator
**And** ne uči nove alijase iz pojedinačnog izračuna.

**Given** isti ulazi se ponovno izračunaju
**When** korisnik ponovi izračun
**Then** rezultat je idempotentan i ne nastaju duplicirani retci vrijednosti
**And** prethodni izračun se zamjenjuje u jednoj transakciji.

**Given** Grupa ima status `rucno`
**When** se pokrene automatski izračun
**Then** sustav ne prepisuje ručni iznos bez izričite potvrde
**And** prikazuje razliku između ručnog i automatskog iznosa.

### Story 3.3: Statusi i razlozi neizračuna

**FRs:** FR-25

As a operater UŠP Ogulin,
I want vidjeti zašto Grupa ili redak nije izračunat,
So that mogu popraviti uzrok i znati koliko je podataka pokriveno.

**Acceptance Criteria:**

**Given** izračun je završio
**When** korisnik otvori Grupu
**Then** vidi točno jedan status Grupe: `izracunato`, `rucno` ili `nije_izracunato`
**And** svaka neizračunata stavka ima vlastiti status i razlog.

**Given** Grupa nije izračunata
**When** sustav bilježi razlog
**Then** koristi jedan od dopuštenih kodova: `nema_paketa`, `nema_para`, `nema_cijene`, `nema_cjenika_za_datum`, `nema_datuma_nadmetanja`, `nerijesen_konflikt`, `nerijesena_vrsta`, `greska`
**And** ne izmišlja nove kodove izvan dogovorenog skupa.

**Given** postoji više uzroka neizračuna
**When** sustav prikazuje razlog
**Then** bilježi sve uzroke, a primarni razlog određuje deterministic prioritet
**And** korisnik može otvoriti detalj svih uzroka.

**Given** status je `izracunato`
**When** sustav sprema zapis
**Then** razlog je prazan
**And** iznos je prisutan.

**Given** status je `rucno`
**When** sustav sprema zapis
**Then** razlog ili napomena su obavezni
**And** iznos je prisutan.

**Given** status je `nije_izracunato`
**When** sustav sprema zapis
**Then** razlog je obavezan, a iznos nije dio zbroja vrijednosti
**And** Grupa se i dalje broji u pokrivenosti kao neizračunata.

**Given** korisnik gleda dashboard
**When** postoje neizračunate Grupe
**Then** vidi broj po statusu i razlogu
**And** ne vidi lažni zbroj koji uključuje neizračunate Grupe kao nulu.

### Story 3.4: Rješavanje konflikata i neriješenih vrsta

**FRs:** FR-26

As a operater UŠP Ogulin,
I want riješiti konflikt ili neriješenu vrstu za pojedini redak,
So that izračun može završiti bez nagađanja i bez pogrešne cijene.

**Acceptance Criteria:**

**Given** stavka ima više mogućih cjenovnih redaka
**When** sustav je izračunava
**Then** označava je kao `nerijesen_konflikt`
**And** prikazuje kandidate s vrstom, sortimentom, razredom, cijenom i izvorom.

**Given** korisnik odabere kandidata
**When** potvrdi odluku
**Then** sustav sprema eksplicitno rješenje za tu stavku i Grupu
**And** ponovno izračuna samo tu stavku i ukupni iznos Grupe.

**Given** vrsta ili sortiment nije prepoznat
**When** korisnik ručno odabere mapiranje
**Then** odluka vrijedi samo za odabranu stavku/Grupu
**And** sustav je ne pretvara u globalni alias bez zasebne administratorske akcije.

**Given** konflikt je riješen
**When** izračun se ponovi
**Then** stavka više nije u konfliktu, a razlog se uklanja ako nema drugih uzroka
**And** Grupa može prijeći u `izracunato`.

**Given** konflikt nije riješen
**When** korisnik pregleda Grupu
**Then** Grupa ostaje `nije_izracunato`
**And** njezin iznos nije u zbroju vrijednosti.

**Given** primijenjeno je class-less pravilo
**When** korisnik pregleda odluku
**Then** vidi oznaku `classless` i upozorenje da je pravilo privremeno
**And** može ga zamijeniti eksplicitnim odabirom bez mijenjanja Cjenika.

**Given** korisnik rješava konflikt
**When** sprema odluku
**Then** Cjenik i njegovi retci ostaju nepromijenjeni
**And** odluka je zabilježena s korisnikom i vremenom.

### Story 3.5: Trag izračuna i pregled razrade

**FRs:** FR-27

As a operater UŠP Ogulin,
I want vidjeti odakle dolazi iznos Grupe,
So that mogu objasniti rezultat i provjeriti svaki korak izračuna.

**Acceptance Criteria:**

**Given** Grupa je izračunata
**When** korisnik otvori razradu
**Then** vidi Cjenik (naziv i datum primjene), stavku Paketa, odabranu cjenovnu stavku, količinu, cijenu i iznos
**And** vidi je li cijena došla iz točnog pogotka, class-less pravila, aliasa ili ručne odluke.

**Given** korisnik otvori pojedinu stavku
**When** pregledava izračun
**Then** vidi formulu `količina × cijena`, zaokruživanje i iznos retka
**And** vidi da je ukupni iznos Grupe zbroj zaokruženih iznosa redaka.

**Given** stavka nije izračunata
**When** korisnik otvori razradu
**Then** vidi razlog i podatak koji nedostaje
**And** nema izmišljene cijene ni nule kao zamjene.

**Given** Grupa ima ručnu korekciju
**When** korisnik otvori razradu
**Then** vidi ručni iznos, razlog, korisnika i vrijeme
**And** vidi prethodni automatski iznos ako postoji.

**Given** Grupa je više puta preračunata
**When** korisnik otvori povijest
**Then** vidi kronološke događaje s ulazima i rezultatom
**And** povijest je append-only i ne mijenja prethodne zapise.

**Given** korisnik pregledava razradu
**When** pokuša urediti cjenovnu stavku ili Paket
**Then** sustav ne dopušta izmjenu kroz razradu
**And** jedina dopuštena izmjena je ručna korekcija iz zasebne akcije.

### Story 3.6: Ručna korekcija i siguran preračun

**FRs:** FR-28

As a operater UŠP Ogulin,
I want ručno korigirati iznos Grupe uz obavezan razlog,
So that iznimke budu transparentne, a automatski izračun ostane provjerljiv.

**Acceptance Criteria:**

**Given** korisnik otvori Grupu
**When** unese ručni iznos i razlog te potvrdi
**Then** sustav sprema status `rucno`, ručni iznos u EUR, razlog, OS korisnika i vrijeme
**And** ukupna vrijednost Grupe koristi ručni iznos umjesto automatskog.

**Given** Grupa ima status `rucno`
**When** se promijeni datum, Cjenik ili Paket
**Then** sustav označava izračun zastarjelim i traži izričitu potvrdu preračuna
**And** ne prepisuje ručni iznos bez korisničke odluke.

**Given** korisnik potvrdi preračun nakon promjene ulaza
**When** izračun završi
**Then** sustav sprema novi rezultat i događaj preračuna
**And** prethodni ručni i automatski iznos ostaju u povijesti.

**Given** korisnik ukloni ručnu korekciju
**When** potvrdi povratak na automatski izračun
**Then** sustav ponovno izračuna Grupu iz trenutnih ulaza
**And** događaj uklanjanja ostaje u povijesti.

**Given** ista Grupa se preračunava više puta
**When** transakcija završi
**Then** postoji najviše jedan aktualni zapis `grupe_vrijednost` za tu Grupu
**And** ne nastaju duplicirani zbrojevi.

**Given** ručna korekcija je spremljena
**When** korisnik pregleda Cjenik i Paket
**Then** njihovi podaci ostaju nepromijenjeni
**And** korekcija je vidljiva isključivo na vrijednosti Grupe uz trag razloga.

## Epic 4: Skupni backfill i Excel regresija

Korisnik može pokrenuti izračun za sve prodane Grupe 2026., prekinuti i nastaviti bez ponovne obrade, dobiti izvještaj po statusu/razlogu i usporedbu s Excel baselineom. Epic je zaseban batch rizik i ne ovisi o Epicu 5.

**FRs covered:** FR-29, FR-30

### Story 4.1: Pokretanje backfilla za prodane Grupe 2026.

**FRs:** FR-29

As a operater UŠP Ogulin,
I want pokrenuti izračun za sve prodane Grupe 2026. uz jasan pregled opsega,
So that cijela godina bude obrađena bez ručnog otvaranja svake Grupe.

**Acceptance Criteria:**

**Given** korisnik otvori backfill
**When** odabere godinu 2026. i opseg prodanih Grupa
**Then** sustav prikaže pregled: 534 prodane Grupe, 129 neprodanih Grupa izvan opsega i 4 postojeće stare vrijednosti koje će se migrirati
**And** prije potvrde ne mijenja nijedan podatak.

**Given** korisnik odabere jedno Nadmetanje
**When** pokrene izračun
**Then** obrađuju se samo prodane Grupe tog Nadmetanja
**And** sve ostale Grupe ostaju nepromijenjene.

**Given** korisnik potvrdi pokretanje
**When** backfill započne
**Then** sustav stvara `backfill_run` sa statusom `u_toku`, parametrima opsega i vremenom početka
**And** obrađuje Grupe jednu po jednu, svaku u zasebnoj transakciji.

**Given** Grupa se obrađuje
**When** izračun završi za tu Grupu
**Then** sustav sprema njezin aktualni `grupe_vrijednost` zapis i razradu stavki
**And** prelazi na sljedeću Grupu bez ponovnog izračuna već obrađenih Grupa.

**Given** postoje 4 stare vrijednosti po retku
**When** backfill obrađuje te Grupe
**Then** stare vrijednosti se migriraju u novi model i preračunavaju kroz isti izračun
**And** stare per-row vrijednosti ostaju read-only i ne zbrajaju se dvaput.

**Given** neprodana Grupa je izvan opsega
**When** backfill radi
**Then** sustav je ne obrađuje i ne mijenja
**And** u izvještaju je jasno navedeno da je isključena.

**Given** backfill završi
**When** korisnik otvori izvještaj
**Then** vidi broj obrađenih Grupa, broj `izracunato`, `rucno` i `nije_izracunato`, razloge, ukupni iznos, trajanje i broj grešaka
**And** izvještaj je vezan uz konkretni `backfill_run`.

**Given** tijekom obrade jedna Grupa uzrokuje grešku
**When** transakcija te Grupe padne
**Then** ostale Grupe ostaju nepromijenjene i obrađene
**And** greška je vidljiva u izvještaju bez prekidanja cijelog runa.

### Story 4.2: Prekid, nastavak i ponovno pokretanje bez duplikata

**FRs:** FR-29

As a operater UŠP Ogulin,
I want sigurno prekinuti i nastaviti backfill,
So that dugi izračun ne mora počinjati od nule i ne stvara duple vrijednosti.

**Acceptance Criteria:**

**Given** backfill je u statusu `u_toku`
**When** korisnik zatraži prekid
**Then** sustav dovrši tekuću Grupu, postavi run u status `prekinut` i sačuva već obrađene Grupe
**And** nijedna Grupa ne ostaje djelomično zapisana.

**Given** run je `prekinut`
**When** korisnik pokrene nastavak
**Then** sustav obrađuje samo preostale Grupe iz istog opsega
**And** ne obrađuje ponovno Grupe koje su već uspješno završene.

**Given** aplikacija se neočekivano zatvori tijekom obrade
**When** korisnik ponovno otvori backfill
**Then** run je vidljiv kao prekinut ili nedovršen
**And** nastavak ne stvara duple zapise za Grupe koje su već commitane.

**Given** Grupa je završena u prethodnom runu
**When** se pokrene novi run istog opsega
**Then** sustav ne stvara duplikat `grupe_vrijednost` zapisa
**And** aktualni zapis i povijest događaja ostaju konzistentni.

**Given** Grupa ima status `rucno`
**When** backfill je obrađuje
**Then** sustav ne prepisuje ručni iznos
**And** Grupu broji kao preskočenu/ručnu u izvještaju.

**Given** Grupa je prethodno pala zbog greške
**When** korisnik odabere ponovni pokušaj
**Then** sustav je ponovno obrađuje bez utjecaja na uspješne Grupe
**And** rezultat ponovnog pokušaja ulazi u novo stanje izvještaja.

### Story 4.3: Excel regresijska usporedba

**FRs:** FR-30

As a operater UŠP Ogulin,
I want usporediti backfill s Excel baselineom,
So that mogu potvrditi da novi izračun ne odstupa neočekivano od postojeće analize.

**Acceptance Criteria:**

**Given** postoji završeni backfill i učitan Excel baseline
**When** korisnik otvori regresijsku usporedbu
**Then** vidi ukupni iznos backfilla, baseline iznos i apsolutnu/relativnu razliku
**And** vidi broj Grupa uključenih u usporedbu.

**Given** baseline iznosi približno 2.386.629,87 EUR
**When** se prikaže usporedba
**Then** baseline je jasno označen kao regresijska referenca, ne kao produkcijski izvor
**And** sustav ga ne prepisuje rezultatima backfilla.

**Given** postoje razlike po Grupama
**When** korisnik otvori detalj
**Then** vidi Grupe s razlikom, iznose i status izračuna
**And** svaka razlika je klasificirana kao objašnjiva ili neobjašnjiva
**And** može filtrirati samo Grupe s razlikom.

**Given** Grupa nije izračunata
**When** se računa usporedba
**Then** Grupa se ne tretira kao nula u zbroju
**And** posebno je prikazana kao izostavljena/neizračunata.

**Given** Excel baseline nedostaje ili nije čitljiv
**When** korisnik otvori usporedbu
**Then** sustav prikazuje jasnu grešku
**And** ne prikazuje lažnu razliku ni prazan uspjeh.

**Given** usporedba je prikazana
**When** korisnik pregleda rezultat
**Then** svaka razlika je objašnjiva kroz razradu Grupe ili status
**And** nema automatskog prihvaćanja ni skrivanja odstupanja.

## Epic 5: Pokrivenost, filteri i Excel izvoz

Korisnik može na dashboardu i u izvozu vidjeti Pokrivenost, Vrijednost na p.s. i Plaćeno više za odabrani filtar, uz jasan broj izostavljenih Grupa. Epic koristi podatke iz Epica 3; Epic 4 daje puni skup.

**FRs covered:** FR-31, FR-32, FR-33

### Story 5.1: Pokrivenost i Plaćeno više na dashboardu

**FRs:** FR-31

As a operater UŠP Ogulin,
I want vidjeti koliko je Grupa obrađeno i kolika je vrijednost samo obrađenih Grupa,
So that ne pomiješam stvarni iznos s neizračunatim Grupama.

**Acceptance Criteria:**

**Given** korisnik otvori dashboard za odabranu godinu
**When** postoje prodane Grupe
**Then** vidi Pokrivenost kao broj obrađenih Grupa / ukupno prodanih Grupa i postotak
**And** kao obrađene se broje Grupe sa statusom `izracunato` ili `rucno`.

**Given** postoje neizračunate Grupe
**When** dashboard prikazuje Pokrivenost
**Then** one se broje u nazivniku i u broju izostavljenih
**And** prikazuje se njihov Izlicitirano, ali ne ulazi u zbroj Vrijednosti na p.s.

**Given** postoje obrađene Grupe
**When** dashboard računa Vrijednost na p.s.
**Then** svaka Grupa ulazi u zbroj točno jednom, bez zbrajanja po stavkama Paketa
**And** ručno korigirane Grupe ulaze sa svojim ručnim iznosom.

**Given** postoje obrađene Grupe s podacima o plaćanju
**When** dashboard računa Plaćeno više
**Then** uključuje samo obrađene Grupe
**And** jasno označava da se neizračunate Grupe ne mogu uključiti u taj iznos.

**Given** nema prodanih Grupa u opsegu
**When** korisnik otvori dashboard
**Then** prikazuje 0 / 0 i prazno stanje
**And** ne dolazi do dijeljenja s nulom ni prikaza lažnog postotka.

**Given** postoje neizračunate Grupe
**When** korisnik klikne na broj izostavljenih
**Then** otvara se filtrirani popis tih Grupa s razlogom
**And** korisnik može odmah otvoriti Grupu i popraviti uzrok.

### Story 5.2: Filteri i agregacije

**FRs:** FR-32

As a operater UŠP Ogulin,
I want filtrirati Grupe i odmah vidjeti usklađene zbrojeve,
So that mogu analizirati dio godine bez ručnog zbrajanja i bez nejasnih ukupnih brojeva.

**Acceptance Criteria:**

**Given** korisnik je na dashboardu
**When** odabere godinu, Nadmetanje, JLS/šumariju, Grupu, vrstu drva, sortiment/KDS, kupca, status ili razlog
**Then** svi prikazi, kartice i tablica koriste isti filtrirani skup podataka
**And** Pokrivenost, Vrijednost na p.s. i Plaćeno više su međusobno usklađeni.

**Given** korisnik promijeni filtar
**When** se prikaz osvježi
**Then** zbrojevi se računaju iz istog read modela, bez zbrajanja po pojedinačnim stavkama Paketa
**And** nema razlike između kartice i tablice za isti filtar.

**Given** filtar isključi sve Grupe
**When** se prikaže rezultat
**Then** sustav prikazuje prazno stanje i nulte zbrojeve
**And** ne prikazuje grešku ni podatke izvan filtra.

**Given** korisnik filtrira po statusu `nije_izracunato`
**When** otvori tablicu
**Then** vidi samo neizračunate Grupe s razlogom
**And** iznos je prazan, a ne nula.

**Given** korisnik filtrira po statusu `rucno`
**When** otvori tablicu
**Then** vidi ručne iznose i razlog korekcije
**And** može otvoriti razradu Grupe.

**Given** korisnik podijeli ili osvježi stranicu
**When** filtar je aktivan
**Then** odabrani filtar se može sačuvati u URL-u
**And** ponovno otvaranje prikazuje isti skup podataka.

### Story 5.3: Excel izvoz s metapodacima izračuna

**FRs:** FR-33

As a operater UŠP Ogulin,
I want izvesti filtrirani pregled u Excel,
So that mogu podijeliti isti skup podataka i dokazati kako je izračun nastao.

**Acceptance Criteria:**

**Given** korisnik ima aktivan filtar na dashboardu
**When** pokrene Excel izvoz
**Then** izvoz sadrži iste Grupe i iste zbrojeve kao filtrirani dashboard
**And** sadrži sažetak Pokrivenosti, broj izostavljenih Grupa i ukupnu vrijednost.

**Given** izvoz sadrži Grupe
**When** korisnik otvori datoteku
**Then** svaki redak sadrži identifikaciju Grupe, status, razlog, Vrijednost na p.s. i Plaćeno više gdje postoje
**And** ručno korigirane Grupe su označene kao `rucno` uz razlog.

**Given** izvoz sadrži podatke o kupcu
**When** korisnik otvori datoteku
**Then** OIB je sakriven prema postojećem PRD pravilu
**And** ostali podaci iz filtriranog pregleda ostaju dostupni.

**Given** Grupa nije izračunata
**When** ulazi u izvoz
**Then** ima status i razlog, a iznos je prazan
**And** nije prikazana kao nula niti ulazi u zbroj.

**Given** izvoz je generiran
**When** korisnik pregleda zaglavlje
**Then** vidi datum/vrijeme izvoza, aktivne filtre i korištenu verziju Cjenika tamo gdje je primjenjivo
**And** izvoz ne sadrži lozinke, tokene ni osjetljive konfiguracije.

**Given** izvozna ćelija počinje znakom formule
**When** se datoteka otvori u Excelu
**Then** tekstualne vrijednosti su zaštićene od formula injection
**And** sadržaj ostaje čitljiv kao tekst.

**Given** nema podataka za odabrani filtar
**When** korisnik pokrene izvoz
**Then** sustav prikazuje jasnu poruku ili generira datoteku sa zaglavljem i nultim sažetkom
**And** ne stvara datoteku s podacima izvan filtra.
