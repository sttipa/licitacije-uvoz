---
title: Cjenik → automatska vrijednost na p.s.
status: draft
created: 2026-12-13
updated: 2026-12-14
---

# PRD: Cjenik → automatska vrijednost na p.s.
*Radni naslov — potvrditi.*

## 0. Svrha dokumenta

Ovaj PRD definira inkrement postojećeg internog alata UŠP Ogulin: automatski izračun **Vrijednosti na p.s.** za prodane Grupe iz službenog Cjenika HŠ i rekapitulacija sortimenata iz Paketa, uz ručnu korekciju kao rezervu. Nadograđuje finalni PRD `prd-nadmetanja-ogulin-2026-12-09`, mijenja njegov ne-cilj „ne računa automatski franko šumsku cestu” i nastavlja numeraciju zahtjeva (FR-20 dalje) te korisničkih tokova (UJ-4 dalje). Namijenjen je vlasniku alata i developeru koji implementira inkrement; tehnička arhitektura nije propisana. Ulazi: razgovor s korisnikom (2026-12-13/14), postojeći PRD, stari alat `lic_cjenik.py`, Cjenici listopad 2025 i travanj 2026 (PDF + DBF), ZIP Paketi s portala i Excel baseline `Izračun_LIC_ANALIZA` (list SVE).

## 1. Vizija

UŠP Ogulin danas zna koliko je izlicitirao na nadmetanjima, ali ne zna sustavno koliko bi ta ista drvna masa vrijedila po fiksnim cijenama na paritetu šumska cesta. Taj se broj povremeno računa ručno u Excelu (stupac O, „Vrijednost na p.s.”), pa je usporedba „koliko smo zaradili nadmetanjem umjesto prodaje po fiksnim ugovorima” nepouzdana i spora.

Ovaj inkrement automatizira taj izračun: za svaku prodanu Grupu sustav pronalazi pripadajući Paket, čita rekapitulaciju sortimenata, pronalazi odgovarajuće Stavke cjenika na paritetu Šumska cesta i zbraja vrijednost. Rezultat ulazi u postojeće filtere, dashboard i Excel izvoz, uz jasnu pokrivenost („vrijednost izračunata za X/Y grupa”) kako se izlicitirano i Plaćeno više ne bi uspoređivali s nepotpunim skupom.

Cilj je da korisnik jednim pokretanjem dobije vrijednost za sve prodane Grupe 2026., da svaki automatski izračun ima provjerljiv trag do retka rekapitulacije i Cjenika, te da sporne situacije (nepoznata vrsta, konflikt naziva i šifre, nedostupan Paket) budu vidljive i rješive — bez tihog nagađanja.

## 2. Ciljni korisnik

### 2.1 Poslovi koje treba obaviti (JTBD)

- Kad završi nadmetanje, želim automatski dobiti Vrijednost na p.s. za prodane Grupe kako je ne bih prepisivao iz Cjenika u Excel.
- Kad analiziram godinu, želim vidjeti Plaćeno više po šumariji, vrsti, sortimentu/KDS-u i kupcu, uz podatak za koliko je Grupa vrijednost stvarno izračunata.
- Kad izračun ne može biti pouzdan (nema Paketa, nema cijene, konflikt), želim to jasno vidjeti i ručno upisati ukupnu vrijednost uz razlog.
- Kad se Cjenik ili Paket promijeni, želim ponovno izračunati bez gubitka svojih ručnih korekcija i bez tihog prepisivanja.
- Kad izađe novo izdanje Cjenika, kao Administrator ga želim sam uvesti i aktivirati bez developera.
- Kad brojke idu dalje, želim izvesti vrijednost, status izračuna i razlog neizračuna zajedno s ostalim podacima.

### 2.2 Ne-korisnici (v1)

- Drugi UŠP-ovi; v1 je fiksno UŠP Ogulin.
- Vanjski ponuditelji i javnost.
- Korisnici koji trebaju ugovaranje, fakturiranje ili dispoziciju.
- Korisnici koji žele proizvoljno uređivati pojedine cijene; Administrator može uvesti novo službeno izdanje, ali ne mijenja cijene izvan njega.

### 2.3 Ključni korisnički tokovi

- **UJ-4. Korisnik pokreće skupni izračun za sve prodane Grupe 2026.**
  - **Persona + kontekst:** vlasnik alata želi jednokratno pokriti sve dosadašnje prodane Grupe (trenutačno 534, od kojih 4 imaju stari automatski/test izračun koji će se preračunati).
  - **Ulazno stanje:** aplikacija je otvorena, odabrana je 2026.; većina Grupa nema Vrijednost na p.s.
  - **Put:** korisnik odabire „Izračunaj sve nedostajuće”; upisuje pristupne podatke za `prodaja.hrsume.hr` (ne spremaju se); sustav preuzima Pakete za nadmetanja 2026., predlaže parove Paket↔Grupa, korisnik potvrđuje/ispravlja parove, pregledava sažetak i rješava konflikte ili nepoznate vrste.
  - **Vrhunac:** sustav prikazuje pokrivenost (npr. 512/534), ukupnu Vrijednost na p.s., ukupno Plaćeno više i regresijsku usporedbu s Excel baselineom; svaka neizračunata Grupa ima razlog.
  - **Rješenje:** statusi i tragovi su spremljeni; ponovno pokretanje obrađuje samo nedostajuće Grupe.
  - **Rubni slučaj:** ako prijava ne uspije ili Paket ne postoji, skupni izračun se ne prekida; pogođene Grupe ostaju „Nije izračunato” i mogu se ručno urediti.

