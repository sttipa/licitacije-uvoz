---
title: 'Temelj aplikacije, SQLite baza i dnevnik uvoza'
type: 'feature'
created: '2026-12-09'
status: 'done'
route: 'oneshot'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/planning-artifacts/architecture/architecture-bmad-2026-12-09/ARCHITECTURE-SPINE.md'
  - '{project-root}/_bmad-output/implementation-artifacts/epic-1-context.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Projekt nema aplikacijski kod ni bazu; operater UŠP Ogulin nema gdje pouzdano spremati rezultate uvoza nadmetanja niti vidjeti što je već obrađeno.

**Approach:** Postaviti lokalni modularni monolit (FastAPI + Jinja2 + SQLite/std lib) sa slojevima `web/`, `services/`, `storage/`, `domain/`, `parser/` (prazan skeleton). Kreirati eksplicitnu SQLite shemu (nadmetanja/dnevnik, dokumenti, grupe_prodane, grupe_neprodane, ponuditelji) i minimalni dashboard koji prikazuje dnevnik uvoza; pokriveno pytest testovima.

</frozen-after-approval>

## Implementation Notes

- Plan: mali greenfield skeleton, bez nejasnoća/ireverzibilnih koraka; route oneshot.
- Dodani: `.gitignore`, `requirements.txt`, `main.py`, `app/domain/models.py`, `app/storage/db.py`, `app/storage/repo.py`, `app/services/import_log_service.py`, `app/web/routes.py`, `app/web/templates/index.html`, `tests/test_storage.py`, `app/parser/__init__.py`.
- SQLite shema eksplicitna (CREATE TABLE IF NOT EXISTS) s CHECK statusa, UNIQUE ključevima (nadmetanje, grupa) i FK; `data_dir` konfigurabilan (`data/` default).
- Provjera: `python -m pytest tests -q` -> 4 passed.
- Ispravak nakon blind-hunter pregleda: korigiran UTF-8 tekst (mojibake) u modelu/templateu i proširen `.gitignore` (*.db/*.sqlite/*.log/OS).

## Spec Change Log

## Review Triage Log

- `app/storage/repo.py:9-33` commit unutar repo metode — verdict: medium (deferred). Evidence: potvrđeno čitanjem; sad bez štete jer postoji samo insert/list, ali sprječava atomarni re-import (Story 1.3/AD-4). Zabilježeno u `deferred-work.md`; nije patchano da se ne mijenja ponašanje bez import flow-a.
- `main.py:17,26` init DB na importu/modul razini — verdict: low (rejected). Evidence: namjerno jednostavan entrypoint; `create_app(data_dir)` je eksplicitan i testovi ga koriste; nema dokaza o štetnom side-effectu u ciljnom lokalnom pokretanju.
- `app/services/import_log_service.py` init_db na read + bez paginacije — verdict: low (rejected). Evidence: idempotentno i osigurava praznu DB za dashboard; volumen dnevnika mali/lokalan.
- `app/web/routes.py` nevalidirana godina/putanje kao tekst — verdict: false/low. Evidence: FastAPI tipizira `godina` kao int; putanje se renderiraju kao tekst, ne kao link/download ruta.
- `app/web/templates/index.html`, `app/domain/models.py` mojibake HR znakovi — verdict: high (patched). Evidence: pronađeni ne-ASCII oštećeni znakovi (`Dopu�teno` itd.); zamijenjeno ispravnim UTF-8 tekstom.
- Nedostaju repo operacije/upsert/migracije/šira validacija — verdict: maybe-false/out-of-scope (deferred where relevant). Evidence: traženo kasnijim pričama/specom izričito isključeno za 1.1; ključni transakcijski dio deferiran.
- Nedostaju README/pyproject/lint config — verdict: low (rejected). Evidence: nije traženo AC-om Story 1.1; ne blokira lokalni rad/test.
- Worktree sadrži nevezane promjene izvan `licitacije-uvoz` — verdict: false (za ovaj changeset). Evidence: `git status` pokazuje promjene na razini `C:\VSCode` roota; `licitacije-uvoz` je zaseban untracked dir, commit nije rađen.

