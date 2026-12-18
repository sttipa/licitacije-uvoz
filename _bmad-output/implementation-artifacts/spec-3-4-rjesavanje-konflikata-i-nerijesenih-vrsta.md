---
title: 'Story 3.4: Rjesavanje konflikata i nerijesenih vrsta'
type: 'feature'
created: '2026-12-18'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/_bmad-output/implementation-artifacts/epic-3-context.md'
story_key: '3-4-rjesavanje-konflikata-i-nerijesenih-vrsta'
---

## Intent

Omoguciti operateru da za pojedinu nerijesenu stavku Rekapitulacije izricito odabere cjenovnu stavku iz važećeg Cjenika. Odabir mora biti potvrđen, ogranicen na tu stavku i verziju Cjenika te ne smije automatski uciti globalne alias-e.

## Boundaries & Constraints

- Odluka je vezana uz grupu, ID stavke paketa i verziju Cjenika; ne primjenjuje se na druge stavke ili grupe.
- Cijena se moze odabrati samo iz aktivnog Cjenika važećeg za datum nadmetanja.
- Potvrda nerijesene stavke ponovno izracunava grupu transakcijski; ako druge stavke ostanu nerijesene, grupa ostaje `nije_izracunato`.
- Ručni grupni iznos ne smije biti prepisan odabirom cijene.
- Odbaciti stavku paketa koja nije dio potvrđene veze i cijenu koja nije iz važećeg Cjenika.
- Odabir je eksplicitan i lokalan; ne mijenja mapiranje vrsta, Cjenik ni Paket.

## I/O & Edge-Case Matrix

| Scenario | Expected behavior |
|----------|-------------------|
| Konflikt s vise cjenovnih kandidata | Prikazati moguce stavke; traziti potvrden izbor; nakon potvrde koristiti tocno odabranu cijenu |
| Nerijesena vrsta ili sortiment | Prikazati cjenovne mogucnosti; bez potvrde nema izracunatog iznosa |
| Druga nerijesena stavka u istoj grupi | Sacuvati odabranu stavku, ali grupni rezultat ostaje neizracunat |
| Druga grupa sa istim konfliktom | Ne nasljeduje odluku |
| Zastarjeli/nacrt cjenik | Odbiti odabir |
| Rucni grupni iznos | Odbiti rjesavanje dok korisnik ne odobri zaseban prepis |

## Implementation

- Add persistent, version-scoped per-row decisions in `izracun_odluka_stavka`.
- Apply only a decision matching the current group, package row, and active price-list version.
- Expose explicit candidate selection beside unresolved rows on the package/group page.
- Record the selected price row as `izvor=rucni_odabir:<cjenik_stavka_id>` in the calculation breakdown.
- Regression tests cover conflict resolution, unknown species, group isolation, candidate visibility, and invalid price-list rejection.

## Acceptance Criteria

- Given a conflict or unresolved species/sortiment, when the operator confirms a candidate, then only that package row uses the selected price.
- Given a decision for a row, when another group or row has the same source text, then it remains unresolved until separately confirmed.
- Given an outdated price-list choice, an unconfirmed package link, or a manual group amount, the request fails explicitly and does not persist a decision.
- All affected tests pass.

## Verification

- `python -m pytest tests/test_izracun.py -q`
- `python -m pytest tests/test_portal_import.py tests/test_portal_parse.py -q`
- `python -m pytest -q --ignore=_bmad`
