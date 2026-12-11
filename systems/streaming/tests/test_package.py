"""Tests for package.py. Standard library only; no instance and no .env.local. Every value is invented.

    python3 -m unittest discover systems/streaming/tests
"""

import datetime
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT / "scripts"))
import package as pk  # noqa: E402

DATE = datetime.date(2026, 12, 11)
ENV = {
    "PACKAGE_PARTNER": "acme", "KAFKA_BROKER_VENDOR": "Acme", "KAFKA_BROKER_PRODUCT": "BrokerX", "KAFKA_BROKER_VERSION": "1.2.3",
    "PACKAGE_COMPOSE": "nisshi",
    "ZETARIS_API_KEY": "key-not-real-0006", "KAFKA_BOOTSTRAP": "192.0.2.77:9092", "ZETARIS_KAFKA_BOOTSTRAP": "198.51.100.8:9094",
    "STREAM_OUT_DIR": "/tmp/acme-private-folder-0007",
}


def quiet(*_a, **_k):
    pass


class ConfigTests(unittest.TestCase):
    def test_valid(self):
        c = pk.Config(ENV, None, DATE)
        self.assertEqual((c.top, c.zip_name, c.broker_name), ("zetaris-acme-streaming-test", "zetaris-acme-streaming-test-20261211.zip", "Acme BrokerX"))

    def test_bad_values_refused(self):
        for patch in ({"PACKAGE_PARTNER": ""}, {"PACKAGE_PARTNER": "Acme Corp"}, {"PACKAGE_PARTNER": "../x"}, {"PACKAGE_COMPOSE": "../../etc/passwd"},
                      {"PACKAGE_COMPOSE": "nosuchbroker"}, {"PACKAGE_DENY_WORDS": "ok,x"}, {"KAFKA_BROKER_PRODUCT": "a\nb"},
                      {"KAFKA_BROKER_VENDOR": "x" * 61}, {"KAFKA_BROKER_VERSION": "v" * 41}):
            with self.assertRaises(pk.BuildError, msg=patch):
                pk.Config({**ENV, **patch}, None, DATE)

    def test_compose_follows_the_broker_name_unless_set(self):
        base = {k: v for k, v in ENV.items() if k != "PACKAGE_COMPOSE"}
        c = pk.Config({**base, "KAFKA_BROKER_PRODUCT": "Nisshi"}, None, DATE)
        self.assertEqual((c.compose, c.compose_inferred), (["nisshi"], True))
        self.assertEqual(pk.Config({**base, "KAFKA_BROKER_PRODUCT": "NoSuchBroker"}, None, DATE).compose, [])
        self.assertEqual(pk.Config({**base, "KAFKA_BROKER_PRODUCT": "Nisshi", "PACKAGE_COMPOSE": ""}, None, DATE).compose, [])

    def test_partner_can_come_from_the_command_line(self):
        self.assertEqual(pk.Config({**ENV, "PACKAGE_PARTNER": ""}, "beta", DATE).top, "zetaris-beta-streaming-test")


