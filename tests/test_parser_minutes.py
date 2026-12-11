from __future__ import annotations

import pytest

from app.parser import Bid, ParseError, parse_auction, parse_zapisnik, select_winner
from tests.fixtures import (
    OBJAVA_2026_29,
    OBJAVA_2026_42,
    ZAPISNIK_2026_29,
    ZAPISNIK_2026_42,
    fixture_path,
)


def _group_by_rb(groups, rb):
    return next(g for g in groups if g.rb == rb)


def test_zapisnik_2026_42_parses_ogulin_groups():
    groups = parse_zapisnik(fixture_path(ZAPISNIK_2026_42))

    assert [g.rb for g in groups] == [1, 7, 8, 9]
    assert all(g.bids for g in groups)


def test_zapisnik_2026_42_group_1_winner():
    groups = parse_zapisnik(fixture_path(ZAPISNIK_2026_42))
    group = _group_by_rb(groups, 1)

    assert group.winner is not None
    assert group.winner.naziv_kupca == "DRVO-M d.o.o."
    assert group.winner.oib == "25641390103"
    assert group.winner.posto_iznad_pocetne == 1.11


def test_zapisnik_2026_42_group_7_highest_percentage_wins():
    groups = parse_zapisnik(fixture_path(ZAPISNIK_2026_42))
    group = _group_by_rb(groups, 7)

    assert len(group.bids) == 3
    # Stvarni zapisnik: najveci postotak je 12,99% (Ratkovic), nema izjednacenja
    # na 1,00%; pobjednik je ponuda s najvecim postotkom.
    assert group.winner is not None
    assert group.winner.naziv_kupca == "Stolarija i pilana Ratković"
    assert group.winner.oib == "23302807642"
    assert group.winner.posto_iznad_pocetne == 12.99


def test_zapisnik_2026_42_groups_8_and_9_winner_branal():
    groups = parse_zapisnik(fixture_path(ZAPISNIK_2026_42))

    for rb in (8, 9):
        group = _group_by_rb(groups, rb)
        assert group.winner is not None
        assert group.winner.naziv_kupca == "BRANAL d.o.o."
        assert group.winner.oib == "SI91284147"
        assert group.winner.posto_iznad_pocetne == 45.46

    assert len(_group_by_rb(groups, 8).bids) == 5
    assert len(_group_by_rb(groups, 9).bids) == 4


def test_zapisnik_2026_29_has_no_ogulin_bids():
    assert parse_zapisnik(fixture_path(ZAPISNIK_2026_29)) == []


def test_tie_break_picks_first_row():
    bids = [
        Bid(naziv_kupca="Prvi d.o.o.", oib="11111111111", posto_iznad_pocetne=10.0),
        Bid(naziv_kupca="Drugi d.o.o.", oib="22222222222", posto_iznad_pocetne=10.0),
    ]

    winner = select_winner(bids)

    assert winner is not None
    assert winner.naziv_kupca == "Prvi d.o.o."


def test_select_winner_none_without_bids():
    assert select_winner([]) is None


def test_zapisnik_missing_file_raises_parse_error(tmp_path):
    with pytest.raises(ParseError):
        parse_zapisnik(str(tmp_path / "nema.pdf"))


def test_zapisnik_invalid_pdf_raises_parse_error(tmp_path):
    bogus = tmp_path / "zapisnik.pdf"
    bogus.write_bytes(b"ovo nije pdf")

    with pytest.raises(ParseError):
        parse_zapisnik(str(bogus))


def test_parse_auction_2026_42_prodano_i_neprodano():
    result = parse_auction(
        fixture_path(OBJAVA_2026_42), fixture_path(ZAPISNIK_2026_42)
    )

    assert result.broj_nadmetanja == 42
    assert len(result.notice_groups) == 15
    assert {g.rb for g in result.prodano} == {1, 7, 8, 9}
    assert {g.rb for g in result.neprodano} == {
        2,
        3,
        4,
        5,
        6,
        10,
        11,
        12,
        13,
        14,
        15,
    }


def test_parse_auction_2026_29_all_neprodano():
    result = parse_auction(
        fixture_path(OBJAVA_2026_29), fixture_path(ZAPISNIK_2026_29)
    )

    assert result.broj_nadmetanja == 29
    assert result.prodano == []
    assert {g.rb for g in result.neprodano} == {1, 2, 3}