- **UJ-5. Korisnik računa vrijednost za novo nadmetanje.**
  - **Persona + kontekst:** nakon uvoza Zapisnika za novo nadmetanje, korisnik želi odmah dodati vrijednost.
  - **Ulazno stanje:** nadmetanje i prodane Grupe su uvezeni; Paketi još nisu pridruženi.
  - **Put:** korisnik otvara nadmetanje i odabire „Izračunaj vrijednost na p.s.”; sustav preuzima Pakete samo za to nadmetanje, predlaže parove, korisnik pregledava razradu po stavkama i potvrđuje izračun.
  - **Vrhunac:** Grupe dobivaju status „Izračunato” ili „Ručno”; dashboard se odmah ažurira.
  - **Rješenje:** korisnik može otvoriti razradu bilo koje Grupe i vidjeti Paket, Cjenik i svaki upareni redak.
  - **Rubni slučaj:** ako dvije Grupe imaju istu ukupnu količinu, sustav traži izričit odabir para umjesto da nagađa.

- **UJ-6. Korisnik analizira zaradu nadmetanjem uz pokrivenost.**
  - **Persona + kontekst:** korisnik želi odgovoriti koliko je nadmetanje donijelo iznad fiksnih cijena za odabranu šumariju ili sortiment.
  - **Ulazno stanje:** dio Grupa ima Vrijednost na p.s.; dio je neizračunat.
  - **Put:** korisnik filtrira po šumariji, vrsti, sortimentu/KDS-u ili kupcu; gleda Izlicitirano, Vrijednost na p.s. i Plaćeno više; uključuje prikaz statusa izračuna.
  - **Vrhunac:** vidi agregat samo za valorizirane Grupe, uz broj izostavljenih Grupa i njihovo izlicitirano.
  - **Rješenje:** izvozi filtrirani pregled u Excel s uključenim statusom i razlogom neizračuna.
  - **Rubni slučaj:** ako u filtru nema nijedne valorizirane Grupe, prikazuje se „nema podataka”, a ne nula.

- **UJ-7. Korisnik ručno ispravlja vrijednost i kasnije ponovno računa.**
  - **Persona + kontekst:** korisnik zna da je automatski izračun nemoguć ili netočan za jednu Grupu.
  - **Ulazno stanje:** Grupa je „Nije izračunato” ili „Izračunato”.
  - **Put:** korisnik otvara Grupu, odabire ručnu korekciju ukupne vrijednosti, upisuje iznos i razlog.
  - **Vrhunac:** Grupa prelazi u „Ručno”; datum, razlog i korisnik su spremljeni.
  - **Rješenje:** pri kasnijem preračunu, ako se automatska vrijednost razlikuje, sustav pita „zadrži ručni unos / upiši preračunato”; ništa se ne prepisuje tiho.

- **UJ-8. Administrator uvozi novi Cjenik.**
  - **Persona + kontekst:** Administrator dobije novo službeno izdanje Cjenika HŠ i mora ga staviti u alat bez developera.
  - **Ulazno stanje:** postojeće verzije Cjenika su aktivne za svoja razdoblja; nova verzija još nije u sustavu.
  - **Put:** Administrator otvara administratorski uvoz, odabire datoteku, unosi naziv i datum primjene, pokreće validaciju kontrolnih uzoraka i potvrđuje aktivaciju.
  - **Vrhunac:** nova verzija je spremljena i od tog datuma se koristi za odabir Cjenika; prethodne verzije ostaju nepromijenjene.
  - **Rješenje:** ako validacija ne prođe, verzija se ne aktivira i prikazuje se razlog; nema tihog fallbacka na stariji Cjenik.
  - **Rubni slučaj:** dvije verzije s istim datumom primjene nisu dopuštene; Administrator mora ispraviti datum ili povući nacrt.

## 3. Rječnik

Ovaj Rječnik proširuje Rječnik postojećeg PRD-a. Termini se u cijelom dokumentu koriste točno ovako.

