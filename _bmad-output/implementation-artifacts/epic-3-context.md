# Epic 3 Context: Izračun vrijednosti po Grupi s razradom i ručnom korekcijom

<!-- Compiled from planning artifacts. Edit freely. Regenerate with compile-epic-context if planning docs change. -->

## Goal

Omogućiti pouzdan izračun vrijednosti prodane Grupe po svakom retku Rekapitulacije, uz jasan status i razlog kad iznos nije moguće odrediti. Epic daje operateru pregled razrade do cijene i stavke, rješavanje konflikata bez nagađanja te sigurnu ručnu korekciju koja ostaje vidljiva i zaštićena pri preračunu. Rezultat je jedan provjerljiv grupni iznos koji se može koristiti u daljnjem backfillu i prikazima.

## Stories

- Story 3.1: Učitavanje stavki Rekapitulacije iz Paketa
- Story 3.2: Izračun vrijednosti po retku i po Grupi
- Story 3.3: Statusi i razlozi neizra��una
- Story 3.4: Rješavanje konflikata i neriješenih vrsta
- Story 3.5: Trag izračuna i pregled razrade
- Story 3.6: Ručna korekcija i siguran preračun

## Requirements & Constraints

- Obuhvat: samo prodane Grupe UŠP Ogulin s jednim pobjednikom; rad je lokalni single-user v1 bez auth.
- Ulazi za izračun moraju biti pripremljeni: potvrđena veza Paket–Grupa, učitane stavke Paketa, poznat Datum otvaranja i važeća aktivna verzija Cjenika za taj datum.
- Svaki redak Rekapitulacije dobiva količinu × cijena šumska cesta; grupni iznos je zbroj redaka. Trupci traže cijenu po razredu; ostali sortimenti koriste jedinstvenu cijenu sortimenta.
- Novac se računa `Decimal` aritmetikom; svaki redak se zaokružuje `ROUND_HALF_UP` na 2 decimale, a ukupni iznos je zbroj već zaokruženih redaka. Vrijednosti se spremaju u EUR nakon kvantizacije.
- Grupa ima točno jedan status: `izracunato`, `rucno` ili `nije_izracunato`. Neizra��unata Grupa mora imati razlog (`nema_paketa`, `nema_para`, `nema_cijene`, `nema_cjenika_za_datum`, `nema_datuma_nadmetanja`, `nerijesen_konflikt`, `nerijesena_vrsta`, `greska`).
- Točnost je važnija od pokrivenosti: nepouzdan/sporan redak ne smije proizvesti automatski ukupni iznos. Nema pogađanja cijene, nema tihog fallbacka, nema nule kao zamjene za neizra��unati iznos.
- Ponovni izračun istih ulaza mora dati isti rezultat (idempotentno), bez dupliciranih redaka vrijednosti.
- Ručna korekcija zahtijeva razlog; sprema se korisnik/OS korisnik i vrijeme. Automatski preračun ne smije prepisati ručni iznos bez izričite potvrde; prethodni iznosi ostaju u povijesti.
- Greška na jednoj Grupi ne smije oštetiti druge Grupe; djelomično parsiranje/izračun ne smije ostaviti lažno �?izračunato�?� stanje.
- Lozinke/tokeni portala se ne spremaju ni ne logiraju; artefakti i putanje ostaju unutar konfiguriranog `data_dir`.

## Technical Decisions

- Arhitektura je postojeći modularni monolit (web -> services -> domain/parser/adapters/storage). Parser Rekapitulacije je jedini izvor interpretacije Rekapitulacije; UI i storage ne pogađaju vrijednosti.
- Čista domena (`domain/valuation`) sadrži statuse, razloge, novčanu logiku, `PriceResolver`, scoring/matching pravila i eksplicitne alias odluke; bez DB/HTTP/UI ovisnosti.
- Odabir cijene je deterministički: točan pogodak `(vrsta, sortiment, razred)`, zatim jedinstveni class-less redak za sortiment, zatim eksplicitni alias, inače konflikt/neriješeno. Više kandidata, konflikt naziv/šifra ili neriješena vrsta traže izričit korisnički odabir za taj redak/Grupu; odluka nije globalno učenje.
- GLUHA�� može biti samo prijedlog kandidata uz potvrdu; class-less pravilo se primjenjuje samo kad je jednoznačno i mora biti vidljivo u tragu.
- Model podataka: `grupe_vrijednost` je jedan aktualni zapis po kanonskom ključu Grupe `(godina, broj_nadmetanja, rb_grupa, sumarija)`; `grupe_vrijednost_stavke` je read-only razrada redaka; `grupe_vrijednost_dogadaji` je append-only JSON trag (`izracun`, `preracun`, `rucna_korekcija`, `migracija`, `paket_povezan`, `cjenik_promijenjen`, `greska`).
- Aktualno stanje i događaj traga upisuju se u istoj transakciji. Zamjena prethodnog izračuna mora biti transakcijska; ne smije nastati više aktualnih zapisa za istu Grupu.
- `franko_eur_m3` i `placeno_vise` su izvedene vrijednosti pri čitanju, ne izvor istine. Negativno `placeno_vise` je dopušteno.
- Razrada je read-only; ne mijenja Cjenik ni Paket. Ručna korekcija mijenja samo grupni iznos/status/provenijenciju, dok stavke ostaju zadnja izračunata razrada.
- Postojeći per-row vrijednosti su legacy/migracijski ulaz i ne smiju se zbrajati s novim grupnim modelom.

## UX & Interaction Patterns

- Detalj Grupe mora jasno pokazati status, primarni razlog i pristup svim uzrocima kad ih ima više.
- Razrada prikazuje cijeli lanac: Paket/rekapitulacijski redak, odabrani Cjenik i datum primjene, odabrana cjenovna stavka, količina, cijena, iznos retka, formula i ukupni grupni zbroj.
- Za konflikt/neriješenu vrstu UI nudi kandidate i zahtijeva eksplicitnu potvrdu; bez potvrde Grupa ostaje neizra��unata.
- Ručna korekcija je zasebna akcija s obaveznim razlogom; pri promjeni ulaza ili preračunu korisnik bira zadržavanje ručnog unosa ili upis preračunatog iznosa.
- Poruke greške moraju biti konkretne (što nedostaje/ne odgovara) i voditi korisnika na ispravku (povezivanje Paketa, dohvat datuma/Cjenika, rješavanje konflikta).

## Cross-Story Dependencies

- Ovisi o Epicu 1: mora postojati validirana/aktivna verzija Cjenika i cjenovne stavke za šumska cesta.
- Ovisi o Epicu 2: Datum otvaranja određuje važeći Cjenik; Paket mora biti preuzet i potvrđeno povezan s Grupom.
- Story 3.1 daje normalizirane `paket_stavka` retke koje 3.2 koristi za izračun; 3.3 standardizira statuse/razloge za sve ishode.
- Story 3.4 rješava blokade iz 3.2/3.3; Story 3.5 oslanja se na spremljenu razradu i događaje iz 3.2/3.4/3.6.
- Story 3.6 mora poštovati ručni override u svim budućim preračunima, uključujući Epic 4 backfill.
- Epic 5 koristi grupni zapis, statuse i razloge iz ovog epica kao izvor za Pokrivenost, filtere i izvoz.
