#!/usr/bin/env python3
"""Strict JSON-only validator and balanced sharder for Ensemble public wrangling records."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CATEGORIES = ("fandoms", "characters", "relationships", "freeforms")
MAX_SOURCE_FILE_BYTES = 2 * 1024 * 1024
SEMVER_TAG_RE = re.compile(r"^v\d+\.\d+\.\d+$")
BIDI_AND_INVISIBLE_CHARS = {
    "\u200b",
    "\u200c",
    "\u200d",
    "\u200e",
    "\u200f",
    "\u202a",
    "\u202b",
    "\u202c",
    "\u202d",
    "\u202e",
    "\u2060",
    "\u2066",
    "\u2067",
    "\u2068",
    "\u2069",
    "\ufeff",
}


class WranglingBuildError(ValueError):
    """Raised when wrangling records violate JSON-only or schema rules."""


def check_text_safety(value: str, context: str) -> str:
    if "\x00" in value:
        raise WranglingBuildError(f"{context}: contains NUL byte")
    for ch in value:
        if ch in BIDI_AND_INVISIBLE_CHARS:
            raise WranglingBuildError(
                f"{context}: contains disallowed invisible/bidi character U+{ord(ch):04X}"
            )
        code = ord(ch)
        if code < 0x20 or code == 0x7F:
            raise WranglingBuildError(
                f"{context}: contains control character U+{code:04X}"
            )
    cleaned = value.strip()
    if not cleaned:
        raise WranglingBuildError(f"{context}: value must not be empty")
    return cleaned


def validate_and_load_source_file(path: Path, expected_category: str) -> list[dict[str, Any]]:
    if path.is_symlink():
        raise WranglingBuildError(f"{path}: symlinks are prohibited in wrangling records")
    if path.suffix != ".json":
        raise WranglingBuildError(
            f"{path}: only lowercase '.json' files are allowed in wrangling records"
        )
    raw = path.read_bytes()
    if not raw:
        raise WranglingBuildError(f"{path}: JSON file is empty")
    if len(raw) > MAX_SOURCE_FILE_BYTES:
        raise WranglingBuildError(
            f"{path}: exceeds max source file size ({MAX_SOURCE_FILE_BYTES} bytes)"
        )
    if b"\x00" in raw:
        raise WranglingBuildError(f"{path}: contains NUL byte")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise WranglingBuildError(f"{path}: invalid UTF-8 ({exc})") from exc

    stripped = text.lstrip()
    if not stripped or stripped[0] != "{":
        raise WranglingBuildError(f"{path}: top-level JSON value must be an object")

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise WranglingBuildError(f"{path}: invalid JSON ({exc})") from exc

    if not isinstance(data, dict):
        raise WranglingBuildError(f"{path}: expected JSON object")
    if data.get("schemaVersion") != 1:
        raise WranglingBuildError(f"{path}: schemaVersion must be 1")
    if data.get("category") != expected_category:
        raise WranglingBuildError(
            f"{path}: category '{data.get('category')}' does not match directory '{expected_category}'"
        )
    entries = data.get("entries")
    if not isinstance(entries, list):
        raise WranglingBuildError(f"{path}: 'entries' must be an array")

    normalized: list[dict[str, Any]] = []
    for idx, entry in enumerate(entries):
        ctx = f"{path}#entries[{idx}]"
        if not isinstance(entry, dict):
            raise WranglingBuildError(f"{ctx}: entry must be an object")
        name = entry.get("name")
        if not isinstance(name, str):
            raise WranglingBuildError(f"{ctx}.name: must be a string")
        clean_name = check_text_safety(name, f"{ctx}.name")

        aliases_raw = entry.get("aliases", [])
        if not isinstance(aliases_raw, list):
            raise WranglingBuildError(f"{ctx}.aliases: must be an array")
        aliases: list[str] = []
        seen_aliases: set[str] = set()
        for a_idx, alias in enumerate(aliases_raw):
            if not isinstance(alias, str):
                raise WranglingBuildError(f"{ctx}.aliases[{a_idx}]: must be a string")
            clean_alias = check_text_safety(alias, f"{ctx}.aliases[{a_idx}]")
            key = clean_alias.casefold()
            if key != clean_name.casefold() and key not in seen_aliases:
                seen_aliases.add(key)
                aliases.append(clean_alias)

        fandoms_raw = entry.get("fandoms", [])
        if not isinstance(fandoms_raw, list):
            raise WranglingBuildError(f"{ctx}.fandoms: must be an array")
        fandoms: list[str] = []
        seen_fandoms: set[str] = set()
        for f_idx, fandom in enumerate(fandoms_raw):
            if not isinstance(fandom, str):
                raise WranglingBuildError(f"{ctx}.fandoms[{f_idx}]: must be a string")
            clean_fandom = check_text_safety(fandom, f"{ctx}.fandoms[{f_idx}]")
            key = clean_fandom.casefold()
            if key not in seen_fandoms:
                seen_fandoms.add(key)
                fandoms.append(clean_fandom)

        normalized.append(
            {
                "name": clean_name,
                "aliases": aliases,
                "fandoms": fandoms,
            }
        )
    return normalized


def collect_records(records_dir: Path) -> dict[str, list[dict[str, Any]]]:
    if not records_dir.is_dir():
        raise WranglingBuildError(f"Records directory does not exist: {records_dir}")

    # Enforce JSON-only strictly across the entire records tree.
    for item in sorted(records_dir.rglob("*")):
        if item.is_symlink():
            raise WranglingBuildError(f"{item}: symlinks are prohibited inside records/")
        if item.is_file():
            rel = item.relative_to(records_dir)
            if item.suffix != ".json":
                raise WranglingBuildError(
                    f"{rel}: non-JSON file detected; only '.json' files are permitted in records/"
                )
            if len(rel.parts) != 2 or rel.parts[0] not in CATEGORIES:
                raise WranglingBuildError(
                    f"{rel}: files must live under one of {', '.join(CATEGORIES)}"
                )

    merged: dict[str, dict[str, dict[str, Any]]] = {cat: {} for cat in CATEGORIES}

    for category in CATEGORIES:
        cat_dir = records_dir / category
        if not cat_dir.exists():
            continue
        if not cat_dir.is_dir():
            raise WranglingBuildError(f"{cat_dir}: expected directory")
        for json_file in sorted(cat_dir.iterdir()):
            if not json_file.is_file():
                continue
            entries = validate_and_load_source_file(json_file, category)
            bucket = merged[category]
            for entry in entries:
                key = entry["name"].casefold()
                if key not in bucket:
                    bucket[key] = {
                        "name": entry["name"],
                        "aliases": list(entry["aliases"]),
                        "fandoms": list(entry["fandoms"]),
                    }
                else:
                    existing = bucket[key]
                    existing_aliases = {a.casefold() for a in existing["aliases"]}
                    for alias in entry["aliases"]:
                        if (
                            alias.casefold() != key
                            and alias.casefold() not in existing_aliases
                        ):
                            existing["aliases"].append(alias)
                            existing_aliases.add(alias.casefold())
                    existing_fandoms = {f.casefold() for f in existing["fandoms"]}
                    for fandom in entry["fandoms"]:
                        if fandom.casefold() not in existing_fandoms:
                            existing["fandoms"].append(fandom)
                            existing_fandoms.add(fandom.casefold())

    result: dict[str, list[dict[str, Any]]] = {}
    for category in CATEGORIES:
        sorted_entries = sorted(
            merged[category].values(), key=lambda e: (e["name"].casefold(), e["name"])
        )
        for entry in sorted_entries:
            entry["aliases"] = sorted(
                entry["aliases"], key=lambda a: (a.casefold(), a)
            )
            entry["fandoms"] = sorted(
                entry["fandoms"], key=lambda f: (f.casefold(), f)
            )
        result[category] = sorted_entries
    return result


def serialize_shard_bytes(category: str, bucket: int, entries: list[dict[str, Any]]) -> bytes:
    payload = {
        "schemaVersion": 1,
        "category": category,
        "bucket": bucket,
        "entries": entries,
    }
    return (
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    ).encode("utf-8")


def split_evenly(
    category: str,
    entries: list[dict[str, Any]],
    max_entries_per_shard: int,
    max_shard_bytes: int,
) -> list[tuple[int, list[dict[str, Any]], bytes]]:
    if not entries:
        return []
    shard_count = max(1, math.ceil(len(entries) / max_entries_per_shard))
    while True:
        base, rem = divmod(len(entries), shard_count)
        chunks: list[tuple[int, list[dict[str, Any]], bytes]] = []
        offset = 0
        oversized = False
        for idx in range(shard_count):
            size = base + (1 if idx < rem else 0)
            if size == 0:
                continue
            part = entries[offset : offset + size]
            offset += size
            data = serialize_shard_bytes(category, idx + 1, part)
            if len(data) > max_shard_bytes:
                if len(part) == 1:
                    raise WranglingBuildError(
                        f"Single entry '{part[0]['name']}' in {category} exceeds max shard bytes ({max_shard_bytes})"
                    )
                oversized = True
                break
            chunks.append((idx + 1, part, data))
        if not oversized:
            return chunks
        shard_count += 1


def build_wrangling_dist(
    records_dir: Path,
    output_dir: Path,
    repository: str,
    release_tag: str,
    commit_sha: str,
    max_entries_per_shard: int = 500,
    max_shard_bytes: int = 512_000,
    strict_only: bool = False,
) -> dict[str, Any]:
    if release_tag != "v0.0.0" and not SEMVER_TAG_RE.match(release_tag):
        raise WranglingBuildError(
            f"Release tag '{release_tag}' must match strict SemVer format v<major>.<minor>.<patch>"
        )
    if max_entries_per_shard < 1:
        raise WranglingBuildError("max_entries_per_shard must be >= 1")
    if max_shard_bytes < 256:
        raise WranglingBuildError("max_shard_bytes must be >= 256")

    categories = collect_records(records_dir)
    if not strict_only:
        output_dir.mkdir(parents=True, exist_ok=True)
        for existing in output_dir.iterdir():
            if existing.is_file() and (
                existing.name == "manifest.json" or existing.name.startswith("wrangling-")
            ):
                existing.unlink()

    shards_meta: list[dict[str, Any]] = []
    totals: dict[str, int] = {}

    for category in CATEGORIES:
        entries = categories[category]
        totals[category] = len(entries)
        for bucket, part, data in split_evenly(
            category, entries, max_entries_per_shard, max_shard_bytes
        ):
            filename = f"wrangling-{category}-{bucket:02d}.json"
            digest = hashlib.sha256(data).hexdigest()
            if not strict_only:
                (output_dir / filename).write_bytes(data)
            shards_meta.append(
                {
                    "category": category,
                    "bucket": bucket,
                    "filename": filename,
                    "count": len(part),
                    "byteSize": len(data),
                    "sha256": digest,
                    "minKey": part[0]["name"],
                    "maxKey": part[-1]["name"],
                }
            )

    manifest: dict[str, Any] = {
        "schemaVersion": 1,
        "repository": repository,
        "releaseTag": release_tag,
        "commitSha": commit_sha,
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "totals": totals,
        "shards": shards_meta,
    }

    if not strict_only:
        manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode(
            "utf-8"
        )
        (output_dir / "manifest.json").write_bytes(manifest_bytes)

    return manifest


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate JSON-only wrangling records and emit balanced shards + manifest.json."
    )
    parser.add_argument("--records-dir", type=Path, default=Path("records"))
    parser.add_argument("--output-dir", type=Path, default=Path("dist"))
    parser.add_argument(
        "--repository",
        default="Ensemble-by-MizProject/ensemble-public-wrangling-records",
    )
    parser.add_argument("--release-tag", default="v0.0.0")
    parser.add_argument("--commit-sha", default="local")
    parser.add_argument("--max-entries-per-shard", type=int, default=500)
    parser.add_argument("--max-shard-bytes", type=int, default=512_000)
    parser.add_argument("--strict-only", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        manifest = build_wrangling_dist(
            records_dir=args.records_dir,
            output_dir=args.output_dir,
            repository=args.repository,
            release_tag=args.release_tag,
            commit_sha=args.commit_sha,
            max_entries_per_shard=args.max_entries_per_shard,
            max_shard_bytes=args.max_shard_bytes,
            strict_only=args.strict_only,
        )
    except WranglingBuildError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    totals = manifest["totals"]
    mode = "Validated (strict-only)" if args.strict_only else f"Built {args.output_dir}"
    print(
        f"[OK] {mode} for {manifest['releaseTag']}: "
        f"fandoms={totals['fandoms']}, characters={totals['characters']}, "
        f"relationships={totals['relationships']}, freeforms={totals['freeforms']}, "
        f"shards={len(manifest['shards'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