- **Cjenik** — službeni cjenik HŠ glavnih šumskih proizvoda s datumom primjene. U v1 su obuhvaćena dva izdanja: **Cjenik listopad 2025** (primjenjuje se od 21.10.2025.) i **Cjenik travanj 2026** (primjenjuje se od 10.4.2026.), a Administrator može uvesti i nova izdanja.
- **Administrator** — korisnik koji smije uvesti, validirati i aktivirati Cjenik; u v1 je to jedina administratorska ovlast, ostali korisnici Cjenik samo koriste.
- **Stavka cjenika** — redak Cjenika određen vrstom drva, sortimentom i razredom, s cijenom na paritetu **Šumska cesta**.
- **Šumska cesta** — cjenovni paritet koji se koristi za Vrijednost na p.s.; u DBF izvozu to je polje `CIJENA`, četvrta od šest cjenovnih kolona.
- **Rekapitulacija** — PDF „PRIPREMA LICITACIJE” unutar Paketa, s recima sortimenata, razreda i količina.
- **Paket** — ZIP datoteka preuzeta s `prodaja.hrsume.hr` za jednu Partiju; sadrži Rekapitulaciju i popis pločica. U v1 vrijedi: jedan Paket odgovara jednoj prodanoj Grupi.
- **Partija** — oznaka Paketa/Grupe na portalu, koristi se pri predlaganju para Paket↔Grupa.
- **Popis pločica** — drugi PDF u Paketu; služi samo kao kontrola, ne kao izvor vrijednosti.
- **Vrijednost na p.s.** — fiksna ugovorna vrijednost Grupe: zbroj količina iz Rekapitulacije pomnoženih cijenama Šumska cesta iz odgovarajućih Stavki cjenika, ili ručno upisani ukupni iznos. Grupa može imati više stavki; Vrijednost na p.s. je grupni zbroj, a razrada po stavkama služi provjeri. U postojećem alatu i Excelu to je polje „Franko šumska cesta (ukupno)” / stupac O.
- **Plaćeno više** — `Izlicitirano − Vrijednost na p.s.` za Grupu ili agregat; prikazuje se samo za Grupe koje imaju obje vrijednosti.
- **Status izračuna** — stanje Vrijednosti na p.s. po Grupi: **Izračunato**, **Ručno** ili **Nije izračunato**.
- **Razlog neizračuna** — objašnjenje uz status Nije izračunato: nema Paketa, nema para, nema cijene, nema Cjenika za datum, nema datuma nadmetanja, neriješen konflikt ili neriješena vrsta.
- **Pokrivenost** — broj Grupa sa statusom Izračunato ili Ručno podijeljen ukupnim brojem prodanih Grupa u promatranom skupu.
- **Trag izračuna** — zapis koji povezuje Grupu s Paketom, Cjenikom, retcima Rekapitulacije, uparenim Stavkama cjenika, cijenama i vremenom izračuna.
- **Trag ručne korekcije** — datum, razlog i korisnik uz ručno upisanu Vrijednost na p.s.
- **Konflikt naziv/šifra** — situacija u kojoj se naziv sortimenta iz Rekapitulacije ne slaže sa šifrom sortimenta pročitanom OCR-om; ne rješava se automatski.
- **Neriješena vrsta** — vrsta drva iz Rekapitulacije koja ne postoji u odabranom Cjeniku ili nije jednoznačno prepoznata.
- **Datum otvaranja** — datum otvaranja nadmetanja; koristi se za odabir Cjenika koji je na taj datum na snazi.
- **Trupci** — sortimenti čija cijena ovisi o razredu (promjer/kvaliteta); cijene se čitaju po retku Rekapitulacije.
- **Ostali sortimenti** — ogrjev, celuloza, sječka i slično; cijena je jedinstvena po sortimentu, bez razreda.

## 4. Značajke

### 4.1 Cjenici, datumi i odabir verzije

**Opis:** Sustav mora znati koja je verzija Cjenika važeća za pojedino Nadmetanje i odbijati neispravne izvore. Cjenik listopad 2025 primjenjuje se od 21.10.2025., a Cjenik travanj 2026 od 10.4.2026. Za 2026. nadmetanja to znači: JN 2026-01 do 2026-12 koriste listopadski, a JN 2026-13 do 2026-47 travanjski Cjenik. Realizira UJ-4, UJ-5.

**Funkcionalni zahtjevi:**

#### FR-20: Uvoz i verzioniranje Cjenika

Administrator može uvesti Cjenik listopad 2025, Cjenik travanj 2026 i nova službena izdanja kao odvojene verzije s datumom primjene i Stavkama cjenika na paritetu Šumska cesta.

**Posljedice (testabilno):**
- Samo Administrator pokreće uvoz i aktivaciju Cjenika; ostali korisnici Cjenik koriste, ali ga ne mogu mijenjati.
- Administrator unosi naziv, datum primjene i izvor; u v1 se Cjenik uvozi iz DBF-a uz fiksne PDF kontrolne uzorke, a službeni PDF se sprema uz verziju za reviziju; prije aktivacije vidi sažetak verzije i rezultat validacije.
- Svaka verzija ima naziv, datum primjene i izvor te se ne može zamijeniti drugom bez izričitog administratorskog postupanja.
- Svaka Stavka cjenika sadrži vrstu, sortiment, razred i cijenu Šumska cesta; cijene su u EUR i po jedinici koja je označena u Cjeniku.
- Uvoz se odbija ako kontrolni uzorci ne odgovaraju službenom PDF-u; datoteka `cjenikSD_listopad_2025.DBF` ne smije se koristiti jer sadrži uglavnom travanjske cijene.
- Dvije verzije s istim datumom primjene nisu dopuštene; nacrt se može spremiti, ali se u izračunu koristi samo aktivirana verzija.
- Ako za Nadmetanje nema važećeg Cjenika, sustav ne koristi stariji Cjenik kao fallback.

#### FR-21: Datum otvaranja i odabir Cjenika

