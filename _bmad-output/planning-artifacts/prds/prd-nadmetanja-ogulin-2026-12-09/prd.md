---
title: Nadmetanja Ogulin - prikupljanje zapisnika i analiza
status: final
created: 2026-12-09
updated: 2026-12-09
---

# PRD: Nadmetanja Ogulin - prikupljanje zapisnika i analiza
*Radni naslov — potvrditi.*

## 0. Svrha dokumenta
Ovaj PRD definira interni web alat za UŠP Ogulin koji prikuplja zapisnike s javnih nadmetanja Hrvatskih šuma, gradi bazu po godini i daje preglede/analize. Namijenjen je vlasniku alata (operativa/analitika) i budućem developeru koji će ga implementirati lokalno, s kasnijom integracijom u postojeću server aplikaciju. Ulazi: razgovor s korisnikom (2026-12-09), primjeri `02 Objava 2026-42.pdf` i `03 Zapisnik 2026-42.pdf`, postojeći ručni Excel (`Izračun_LIC_ANALIZA`, listovi SVE/Pivot). Ovaj PRD ne definira tehničku implementaciju.

## 1. Vizija
UŠP Ogulin prati prodaju drvnih sortimenata kroz javna nadmetanja Hrvatskih šuma. Danas se podaci ručno prepisuju iz PDF objava i zapisnika u Excel: koja je grupa imala ponudu, tko je pobijedio, koliki je postotak iznad početne cijene i koliko je to u novcu. To je sporo, podložno greškama i teško za usporedbu kroz vrijeme.

Alat automatski pronalazi nove zapisnike na portalu nadmetanja HŠ, izvlači podatke relevantne za UŠP Ogulin i sprema ih u preglednu bazu organiziranu po godini. Korisnik na jednom mjestu vidi stanje tekuće godine, može filtrirati i analizirati prodaju po šumarijama, vrstama drveta, sortimentima i kupcima, te izvesti podatke u Excel. Neprodane grupe (nema ponude) se prate odvojeno, a povijesni podaci se mogu učitati iz već skinutih PDF-ova.

Cilj je pouzdan interni alat koji zamjenjuje ručni Excel, čuva trag što je uvezeno, i ostavlja prostor da kasnije postane dio postojeće server aplikacije za praćenje/dispoziciju.

## 2. Ciljni korisnik

### 2.1 Poslovi koje treba obaviti (JTBD)
- Kad izađe novo nadmetanje, želim brzo uvesti rezultate za UŠP Ogulin kako ne bih ručno prepisivao PDF-ove.
- Kad pregledavam prodaju, želim vidjeti samo grupe gdje ima ponuda i tko je dao najveći postotak, kako bih znao stvarni ishod nadmetanja.
- Kad analiziram godinu, želim usporediti šumarije/vrste/sortimente i kupce (količine, novac, plaćeno više) kako bih donio bolje odluke.
- Kad radim obračune, želim ručno upisati franko šumsku cestu (ukupno) i napomenu kako bi evidencija bila potpuna.
- Kad trebam podijeliti brojke, želim izvesti filtrirani pregled u Excel.

### 2.2 Ne-korisnici (v1)
- Drugi UŠP-ovi (v1 je fiksno UŠP Ogulin). `[ASSUMPTION: kasnije se može proširiti, ali v1 ne projektira to.]`
- Javni korisnici / vanjski ponuditelji.
- Korisnici koji trebaju ugovaranje, fakturiranje ili operativnu dispoziciju (to je domena druge aplikacije).

### 2.3 Ključni korisnički tokovi

