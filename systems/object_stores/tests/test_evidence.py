"""Tests for evidence.py: the evidence record and the issue text, from an invented report.

    python3 -m unittest discover systems/object_stores/tests
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import evidence as ev  # noqa: E402


def report(**over):
    doc = {
        "kind": "zetaris-object-store-report", "generated_at": "2026-12-10T01:02:03Z", "result": "PASS",
        "store": {"name": "Acme Store", "vendor": "Acme", "product": "Store", "version": "2.1.0"},
        "settings": {"addressing": "path", "region": "us-east-1", "endpoint_scheme": "http"},
        "environment": {"zetaris": {"version": "9.9.9"}, "channel": "jdbc", "harness": "git abc123def456"},
        "claims": {"source": "PASS", "sink": "PASS"},
        "checks": [
            {"id": "parquet.sic_code", "status": "PASS", "data": {"rows": 1005}},
            {"id": "parquet.company", "status": "PASS", "data": {"rows": 7}},
            {"id": "read.sic_code", "status": "PASS", "data": {"zetaris_rows": 1005}},
            {"id": "read.company", "status": "PASS", "data": {"zetaris_rows": 7}},
        ],
    }
    doc.update(over)
    return doc


def record(doc=None, **kw):
    return ev.make_record(doc or report(), "acme-s3", edition=kw.get("edition", "Platform"), engine="", extra=kw.get("extra", []), report_stem="acme-20261210")


class Record(unittest.TestCase):
    def test_fields_come_from_the_report(self):
        r = record()
        self.assertEqual(r["connector"], "acme-s3")
        self.assertEqual(r["system"], {"vendor": "Acme", "product": "Store", "version": "2.1.0"})
        self.assertEqual(r["zetaris"], {"version": "9.9.9", "edition": "Platform", "engine": None})
        self.assertEqual((r["tested"], r["channel"], r["triage"], r["origin"]), ("2026-12-10", "jdbc", "needs-triage", "harness"))
        self.assertEqual(r["reports"], ["acme-20261210"])

    def test_workarounds_follow_the_settings(self):
        w = record(extra=["bucket region must be us-east-1"])["workarounds"]
        self.assertIn("path-style addressing", w)
        self.assertTrue(any("plain http" in x for x in w))
        self.assertIn("bucket region must be us-east-1", w)

    def test_summary_names_both_directions(self):
        s = record()["summary"]
        self.assertIn("Sink:", s)
        self.assertIn("1,005", s)
        self.assertIn("Source:", s)

    def test_version_not_stated_is_null(self):
        d = report()
        d["store"]["version"] = "not stated"
        self.assertIsNone(record(d)["system"]["version"])

    def test_refuses_what_it_cannot_support(self):
        for change, text in ((dict(store={"name": "x", "vendor": "", "product": ""}), "name the store"),
                             (dict(environment={"zetaris": {"version": "unknown"}}), "Zetaris version"),
                             (dict(claims=None), "claims"),
                             (dict(result="FAIL"), "failed overall")):
            d = report(**change)
            if change.get("claims", 1) is None:
                del d["claims"]
            with self.assertRaises(ev.EvidenceError, msg=text) as cm:
                record(d)
            self.assertIn(text, str(cm.exception))


class Issue(unittest.TestCase):
    def test_title_labels_and_form_headings(self):
        title, labels, body = ev.issue_parts(record(), "# Report\n\nbody", "single node on a LAN")
        self.assertEqual(title, "Connector evidence: acme-s3, both, Zetaris 9.9.9")
        self.assertEqual(labels, ["connector-evidence", "needs-triage", "acme-s3", "source", "sink"])
        for h in ("Connector", "What the evidence supports", "Zetaris version and edition", "Engine", "Connected system and version",
                  "Channel used", "Harness and version", "Overall result", "Reports", "Settings or workarounds that were needed", "Before submitting"):
            self.assertIn(f"### {h}\n", body)
        self.assertIn("Acme Store 2.1.0, single node on a LAN", body)
        self.assertIn("- [ ] The reports passed the leak check", body, "the person ticks the boxes, not the tool")

    def test_a_vendor_and_product_with_the_same_name_read_as_one(self):
        d = report()
        d["store"].update(vendor="RustFS", product="RustFS")
        _, _, body = ev.issue_parts(record(d), "x", "")
        self.assertIn("RustFS 2.1.0", body)
        self.assertNotIn("RustFS RustFS", body)

    def test_a_sink_only_report(self):
        d = report(claims={"source": "UNTESTED", "sink": "PASS"})
        title, labels, _ = ev.issue_parts(record(d), "x", "")
        self.assertIn(", sink,", title)
        self.assertNotIn("source", labels)

    def test_leak_check_refuses_private_addresses_and_env_values(self):
        self.assertTrue(ev.problems_in("see http://192.168.1.5:3900", None))
        self.assertTrue(ev.problems_in("host nas.lan", None))
        self.assertEqual(ev.problems_in("clean text about Zetaris 2.4.3.1", None), [])
        with tempfile.TemporaryDirectory() as d:
            env = Path(d) / ".env.local"
            env.write_text("S3_BUCKET=my-private-bucket-77\n")
            self.assertEqual(ev.problems_in("wrote to my-private-bucket-77", env), ["the value of S3_BUCKET"])


if __name__ == "__main__":
    unittest.main()
