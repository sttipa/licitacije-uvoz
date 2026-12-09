# Deferred Work

- source_spec: `_bmad-output/implementation-artifacts/spec-1-1-temelj-aplikacije-sqlite-baza-i-dnevnik-uvoza.md`
  summary: Odvojiti commit/transaction granicu iz storage repo metoda kako bi import servis mogao atomarno zamijeniti zapis nadmetanja.
  evidence: `app/storage/repo.py` radi `conn.commit()` unutar `insert_nadmetanje_log`; Story 1.3/1.4 trebaju transakcijski re-import bez djelomičnog spremanja (AD-4/NFR-5). Nije uzrokovalo bug u Story 1.1 (nema import flow), ali blokira čistu kompoziciju.