Sustav može dohvatiti Datum otvaranja iz arhive portala, spremiti ga uz Nadmetanje i odabrati Cjenik koji je na taj datum na snazi.

**Posljedice (testabilno):**
- Za odabrano Nadmetanje prikazuje se Datum otvaranja i Cjenik koji će se primijeniti.
- Cjenik se bira kao najnovija verzija čiji je datum primjene ≤ Datum otvaranja.
- Ako Datum otvaranja nedostaje, Grupe dobivaju status Nije izračunato s razlogom „nema datuma nadmetanja”; ako nema Cjenika, razlog je „nema Cjenika za datum”.
- Promjena Datuma otvaranja mijenja odabir Cjenika samo uz ponovni izračun i uz vidljivo upozorenje.

**Napomene:** Postojeći podaci imaju `datum_nadmetanja = NULL` za sva nadmetanja, pa je dohvat datuma preduvjet za backfill. Arhiva portala daje datume otvaranja (npr. JN 2026-02 = 23.1.2026.; JN 2026-13 = 10.4.2026.; JN 2026-46 = 11.12.2026.).

### 4.2 Preuzimanje Paketa i uparivanje s Grupama

**Opis:** Paketi se preuzimaju s `prodaja.hrsume.hr` nakon prijave korisničkim računom. Sustav za odabrani UŠP i Nadmetanje dohvaća popis Paketa i preuzima ZIP datoteke, a zatim predlaže parove Paket↔Grupa na temelju ukupne količine i naziva. Korisnik potvrđuje ili ispravlja parove. Realizira UJ-4, UJ-5.

**Funkcionalni zahtjevi:**

#### FR-22: Prijava i preuzimanje Paketa

Korisnik može unijeti pristupne podatke za `prodaja.hrsume.hr`, odabrati UŠP Ogulin i Nadmetanje te preuzeti sve dostupne Pakete za to Nadmetanje.

**Posljedice (testabilno):**
- Lozinka se ne sprema na disk; sesija se koristi samo za preuzimanje.
- Sustav prikazuje broj pronađenih Paketa, broj preuzetih i broj preskočenih (već postojećih) te jasnu grešku pri neuspjeloj prijavi.
- Ako za Grupu ne postoji Paket, Grupa ostaje Nije izračunato s razlogom „nema Paketa”; preuzimanje ostalih se nastavlja.
- Već preuzeti Paket se ponovno koristi; ponovno preuzimanje je moguće samo izričitom akcijom.

#### FR-23: Predlaganje i potvrda para Paket↔Grupa

Sustav može predložiti par Paket↔Grupa na temelju ukupne količine i naziva te tražiti potvrdu ili ispravak.

**Posljedice (testabilno):**
- Jedan Paket može biti dodijeljen najviše jednoj Grupi i obrnuto.
- Ako je par jednoznačan, sustav ga prikazuje predloženog, ali ga korisnik mora potvrditi prije izračuna.
- Ako više Paketa ili Grupa ima istu ukupnu količinu, sustav traži izričit odabir i ne nagađa.
- Ako se ukupna količina Paketa ne slaže s količinom Grupe, sustav prikazuje razliku i traži potvrdu; potvrđeni par se računa, a nesklad se bilježi u Trag izračuna.
- Potvrđeni par se pamti za kasnije izračune; korisnik ga može promijeniti uz ponovni izračun.
- Grupa bez potvrđenog para dobiva status Nije izračunato s razlogom „nema para”.

### 4.3 Izračun Vrijednosti na p.s.

**Opis:** Vrijednost se računa po svakom retku Rekapitulacije: količina × cijena Šumska cesta za vrstu, sortiment i razred tog retka. Grupa može sadržavati više vrsta, pa se cijena ne smije birati prema „vrsti Grupe”. Trupci se cijene po razredu, a Ostali sortimenti jedinstvenom cijenom sortimenta. Rezultat je zbroj redaka, uz puni Trag izračuna. Realizira UJ-4, UJ-5, UJ-7.

**Funkcionalni zahtjevi:**

#### FR-24: Izračun po retku Rekapitulacije

Sustav može za svaki redak Rekapitulacije pronaći odgovarajuću Stavku cjenika i izračunati vrijednost retka, a zatim zbrojiti vrijednosti u Vrijednost na p.s. Grupe.

**Posljedice (testabilno):**
- Svaki redak ima količinu, vrstu, sortiment, razred, uparenu Stavku cjenika, cijenu Šumska cesta i vrijednost retka.
- Grupa s više vrsta dobiva zbroj svih redaka; cijena se određuje po retku, ne po vrsti Grupe.
- Za Trupce se razred uzima iz retka Rekapitulacije; za Ostale sortimente koristi se jedinstvena cijena sortimenta.
- Popis pločica ne ulazi u izračun; koristi se samo za kontrolu.
- Sve količine su u m³, a cijene u EUR/m³. Vrijednost svakog retka zaokružuje se na dvije decimale, a Vrijednost na p.s. Grupe je zbroj tako zaokruženih vrijednosti redaka.
- Ako barem jedan redak nije pouzdano uparen, Grupa ne dobiva automatski ukupni iznos; vidi FR-25 i FR-26.

