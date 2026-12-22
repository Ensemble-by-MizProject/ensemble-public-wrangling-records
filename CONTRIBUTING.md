# Contributing to Ensemble Public Wrangling Records

Thanks for helping keep Ensemble's AO3-style autocomplete accurate and up to date!

## Option 1: 1-Minute Issue Submission (Recommended, No Coding Needed)

Go to **Issues -> New issue** and pick one of the three ready-made forms:

1. **Add a Fandom** for adding a new fandom (plus optional starter characters and ships).
2. **Add Characters or Ships** for adding missing characters or relationships to an existing fandom.
3. **Add Tags or Fix Entry** for freeform/additional tags, aliases, or typo fixes.

Include a public HTTPS link to the official wiki (Wiki.gg, Fandom, publisher/creator site) or canonical AO3 tag page so maintainers can verify spelling before publishing the next tagged JSON release.

## Option 2: Direct JSON Pull Request

1. Edit or add a lowercase `.json` file under one of:
   - `records/fandoms/`
   - `records/characters/`
   - `records/relationships/`
   - `records/freeforms/`
2. Follow the schema:
   ```json
   {
     "schemaVersion": 1,
     "category": "characters",
     "entries": [
       { "name": "Caelus (Honkai: Star Rail)", "aliases": ["Trailblazer"], "fandoms": ["Honkai: Star Rail (Video Game)"] }
     ]
   }
   ```
3. Run validation locally before opening a PR:
   ```bash
   python3 -m unittest discover -s tests -v
   python3 scripts/build_wrangling_index.py --records-dir records --output-dir dist --strict-only
   ```
4. Never commit non-`.json` files, symlinks, NUL bytes, or bidi/invisible control characters under `records/`.
