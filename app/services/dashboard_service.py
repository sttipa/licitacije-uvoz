from __future__ import annotations
from typing import Any

from app.domain.models import IZRACUN_RAZLOGI, IZRACUN_STATUSES


def _num(v):
    return float(v) if v is not None else 0.0

def _r2(v):
    return round(v + 1e-12, 2)


def grupa_je_obradena(row: dict[str, Any]) -> bool:
    return (
        row.get('izracun_status') in ('izracunato', 'rucno')
        and row.get('vrijednost_ps_izracun') is not None
    )


def build_dashboard(prodano: list[dict[str, Any]], neprodano: list[dict[str, Any]]) -> dict[str, Any]:
    # totals (prodano) - pondered % = (sum izlicitirano / sum pocetna - 1)*100
    sum_kol = sum(_num(r.get('kolicina_m3')) for r in prodano)
    sum_poc = sum(_num(r.get('pocetna_eur')) for r in prodano)
    sum_izl = sum(_num(r.get('izlicitirano_eur')) for r in prodano)
    sum_ps = sum(_num(r.get('franko_sumska_cesta_ukupno')) for r in prodano)
    vrijednosti_izracunane = [r for r in prodano if grupa_je_obradena(r)]
    sum_vrijednost = sum(_num(r.get('vrijednost_ps_izracun')) for r in vrijednosti_izracunane)
    count_vrijednost = len(vrijednosti_izracunane)
    grupe_s_izlicitiranim = [
        r for r in vrijednosti_izracunane if r.get('izlicitirano_eur') is not None
    ]
    sum_placeno_vise = sum(
        _num(r.get('izlicitirano_eur')) - _num(r.get('vrijednost_ps_izracun'))
        for r in grupe_s_izlicitiranim
    )
    pondered_pct = ((sum_izl / sum_poc - 1) * 100) if sum_poc else None

    status_counts = {status: 0 for status in IZRACUN_STATUSES}
    razlog_counts = {kod: 0 for kod in IZRACUN_RAZLOGI}
    for r in prodano:
        status = r.get('izracun_status')
        if grupa_je_obradena(r):
            status_counts[status] += 1
        else:
            status_counts['nije_izracunato'] += 1
            if status == 'nije_izracunato':
                kod = r.get('izracun_razlog')
                if kod in razlog_counts:
                    razlog_counts[kod] += 1
                elif kod:
                    razlog_counts['greska'] += 1

    ukupno_grupa = len(prodano)
    izostavljeno_grupa = ukupno_grupa - count_vrijednost
    totals = {
        'kolicina_m3': _r2(sum_kol),
        'pocetna_eur': _r2(sum_poc),
        'izlicitirano_eur': _r2(sum_izl),
        'pondered_pct': round(pondered_pct, 4) if pondered_pct is not None else None,
        'vrijednost_ps': _r2(sum_ps),
        'vrijednost_ps_izracun': (
            _r2(sum_vrijednost) if count_vrijednost or not prodano else None
        ),
        'placeno_vise': (
            _r2(sum_placeno_vise) if grupe_s_izlicitiranim or not prodano else None
        ),
        'placeno_vise_grupa': len(grupe_s_izlicitiranim),
        'izracunato_grupa': count_vrijednost,
        'nije_izracunato_grupa': izostavljeno_grupa,
        'ukupno_grupa': ukupno_grupa,
        'pokrivenost_pct': round(count_vrijednost / ukupno_grupa * 100, 2) if ukupno_grupa else None,
        'razlika_lic_ps': _r2(sum_izl - sum_ps),
    }

    # pivot by kupac (like Excel pivot 0)
    by_kupac: dict[str, dict[str, float]] = {}
    for r in prodano:
        kupac = (r.get('kupac_naziv') or '(bez kupca)').strip() or '(bez kupca)'
        a = by_kupac.setdefault(kupac, {'kolicina_m3':0.0,'vrijednost_ps':0.0,'izlicitirano_eur':0.0})
        a['kolicina_m3'] += _num(r.get('kolicina_m3'))
        a['vrijednost_ps'] += _num(r.get('franko_sumska_cesta_ukupno'))
        a['izlicitirano_eur'] += _num(r.get('izlicitirano_eur'))
    pivot_kupac = []
    for kupac, a in sorted(by_kupac.items()):
        razlika = a['izlicitirano_eur'] - a['vrijednost_ps']
        razlika_m3 = (razlika / a['kolicina_m3']) if a['kolicina_m3'] else None
        pivot_kupac.append({
            'kupac': kupac,
            'kolicina_m3': _r2(a['kolicina_m3']),
            'vrijednost_ps': _r2(a['vrijednost_ps']),
            'izlicitirano_eur': _r2(a['izlicitirano_eur']),
            'razlika_lic_ps': _r2(razlika),
            'razlika_m3': _r2(razlika_m3) if razlika_m3 is not None else None,
        })

    # pivot sumarija x vrsta drva x KDS (kolicina / izlicitirano)
    # collect KDS columns
    kds_set = sorted({(r.get('kds') or '').strip() for r in prodano if (r.get('kds') or '').strip()})
    # build nested
    def build_matrix(value_field: str):
        rows: dict[tuple[str,str], dict[str,float]] = {}
        for r in prodano:
            sumarija = (r.get('sumarija') or '').strip()
            vrsta = (r.get('vrsta_drva') or '').strip()
            kds = (r.get('kds') or '').strip()
            key = (sumarija, vrsta)
            row = rows.setdefault(key, {k:0.0 for k in kds_set})
            row.setdefault(kds, 0.0)
            row[kds] = row.get(kds, 0.0) + _num(r.get(value_field))
        out = []
        # group by sumarija with subtotals
        by_sum: dict[str, list[tuple[str,dict[str,float]]]] = {}
        for (sumarija, vrsta), vals in rows.items():
            by_sum.setdefault(sumarija, []).append((vrsta, vals))
        grand = {k:0.0 for k in kds_set}
        for sumarija in sorted(by_sum.keys()):
            items = sorted(by_sum[sumarija], key=lambda x: x[0])
            sub = {k:0.0 for k in kds_set}
            for vrsta, vals in items:
                row_total = sum(vals.get(k,0.0) for k in kds_set)
                for k in kds_set:
                    sub[k] += vals.get(k,0.0)
                    grand[k] += vals.get(k,0.0)
                out.append({'level':'row','sumarija':sumarija,'vrsta_drva':vrsta,'values':{k:_r2(vals.get(k,0.0)) for k in kds_set}, 'total':_r2(row_total)})
            out.append({'level':'subtotal','sumarija':sumarija,'vrsta_drva':'Ukupno','values':{k:_r2(sub[k]) for k in kds_set}, 'total':_r2(sum(sub.values()))})
        out.append({'level':'grand','sumarija':'UKUPNO','vrsta_drva':'','values':{k:_r2(grand[k]) for k in kds_set}, 'total':_r2(sum(grand.values()))})
        return out

    pivot_kolicina = build_matrix('kolicina_m3')
    pivot_izlicitirano = build_matrix('izlicitirano_eur')

    return {
        'totals': totals,
        'izracun_statusi': status_counts,
        'izracun_razlozi': razlog_counts,
        'pivot_kupac': pivot_kupac,
        'pivot_kolicina': pivot_kolicina,
        'pivot_izlicitirano': pivot_izlicitirano,
        'kds_columns': kds_set,
        'neprodano_count': len(neprodano),
    }
