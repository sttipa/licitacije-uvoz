# Epic 1 Context: Administrator upravlja Cjenikom bez developera

<!-- Compiled from planning artifacts. Edit freely. Regenerate with compile-epic-context if planning docs change. -->

## Goal

Omogućiti administratoru da samostalno uveze novo službeno izdanje Cjenika, provjeri ga protiv kontrolnih uzoraka iz PDF-a i aktivira ga za korištenje u izračunu vrijednosti na šumskoj cesti. Epic uspostavlja pouzdan, verzionirani katalog Cjenika i revizijski trag artefakata, bez ovisnosti o developeru i bez ikakvog utjecaja na izračun grupa.

## Stories

- Story 1.1: Uvoz DBF-a kao nacrt Cjenika
- Story 1.2: Validacija nacrta prema PDF kontrolnim uzorcima
- Story 1.3: Aktivacija validirane verzije
- Story 1.4: Pregled verzija i revizijskih artefakata

## Requirements & Constraints

- Podržati uvoz službenih Cjenika kao odvojenih verzija s nazivom, datumom primjene i izvorom; obuhvatiti postojeća izdanja (listopad 2025, travanj 2026) i buduća izdanja istim postupkom.
- Cjenik se uvozi iz DBF-a; službeni PDF se pohranjuje uz verziju kao revizijski artefakt. Fiksni kontrolni uzorci iz PDF-a moraju odgovarati DBF-u prije aktivacije.
- Svaka stavka cjenika nosi vrstu, sortiment, razred i cijenu na paritetu šumska cesta (EUR po jedinici označenoj u cjeniku). Paritet šumska cesta odgovara četvrtoj od šest cjenovnih kolona u DBF-u.
- Poznato pogrešno označena DBF datoteka (cjenikSD_listopad_2025.DBF, sadrži uglavnom travanjske cijene) ne smije proći validaciju/aktivaciju.
- Uvoz mora biti atomičan: neispravan DBF ili neispravni redci ne smiju proizvesti djelomično spremljenu verziju/retke; greška mora jasno identificirati uzrok (npr. kolona/redak).
- Za isti datum primjene dopuštena je najviše jedna aktivna verzija; nacrt s istim datumom smije postojati uz upozorenje, ali se ne smije aktivirati uz postojeću aktivnu verziju za taj datum.
- Ako za datum nadmetanja nema važeće aktivne verzije, sustav ne smije koristiti stariji/budući cjenik kao fallback.
- Aktivna verzija i njezini retci su nepromjenjivi (bez uređivanja i brisanja cijena/reda); nova izdanja unose se isključivo kao nova verzija. Postojeća aktivna verzija ne smije se promijeniti uvozom nacrta.
- Validacija mora dati jasan prolaz/pad po uzorku (očekivana vs. stvarna vrijednost). Nečitljiv PDF/OCR neuspjeh na kontrolnom uzorku znači pad validacije, bez promjene aktivne verzije.
- Revizijski podaci po verziji: izvorni naziv datoteke, SHA-256, vrijeme uvoza/aktivacije, broj redaka, izvorni redni broj retka, rezultat validacije po uzorku, povijest aktivacije.
- Lokalni single-user alat; "Administrator" je operativna uloga, ne sigurnosna granica (nema auth). Lozinke/tokeni se ne smiju spremati ni prikazivati; u prikazima artefakata nema osjetljivih konfiguracija.

## Technical Decisions

- Inkrement u postojećem modularnom monolitu (FastAPI/Jinja2/SQLite), bez novog projekta/servisa. Slojevi: web (tanak) -> services -> domain/adapters/storage; parser/adapters čisti od DB/UI.
- Cjenik je zasebna potdomena: DBF čitanje i PDF/OCR kontrola idu kroz adapters (cjenik_dbf, cjenik_pdf); uvoz/validacija/aktivacija/odabir orkestrira cjenik_service; perzistencija kroz cjenik_repo.
- Model podataka: cjenik_verzija (status nacrt/validirana/aktivna/povucena, datum primjene, izvor, metapodaci, hashovi/putanje artefakata) i pripadajuće cjenik_stavka (vrsta, sortiment, razred, cijena šumska cesta, izvorni redni broj; čuvati i izvorni naziv/šifru).
- Stavka cjenika jedinstvena po (cjenik_verzija_id, normalizirana vrsta, normalizirani sortiment, normalizirani razred); prazni razred dopušten samo za class-less cijenu.
- Samo aktivna verzija ulazi u izračun. Odabir verzije po datumu: najnovija aktivna verzija s datum_primjene <= datum_otvaranja; inače eksplicitni razlog (bez fallbacka).
- Validacija Cjenika događa se pri uvozu (kontrolni uzorci), ne pri računanju vrijednosti; izračun ne mijenja Cjenik.
- PDF kontrolni uzorci: primarno tekstni sloj; OCR samo za stranice/uzorke bez upotrebljivog teksta. OCR stack: maintained rapidocr (s tankim adapterom) + onnxruntime, uz legacy fallback samo ako fixture testovi to zahtijevaju.
- Datoteke/artefakti pohranjuju se isključivo pod konfiguriranim data_dir (npr. data_dir/cjenici/<verzija_id>/), s relativnom putanjom u bazi i SHA-256; originalno ime kao metadata, ne putanja. Sanitizirana imena; nema pisanja izvan data_dir.
- Novac/cijene: Decimal aritmetika, ROUND_HALF_UP na 2 decimale; u SQLite REAL EUR nakon kvantizacije; nikad float izračun. Datumi poslovni ISO YYYY-MM-DD, timestampovi YYYY-MM-DD HH:MM:SS.
- Greške strukturirane (code, message, kontekst); nema tihog gutanja iznimki. Sve relevantne radnje ostavljaju trag (append-only događaji/povijest gdje primjenjivo).
- Naslijeđene granice: parser/adapter je jedini interpretator izvora; točnost > automatika (neuspjeh vidljiv); kanonski ključ grupe ostaje (godina, broj_nadmetanja, rb_grupa, sumarija) u ostatku sustava; data_dir konfigurabilan; bez ovisnosti domene o web okvirima.

## UX & Interaction Patterns

- Odvojeni admin ekran za Cjenik: uvoz (DBF + naziv/datum primjene/izvor + PDF), prikaz rezultata validacije po uzorku, akcija aktivacije, te povijest/detalj verzija.
- Stanja i greške moraju biti eksplicitni: nacrt/validirana/aktivna/povučena vidljivo označeni; pad validacije prikazuje očekivano/stvarno i blokira aktivaciju; prazno stanje nudi uvoz prve verzije.
- Detalj verzije je pregledno/revizijski (putanje/hashovi/rezultati/brojevi), bez mogućnosti uređivanja zaključanih podataka.

## Cross-Story Dependencies

- Story 1.1 uspostavlja model/verzioniranje i atomični DBF uvoz nacrta; Story 1.2 dodaje PDF kontrolnu validaciju i prijelaz u validirana; Story 1.3 uvodi aktivaciju i pravila odabira aktivne verzije; Story 1.4 izlaže povijest/detalj/revizijske artefakte.
- Epic 1 je neovisan o izračunu vrijednosti i može se isporučiti samostalno; Epic 2 oslanja se na aktivne verzije Cjenika i odabir po datumu koji ovaj epic definira.
