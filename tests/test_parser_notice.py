from __future__ import annotations

import pytest

from app.parser import ParseError, parse_objava
from app.parser.normalize import parse_hr_number, parse_hr_percent
from tests.fixtures import OBJAVA_2026_29, OBJAVA_2026_42, fixture_path


def test_objava_2026_42_returns_15_ogulin_groups():
    groups = parse_objava(fixture_path(OBJAVA_2026_42))

    assert len(groups) == 15
    assert [g.rb for g in groups] == list(range(1, 16))

    first = groups[0]
    assert first.rb == 1
    assert first.sumarija == "Saborsko"
    assert first.vrsta_drva == "JELA"
    assert first.kds == "I-III"
    assert first.kolicina_m3 == 50.8
    assert first.pocetna_eur == 4999.23
    assert first.pocetna_eur_m3 == 98.41

    seventh = groups[6]
    assert seventh.rb == 7
    assert seventh.sumarija == "Saborsko"
    assert seventh.vrsta_drva == "BUKVA"
    assert seventh.kolicina_m3 == 24.67
    assert seventh.pocetna_eur == 1468.61
    assert seventh.pocetna_eur_m3 == 59.53

    eighth = groups[7]
    assert eighth.rb == 8
    assert eighth.sumarija == "Ogulin"
    assert eighth.kolicina_m3 == 100.0


def test_objava_2026_29_returns_3_ogulin_groups():
    groups = parse_objava(fixture_path(OBJAVA_2026_29))

    assert len(groups) == 3
    assert [g.rb for g in groups] == [1, 2, 3]
    assert all(g.sumarija == "Josipdol" for g in groups)
    assert all(g.vrsta_drva == "JELA" for g in groups)


def test_objava_invalid_pdf_raises_parse_error(tmp_path):
    bogus = tmp_path / "objava.pdf"
    bogus.write_bytes(b"ovo nije pdf")

    with pytest.raises(ParseError):
        parse_objava(str(bogus))


def test_objava_missing_file_raises_parse_error(tmp_path):
    with pytest.raises(ParseError):
        parse_objava(str(tmp_path / "nema.pdf"))


def test_parse_hr_number():
    assert parse_hr_number("1.234,56") == 1234.56
    assert parse_hr_number("50,8") == 50.8
    assert parse_hr_number("47,16") == 47.16


def test_parse_hr_percent():
    assert parse_hr_percent("10%") == 10.0
    assert parse_hr_percent("1,11%") == 1.11
