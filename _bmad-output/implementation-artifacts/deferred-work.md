# Deferred Work

- source_spec: `_bmad-output/implementation-artifacts/spec-1-1-temelj-aplikacije-sqlite-baza-i-dnevnik-uvoza.md`
  status: resolved
  summary: Odvojiti commit/transaction granicu iz storage repo metoda kako bi import servis mogao atomarno zamijeniti zapis nadmetanja.
  resolution: Rijeseno u Story 1.3 (`repo` metode podrzavaju `commit=False`, `local_import_service` koristi transakcije).

- source_spec: `_bmad-output/implementation-artifacts/spec-1-1-uvoz-dbf-a-kao-nacrt-cjenika.md`
  summary: Ukloniti jednokratne `_tmp_*.py` debug/patch skriptove iz isporuke.
  evidence: Skripte su već bile untracked prije ove priče, hardkodiraju putanje i izravno prepisuju `index.html`; nastale su tijekom ranog čišćenja HTML-a, ne u implementaciji uvoza Cjenika.

- source_spec: `_bmad-output/implementation-artifacts/spec-1-1-uvoz-dbf-a-kao-nacrt-cjenika.md`
  summary: Uskladiti `datoteka_putanja` s arhitekturom tako da sadrži relativnu putanju unutar `data_dir`.
  evidence: Trenutni kod sprema apsolutnu putanju, što bi slomilo pregled artefakata ako se `data_dir` premjesti; nije dokazano da će konzument u ovoj priči to učiniti. Razriješit će zahtjev ili test u Story 1.4.

- source_spec: `_bmad-output/implementation-artifacts/spec-1-1-uvoz-dbf-a-kao-nacrt-cjenika.md`
  summary: Provjeriti hash kopije nakon `copy_artifact()` kako bi se spriječio mismatch ako se izvorni DBF promijeni između čitanja i kopiranja.
  evidence: `read_dbf()` hashira izvor prije transakcije, a `copy_artifact()` ga kopira kasnije; nije demonstrirana konkurentna izmjena. Razriješit će test koji promijeni datoteku između ta dva koraka.

- source_spec: `_bmad-output/implementation-artifacts/spec-1-1-uvoz-dbf-a-kao-nacrt-cjenika.md`
  summary: Ponoviti provjeru dupliciranog datuma unutar `BEGIN IMMEDIATE` kako bi se spriječila utrka dvaju istovremenih uvoza.
  evidence: Provjera se izvršava prije transakcije; nije demonstriran istovremeni POST. Razriješit će test s dva paralelna uvoza istog datuma.

- source_spec: `_bmad-output/implementation-artifacts/spec-1-2-validacija-nacrta-prema-pdf-kontrolnim-uzorcima.md`
  summary: Ciljati OCR samo na stranice/uzorke bez tekstnog sloja umjesto OCR-a cijelog PDF-a.
  evidence: `extract_control_samples` prvo parsira tekst, zatim `extract_rows(use_ocr=True)` OCR-a sve stranice; kašnjenje je stvarno, ali ispravka zahtijeva novu logiku za odabir stranica koju spec ne specificira.

- source_spec: `_bmad-output/implementation-artifacts/spec-1-2-validacija-nacrta-prema-pdf-kontrolnim-uzorcima.md`
  summary: Ukloniti tri duplicirana testova aktivacije i odabira cjenika u `tests/test_cjenik_validacija.py`.
  evidence: Ista imena pojavljuju se dvaput (`test_activate_validirana_blocks_same_date_and_keeps_existing_active`, `test_cannot_activate_nacrt`, `test_odabir_cjenika_po_datumu_bez_fallbacka`); duplikati su uvedeni kasnijim commitom `2cfda27`, ne Storyjem 1.2.

- source_spec: `_bmad-output/planning-artifacts/epics-cjenik-vrijednost-na-ps-2026-12-14/epics.md` (Story 2.2 / FR-22)
  summary: Dovršiti portal-prijavu i skupno otkrivanje/preuzimanje Paketa s `prodaja.hrsume.hr`.
  evidence: Aplikacija trenutno podržava ručno zadani URL i lokalnu ZIP datoteku, ali nema dokazanu prijavu u portal, dohvat popisa svih dostupnih Paketa ni izvještaj o preuzetim/preskočenim stavkama. Za implementaciju bez nagađanja potreban je anonimizirani primjer toka prijave, popisa i preuzimanja (HTML ili HTTP/API zahtjevi/odgovori); ne uključivati lozinke ni tokene.

## Deferred from: code review of epics.md (2026-12-20)

- **Hash Paketa nije prikazan u detalju Grupe** (`app/web/templates/index.html:268-270`) — blok `pkts` ispisuje `izvor / naziv / status / preuzet_at`, ali ne i `sha256`, iako AC7 traži hash. Problem je pre-existing (blok nije diran u ovom diffu), pa nije uzrokovan Storyjem 2.2.

