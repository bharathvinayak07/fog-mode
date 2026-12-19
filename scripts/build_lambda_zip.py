from __future__ import annotations

import os
import sys
import zipfile
from pathlib import Path


EXCLUDED_DIRS = {
    ".git",
    ".venv",
    "__pycache__",
    ".pytest_cache",
    "tests",
    "assets",
    "examples",
    "dist",
    "build",
}

REQUIRED_ENTRIES = [
    "backend/lambda_handler.py",
    "backend/api/app.py",
    "data/stations_registry_demo.json",
    "data/train_schedules_demo.json",
    "frontend/index.html",
    "frontend/app.js",
    "frontend/styles.css",
    "mangum/__init__.py",
    "fastapi/__init__.py",
    "boto3/__init__.py",
]


def build_zip(build_dir: Path, output_zip: Path) -> tuple[int, int, int]:
    total_uncompressed = 0
    file_count = 0

    with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for root, dirs, files in os.walk(build_dir):
            dirs[:] = sorted(d for d in dirs if d not in EXCLUDED_DIRS)
            for name in sorted(files):
                if name.endswith((".pyc", ".pyo", ".log")) or name.startswith(".env"):
                    continue
                full_path = Path(root) / name
                rel_path = full_path.relative_to(build_dir).as_posix()
                zf.write(full_path, rel_path)
                total_uncompressed += full_path.stat().st_size
                file_count += 1

    with zipfile.ZipFile(output_zip, "r") as zf:
        names = set(zf.namelist())
        missing = [entry for entry in REQUIRED_ENTRIES if entry not in names]
        if missing:
            raise RuntimeError(f"Missing required entries in Lambda ZIP: {missing}")

        forbidden = [
            name
            for name in names
            if name.startswith((".venv/", "tests/", ".git/", "assets/", "examples/"))
            or "__pycache__" in name
            or name.endswith(".pyc")
        ]
        if forbidden:
            raise RuntimeError(f"Forbidden dev/cache entries found in Lambda ZIP: {forbidden[:5]}")

    return file_count, output_zip.stat().st_size, total_uncompressed


def main() -> int:
    if len(sys.argv) != 3:
        print("Usage: build_lambda_zip.py <build_dir> <output_zip>", file=sys.stderr)
        return 2
    build_dir = Path(sys.argv[1]).resolve()
    output_zip = Path(sys.argv[2]).resolve()
    count, compressed, uncompressed = build_zip(build_dir, output_zip)
    print(f"Created {output_zip}")
    print(f"Files packaged: {count}")
    print(f"Compressed ZIP size: {compressed} bytes ({compressed / (1024 * 1024):.2f} MB)")
    print(f"Uncompressed size: {uncompressed} bytes ({uncompressed / (1024 * 1024):.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
