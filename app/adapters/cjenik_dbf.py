from __future__ import annotations

import hashlib
import shutil
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from dbfread import DBF

OBAVEZNA_POLJA = ("ID", "VRSTA", "SORTIMENT", "RAZRED", "CIJENA")
CIJENOVNA_POLJA = ("CIJENANP", "CIJENAKPO", "CIJENAKP", "CIJENA", "CIJENAGS", "CIJENAG")
CIJENA_KVANT = Decimal("0.01")


class CjenikError(Exception):
    pass


class MissingColumnError(CjenikError):
    pass


class InvalidRowError(CjenikError):
    pass


class ArtifactCopyError(CjenikError):
    pass


@dataclass(frozen=True)
class CjenikStavkaPodaci:
    sifra: str
    vrsta: str | None
    sortiment: str | None
    razred: str | None
    cijena: Decimal
    redni_broj: int


@dataclass(frozen=True)
class CjenikPodaci:
    izvorni_naziv_datoteke: str
    sha256: str
    broj_redaka: int
    stavke: tuple[CjenikStavkaPodaci, ...]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _polje(row: object, naziv: str) -> object:
    if hasattr(row, "get"):
        return row.get(naziv)
    return getattr(row, naziv, None)


def _tekst(row: object, naziv: str, redni_broj: int, *, obavezno: bool = False) -> str | None:
    value = _polje(row, naziv)
    tekst = "" if value is None else str(value).strip()
    if obavezno and not tekst:
        raise InvalidRowError(f"Prazan ključ ({naziv}) u zapisu br. {redni_broj}.")
    return tekst or None


def _cijena(row: object, redni_broj: int) -> Decimal:
    value = _polje(row, "CIJENA")
    if value is None or str(value).strip() == "":
        raise InvalidRowError(f"Neispravan broj u polju CIJENA u zapisu br. {redni_broj}: {value!r}.")
    try:
        broj = Decimal(str(value).strip().replace(",", "."))
    except InvalidOperation:
        raise InvalidRowError(f"Neispravan broj u polju CIJENA u zapisu br. {redni_broj}: {value!r}.") from None
    if not broj.is_finite():
        raise InvalidRowError(f"Neispravan broj u polju CIJENA u zapisu br. {redni_broj}: {value!r}.")
    return broj.quantize(CIJENA_KVANT, rounding=ROUND_HALF_UP)


def read_dbf(source: str | Path) -> CjenikPodaci:
    path = Path(source)
    if not path.is_file():
        raise CjenikError(f"DBF datoteka ne postoji: {path}")
    sha256 = _sha256(path)
    try:
        table = DBF(str(path), encoding="cp852")
        fields = {str(field.name).upper() for field in table.fields}
        missing = [name for name in OBAVEZNA_POLJA if name not in fields]
        if missing:
            raise MissingColumnError(f"Nedostaje obavezno polje: {', '.join(missing)}.")
        stavke = []
        videne_sifre: set[str] = set()
        for redni_broj, row in enumerate(table, start=1):
            sifra = _tekst(row, "ID", redni_broj, obavezno=True)
            if sifra in videne_sifre:
                raise InvalidRowError(f"Duplicirani ključ (ID) {sifra} u zapisu br. {redni_broj}.")
            videne_sifre.add(sifra)
            stavke.append(
                CjenikStavkaPodaci(
                    sifra=str(sifra),
                    vrsta=_tekst(row, "VRSTA", redni_broj),
                    sortiment=_tekst(row, "SORTIMENT", redni_broj),
                    razred=_tekst(row, "RAZRED", redni_broj),
                    cijena=_cijena(row, redni_broj),
                    redni_broj=redni_broj,
                )
            )
    except CjenikError:
        raise
    except Exception as exc:
        raise CjenikError(f"Ne mogu čitati DBF datoteku {path}: {exc}") from exc
    return CjenikPodaci(
        izvorni_naziv_datoteke=path.name,
        sha256=sha256,
        broj_redaka=len(stavke),
        stavke=tuple(stavke),
    )


def _sanitize_filename(name: str) -> str:
    base = Path(name).name
    cleaned = "".join(slovo if slovo.isalnum() or slovo in "-_." else "_" for slovo in base).strip(". ")
    return cleaned or "cjenik.dbf"


def copy_artifact(source: str | Path, data_dir: str | Path, verzija_id: int) -> Path:
    src = Path(source)
    dest_dir = Path(data_dir) / "cjenici" / str(int(verzija_id))
    dest = dest_dir / _sanitize_filename(src.name)
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
        if src.resolve() == dest.resolve():
            return dest
        tmp = dest_dir / f".{dest.name}.tmp"
        try:
            shutil.copy2(src, tmp)
            tmp.replace(dest)
        finally:
            if tmp.exists():
                tmp.unlink()
    except OSError as exc:
        raise ArtifactCopyError(f"Kopiranje DBF datoteke u {dest} nije uspjelo: {exc}") from exc
    return dest


def remove_artifact(path: str | Path) -> None:
    artifact = Path(path)
    if artifact.is_file():
        artifact.unlink()
    try:
        artifact.parent.rmdir()
    except OSError:
        pass