- **UJ-1. Korisnik uvodi rezultate novog nadmetanja.** Korisnik, operativa za Ogulin, otvara aplikaciju (lokalno) nakon petka. Na dashboardu tekuće godine vidi da postoji novo nadmetanje koje još nije u Dnevniku uvoza. Pokrene provjeru/uvoz; aplikacija pronađe zapisnik na portalu HŠ, preuzme PDF-ove i lokalno ih spremi, izvuče samo Ogulin grupe s ponudama i spremi pobjedničke podatke. Korisnik vidi sažetak: broj nadmetanja, koliko grupa uvezeno, koliko neprodanih. Zapisu ostaje oznaka da je nadmetanje obrađeno (čak i ako Ogulin nema grupa/prodaje).
  - *Rubni slučaj:* ako zapisnik ne postoji, nije parsabilan ili nema Ogulin sekciju, korisnik dobije jasnu poruku i nadmetanje ostaje označeno kao “provjereno bez uvoza” ili “greška” (ne tiho preskočeno).

- **UJ-2. Korisnik analizira prodaju tekuće godine.** Korisnik otvara dashboard godine. Filtrira po šumariji, vrsti drva, sortimentu/KDS ili kupcu. Vidi količine, početne vrijednosti, izlicitirano, postotak i plaćeno više. Otvara odvojeni tab “Neprodano” za grupe bez ponude. Po potrebi upiše franko šumsku cestu (ukupno) i napomenu; aplikacija izračuna franko EUR/m³. Izveze prikaz u Excel.

- **UJ-3. Korisnik radi povijesni uvoz.** Korisnik odabere lokalnu mapu sa starim objavama i zapisnicima. Aplikacija prepozna nadmetanja, uveze Ogulin podatke po godinama i prikaže izvještaj što je uvezeno/preskočeno/greška.

## 3. Rječnik
- **Nadmetanje** — javno nadmetanje HŠ za prodaju drvnih sortimenata, identificirano brojem i godinom (npr. 2026-42 / JN 2026-42). Jedno Nadmetanje ima Objava dokumente i Zapisnik.
- **Objava** — PDF dokument nadmetanja s popisom grupa, količina i početnih cijena po UŠP/šumariji/mjestu prodaje.
- **Zapisnik** — PDF dokument “Zapisnik o otvaranju ponuda i odabiru najpovoljnijih ponuditelja…” s ponudama po grupi i rezultatom.
- **Grupa** — stavka prodaje u Nadmetanju (RB grupe + šumarija + kontekst mjesta/GJ/odjela/sortimenta). Grupa može biti prodana ili neprodana.
- **Neprodana grupa** — Grupa za koju nema ponude (primjer: JN 2026-29). Evidentira se odvojeno od prodanih.
- **Ponuda** — ponuda ponuditelja na Grupu, s postotkom iznad Početne cijene i ponuđenom vrijednosti.
- **Pobjednička ponuda** — Ponuda s najvećim postotkom iznad Početne cijene za Grupu. Ako više ponuda dijeli najveći postotak, pobjednik je ponuda na prvom (najvišem) redu u Zapisniku (ranije predana ponuda).
- **Početna cijena** — cijena iz Objave; prati se ukupna početna vrijednost (EUR) i početna cijena po m³/t (`Početna cijena / količina`).
- **Postotak iznad početne (%)** — postotak povišenja nad Početnom cijenom iz Zapisnika (npr. 10% na 1.000 € = 1.100 €).
- **Franko šumska cesta** — vrijednost robe po cjeniku HŠ, paritet prodaja šumska cesta. U v1 korisnik unosi ukupno; aplikacija izračuna EUR/m³ = ukupno / količina.
- **Izlicitirano** — vrijednost/cijena Pobjedničke ponude (najveći postotak). Prati se ukupno i EUR/m³.
- **Plaćeno više** — `Izlicitirano ukupno - Franko šumska cesta ukupno`. Prikazuje se kad je Franko unesena.
- **Dnevnik uvoza** — evidencija provjerenih Nadmetanja (broj, godina, datum provjere, status, izvorni PDF-ovi, napomena) uključujući slučajeve bez Ogulin podataka.

## 4. Značajke

