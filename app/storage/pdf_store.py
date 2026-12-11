from __future__ import annotations

import shutil
from pathlib import Path


def store_pdf(source: str | Path, data_dir: str | Path, godina: int, broj_nadmetanja: str) -> str:
    """Kopira PDF u data_dir/pdfs/<godina>/<broj>/ i vraca odredisnu putanju."""
    src = Path(source)
    dest_dir = Path(data_dir) / "pdfs" / str(godina) / str(broj_nadmetanja)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src.name
    if src.resolve() != dest.resolve():
        shutil.copy2(src, dest)
    return str(dest)
