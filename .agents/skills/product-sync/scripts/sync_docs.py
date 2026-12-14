#!/usr/bin/env python3
"""Sync engineering architecture docs into product-docs/ with SHA-256 manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_title(path: Path) -> str:
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            stripped = line.strip()
            if stripped.startswith("# "):
                return stripped[2:].strip()
    except OSError:
        pass
    return path.stem


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync docs/arquitetura into product-docs/")
    default_source = os.environ.get("SELETORTIKTOK_DOCS_DIR", "../seletortiktok/docs/arquitetura")
    parser.add_argument("--source", default=default_source, help="Path to engineering docs/arquitetura")
    parser.add_argument("--dest", default="product-docs", help="Destination root directory")
    parser.add_argument("--dry-run", action="store_true", help="Report changes without writing")
    parser.add_argument("--check", action="store_true", help="Exit non-zero if destination is out of sync")
    args = parser.parse_args()

    source_dir = Path(args.source).resolve()
    dest_root = Path(args.dest).resolve()
    dest_arch = dest_root / "arquitetura"
    manifest_path = dest_root / "sync_manifest.json"
    index_path = dest_root / "INDEX.md"

    if not source_dir.is_dir():
        print(f"ERROR: Source directory not found: {source_dir}", file=sys.stderr)
        return 2

    source_files = {p.name: p for p in sorted(source_dir.glob("*.md"))}
    old_manifest: dict[str, str] = {}
    if manifest_path.is_file():
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            old_manifest = data.get("files", {})
        except (OSError, json.JSONDecodeError):
            old_manifest = {}

    new_hashes = {name: sha256_file(path) for name, path in source_files.items()}

    added = sorted(name for name in new_hashes if name not in old_manifest)
    removed = sorted(name for name in old_manifest if name not in new_hashes)
    modified = sorted(
        name for name in new_hashes if name in old_manifest and old_manifest[name] != new_hashes[name]
    )
    unchanged = sorted(
        name for name in new_hashes if name in old_manifest and old_manifest[name] == new_hashes[name]
    )

    dest_missing = [name for name in new_hashes if not (dest_arch / name).is_file()]
    in_sync = not (added or removed or modified or dest_missing)

    print(f"Source: {source_dir}")
    print(f"Total: {len(new_hashes)} | Added: {len(added)} | Modified: {len(modified)} | Removed: {len(removed)} | Unchanged: {len(unchanged)}")
    if added:
        print("  ADDED:", ", ".join(added))
    if modified:
        print("  MODIFIED:", ", ".join(modified))
    if removed:
        print("  REMOVED:", ", ".join(removed))

    if args.check:
        if not in_sync:
            print("CHECK FAILED: product-docs is out of sync with source.", file=sys.stderr)
            return 1
        print("CHECK OK: product-docs is 100% in sync.")
        return 0

    if args.dry_run:
        print("DRY-RUN: No files were modified.")
        return 0

    dest_arch.mkdir(parents=True, exist_ok=True)
    for name, src_path in source_files.items():
        shutil.copy2(src_path, dest_arch / name)

    for name in removed:
        orphan = dest_arch / name
        if orphan.is_file():
            orphan.unlink()

    manifest_payload = {
        "synced_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_file_count": len(new_hashes),
        "files": new_hashes,
    }
    manifest_path.write_text(json.dumps(manifest_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    lines = [
        "# Product Architecture Index (SSOT)",
        "",
        f"Total modules synced: **{len(source_files)}**",
        "",
        "| File | Title |",
        "| :--- | :--- |",
    ]
    for name in sorted(source_files):
        title = extract_title(dest_arch / name).replace("|", "\\|")
        lines.append(f"| `{name}` | {title} |")
    index_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"SYNC COMPLETE: {len(source_files)} files written to {dest_arch}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