### 4.1 Otkrivanje i uvoz nadmetanja
**Opis:** Aplikacija na otvorenje provjerava portal HŠ nadmetanja i pronalazi Nadmetanja koja nisu u Dnevniku uvoza. Korisnik može pokrenuti uvoz odabranog Nadmetanja. Podržan je i uvoz iz lokalnih PDF datoteka (povijesni backfill). Izvor: `https://nadmetanja.hrsume.hr/`. Uvoz obrađuje Objava i Zapisnik PDF-ove. Realizira UJ-1, UJ-3.

**Funkcionalni zahtjevi:**

#### FR-1: Provjera novih nadmetanja na otvorenje
Sustav može pri pokretanju provjeriti portal nadmetanja i prikazati Nadmetanja koja nisu evidentirana u Dnevniku uvoza.
**Posljedice (testabilno):**
- Korisnik na dashboardu vidi popis/indikator novih neobrađenih Nadmetanja.
- Provjera ne duplicira postojeće zapise u Dnevniku uvoza.

#### FR-2: Uvoz nadmetanja s portala
Korisnik može odabrati Nadmetanje i pokrenuti Uvoz s portala.
**Posljedice (testabilno):**
- Sustav preuzima relevantne PDF dokumente (min. Zapisnik, po potrebi Objava) i sprema ih lokalno.
- Uspješan Uvoz stvara/ažurira zapise Grupe i zapis u Dnevniku uvoza.

#### FR-3: Uvoz iz lokalnih datoteka
Korisnik može odabrati lokalnu mapu/datoteke Objava i Zapisnik PDF-ova za povijesni Uvoz.
**Posljedice (testabilno):**
- Sustav prepoznaje broj/godinu Nadmetanja iz naziva/sadržaja datoteke. `[ASSUMPTION: naziv datoteke sadrži broj nadmetanja kao u primjerima.]`
- Rezultat Uvoza prikazuje broj uspješno uvezenih, preskočenih i neuspjelih datoteka.

#### FR-4: Dnevnik uvoza
Sustav vodi Dnevnik uvoza po Nadmetanju.
**Posljedice (testabilno):**
- Za svako provjereno Nadmetanje postoji zapis: identifikator, godina, datum provjere, status (uvezeno / nema Ogulin podataka / greška / preskočeno), lokalna putanja PDF-ova, napomena.
- Nadmetanje koje je već uvezeno nije ponovno uvezeno bez izričite korisničke akcije.

#### FR-5: Opseg podataka — samo UŠP Ogulin
Sustav pri Uvozu uzima samo podatke za UŠP Ogulin.
**Posljedice (testabilno):**
- Grupe drugih UŠP-ova nisu spremljene.
- Ako Nadmetanje nema Ogulin sekciju, Dnevnik uvoza bilježi “nema Ogulin podataka”.

#### FR-6: Ručna ispravka/ponovni uvoz
Korisnik može ponovno pokrenuti Uvoz za postojeće Nadmetanje.
**Posljedice (testabilno):**
- Sustav traži potvrdu prije zamjene postojećih podataka tog Nadmetanja.
- Ponovni Uvoz ne briše podatke drugih Nadmetanja.

### 4.2 Evidencija prodanih grupa (pobjednik)
**Opis:** Za svaku Ogulin Grupu koja ima Ponude sustav sprema samo Pobjedničku ponudu i povezane podatke iz Objave/Zapisnika. Ovo je glavni radni prikaz (ekvivalent listu “SVE”). Realizira UJ-2.

**Funkcionalni zahtjevi:**

#### FR-7: Spremanje pobjedničke ponude
Sustav sprema jednu Pobjedničku ponudu po Grupi (najveći postotak iznad Početne cijene).
**Posljedice (testabilno):**
- Za Grupu s ponudama postoji točno jedan pobjednički zapis.
- Ako dvije ponude dijele najveći postotak, pobjednik je prvi red u Zapisniku (ranije predana ponuda).