#### FR-25: Statusi izračuna i razlozi

Sustav može svakoj Grupi dodijeliti Status izračuna i Razlog neizračuna te nastaviti obradu ostalih Grupa.

**Posljedice (testabilno):**
- Status je točno jedan od: Izračunato, Ručno, Nije izračunato.
- Grupa je Izračunato samo ako su svi retci Rekapitulacije pouzdano upareni i Cjenik je određen.
- Grupa je Nije izračunato ako nedostaje Paket, par, cijena, Cjenik, Datum otvaranja ili ako postoji neriješen konflikt/vrsta.
- Neizračunata Grupa nema djelomični automatski ukupni iznos; može dobiti Ručno upisan iznos.
- Greška na jednoj Grupi ne prekida obradu preostalih Grupa.

#### FR-26: Konflikti i neriješene vrste

Sustav može zaustaviti automatski izračun spornog retka i ponuditi korisniku izričit odabir za Konflikt naziv/šifra ili Neriješenu vrstu.

**Posljedice (testabilno):**
- Kod Konflikta naziv/šifra korisnik bira je li ispravan naziv sortimenta ili OCR šifra; izbor se bilježi u Trag izračuna.
- Kod Neriješene vrste prikazuje se popis vrsta iz odabranog Cjenika; odabir vrijedi za taj redak/Grupu i ne stvara globalno pamćenje vrste.
- GLUHAĆ se može ponuditi kao „Javor ostali – ACER sp.” (šifra 07), ali se ne smije automatski primijeniti bez potvrde.
- Ako korisnik odustane ili nema odgovarajuće vrste, Grupa ostaje Nije izračunato s razlogom „neriješen konflikt” ili „neriješena vrsta”.
- Sustav ne smije tiho dati prednost nazivu ni šifri.

#### FR-27: Trag izračuna i pregled razrade

Korisnik može otvoriti razradu Vrijednosti na p.s. za pojedinu Grupu i vidjeti cijeli put od Paketa do iznosa.

**Posljedice (testabilno):**
- Razrada prikazuje Paket, Cjenik i njegov datum primjene, retke Rekapitulacije, uparene Stavke cjenika, cijene, količine, vrijednosti redaka i ukupno.
- Vrijednost na p.s. i Status izračuna prikazuju se na razini Grupe; razrada po stavkama je read-only i služi provjeri.
- Razrada prikazuje Status izračuna, Razlog neizračuna i Trag ručne korekcije kad postoji.
- Trag izračuna ostaje dostupan i nakon ponovnog izračuna, uz oznaku koja je verzija aktualna.
- Razrada je read-only; jedine akcije su rješavanje konflikta i ručna korekcija na razini Grupe.

#### FR-28: Ručna korekcija i preračun

Korisnik može ručno upisati ukupnu Vrijednost na p.s. za bilo koju Grupu, uz obavezan razlog, te kasnije sigurno ponovno izračunati.

**Posljedice (testabilno):**
- Vrijednost na p.s. sprema se na razini Grupe; pojedine stavke služe razradi i provjeri.
- Ručni unos mijenja Status izračuna u Ručno i sprema datum, razlog i korisnika iz OS sesije. `[ASSUMPTION: u lokalnom alatu „tko” je OS korisnik.]`
- Ručna korekcija je samo na razini ukupne vrijednosti Grupe; pojedine stavke se ne uređuju ručno.
- Ako preračun daje različitu vrijednost od ručne, sustav prikazuje dijalog „zadrži ručni unos / upiši preračunato”; bez odabira se ništa ne mijenja.
- Postojeće 4 vrijednosti po stavkama tretiraju se kao stari automatski/test izračun; novi izračun ih zamjenjuje, a stari iznosi ostaju u Tragu izračuna.
- Ručni iznos smije biti veći ili manji od Izlicitiranog; sustav ne blokira negativno Plaćeno više.

#### FR-29: Pokretanje izračuna po nadmetanju i skupno

Korisnik može pokrenuti izračun za jedno Nadmetanje ili za sve prodane Grupe 2026. kojima Vrijednost na p.s. nedostaje.

**Posljedice (testabilno):**
- Izračun je zasebna korisnička akcija nakon uvoza Zapisnika; ne pokreće se automatski tijekom uvoza.
- Skupni izračun obuhvaća sve prodane Grupe 2026. (trenutačno 534) i ne dira neprodane Grupe.
- Izračun je prekidiv i nastavlja se bez ponovne obrade već izračunatih Grupa, osim ako korisnik izričito zatraži preračun.
- Na kraju se prikazuje izvještaj: broj Izračunato, Ručno i Nije izračunato, razlozi, ukupna Vrijednost na p.s. i trajanje.
- Skupni izračun ne staje na prvoj grešci; sve greške su vidljive u izvještaju.

#### FR-30: Regresijska provjera prema Excel baselineu

Sustav može usporediti rezultat skupnog izračuna s postojećim Excel baselineom za 2026. i prikazati razlike.

