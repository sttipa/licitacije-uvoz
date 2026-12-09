# PRD Quality Review — Nadmetanja Ogulin

## Overall verdict
PRD je jasan, uzak i primjenjiv za mali interni alat: pokriva stvarni Excel/PDF tok (objava→zapisnik→SVE/Pivot), ima testabilne FR-ove i eksplicitne ne-ciljeve. Glavni rizici nisu strateški nego implementacijski (parsiranje PDF-a, rubni slučajevi “neprodano”/tie-break) i nekoliko otvorenih pitanja koja su prihvatljivo odgođena za v1.

## Decision-readiness — adequate
Odluke su uglavnom eksplicitne: Ogulin-only, samo pobjednik, neprodano odvojeno, franko ručni unos (ukupno), godina kao kontekst, lokalno pa integracija kasnije. Trade-off brzina/točnost i jednostavnost/feature-creep imenovani su kroz ne-ciljeve i kontramjere. Otvorena pitanja su stvarna (format PDF-a, tie potvrda, stupci izvoza), ne retorička.

### Findings
- **[medium]** Normalizacija PDF vrijednosti nije specificirana (§8 OQ5) — postoci/decimalni zarez/tisućice mogu slomiti izračun. *Fix:* pri implementaciji definirati parser pravila i test fixture iz 2026-42/2026-29.

## Substance over theater — strong
Nema persona-theatera, buzzworda ni generičkih NFR-ova. Vizija i JTBD su konkretni (ručni Excel, Ogulin, petak/uvoz). Sekcije su kratke i vezane uz stvarni posao.

### Findings
- Nema kritičnih nalaza.

## Strategic coherence — adequate
Teza je jasna: zamijeniti ručni Excel pouzdanim uvozom + bazom + pregledima za jednu godinu/UŠP. MVP opseg slijedi tezu. Mjere uspjeha mjere ishod (vrijeme uvoza, točnost pobjednika, izvoz pregleda), ne “aktivnost”.

### Findings
- **[low]** “Integracija u pracenje-dispozicija” je spomenuta ali namjerno bez zahtjeva (§1, §5, §6.2) — ok za v1, ali treba ne zaboraviti čisti model podataka. *Fix:* zadržati kao napomenu pri arhitekturi.

## Done-ness clarity — adequate
Većina FR-ova ima provjerljive posljedice (ključ zapisa, formula, tie pravilo, odvojeni tab, filtri, izvoz). Nekoliko rubova ostaje za potvrdu primjerima.

### Findings
- **[medium]** “Neprodano” definiran kao “nema ponude” (§3, FR-12) uz primjer JN 2026-29, ali nije potvrđeno na više zapisnika. *Fix:* validirati na 3-5 povijesnih zapisnika pri backfillu.
- **[medium]** Ponašanje ponovnog uvoza za ručna polja označeno ASSUMPTION (§FR-9). *Fix:* potvrditi prije implementacije (preporuka: ne brisati franko/napomenu).

## Scope honesty — strong
Ne-ciljevi su eksplicitni (bez drugih UŠP-ova, bez auto-franko, bez svih ponuda, bez schedulera, bez potpune integracije). Pretpostavke su označene i indeksirane. Otvorena pitanja su navedena.

### Findings
- **[low]** OQ1 (točan redoslijed SVE stupaca) ostaje otvoren. *Fix:* uskladiti s korisnikom na prvom exportu.

## Downstream usability — adequate
Rječnik definira ključne pojmove; FR/SM ID-ovi su jedinstveni i povezani. Ključ grupe je definiran (nadmetanje + RB grupe + šumarija). Dovoljno za arhitekturu/epike malog alata.

### Findings
- **[low]** Datum otvaranja nadmetanja postoji u Excelu ali nije eksplicitno polje u FR-8/FR-12. *Fix:* dodati kao opcionalno polje pri implementaciji ako parser može pouzdano izvući.

## Shape fit — strong
Oblik odgovara internom operativnom alatu: malo UJ-ova, jasna pravila podataka, bez suvišnih enterprise sekcija. Nema over-formalizacije.

### Findings
- Nema kritičnih nalaza.

## Mechanical notes
- `[ASSUMPTION]` oznake su inline i sve imaju smisla; indeks je pokriven sekcijom 9.
- ID-ovi: FR-1..FR-19, SM-1..SM-5, SM-C1..SM-C2, UJ-1..UJ-3 — bez rupa/duplikata.
- Pojmovi konzistentni: “Neprodana grupa = nema ponude”, “Franko šumska cesta = ručni unos ukupno”, “Plaćeno više = Izlicitirano − Franko”.
- Mali jezični/encoding artefakti mogu postojati u izvorima; PRD tekst je čitak.