#### FR-8: Polja prodane grupe
Sustav po prodanoj Grupi prikazuje i sprema: Nadmetanje (broj/godina/datum), RB grupe, šumarija, mjesto prodaje, stovarište/GJ/odjel/odsjek, vrsta drva, KDS, količina (m³/t), početna vrijednost EUR, početna EUR/m³, postotak iznad početne, izlicitirana vrijednost EUR, izlicitirano EUR/m³, naziv kupca, OIB kupca.
**Posljedice (testabilno):**
- Početna EUR/m³ = početna vrijednost / količina (kad je količina > 0).
- % i izlicitirano preuzeti su iz Zapisnika (pobjednik).
- Ključ zapisa je `broj nadmetanja + RB grupe + šumarija`.

#### FR-9: Ručna polja i izračun
Korisnik može po Grupi unijeti Franko šumsku cestu (ukupno) i napomenu.
**Posljedice (testabilno):**
- Franko EUR/m³ = Franko ukupno / količina (izračun aplikacije).
- “Plaćeno više” = Izlicitirano ukupno − Franko ukupno; prikazuje se kad je Franko unesena.
- Ručna polja preživljavaju ponovni prikaz/ponovni uvoz (osim ako korisnik izričito zamijeni). `[ASSUMPTION: ručna polja se ne brišu automatskim ponovnim uvozom.]`

#### FR-10: Vidljivost OIB-a
Sustav omogućuje rad bez isticanja OIB-a u standardnim pregledima.
**Posljedice (testabilno):**
- OIB kupca nije obavezno vidljiv u tabličnom pregledu; dostupan je na detalju/zasebnom prikazu ili po postavci. `[ASSUMPTION: zadano skriveno.]`

### 4.3 Neprodane grupe
**Opis:** Grupe bez ponude za UŠP Ogulin prate se odvojeno od prodanih, u zasebnom tabu/pogledu. Realizira UJ-2.

**Funkcionalni zahtjevi:**

#### FR-11: Odvojeni pregled neprodanih grupa
Sustav prikazuje neprodane Ogulin grupe u zasebnom tabu/pogledu, odvojenom od prodanih.
**Posljedice (testabilno):**
- Neprodane grupe nisu prikazane u glavnom popisu prodanih.
- Korisnik može otvoriti tab “Neprodano” i vidjeti grupe bez ponude za odabranu godinu.

#### FR-12: Podaci neprodane grupe
Sustav za neprodanu Grupu sprema barem: Nadmetanje, RB grupe, šumarija, mjesto prodaje, stovarište/GJ/odjel/odsjek, vrsta drva, KDS, količina, početna vrijednost/cijena, status “nema ponude”, napomenu. Izvor: Objava/Zapisnik (grupa bez ponude, npr. JN 2026-29).

### 4.4 Baza ponuditelja
**Opis:** Aplikacija vodi jedinstvenu bazu pravnih subjekata/ponuditelja viđenih u Zapisnicima, radi brzog pretraživanja. Realizira UJ-1.

**Funkcionalni zahtjevi:**

#### FR-13: Jedinstveni ponuditelji
Sustav pri Uvozu dodaje/ažurira ponuditelje u jedinstvenu bazu (ključ: OIB ili ekvivalent iz zapisa).
**Posljedice (testabilno):**
- Isti ponuditelj (isti OIB) postoji samo jednom u bazi.
- Baza sadrži naziv i OIB ponuditelja.

#### FR-14: Pretraga ponuditelja
Korisnik može pretraživati ponuditelje abecedno i po unosu nekoliko znakova.
**Posljedice (testabilno):**
- Unos dijela naziva filtrira listu (brz rezultat).
- Lista je abecedno sortirana.

### 4.5 Dashboard, analize i pregledi
**Opis:** Godišnji dashboard daje brzi pregled i ulaz u analize. Analize odgovaraju dosadašnjim Pivot pogledima. Realizira UJ-2.

**Funkcionalni zahtjevi:**

