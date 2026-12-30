#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Download, verify, and extract the public Olist e-commerce dataset.

Source : https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce
License: CC BY-NC-SA 4.0 (see dataset metadata and docs/data_source.md)

The raw CSVs are intentionally ignored by git. Anyone can rebuild them with:
    python scripts/download_olist.py

Only the Python standard library is required for this step.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import sys
import urllib.request
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RAW_DIR = PROJECT_ROOT / "data" / "raw"
DOWNLOAD_URL = "https://www.kaggle.com/api/v1/datasets/download/olistbr/brazilian-ecommerce"
EXPECTED_ZIP_SHA256 = "967e41e04fc306fe604e2a693f488995a8b41e5047418f8a5c8e4abd6deca784"
EXPECTED_CSV_COUNT = 9


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url: str, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "olist-flagship-setup/1.0"})
    print(f"Downloading {url}")
    with urllib.request.urlopen(request, timeout=120) as response, tmp.open("wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        last_report = 0
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if total and done - last_report >= 5 * 1024 * 1024:
                print(f"  {done / 1048576:.1f}/{total / 1048576:.1f} MiB")
                last_report = done
    os.replace(tmp, target)
    print(f"  saved {done / 1048576:.1f} MiB -> {target}")


def count_rows(path: Path) -> int:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return max(sum(1 for _ in csv.reader(f)) - 1, 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--force", action="store_true", help="redownload even if a verified zip exists")
    args = parser.parse_args()

    raw_dir: Path = args.raw_dir
    raw_dir.mkdir(parents=True, exist_ok=True)
    archive = raw_dir / "brazilian-ecommerce.zip"

    if args.force or not archive.exists():
        download(DOWNLOAD_URL, archive)
    else:
        print(f"Using existing archive: {archive}")

    actual = sha256_of(archive)
    if actual != EXPECTED_ZIP_SHA256:
        print("SHA256 mismatch. Expected:", EXPECTED_ZIP_SHA256, file=sys.stderr)
        print("Actual  :", actual, file=sys.stderr)
        print("Delete the archive or rerun with --force if the source genuinely changed.", file=sys.stderr)
        return 1
    print(f"SHA256 verified: {actual}")

    files = []
    with zipfile.ZipFile(archive) as zf:
        bad = zf.testzip()
        if bad is not None:
            print(f"Corrupt member in archive: {bad}", file=sys.stderr)
            return 1
        members = [m for m in zf.infolist() if m.filename.lower().endswith(".csv")]
        if len(members) != EXPECTED_CSV_COUNT:
            print(f"Expected {EXPECTED_CSV_COUNT} CSV files, found {len(members)}", file=sys.stderr)
            return 1
        for member in sorted(members, key=lambda m: m.filename):
            # Flatten any archive directories and never trust member paths.
            name = Path(member.filename).name
            target = raw_dir / name
            with zf.open(member) as src, target.open("wb") as dst:
                while True:
                    block = src.read(1024 * 1024)
                    if not block:
                        break
                    dst.write(block)
            files.append({"file": name, "bytes": target.stat().st_size, "rows": count_rows(target)})
            print(f"  {name:<46} {files[-1]['rows']:>9,} rows")

    manifest = {
        "dataset": "Brazilian E-Commerce Public Dataset by Olist",
        "source_url": "https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce",
        "download_url": DOWNLOAD_URL,
        "license": "CC BY-NC-SA 4.0",
        "archive_sha256": actual,
        "prepared_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "csv_files": files,
    }
    (raw_dir / "_source.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Done. {len(files)} files extracted to {raw_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
