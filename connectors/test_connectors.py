"""Tests for scripts/connectors.py with invented pools.

    python3 -m unittest discover connectors
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import connectors as cn  # noqa: E402

BASE = {"connectors": [{"hs_path": "acme-s3", "hs_name": "Acme S3", "connector": "S3 Compatible", "category": "Storage",
                        "direction": "Not evidenced", "status": "Supported", "open_data": ["pq1"], "notes": "Curated note."}]}
MANIFEST = {"sources": [{"id": "pq1", "kind": "filestore", "script": "open_data/x/01_pq1_create.sql", "status": "verified"}]}


def record(**over):
    r = {"connector": "acme-s3", "tested": "2026-12-09", "result": "PASS", "triage": "needs-triage", "issue": None,
         "claims": {"source": "PASS", "sink": "PASS"}, "system": {"vendor": "Acme", "product": "Store", "version": "2.1.0"},
         "zetaris": {"version": "9.9.9"}, "workarounds": ["path-style addressing"]}
    r.update(over)
    return r


def merged(rec=None, base=BASE):
    rows, problems = cn.merge(base, MANIFEST, [rec] if rec else [])
    return rows, problems + cn.check_rows(rows, [rec] if rec else [])


def errors(problems):
    return [m for lvl, _, m in problems if lvl == "error"]


class Direction(unittest.TestCase):
    def test_an_untriaged_record_is_stated_as_such(self):
        rows, problems = merged(record())
        self.assertEqual(rows[0]["direction"], "Source and Sink (tested, awaiting triage, 2026-12-09)")
        self.assertIn("tested on Zetaris 9.9.9, Store 2.1.0", rows[0]["versions"])
        self.assertIn("path-style addressing", rows[0]["notes"])
        self.assertTrue(any("not yet triaged" in m for lvl, _, m in problems if lvl == "warning"))

    def test_a_verified_record_needs_its_issue_and_then_reads_verified(self):
        self.assertIn("verified needs an issue link", errors(merged(record(triage="verified"))[1]))
        rows, problems = merged(record(triage="verified", issue="https://github.com/o/r/issues/1"))
        self.assertEqual(rows[0]["direction"], "Source and Sink (verified, 2026-12-09)")
        self.assertEqual(errors(problems), [])
        self.assertIn("issues/1", rows[0]["evidence_html"])

    def test_an_untested_direction_is_named(self):
        rows, _ = merged(record(claims={"source": "UNTESTED", "sink": "PASS"}))
        self.assertTrue(rows[0]["direction"].startswith("Sink (tested"))
        self.assertTrue(rows[0]["direction"].endswith("source not tested"))

    def test_a_tested_and_failed_direction_is_not_called_untested(self):
        rows, _ = merged(record(claims={"source": "PASS", "sink": "FAIL"}))
        self.assertTrue(rows[0]["direction"].endswith("sink tested and not supported"))
        self.assertNotIn("not tested", rows[0]["direction"])

    def test_no_record_leaves_the_curated_direction(self):
        rows, _ = merged()
        self.assertEqual(rows[0]["direction"], "Not evidenced")
        self.assertIn("Repo evidence: 1 verified source(s).", rows[0]["notes"])


class Checks(unittest.TestCase):
    def test_a_pass_claim_on_a_failed_run_is_an_error(self):
        self.assertIn("claim source PASS but result FAIL", errors(merged(record(result="FAIL"))[1]))

    def test_a_record_for_an_unknown_connector_is_an_error(self):
        self.assertIn("evidence record names a connector that is not in base", errors(merged(record(connector="nope"))[1]))

    def test_a_missing_zetaris_version_is_an_error(self):
        self.assertIn("Zetaris version missing", errors(merged(record(zetaris={}))[1]))

    def test_an_unknown_manifest_id_is_an_error(self):
        base = {"connectors": [dict(BASE["connectors"][0], open_data=["missing"])]}
        self.assertTrue(any("not in manifest.json" in m for m in errors(merged(base=base)[1])))

    def test_private_addresses_in_a_record_are_errors(self):
        bad = record(workarounds=["endpoint 192.168.1.5"])
        self.assertTrue(any("leak pattern" in m for m in errors(merged(bad)[1])))
        self.assertTrue(any("leak pattern" in m for m in errors(merged(record(summary="host nas.lan"))[1])))

    def test_a_clean_record_has_no_errors(self):
        self.assertEqual(errors(merged(record())[1]), [])


if __name__ == "__main__":
    unittest.main()