class ContentTests(unittest.TestCase):
    def files(self, **patch):
        return pk.build_files(pk.Config({**ENV, **patch}, None, DATE))

    def test_the_package_carries_the_commit_it_was_built_from(self):
        f = self.files()
        self.assertRegex(f["systems/streaming/KIT_COMMIT"].decode().strip(), r"^[0-9a-f]{7,40}( \(modified\))?$|^unknown$")
        self.assertIn("systems/streaming/KIT_COMMIT", f["MANIFEST.txt"].decode())

    def test_what_is_in_and_what_is_not(self):
        f = self.files()
        for must in ("HOWTO.md", "README.md", "MANIFEST.txt", "SHA256SUMS", "systems/streaming/scripts/report.py", "systems/streaming/scripts/serve_viewer.py",
                     "systems/streaming/fixtures/air-temperature-snapshot.json", "systems/streaming/viewer/assets/fonts/plus-jakarta-sans.ttf",
                     "systems/streaming/compose/nisshi.yml", "systems/object_stores/scripts/leaks.py", "scripts/zetaris_sql.py"):
            self.assertIn(must, f)
        for never in ("systems/streaming/scripts/package.py", "systems/streaming/scripts/settings_docs.py", "systems/streaming/scripts/check_viewer.py",
                      "systems/streaming/compose/redpanda.yml", "systems/streaming/tests/test_stream.py"):
            self.assertNotIn(never, f)
        self.assertEqual([n for n in f if n.startswith(".") or "/." in n], ["systems/streaming/.env.example"])

    def test_no_compose_by_default(self):
        self.assertFalse([n for n in self.files(PACKAGE_COMPOSE="") if "compose" in n])

    def test_the_broker_name_is_baked_in(self):
        f = self.files()
        self.assertIn("Acme BrokerX", f["HOWTO.md"].decode())
        self.assertIn("KAFKA_BROKER_VENDOR=Acme", f["systems/streaming/.env.example"].decode())
        self.assertNotIn("{{", f["HOWTO.md"].decode())

    def test_repo_only_text_is_removed(self):
        readme = self.files()["systems/streaming/README.md"].decode()
        self.assertNotIn("package.py", readme)
        self.assertNotIn("repo-only", readme)
        self.assertNotIn("unittest", readme)

    def test_no_path_dangles(self):
        self.assertEqual(pk.dangling_paths(self.files()), [])

    def test_a_dangling_path_is_found(self):
        self.assertEqual(pk.dangling_paths({"README.md": b"see systems/streaming/nope.py"}), ["README.md: systems/streaming/nope.py"])

    def test_the_zip_is_reproducible(self):
        c = pk.Config(ENV, None, DATE)
        f = pk.build_files(c)
        self.assertEqual(pk.zip_bytes(f, c), pk.zip_bytes(f, c))
        self.assertEqual(pk.read_back(pk.zip_bytes(f, c), c).keys(), f.keys())


class LeakTests(unittest.TestCase):
    def run_build(self, env, out, dry=False):
        return pk.build(env, None, DATE, Path(out), dry, log=quiet)

    def test_a_clean_build_passes_and_writes_a_tree_and_a_zip(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.run_build(ENV, d), 0)
            self.assertTrue((Path(d) / "zetaris-acme-streaming-test" / "HOWTO.md").is_file())
            self.assertTrue((Path(d) / "zetaris-acme-streaming-test-20261211.zip").is_file())

    def test_dry_run_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.run_build(ENV, d, dry=True), 0)
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_each_seeded_leak_fails_the_build_and_writes_nothing(self):
        real = pk.build_files

        def with_leak(text):
            def go(cfg):
                f = real(cfg)
                f["HOWTO.md"] += text.encode()
                return f
            return go
        for label, text in (("key", "key-not-real-0006"), ("broker host", "192.0.2.77"), ("zetaris host", "198.51.100.8"), ("folder", "/tmp/acme-private-folder-0007")):
            with tempfile.TemporaryDirectory() as d, mock.patch.object(pk, "build_files", with_leak(f" see {text} here")):
                self.assertEqual(self.run_build(ENV, d), 1, label)
                self.assertEqual(list(Path(d).iterdir()), [], label)

    def test_a_denied_word_fails_the_build(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.run_build({**ENV, "PACKAGE_DENY_WORDS": "Zetaris"}, d), 1)
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_a_forbidden_file_is_caught(self):
        self.assertTrue(pk.leak_check({"a/.env.local": b"x", "b/x.pyc": b"x"}, [], []))

    def test_an_unresolved_token_is_caught(self):
        self.assertTrue(pk.leak_check({"HOWTO.md": b"hello {{BROKER_NAME}}"}, [], []))

    def test_package_settings_are_not_treated_as_secrets(self):
        values, _ = pk.forbidden_values(ENV)
        labels = {k for k, _ in values}
        self.assertNotIn("PACKAGE_COMPOSE", labels)
        self.assertNotIn("PACKAGE_PARTNER", labels)
        self.assertIn("ZETARIS_API_KEY", labels)

    def test_a_rebuild_keeps_the_persons_files_and_refuses_a_foreign_folder(self):
        with tempfile.TemporaryDirectory() as d:
            self.run_build(ENV, d)
            tree = Path(d) / "zetaris-acme-streaming-test"
            (tree / ".env.local").write_text("X=1")
            (tree / "reports").mkdir()
            (tree / "stale.txt").write_text("old")
            self.run_build(ENV, d)
            self.assertTrue((tree / ".env.local").is_file() and (tree / "reports").is_dir())
            self.assertFalse((tree / "stale.txt").exists())
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "zetaris-acme-streaming-test").mkdir()
            (Path(d) / "zetaris-acme-streaming-test" / "mine.txt").write_text("keep")
            with self.assertRaises(pk.BuildError):
                self.run_build(ENV, d)


if __name__ == "__main__":
    unittest.main()