**Posljedice (testabilno):**
- Izvještaj prikazuje ukupnu Vrijednost na p.s. za 2026. i referentni iznos ~2.386.629,87 EUR iz Excela.
- Razlike se prikazuju po Grupi i klasificiraju kao objašnjive (ručna korekcija, neriješen konflikt, nedostupan Paket) ili neobjašnjive.
- Excel baseline nije izvor istine i ne prepisuje izračun; služi samo kao kontrola.
- Neobjašnjiva razlika mora biti vidljiva prije nego se izračun proglasi završenim.

### 4.4 Pregledi, dashboard i izvoz

**Opis:** Vrijednost na p.s. mora ući u sve postojeće filtere i agregacije, ali tako da nepotpuna pokrivenost bude vidljiva. Realizira UJ-6.

**Funkcionalni zahtjevi:**

#### FR-31: Pokrivenost i Plaćeno više na dashboardu

Sustav može na dashboardu prikazati Pokrivenost i Plaćeno više samo za Grupe koje imaju Vrijednost na p.s.

**Posljedice (testabilno):**
- Dashboard prikazuje „Vrijednost izračunata za X/Y grupa”.
- Ukupna Vrijednost na p.s. i Plaćeno više zbrajaju samo Grupe sa statusom Izračunato ili Ručno.
- Grupni iznos se u agregatima broji jednom po Grupi, ne po stavci; inače bi se Grupe s više stavki dvostruko zbrajale.
- Prikazuje se broj izostavljenih Grupa i njihovo ukupno Izlicitirano kako se ne bi stvorio dojam da je obuhvaćeno sve.
- Nakon izračuna dashboard se osvježava bez ručnog reloada. `[ASSUMPTION: dovoljno je osvježiti pri povratku na dashboard.]`

#### FR-32: Filteri i agregacije

Sustav može koristiti Vrijednost na p.s. u svim postojećim filterima i agregacijama: nadmetanje, šumarija, vrsta drva, sortiment/KDS, kupac i godina.

**Posljedice (testabilno):**
- Agregati prikazuju Vrijednost na p.s. i Plaćeno više za valorizirane Grupe, uz Pokrivenost za isti filtar.
- Neizračunate Grupe se ne tretiraju kao nula; izostavljaju se iz zbroja i broje se u pokrivenosti.
- Postoji filtar Status izračuna (Izračunato / Ručno / Nije izračunato).
- Promjena filtera ne mijenja Status izračuna niti ručne vrijednosti.

#### FR-33: Excel izvoz s metapodacima izračuna

Korisnik može izvesti filtrirani pregled u Excel s Vrijednošću na p.s., Statusom izračuna i Razlogom neizračuna.

**Posljedice (testabilno):**
- Izvoz poštuje aktivne filtere i godinu.
- Izvoz sadrži barem: Nadmetanje, Grupu, količinu, Izlicitirano, Vrijednost na p.s., Plaćeno više, Status izračuna, Razlog neizračuna, verziju Cjenika i napomenu ručne korekcije.
- Izvoz sadrži sažetak Pokrivenosti za izvezeni skup.
- Izvoz ne uključuje OIB ako je sakriven prema postojećem PRD-u.

## 5. Ne-ciljevi (eksplicitno)

- Nije automatsko preuzimanje ili održavanje Cjenika s portala HŠ; v1 koristi dva dostavljena izdanja.
- Nije zakazani/pozadinski izračun (cron); izračun pokreće korisnik.
- Nije potpuna zamjena ručne korekcije; ručni unos ostaje rezerva i izlaz za sporne Grupe.
- Ne uređuju se pojedini retci Rekapitulacije ručno; ručna korekcija je na razini ukupne Grupe.
- Ne pamte se globalna mapiranja nepoznatih vrsta; svaki slučaj je izričit odabir.
- Ne rješavaju se Konflikti naziv/šifra automatski ni tihim prioritetom.
- Ne obrađuju se neprodane Grupe, drugi UŠP-ovi ni druge godine u v1.
- Nije ugovaranje, fakturiranje, dispozicija ni otprema.
- Ne spremaju se pristupni podaci za portal.
- Ne koristi se Popis pločica za izračun vrijednosti.
- Ne uvodi se puna matrica rola ni višekorisničko odobravanje; uvodi se samo Administrator za uvoz i aktivaciju Cjenika.

## 6. Opseg MVP-a

### 6.1 U opsegu

- Administratorski uvoz i verzioniranje Cjenika listopad 2025, travanj 2026 i novih službenih izdanja, s cijenama Šumska cesta.
- Dohvat i spremanje Datuma otvaranja; odabir Cjenika prema datumu.
- Prijava na `prodaja.hrsume.hr` bez spremanja lozinke; preuzimanje Paketa za UŠP Ogulin i odabrano Nadmetanje.
- Predlaganje i potvrda para Paket↔Grupa, uz rješavanje duplikata količine.
- Izračun po retcima Rekapitulacije, uključujući multi-vrste, Trupce po razredu i Ostale sortimente.
- Statusi Izračunato / Ručno / Nije izračunato s razlozima; obrada se nastavlja unatoč greškama.
- Rješavanje Konflikta naziv/šifra i Neriješene vrste bez globalnog pamćenja.
- Trag izračuna i pregled razrade po Grupi, s prikazom stavki.
- Vrijednost na p.s. i Status izračuna na razini Grupe; stavke su read-only, a grupni iznos je njihov zbroj.
- Ručna korekcija ukupne vrijednosti s razlogom, datumom i korisnikom; sigurno ponašanje pri preračunu.
- Skupni backfill svih prodanih Grupa 2026. (trenutačno 534) i izračun po jednom Nadmetanju.
- Regresijska usporedba s Excel baselineom (~2.386.629,87 EUR).
- Dashboard Pokrivenost i Plaćeno više; filteri i agregacije; Excel izvoz s metapodacima.