#### FR-15: Dashboard po godini
Sustav prikazuje dashboard za odabranu godinu (zadano tekuća).
**Posljedice (testabilno):**
- Korisnik može promijeniti godinu; prikaz pokazuje samo podatke odabrane godine.
- Nova godina počinje prazno (bez prenesenih podataka), a prijašnje godine ostaju dostupne za pregled.

#### FR-16: Analitički pregledi
Sustav nudi preglede agregirane po: šumarija, vrsta drva, sortiment/KDS, kupac.
**Posljedice (testabilno):**
- Svaki pregled prikazuje barem: količinu, ukupnu početnu vrijednost, ukupno izlicitirano, ukupno franko (kad uneseno), ukupno plaćeno više (kad uneseno).
- Kupac pregled koristi naziv kupca; OIB skriven prema FR-10.

#### FR-17: Filteri i napomena
Korisnik može filtrirati tablične preglede i vidjeti/urediti napomenu.
**Posljedice (testabilno):**
- Filteri uključuju barem: godina, nadmetanje, šumarija, vrsta drva, KDS/sortiment, kupac, status.
- Napomena je vidljiva u pregledu i uključena u izvoz.

#### FR-18: Grafički prikaz (opcionalno v1)
Sustav može prikazati jednostavan grafički sažetak za odabrani pregled. `[ASSUMPTION: poželjno, ne blokira v1 ako osnovna tablica radi.]`

### 4.6 Izvoz
**Opis:** Korisnik može izvesti podatke za daljnju obradu.

**Funkcionalni zahtjevi:**

#### FR-19: Izvoz u Excel
Korisnik može izvesti trenutačno filtrirani pregled u Excel.
**Posljedice (testabilno):**
- Izvoz sadrži stupce prikazane u pregledu (uklj. napomenu) i poštuje aktivne filtre/godinu.
- Izvoz prodanih grupa pokriva stupce ekvivalente listu “SVE” (bez “Otprema DA” i bez “ponavljano na nad. br.”): Nadmetanje, RB grupe, šumarija, mjesto prodaje, vrsta drva, KDS, GJ/odjel-odsjek (naziv), količina, početna vrijednost, početna EUR/m³, postotak, izlicitirana vrijednost, izlicitirano EUR/m³, franko ukupno, franko EUR/m³, najviša ponuda/kupac, OIB, napomena, status/neprodano. `[ASSUMPTION: točan redoslijed stupaca uskladiti pri implementaciji prema postojećem Excelu.]`

## 5. Ne-ciljevi (eksplicitno)
- Nije sustav za druge UŠP-ove u v1.
- Nije zamjena za `pracenje-dispozicija` (dispozicija, ugovori, fakture, operativa).
- Ne računa automatski “franko šumska cesta” iz cjenika HŠ u v1 (korisnik unosi ukupno).
- Ne unosi sve ponude svih ponuditelja po grupi u v1 (samo pobjednik; baza ponuditelja je zaseban popis sudionika).
- Nema automatskog rasporeda/pozadinskog servisa u v1 (provjera na otvorenje aplikacije). `[NOTE FOR PM: automatika petkom 18:00 je želja za kasnije.]`
- Ne garantira parsiranje ako HŠ promijeni strukturu PDF-a bez prilagodbe.

## 6. Opseg MVP-a

### 6.1 U opsegu
- Uvoz Objava+Zapisnik s portala i iz lokalnih PDF-ova.
- Lokalno spremanje preuzetih PDF-ova.
- Dnevnik uvoza (uklj. “nema Ogulin podataka”).
- UŠP Ogulin, prodane grupe: samo pobjednik (max %; tie = prvi red u zapisniku).
- Odvojeni tab/pregled neprodanih grupa (nema ponude).
- Ručni unos: franko šumska cesta ukupno + napomena; izračun franko EUR/m³ i plaćeno više.
- Godišnji dashboard, filtri, analize (šumarija/vrsta/sortiment/kupac), Excel izvoz.
- Baza ponuditelja s pretragom.
- Povijesni uvoz postojećih lokalnih PDF-ova.
- Godišnji rollover (nova godina prazna, stare pregledive).

