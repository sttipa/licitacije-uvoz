# Deferred Work

- source_spec: `_bmad-output/implementation-artifacts/spec-1-1-temelj-aplikacije-sqlite-baza-i-dnevnik-uvoza.md`
  status: resolved
  summary: Odvojiti commit/transaction granicu iz storage repo metoda kako bi import servis mogao atomarno zamijeniti zapis nadmetanja.
  resolution: Rijeseno u Story 1.3 (`repo` metode podrzavaju `commit=False`, `local_import_service` koristi transakcije).
