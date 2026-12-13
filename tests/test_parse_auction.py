from __future__ import annotations

import shutil

import pytest

from app.parser import parse_auction
from app.parser.parse_minutes import parse_zapisnik
from app.services.local_import_service import import_local_folder
from app.storage.db import get_connection, init_db
from tests.fixtures import (
    IZMJENA_2026_15,
    OBJAVA_2026_06,
    OBJAVA_2026_15,
    OBJAVA_2026_20,
    ZAPISNIK_2026_06,
    ZAPISNIK_2026_15,
    ZAPISNIK_2026_20,
    fixture_path,
)


def test_merged_zapisnik_line_is_split_across_notice_lines():
    result = parse_auction(fixture_path(OBJAVA_2026_06), fixture_path(ZAPISNIK_2026_06))

    merged = [line for line in result.lines if line.notice.rb == 20 and line.notice.sumarija == "Josipdol"]
    assert len(merged) == 2
    assert sorted(line.notice.kolicina_m3 for line in merged) == [80.0, 250.0]
    assert sorted(line.izlicitirano_eur for line in merged) == [755.32, 2360.38]
    assert sum(line.izlicitirano_eur for line in merged) == pytest.approx(3115.70)
    assert any("spojeno" in w for w in result.warnings)


def test_matching_quantity_selects_right_zapisnik_line():
    result = parse_auction(fixture_path(OBJAVA_2026_20), fixture_path(ZAPISNIK_2026_20))

    bukva = [
        line
        for line in result.lines
        if line.notice.rb == 14 and line.notice.sumarija == "Saborsko" and line.notice.vrsta_drva == "BUKVA"
    ]
    by_qty = {round(line.notice.kolicina_m3, 2): line for line in bukva}
    assert by_qty[143.18].minutes.kolicina_m3 == 143.18
    assert by_qty[143.18].izlicitirano_eur == 8185.22
    assert by_qty[51.29].minutes.kolicina_m3 == 51.29
    assert by_qty[51.29].izlicitirano_eur == 2747.46


def test_wrapped_buyer_name_excludes_table_header():
    groups = parse_zapisnik(fixture_path(ZAPISNIK_2026_20))
    group = next(g for g in groups if g.rb == 2 and g.sumarija == "Josipdol")

    assert group.winner is not None
    assert group.winner.naziv_kupca == "GEC GP d.o.o."
    assert group.winner.oib == "84623682804"


def test_amendment_objava_is_ignored_when_base_objava_exists(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    for name in (OBJAVA_2026_15, IZMJENA_2026_15, ZAPISNIK_2026_15):
        shutil.copy2(fixture_path(name), src / name)
    data_dir = tmp_path / "data"

    result = import_local_folder(src, data_dir=data_dir)

    assert result["summary"]["uvezeno"] == 1
    assert result["summary"]["greska"] == 0
    conn = get_connection(init_db(data_dir))
    try:
        nad = conn.execute("SELECT id FROM nadmetanja WHERE broj_nadmetanja='15'").fetchone()
        prod = conn.execute("SELECT COUNT(*) FROM grupe_prodane WHERE nadmetanje_id=?", (nad["id"],)).fetchone()[0]
    finally:
        conn.close()
    assert prod == 11