### 6.2 Izvan opsega za MVP
- Automatski zakazani uvoz (cron/servis) — kasnije.
- Integracija u `pracenje-dispozicija` server aplikaciju — kasnije (planirati kompatibilnost, ne implementirati sada).
- Automatski izračun franko šumske ceste iz cjenika — kasnije.
- Multi-UŠP / multi-korisnik / role — kasnije.
- Grafovi napredne razine (v1 dovoljno tablice + jednostavan graf po potrebi).

## 7. Mjere uspjeha

**Primarne**
- **SM-1**: Korisnik može uvesti novo nadmetanje (Ogulin) u < 2 minute bez ručnog prepisivanja redaka. Validira FR-1, FR-2, FR-7, FR-8.
- **SM-2**: 100% uvezenih prodanih Ogulin grupa ima točnog pobjednika (max %, tie po prvom redu zapisnika) i početne/izlicitirane vrijednosti provjerljive na izvorni zapisnik. Validira FR-7, FR-8.
- **SM-3**: Korisnik može dobiti godišnji pregled po šumariji/vrsti/sortimentu/kupcu i izvesti ga u Excel. Validira FR-15, FR-16, FR-17, FR-19.

**Sekundarne**
- **SM-4**: Povijesni lokalni PDF-ovi se mogu masovno uvesti uz izvještaj grešaka. Validira FR-3, FR-4.
- **SM-5**: Ponuditelj se pronalazi pretragom po ≤ 3 znaka. Validira FR-14.

**Kontramjere (ne optimizirati)**
- **SM-C1**: Brzina uvoza ne smije nadjačati točnost parsiranja/podataka (pogrešno parsirani redovi su neprihvatljivi). Protuteža SM-1.
- **SM-C2**: Količina polja/grafova ne smije zakomplicirati unos i pregled. Protuteža SM-3.

## 8. Otvorena pitanja
1. Točan redoslijed i puni skup stupaca Excel izvoza prema “SVE” listu (uključiti “Otprema DA”, “ponavljano na nad. br.”?).
2. Potvrditi na više zapisnika pravilo tie-breaka “prvi red = ranije predana ponuda”.
3. Za neprodane grupe: uzimati samo iz zapisa/objave gdje eksplicitno nema ponude; potvrditi rubne slučajeve.
4. Treba li čuvati i datum otvaranja nadmetanja kao zasebno polje (u Excelu postoji “Nadmet. Br Datum otv.”)?
5. Normalizacija formata brojeva/postotaka iz PDF-a (decimalni zarez/točka, tisućice).

## 9. Popis pretpostavki
- `[ASSUMPTION]` Interni alat, jedan primarni korisnik, lokalno pokretanje u v1.
- `[ASSUMPTION]` UŠP Ogulin je fiksan filter u v1.
- `[ASSUMPTION]` Izvor podataka je javni portal `nadmetanja.hrsume.hr`; struktura PDF-a dovoljno slična primjeru 2026-42.
- `[ASSUMPTION]` Samo pobjednička ponuda (najveći %) se sprema; ostale ponude nisu potrebne u bazi.
- `[ASSUMPTION]` Franko šumska cesta se unosi ručno (ukupno) u v1; EUR/m³ i plaćeno više računa aplikacija.
- `[ASSUMPTION]` OIB kupca je zadano skriven u standardnom pregledu.
- `[ASSUMPTION]` Povijesni uvoz radi iz lokalno skinutih PDF datoteka.
- `[ASSUMPTION]` Godina je glavni kontekst; nova godina počinje prazno, stare ostaju čitljive.
- `[ASSUMPTION]` Ručna polja (franko, napomena) se ne brišu automatskim ponovnim uvozom.
- `[ASSUMPTION]` Buduća integracija u `pracenje-dispozicija` zahtijeva čist model podataka, ali nije dio v1 implementacije.
