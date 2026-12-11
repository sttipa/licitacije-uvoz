"""Cisti parser objave i zapisnika UŠP Ogulin.

Javni API:
    parse_objava   - grupe UŠP Ogulin iz PDF objave
    parse_zapisnik - ponude i pobjednici UŠP Ogulin iz PDF zapisnika
    parse_auction  - spojeni rezultat (prodano/neprodano) jednog nadmetanja

Modul ne smije uvoziti DB, web ili FastAPI sloj (parser je pure).
"""
from app.parser.models import (
    AuctionParseResult,
    Bid,
    MinutesGroup,
    NoticeGroup,
    ParseError,
    Winner,
)
from app.parser.parse_auction import parse_auction
from app.parser.parse_minutes import parse_zapisnik, select_winner
from app.parser.parse_notice import parse_objava

__all__ = [
    "AuctionParseResult",
    "Bid",
    "MinutesGroup",
    "NoticeGroup",
    "ParseError",
    "Winner",
    "parse_auction",
    "parse_objava",
    "parse_zapisnik",
    "select_winner",
]