### 6.2 Izvan opsega za MVP

- Automatski zakazani izračun — kasnije.
- Automatsko preuzimanje novih Cjenika s portala — kasnije; za sada ručni uvoz dva izdanja.
- Podrška za 2025. i starije Cjenike — kasnije; 2025-46 i starija nadmetanja nisu dio ovog backfilla.
- Drugi UŠP-ovi — kasnije.
- Ručno uređivanje pojedinih redaka Rekapitulacije — nije predviđeno; samo izbor vrste/šifre i ručni ukupni iznos.
- Globalna baza mapiranja vrsta — namjerno izostavljena.
- Puna matrica rola i odobravanje ručnih korekcija — v1 ima samo Administratora za uvoz Cjenika.
- Integracija u `pracenje-dispozicija` — kasnije.
- Napredna analitika/grafovi specifični za Plaćeno više — v1 koristi postojeće preglede.

## 7. Mjere uspjeha

**Primarne**

- **SM-6**: Najmanje 95% od 534 prodane Grupe 2026. ima Status izračuna Izračunato ili Ručno; svaka preostala Grupa ima zabilježen Razlog neizračuna. Validira FR-20–FR-29.
- **SM-7**: 100% Grupa sa statusom Izračunato ima Trag izračuna koji se može provjeriti do retka Rekapitulacije i Stavke cjenika; na uzorku od 20 Grupa nema neobjašnjenih odstupanja. Validira FR-24, FR-27.
- **SM-8**: Ukupna Vrijednost na p.s. za 2026. odstupa od Excel baselinea (~2.386.629,87 EUR) najviše 0,5% ili su sve razlike klasificirane kao objašnjive. Validira FR-30.
- **SM-9**: Skupni backfill od 534 Grupe završava bez ručnog nadzora, ne prekida se na greškama i daje izvještaj s brojevima po statusu i razlogu. Validira FR-29.
- **SM-10**: Korisnik može u dashboardu i Excel izvozu vidjeti Pokrivenost, Vrijednost na p.s. i Plaćeno više za odabrani filtar. Validira FR-31–FR-33.

**Sekundarne**

- **SM-11**: Korisnik može za novo Nadmetanje pokrenuti izračun i pregledati razradu bez ručnog prepisivanja Cjenika. Validira FR-22–FR-27.
- **SM-12**: Ručna korekcija i kasniji preračun ne gube trag ni iznos bez izričitog odabira korisnika. Validira FR-28.

**Kontramjere (ne optimizirati)**

- **SM-C3**: Pokrivenost se ne smije povećavati nagađanjem vrste, šifre ili cijene; bolje je ostaviti Grupu Nije izračunato nego prikazati netočan iznos. Protuteža SM-6.
- **SM-C4**: Ukupna vrijednost se ne smije „uskladiti” s Excelom prepisivanjem Excelovih iznosa; svaki iznos mora imati Trag izračuna ili Trag ručne korekcije. Protuteža SM-8.

## 8. Otvorena pitanja

1. **Jedan Paket = jedna Grupa:** Potvrditi na cijelom skupu 2026. da svaki Paket odgovara točno jednoj prodanoj Grupi, uključujući Pakete s više vrsta.
2. **„Tko” u tragu:** Je li OS korisnik dovoljan za Trag ručne korekcije u lokalnom alatu, ili je potreban zaseban unos imena?
3. **Negativno Plaćeno više:** Potvrditi da je dopušteno i da se prikazuje kao negativan iznos bez blokiranja.
4. **Cjenik bez razreda:** Kako tretirati Stavke cjenika koje za neki sortiment nemaju razred (jedinstvena cijena) i retke Rekapitulacije koji ipak nose razred?
5. **Backfill 2025-46:** Ako se kasnije uključi 2025-46 (19.12.2025.), treba li i za njega vrijednost prema listopadskom Cjeniku, ili 2025. ostaje izvan opsega?

Format i validacija importa Cjenika odlučeni su: DBF uz fiksne PDF kontrolne uzorke; službeni PDF sprema se uz verziju za reviziju.

## 9. Popis pretpostavki

