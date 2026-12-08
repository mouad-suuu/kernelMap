#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "[vercel_build] Building React + TypeScript frontend..."
cd "${ROOT_DIR}/frontend"
npm ci
npm run build

cd "${ROOT_DIR}"
mkdir -p data

if [ ! -f data/linux-core.db ] && [ -n "${KERNELMAP_DB_URL:-}" ]; then
  echo "[vercel_build] Downloading SQLite snapshot from KERNELMAP_DB_URL..."
  tmp_file="data/linux-core.download"
  curl -fsSL "${KERNELMAP_DB_URL}" -o "${tmp_file}"
  if head -c 2 "${tmp_file}" | od -An -tx1 | grep -qi "1f 8b"; then
    gzip -dc "${tmp_file}" > data/linux-core.db
    rm -f "${tmp_file}"
  else
    mv "${tmp_file}" data/linux-core.db
  fi
  ls -lh data/linux-core.db
elif [ -f data/linux-core.db ]; then
  echo "[vercel_build] Using existing data/linux-core.db"
else
  echo "[vercel_build] WARNING: data/linux-core.db not present and KERNELMAP_DB_URL is unset."
fi
