# Ensemble Public Wrangling Records

Public, JSON-only canonical tag index powering AO3-style fandom, character, relationship, and additional tag autocomplete in **Ensemble**.

## Repository Policy

- **JSON only:** Every file under `records/` and every asset published on GitHub Releases must be valid UTF-8 `.json` with `schemaVersion: 1`. Any other file extension, symlink, NUL byte, or bidi/control character fails CI.
- **Tag-based approved releases only:** Ensemble Desktop never fetches mutable branches. Updates are discovered strictly from SemVer git tags (`v<major>.<minor>.<patch>`) and downloaded only from approved GitHub Releases containing `manifest.json` and SHA-256-verified `wrangling-*.json` shards.
- **Balanced sharding:** `scripts/build_wrangling_index.py` deduplicates case-insensitively, sorts canonically, and splits each category evenly into bounded flat shards (`wrangling-fandoms-01.json`, `wrangling-characters-01.json`, `wrangling-relationships-01.json`, `wrangling-freeforms-01.json`).

## Directory Layout

- `records/fandoms/*.json` - Canonical fandom names and aliases
- `records/characters/*.json` - Canonical character names, aliases, and parent fandoms
- `records/relationships/*.json` - Canonical `/` (romantic) and `&` (platonic) relationships and parent fandoms
- `records/freeforms/*.json` - Canonical additional/freeform tags and aliases
- `scripts/build_wrangling_index.py` - Strict validator and balanced shard generator
- `tests/test_wrangling_builder.py` - Unit tests covering JSON-only rules, sharding, and SHA-256 verification

## Local Validation

```bash
python3 -m unittest discover -s tests -v
python3 scripts/build_wrangling_index.py --records-dir records --output-dir dist --release-tag v1.0.0
```

## Requesting New Tags

No coding needed! Open **Issues -> New issue** and choose one of our 3 quick submission forms:

- **Add a Fandom** (with optional starter characters and ships)
- **Add Characters or Ships** (for an existing fandom)
- **Add Tags or Fix Entry** (freeform tags, aliases, or spelling corrections)

See [CONTRIBUTING.md](CONTRIBUTING.md) if you prefer submitting a JSON pull request directly.
