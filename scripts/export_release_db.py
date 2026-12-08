#!/usr/bin/env python3
"""Export a clean, single-file, read-only-safe gzipped SQLite snapshot for GitHub Releases."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import shutil
import sqlite3
from pathlib import Path


def export_release_db(src_path: Path, out_gz: Path) -> None:
    if not src_path.is_file():
        raise FileNotFoundError(f"Source database not found: {src_path}")

    out_gz.parent.mkdir(parents=True, exist_ok=True)
    tmp_db = out_gz.with_suffix(".tmp.db")
    tmp_db.unlink(missing_ok=True)

    try:
        src_conn = sqlite3.connect(str(src_path))
        dst_conn = sqlite3.connect(str(tmp_db))
        src_conn.backup(dst_conn)
        src_conn.close()

        # Convert to single-file rollback journal mode for immutable read-only mounts (Vercel/Docker)
        dst_conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        dst_conn.execute("PRAGMA journal_mode = DELETE;")
        dst_conn.commit()
        dst_conn.close()

        raw_size = tmp_db.stat().st_size
        hasher = hashlib.sha256()
        with tmp_db.open("rb") as f_in, gzip.open(out_gz, "wb", compresslevel=9) as f_out:
            shutil.copyfileobj(f_in, f_out)
        with out_gz.open("rb") as f_gz:
            for chunk in iter(lambda: f_gz.read(1024 * 1024), b""):
                hasher.update(chunk)

        gz_size = out_gz.stat().st_size
        print(f"Exported: {out_gz}")
        print(f"  Raw SQLite : {raw_size / (1024 * 1024):.2f} MiB ({raw_size:,} bytes)")
        print(f"  Gzipped    : {gz_size / (1024 * 1024):.2f} MiB ({gz_size:,} bytes)")
        print(f"  SHA256     : {hasher.hexdigest()}")
    finally:
        tmp_db.unlink(missing_ok=True)
        Path(f"{tmp_db}-wal").unlink(missing_ok=True)
        Path(f"{tmp_db}-shm").unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Package a single-file read-only-safe linux-core.db.gz for GitHub Releases / Vercel."
    )
    parser.add_argument("--src", default="data/linux-core.db")
    parser.add_argument("--out", default="data/linux-core.db.gz")
    args = parser.parse_args()
    export_release_db(Path(args.src), Path(args.out))


if __name__ == "__main__":
    main()
