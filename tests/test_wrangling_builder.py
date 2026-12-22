import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from build_wrangling_index import WranglingBuildError, build_wrangling_dist  # noqa: E402


class WranglingBuilderTests(unittest.TestCase):
    def _write_json(self, path: Path, payload: object) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")

    def test_rejects_non_json_file_in_records(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rec = Path(tmp) / "records"
            out = Path(tmp) / "dist"
            (rec / "fandoms").mkdir(parents=True)
            (rec / "fandoms" / "evil.txt").write_text("nope", encoding="utf-8")
            with self.assertRaises(WranglingBuildError):
                build_wrangling_dist(rec, out, "owner/repo", "v1.0.0", "abc123")

    def test_rejects_bidi_and_malformed_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rec = Path(tmp) / "records"
            out = Path(tmp) / "dist"
            self._write_json(
                rec / "fandoms" / "bad.json",
                {
                    "schemaVersion": 1,
                    "category": "fandoms",
                    "entries": [{"name": "Bad\u202eName", "aliases": [], "fandoms": []}],
                },
            )
            with self.assertRaises(WranglingBuildError):
                build_wrangling_dist(rec, out, "owner/repo", "v1.0.0", "abc123")

    def test_balanced_sharding_dedup_and_sha256_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rec = Path(tmp) / "records"
            out = Path(tmp) / "dist"
            entries = [
                {"name": f"Tag {i:02d}", "aliases": [], "fandoms": []}
                for i in range(1, 6)
            ]
            # Add case-insensitive duplicate with an alias
            entries.append({"name": "tag 01", "aliases": ["First Tag"], "fandoms": []})
            self._write_json(
                rec / "freeforms" / "batch.json",
                {"schemaVersion": 1, "category": "freeforms", "entries": entries},
            )
            manifest = build_wrangling_dist(
                rec,
                out,
                "owner/repo",
                "v1.2.3",
                "deadbeef",
                max_entries_per_shard=3,
            )
            self.assertEqual(manifest["totals"]["freeforms"], 5)
            self.assertEqual(len(manifest["shards"]), 2)
            # Balanced split: 3 and 2 (not 4 and 1)
            self.assertEqual([s["count"] for s in manifest["shards"]], [3, 2])
            for shard in manifest["shards"]:
                shard_path = out / shard["filename"]
                raw = shard_path.read_bytes()
                self.assertEqual(len(raw), shard["byteSize"])
                self.assertEqual(hashlib.sha256(raw).hexdigest(), shard["sha256"])

            first_shard = json.loads((out / manifest["shards"][0]["filename"]).read_text("utf-8"))
            self.assertEqual(first_shard["entries"][0]["aliases"], ["First Tag"])

    def test_rejects_non_semver_release_tag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rec = Path(tmp) / "records"
            out = Path(tmp) / "dist"
            rec.mkdir()
            with self.assertRaises(WranglingBuildError):
                build_wrangling_dist(rec, out, "owner/repo", "main", "abc123")

    def test_live_repository_records_validate_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manifest = build_wrangling_dist(
                ROOT / "records",
                Path(tmp) / "dist",
                "Ensemble-by-MizProject/ensemble-public-wrangling-records",
                "v1.0.0",
                "local",
            )
            self.assertGreaterEqual(manifest["totals"]["fandoms"], 35)
            self.assertGreaterEqual(manifest["totals"]["characters"], 100)
            self.assertGreaterEqual(manifest["totals"]["relationships"], 40)
            self.assertGreaterEqual(manifest["totals"]["freeforms"], 50)


if __name__ == "__main__":
    unittest.main()
