"""Vercel Python ASGI entrypoint for kernelMap read-only FastAPI backend."""

from __future__ import annotations

import gzip
import os
import shutil
import sys
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from documenter.api import create_app  # noqa: E402


def _resolve_db_path() -> Path:
    env_db = os.environ.get("KERNELMAP_DB", "").strip()
    if env_db:
        candidate = Path(env_db)
        if candidate.is_file():
            return candidate

    bundled_db = ROOT_DIR / "data" / "linux-core.db"
    if bundled_db.is_file():
        return bundled_db

    db_url = os.environ.get("KERNELMAP_DB_URL", "").strip()
    if db_url:
        tmp_db = Path("/tmp/kernelmap-linux-core.db")
        if tmp_db.is_file() and tmp_db.stat().st_size > 0:
            return tmp_db

        tmp_download = Path(f"/tmp/kernelmap-download-{os.getpid()}.tmp")
        tmp_out = Path(f"/tmp/kernelmap-db-{os.getpid()}.tmp")
        req = urllib.request.Request(
            db_url,
            headers={"User-Agent": "kernelMap-vercel/0.1"},
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp, tmp_download.open("wb") as f:
                shutil.copyfileobj(resp, f)
            with tmp_download.open("rb") as f:
                magic = f.read(2)
            if magic == b"\x1f\x8b":
                with gzip.open(tmp_download, "rb") as gz_in, tmp_out.open("wb") as out_f:
                    shutil.copyfileobj(gz_in, out_f)
                tmp_download.unlink(missing_ok=True)
                os.replace(tmp_out, tmp_db)
            else:
                os.replace(tmp_download, tmp_db)
            return tmp_db
        finally:
            tmp_download.unlink(missing_ok=True)
            tmp_out.unlink(missing_ok=True)

    raise RuntimeError(
        "kernelMap SQLite snapshot not found. Set KERNELMAP_DB_URL in Vercel "
        "Environment Variables pointing to your linux-core.db.gz GitHub Release asset."
    )


app = create_app(
    db_path=_resolve_db_path(),
    overlay_path=ROOT_DIR / "overlays" / "linux-core.yaml",
    frontend_dist=None,
    read_only=True,
)