- `[ASSUMPTION]` Sva 2026. nadmetanja koriste jedan od dva Cjenika: JN 2026-01 do 2026-12 listopadski, JN 2026-13 do 2026-47 travanjski.
- `[ASSUMPTION]` Sve količine su u m³, cijene u EUR/m³; vrijednost svakog retka zaokružuje se na dvije decimale, a zatim zbraja.
- `[ASSUMPTION]` Jedan Paket odgovara jednoj prodanoj Grupi.
- `[ASSUMPTION]` Ukupna količina iz Rekapitulacije usporediva je s količinom Grupe; nesklad se prikazuje, a izračun se nastavlja nakon korisnikove potvrde.
- `[ASSUMPTION]` Rekapitulacija može sadržavati više vrsta i više razreda; cijena se bira po retku.
- `[ASSUMPTION]` Ručna korekcija ukupne vrijednosti dopuštena je za svaku Grupu i u svakom statusu.
- `[ASSUMPTION]` Postojeće 4 vrijednosti po stavkama su stari automatski/test izračun; preračunavaju se, a stari iznosi ostaju u tragu.
- `[ASSUMPTION]` Aplikacija je lokalna, s jednim primarnim korisnikom i Administratorom za uvoz Cjenika; nema pune matrice rola ni odobravanja.
- `[ASSUMPTION]` Službeni PDF Cjenika je izvor istine; DBF se koristi samo ako prođe kontrolu.
- `[ASSUMPTION]` Korisnički račun ima pristup Paketima za sva 2026. nadmetanja, uključujući starija.
- `[ASSUMPTION]` Vrijednost na p.s. sprema se na razini Grupe, uz razradu po stavkama i metapodatke statusa i traga; točan model podataka nije propisan ovim PRD-om.
- `[ASSUMPTION]` Plaćeno više se računa samo za Grupe s vrijednošću; neizračunate Grupe se ne imputiraju.
- `[ASSUMPTION]` U izračun ne ulaze porezi, prijevoz ni drugi troškovi; koristi se isključivo cijena Šumska cesta.

## 10. Rizici i mitigacije

- **OCR pogreške u Rekapitulaciji** mogu zamijeniti sortiment, razred ili količinu. Mitigacija: Trag izračuna po retku, Konflikt naziv/šifra, obavezna potvrda sumnjivih parova, Pokrivenost umjesto tihog zbrajanja.
- **Neispravan ili zamijenjen Cjenik** (`cjenikSD_listopad_2025.DBF` sadrži uglavnom travanjske cijene). Mitigacija: verzioniranje, kontrolni uzorci prema PDF-u, odbijanje sumnjivog izvora, zabrana fallbacka.
- **Nedostupni Paketi ili račun bez pristupa** mogu ostaviti mnogo Grupa neizračunatima. Mitigacija: jasni razlozi, nastavak obrade, ručna korekcija, izvještaj o pokrivenosti.
- **Duplicirane ukupne količine** mogu dovesti do pogrešnog para. Mitigacija: obavezna potvrda, izričit odabir kod duplikata, mogućnost ispravka para.
- **Multi-vrste i miješani razredi** mogu navesti na cijenu po vrsti Grupe. Mitigacija: izračun isključivo po retku Rekapitulacije.
- **Pogrešno tumačenje „Plaćeno više”** na nepotpunom skupu. Mitigacija: Pokrivenost i izostavljeno Izlicitirano uvijek uz agregat.
- **Gubitak ručnih korekcija** pri preračunu. Mitigacija: dijalog zadrži/upiši, Trag ručne korekcije, zabrana tihog prepisivanja.
- **Dvostruko zbrajanje kod Grupa s više stavki** jer postojeći model i dashboard rade po stavci. Mitigacija: grupni iznos se čuva i agregira jednom po Grupi, uz razradu po stavkama; migracija postojećih per-stavka vrijednosti.
- **Promjena strukture PDF-a ili portala** može slomiti preuzimanje/parsiranje. Mitigacija: greške po Grupi, izvještaj, ručna korekcija; parsiranje nije zajamčeno bez prilagodbe.

## 11. Ovisnosti i nefunkcionalni zahtjevi

**Ovisnosti**
- `nadmetanja.hrsume.hr` — arhiva nadmetanja za Datum otvaranja i objave.
- `prodaja.hrsume.hr` — prijava, popis Paketa i preuzimanje ZIP datoteka.
- Službeni Cjenici listopad 2025 i travanj 2026 (PDF kao izvor istine; DBF nakon validacije).
- Postojeća baza i model Grupa/Nadmetanja te postojeći dashboard, filteri i Excel izvoz.
- Excel baseline `Izračun_LIC_ANALIZA`, list SVE (regresijska kontrola).

**Nefunkcionalni zahtjevi**
- **Točnost ispred pokrivenosti:** nijedan iznos ne smije nastati nagađanjem; sporne Grupe ostaju Nije izračunato.
- **Idempotentnost:** ponovni izračun istih ulaza daje isti rezultat; ručne korekcije se ne mijenjaju bez potvrde.
- **Tragivost:** svaki automatski iznos ima Trag izračuna; svaki ručni iznos ima Trag ručne korekcije.
- **Sigurnost:** lozinka za portal se ne sprema; pristupni podaci se ne logiraju; OIB ostaje sakriven prema postojećem PRD-u.
- **Robusnost:** greška na jednoj Grupi ne prekida skupni izračun; izvještaj navodi sve razloge.
- **Performanse:** skupni izračun 534 Grupe mora biti praktičan za jednokratni backfill i ponovna pokretanja; preuzimanje se preskače za postojeće Pakete.
- **Lokalnost:** v1 radi lokalno, bez server integracije i bez pozadinskog servisa.
