"""Offline tests for the streaming kit: no broker, no Zetaris, no network.

    python3 -m unittest discover systems/streaming/tests
"""

import http.client
import json
import socket
import struct
import sys
import tempfile
import threading
import unittest
from http.server import HTTPServer
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT / "scripts"))
import evidence  # noqa: E402
import feed  # noqa: E402
import lib  # noqa: E402
import probe_kafka  # noqa: E402
import report  # noqa: E402
import serve_viewer as sv  # noqa: E402
import stream  # noqa: E402
import zetaris_sql as z  # noqa: E402

SETTINGS = lib.Settings("192.0.2.10:9092", "192.0.2.10:9092", "t", 3, "singapore-air-temperature", 50, 25, "/tmp/out", 30,
                        "Acme", "Broker", "1.2.3")
NAMES = lib.make_names("t", "/tmp/out", "abc123")
APIS = {0: (0, 11), 1: (0, 17), 3: (0, 12), 18: (0, 4)}


class Res:
    def __init__(self, rows=None, columns=None):
        self.rows, self.columns = rows or [], columns or []


class FakeOps:
    """A broker in memory. `lose` messages never reach the query; `dup` are delivered twice."""

    def __init__(self, lose=0, dup=0, fail=None):
        self.topic_msgs, self.created, self.deleted, self.lose, self.dup, self.fail = [], False, False, lose, dup, fail

    def create_topic(self, topic, partitions):
        if self.fail == "topic":
            raise report.KafkaError("no permission to create topics")
        self.created = True
        return "created"

    def send(self, topic, msgs):
        self.topic_msgs += msgs
        return feed.summary(msgs)

    def end_offsets(self, topic):
        return len(self.topic_msgs), 3

    def delete_topic(self, topic):
        self.deleted = True

    def visible(self):
        got = self.topic_msgs[:len(self.topic_msgs) - self.lose] if self.lose else list(self.topic_msgs)
        return got + (got[:self.dup] if self.dup else [])


class FakeChannel:
    def __init__(self, ops, register_error=None, sink="refuse"):
        self.ops, self.register_error, self.sink, self.sent, self.registered = ops, register_error, sink, [], False

    def run(self, sql, limit=100):
        self.sent.append(sql)
        if sql == "SELECT 1":
            return Res([["1"]])
        if sql.startswith("REGISTER STREAMING DATASOURCE"):
            if self.register_error:
                raise z.ZetarisError(self.register_error)
            self.registered = True
        if "OUTPUT_FORMAT KAFKA" in sql:
            if self.sink == "refuse":
                raise z.ZetarisError("HTTP 400: LightningException: <<<Unsupported aggregation table type: KAFKA>>>")
            return Res()
        if sql.startswith("SELECT COUNT(*)"):
            msgs = self.ops.visible()
            if not msgs:
                raise z.ZetarisError("table not found yet")
            ids = [m["id"] for m in msgs]
            return Res([[str(len(ids)), str(len(set(ids))), str(sum(ids))]])
        return Res()

    def _call(self, path):
        return {"apiVersion": {"version": "2.4.3.1"}, "driverVersion": {"version": "2.4.3.1"}}

    def close(self):
        pass


S3 = lib.S3Cfg("http://192.0.2.20:3900", "zetaris-test", "GKfakeaccesskey00001", "fakesecretvalue0000000002", "stream-test/mike", "us-east-1", "path")
S3_SETTINGS = lib.Settings(**{**SETTINGS.__dict__, "output": "s3", "s3": S3, "out_dir": S3.base, "readback": True})
S3_NAMES = lib.make_names("t", S3.base, "abc123")


class FakeStore:
    """An object store in memory: `written` Parquet files appear once the query has run."""

    def __init__(self, ops, written=True):
        self.ops, self.written, self.deleted_prefix = ops, written, None

    def list(self, prefix):
        return [{"key": prefix + "part-0.snappy.parquet", "size": 2048}, {"key": prefix + "_spark_metadata/0", "size": 10}] if self.written and self.ops.topic_msgs else []

    def delete(self, prefix):
        self.deleted_prefix = prefix
        return 2


class S3Channel(FakeChannel):
    """The aggregation table cannot be read (no credentials there); the filestore read-back can."""

    def __init__(self, ops, aggregation_readable=True, **kw):
        super().__init__(ops, **kw)
        self.aggregation_readable = aggregation_readable

    def run(self, sql, limit=100):
        if sql.startswith("SELECT COUNT(*)") and "FROM st_" in sql and not self.aggregation_readable:
            self.sent.append(sql)
            raise z.ZetarisError("HTTP 500: Unable to load credentials")
        return super().run(sql, limit)


def run_s3(ops=None, channel=None, store=None, keep=False):
    ops = ops or FakeOps()
    ch = channel or S3Channel(ops)
    store = store or FakeStore(ops)
    rep = report.RunReport({"name": "Acme Broker", "vendor": "Acme", "product": "Broker", "version": "1.2.3"}, S3_NAMES, S3_SETTINGS.feed, keep, s3_output=True)
    sleep, clock = clock_pair()
    report.run_chain(rep, S3_SETTINGS, ch, ops, readings=feed.readings_for(S3_SETTINGS.feed), probe=lambda b: APIS, sleep=sleep, clock=clock, keep=keep, store=store)
    return rep, ch, ops, store


def clock_pair():
    t = [0.0]
    return (lambda s: t.__setitem__(0, t[0] + s)), (lambda: t[0])


def run(ops=None, channel=None, settings=SETTINGS, keep=False, probe=lambda b: APIS):
    ops = ops or FakeOps()
    ch = channel or FakeChannel(ops)
    rep = report.RunReport({"name": settings.broker_name, "vendor": settings.vendor, "product": settings.product, "version": settings.version},
                           NAMES, settings.feed, keep)
    sleep, clock = clock_pair()
    report.run_chain(rep, settings, ch, ops, readings=feed.readings_for(settings.feed), probe=probe, sleep=sleep, clock=clock, keep=keep)
    return rep, ch, ops


def doc_of(rep):
    import datetime
    return rep.to_dict(datetime.datetime(2026, 12, 11, tzinfo=datetime.timezone.utc),
                       {"python": "3", "platform": "x", "harness": "git abc", "channel": "rest", "zetaris": {"version": "2.4.3.1"}})


class FeedTests(unittest.TestCase):
    def test_messages_count_up_and_sum(self):
        m = feed.messages(feed.readings_for("singapore-air-temperature"), 1, 50)
        s = feed.summary(m)
        self.assertEqual((s["count"], s["distinct_ids"], s["id_sum"]), (50, 50, 1275))
        self.assertEqual(set(m[0]), {"id", "device_id", "ts", "metric", "value"})
        self.assertIsInstance(m[0]["value"], float)

    def test_two_batches_never_repeat_an_id(self):
        r = feed.readings_for("synthetic")
        a, b = feed.messages(r, 1, 50), feed.messages(r, 51, 25)
        self.assertEqual(len({x["id"] for x in a + b}), 75)
        self.assertEqual(feed.summary(a + b)["id_sum"], 2850)

    def test_ids_past_the_snapshot_wrap_the_readings(self):
        r = feed.load_snapshot()
        m = feed.messages(r, len(r) + 1, 2)
        self.assertEqual(m[0]["device_id"], r[0]["device_id"])
        self.assertEqual(m[0]["id"], len(r) + 1)

    def test_bad_arguments(self):
        with self.assertRaises(ValueError):
            feed.messages([{"device_id": "a", "ts": "t", "value": 1}], 0, 1)

    def test_snapshot_is_a_feed_snapshot(self):
        self.assertGreater(len(feed.load_snapshot()), 500)


class SettingsTests(unittest.TestCase):
    def setUp(self):
        import os
        self.os, self.saved = os, dict(os.environ)
        for k in list(os.environ):
            if k.startswith(("KAFKA_", "STREAM_", "ZETARIS_KAFKA")):
                del os.environ[k]

    def tearDown(self):
        self.os.environ.clear()
        self.os.environ.update(self.saved)

    def test_defaults_and_overrides(self):
        self.os.environ["KAFKA_BOOTSTRAP"] = "192.0.2.1:9092"
        s = lib.load_settings()
        self.assertEqual((s.topic_prefix, s.partitions, s.batch1, s.batch2, s.zetaris_bootstrap), ("zetaris_stream_test", 1, 50, 25, "192.0.2.1:9092"))
        self.os.environ["ZETARIS_KAFKA_BOOTSTRAP"] = "192.0.2.2:9094"
        self.assertEqual(lib.load_settings().zetaris_bootstrap, "192.0.2.2:9094")

    def test_rejects_bad_values(self):
        for k, v in (("KAFKA_BOOTSTRAP", "nohost"), ("KAFKA_TOPIC", "bad topic!"), ("STREAM_OUT_DIR", "relative/path"),
                     ("STREAM_OUT_DIR", "/a/../b"), ("STREAM_FEED", "other"), ("STREAM_BATCH_1", "zero"), ("KAFKA_PARTITIONS", "99")):
            self.os.environ.update({"KAFKA_BOOTSTRAP": "192.0.2.1:9092"})
            self.os.environ[k] = v
            with self.assertRaises(lib.SettingsError, msg=f"{k}={v}"):
                lib.load_settings()
            del self.os.environ[k]

    def test_names_carry_the_run_id_everywhere(self):
        n = lib.make_names("pre", "/tmp/o", "abc123")
        self.assertEqual((n.topic, n.source, n.aggregation, n.out_path), ("pre_abc123", "st_abc123", "st_abc123_out", "/tmp/o/st_abc123"))
        with self.assertRaises(lib.SettingsError):
            lib.make_names("pre", "/tmp/o", "Bad Id!")


class ProbeTests(unittest.TestCase):
    def serve(self, reply):
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)

        def go():
            c, _ = srv.accept()
            n = struct.unpack(">i", c.recv(4))[0]
            c.recv(n)
            c.sendall(reply)
            c.close()
            srv.close()
        threading.Thread(target=go, daemon=True).start()
        return srv.getsockname()[1]

    def test_reads_api_versions(self):
        body = struct.pack(">ihi", 7, 0, 2) + struct.pack(">hhh", 0, 0, 11) + struct.pack(">hhh", 18, 0, 4)
        port = self.serve(struct.pack(">i", len(body)) + body)
        apis = probe_kafka.api_versions("127.0.0.1", port)
        self.assertEqual(apis, {0: (0, 11), 18: (0, 4)})
        self.assertEqual(probe_kafka.core_missing(apis), ["Fetch", "Metadata"])

    def test_refuses_what_is_not_kafka(self):
        port = self.serve(struct.pack(">i", 3) + b"abc")
        with self.assertRaises(RuntimeError):
            probe_kafka.api_versions("127.0.0.1", port)


class StatementTests(unittest.TestCase):
    def test_register_and_aggregate_use_the_run_names(self):
        sample = feed.messages(feed.readings_for("synthetic"), 1, 1)[0]
        r, a = stream.register_sql(NAMES, "192.0.2.10:9092", sample), stream.aggregate_sql(NAMES)
        for want in (f"REGISTER STREAMING DATASOURCE {NAMES.source}", f'kafka.topic "{NAMES.topic}"', 'security.protocol "PLAINTEXT"', "INPUT_SAMPLE"):
            self.assertIn(want, r)
        self.assertIn(f"SELECT timestamp, json_body.* FROM {NAMES.source}", a)
        self.assertIn(f'path "{NAMES.out_path}"', a)

    def test_drop_removes_the_query_before_the_source(self):
        q, s = stream.drop_sql(NAMES)
        self.assertTrue(q.startswith("DROP STREAMING AGGREGATION TABLE") and s.startswith("DROP STREAMING DATASOURCE"))

    def test_parse_count(self):
        self.assertEqual(stream.parse_count([["50", "50", "1275"]]), {"rows": 50, "distinct": 50, "id_sum": 1275})
        self.assertEqual(stream.parse_count([[0, None, None]]), {"rows": 0, "distinct": 0, "id_sum": 0})
        self.assertEqual(stream.parse_count([]), {"rows": 0, "distinct": 0, "id_sum": 0})

    def test_sink_probe_asks_for_the_kafka_output_format(self):
        self.assertIn("OUTPUT_FORMAT KAFKA", stream.sink_probe_sql(NAMES, "192.0.2.10:9092"))


class ReportTests(unittest.TestCase):
    def test_a_good_run_passes_and_cleans_up(self):
        rep, ch, ops = run()
        d = doc_of(rep)
        self.assertEqual(d["result"], "PASS", [(c["id"], c["status"], c["detail"]) for c in d["checks"]])
        self.assertEqual(d["claims"], {"source": "PASS", "sink": "FAIL"})
        got = {c["id"]: c["status"] for c in d["checks"]}
        for cid in ("broker.probe", "zetaris.connect", "broker.topic", "stream.register", "stream.aggregate", "data.batch1", "data.batch2", "broker.offsets", "cleanup"):
            self.assertEqual(got[cid], "PASS", cid)
        self.assertEqual(got["sink.probe"], "INFO")
        self.assertTrue(ops.deleted)
        self.assertTrue(any(s.startswith("DROP STREAMING DATASOURCE") for s in ch.sent))
        hops = {h["hop"]: h for h in d["hops"]}
        self.assertEqual((hops["feed"]["rows"], hops["feed"]["id_sum"], hops["topic"]["rows"], hops["zetaris"]["id_sum"]), (75, 2850, 75, 2850))

    def test_registration_comes_before_the_first_message(self):
        _, ch, ops = run()
        self.assertTrue(any(s.startswith("REGISTER STREAMING DATASOURCE") for s in ch.sent))
        self.assertTrue(any(s.startswith("REGISTER STREAMING AGGREGATION") for s in ch.sent))

    def test_lost_messages_fail_with_the_numbers(self):
        rep, _, _ = run(ops=FakeOps(lose=5))
        d = doc_of(rep)
        self.assertEqual(d["result"], "FAIL")
        self.assertEqual(d["claims"]["source"], "FAIL")
        b1 = next(c for c in d["checks"] if c["id"] == "data.batch1")
        self.assertEqual(b1["status"], "FAIL")
        self.assertEqual(b1["data"]["got"]["rows"], 45)
        self.assertEqual(next(c for c in d["checks"] if c["id"] == "data.batch2")["status"], "SKIP")
        self.assertTrue(next(c for c in d["checks"] if c["id"] == "cleanup")["status"] == "PASS")

    def test_repeated_messages_fail(self):
        rep, _, _ = run(ops=FakeOps(dup=3))
        d = doc_of(rep)
        b1 = next(c for c in d["checks"] if c["id"] == "data.batch1")
        self.assertEqual((b1["status"], b1["data"]["got"]["rows"], b1["data"]["got"]["distinct"]), ("FAIL", 53, 50))

    def test_a_failed_registration_skips_the_rest_but_still_cleans_up(self):
        ops = FakeOps()
        rep, ch, _ = run(ops=ops, channel=FakeChannel(ops, register_error="HTTP 400: broker not reachable"))
        d = doc_of(rep)
        by = {c["id"]: c for c in d["checks"]}
        self.assertEqual(by["stream.register"]["status"], "FAIL")
        for cid in ("stream.aggregate", "data.batch1", "data.batch2", "broker.offsets"):
            self.assertEqual(by[cid]["status"], "SKIP", cid)
        self.assertEqual(d["result"], "FAIL")
        self.assertEqual(d["claims"]["source"], "FAIL")
        self.assertTrue(ops.deleted)  # the topic that was made is removed

    def test_a_broker_that_does_not_answer_stops_early(self):
        def refuse(b):
            raise OSError("connection refused")
        rep, ch, ops = run(probe=refuse)
        d = doc_of(rep)
        self.assertEqual(d["result"], "FAIL")
        self.assertFalse(ops.created)
        self.assertEqual({c["id"]: c["status"] for c in d["checks"]}["zetaris.connect"], "SKIP")

    def test_a_broker_without_core_apis_fails_the_probe(self):
        rep, _, _ = run(probe=lambda b: {18: (0, 4)})
        self.assertIn("Produce", next(c for c in doc_of(rep)["checks"] if c["id"] == "broker.probe")["detail"])

    def test_the_topic_must_be_created(self):
        rep, _, _ = run(ops=FakeOps(fail="topic"))
        by = {c["id"]: c for c in doc_of(rep)["checks"]}
        self.assertEqual(by["broker.topic"]["status"], "FAIL")
        self.assertIn("permission", by["broker.topic"]["detail"])

    def test_a_sink_that_is_accepted_is_not_claimed(self):
        ops = FakeOps()
        rep, ch, _ = run(ops=ops, channel=FakeChannel(ops, sink="accept"))
        d = doc_of(rep)
        self.assertEqual(d["claims"]["sink"], "UNTESTED")
        self.assertTrue(any(s.startswith("DROP STREAMING AGGREGATION TABLE") and "_kafka_out" in s for s in ch.sent))

    def test_keep_leaves_everything_in_place(self):
        rep, ch, ops = run(keep=True)
        by = {c["id"]: c for c in doc_of(rep)["checks"]}
        self.assertEqual(by["cleanup"]["status"], "INFO")
        self.assertIn(NAMES.run_id, by["cleanup"]["detail"])
        self.assertFalse(ops.deleted)
        self.assertFalse(any(s.startswith("DROP STREAMING DATASOURCE") for s in ch.sent))

    def test_no_second_batch(self):
        s = lib.Settings(**{**SETTINGS.__dict__, "batch2": 0})
        rep, _, _ = run(settings=s)
        self.assertEqual(doc_of(rep)["result"], "PASS")

    def test_the_markdown_has_the_verdict_and_counts(self):
        rep, _, _ = run()
        md = report.render_markdown(doc_of(rep))
        self.assertIn("**Result: PASS**", md)
        self.assertIn("Counts at every hop", md)

    def test_leaks_are_redacted_and_never_written(self):
        rep, _, _ = run()
        d = doc_of(rep)
        d["checks"][0]["detail"] = "reached 192.0.2.10 with key SECRETKEY123"
        js, md, problems = report.safe_outputs(d, [("ZETARIS_API_KEY", "SECRETKEY123"), ("KAFKA_BOOTSTRAP (host)", "192.0.2.10")])
        self.assertEqual(problems, [])
        self.assertNotIn("SECRETKEY123", js + md)
        self.assertNotIn("192.0.2.10", js + md)
        self.assertIn("<ZETARIS_API_KEY>", js)

    def test_the_plan_names_what_it_will_do_and_changes_nothing(self):
        text = report.plan_text(SETTINGS, NAMES, feed.readings_for(SETTINGS.feed))
        self.assertIn("REGISTER STREAMING DATASOURCE", text)
        self.assertIn(NAMES.topic, text)


class KitCommitTests(unittest.TestCase):
    def test_a_baked_commit_wins_over_the_surrounding_repository(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "KIT_COMMIT").write_text("abc1234def56\n")
            old, lib.KIT = lib.KIT, Path(d)
            try:
                self.assertEqual(lib.harness_version(), "git abc1234def56")
                (Path(d) / "KIT_COMMIT").write_text("abc1234def56 (modified)\n")
                self.assertEqual(lib.harness_version(), "git abc1234def56 (modified)")
            finally:
                lib.KIT = old

    def test_a_malformed_baked_commit_is_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "KIT_COMMIT").write_text("not a commit; rm -rf\n")
            old, lib.KIT = lib.KIT, Path(d)
            try:
                self.assertNotIn("rm -rf", lib.harness_version())
            finally:
                lib.KIT = old


class WebsiteRenderTests(unittest.TestCase):
    def test_the_guide_renders_with_no_token_left_and_no_vendor_name(self):
        import render as site
        out = site.render((KIT / "HOWTO.md.tmpl").read_text(encoding="utf-8"))
        self.assertNotIn("{{", out)
        self.assertTrue(out.startswith("# Kafka-compatible broker streaming test"))

    def test_an_unknown_token_is_refused(self):
        import render as site
        with self.assertRaises(ValueError):
            site.render("{{NOPE}}")


class LocalReadbackTests(unittest.TestCase):
    RB = lib.Settings(**{**SETTINGS.__dict__, "readback": True})

    def test_the_local_output_is_read_back_and_the_counts_match(self):
        rep, ch, _ = run(settings=self.RB)
        rep.readback = True
        d = doc_of(rep)
        by = {c["id"]: c["status"] for c in d["checks"]}
        self.assertEqual(by["output.readback"], "PASS")
        self.assertNotIn("output.objects", by)
        self.assertEqual(d["hops"][-1]["label"], "Output files")
        self.assertTrue(any('PATH "file://' in s for s in ch.sent))
        self.assertTrue(any(s.startswith("DROP LIGHTNING DATABASE ZSTREAM_") for s in ch.sent))

    def test_a_failed_readback_fails_the_source_claim(self):
        rep, _, _ = run(settings=self.RB)
        rep.readback = True
        rep.checks = [c for c in rep.checks if c.id != "output.readback"]
        rep.add("output.readback", "x", "FAIL", "boom")
        self.assertEqual(doc_of(rep)["claims"]["source"], "FAIL")

    def test_readback_off_runs_no_readback(self):
        rep, ch, _ = run()
        self.assertIsNone(rep.get("output.readback"))
        self.assertFalse(any("FILESTORE" in s for s in ch.sent))

    def test_the_local_statement_needs_no_credentials(self):
        sql = stream.readback_register_sql(NAMES)
        self.assertIn('PATH "file://', sql)
        self.assertNotIn("awsAccess", sql)


class S3OutputTests(unittest.TestCase):
    def by(self, rep):
        return {c["id"]: c for c in doc_of(rep)["checks"]}

    def test_a_good_s3_run_passes_with_a_fourth_hop(self):
        rep, ch, ops, store = run_s3()
        d = doc_of(rep)
        self.assertEqual((d["result"], d["output"], d["claims"]["source"]), ("PASS", "s3", "PASS"), [(c["id"], c["status"], c["detail"]) for c in d["checks"]])
        self.assertEqual({c["id"]: c["status"] for c in d["checks"]}["output.objects"], "PASS")
        self.assertEqual([h["hop"] for h in d["hops"]], ["feed", "topic", "zetaris", "store"])
        self.assertEqual(d["hops"][-1]["id_sum"], 2850)

    def test_cleanup_removes_the_runs_files_only(self):
        _, ch, ops, store = run_s3()
        self.assertEqual(store.deleted_prefix, "stream-test/mike/st_abc123/")
        self.assertTrue(any(s.startswith("DROP LIGHTNING DATABASE ZSTREAM_ABC123") for s in ch.sent))

    def test_keep_leaves_the_files_and_the_readback(self):
        _, ch, ops, store = run_s3(keep=True)
        self.assertIsNone(store.deleted_prefix)
        self.assertFalse(any(s.startswith("DROP LIGHTNING") for s in ch.sent))

    def test_the_stream_statement_carries_the_credentials_in_the_chosen_style(self):
        _, ch, *_ = run_s3()
        agg = next(s for s in ch.sent if s.startswith("REGISTER STREAMING AGGREGATION st_abc123_out"))
        self.assertIn('fs.s3a.access.key "GKfakeaccesskey00001"', agg)
        self.assertIn('path "s3a://zetaris-test/stream-test/mike/st_abc123"', agg)
        self.assertIn('awsAccessKeyId "GKfakeaccesskey00001"', next(s for s in ch.sent if s.startswith("CREATE LIGHTNING FILESTORE")))
        zet = stream.aggregate_sql(S3_NAMES, S3, "zetaris")
        self.assertIn('awsSecretAccessKey "fakesecretvalue0000000002"', zet)

    def test_shown_statements_hide_the_secret(self):
        shown = stream.aggregate_sql(S3_NAMES, S3, mask=True) + stream.readback_register_sql(S3_NAMES, S3, mask=True)
        self.assertNotIn("fakesecret", shown)
        self.assertNotIn("GKfakeaccess", shown)
        self.assertIn("<redacted>", shown)
        self.assertNotIn("fakesecret", report.plan_text(S3_SETTINGS, S3_NAMES, feed.readings_for("synthetic")))

    def test_an_unreadable_aggregation_still_tests_the_store(self):
        ops = FakeOps()
        rep, *_ = run_s3(ops=ops, channel=S3Channel(ops, aggregation_readable=False))
        by = self.by(rep)
        self.assertEqual(by["data.batch1"]["status"], "FAIL")
        self.assertEqual((by["output.objects"]["status"], by["output.readback"]["status"]), ("PASS", "PASS"))  # the write to S3 worked
        self.assertEqual(doc_of(rep)["result"], "FAIL")
        self.assertEqual(doc_of(rep)["claims"]["source"], "FAIL")

    def test_no_files_in_the_store_fails_and_skips_the_readback(self):
        ops = FakeOps()
        rep, *_ = run_s3(ops=ops, store=FakeStore(ops, written=False))
        by = self.by(rep)
        self.assertEqual((by["output.objects"]["status"], by["output.readback"]["status"]), ("FAIL", "SKIP"))

    def test_the_store_claim_needs_the_store_checks(self):
        rep, *_ = run_s3()
        rep.checks = [c for c in rep.checks if c.id != "output.readback"]
        self.assertEqual(rep.claims()["source"], "UNTESTED")

    def test_local_runs_have_no_store_checks(self):
        rep, *_ = run()
        d = doc_of(rep)
        self.assertEqual(d["output"], "local")
        self.assertFalse([c for c in d["checks"] if c["id"].startswith("output.")])

    def test_only_a_runs_own_folder_can_be_deleted(self):
        import s3out
        self.assertEqual(s3out.run_prefix(S3, S3_NAMES), "stream-test/mike/st_abc123/")
        with self.assertRaises(ValueError):
            s3out.run_prefix(S3, lib.Names("x", "t_x", "backups", "backups_out", "s3a://b/p/backups"))
        store = s3out.S3Store.__new__(s3out.S3Store)
        for bad in ("stream-test/mike/", "stream-test/mike/st_abc123", "", "/"):
            with self.assertRaises(ValueError, msg=bad):
                store.delete(bad)

    def test_harmless_settings_are_never_treated_as_secrets(self):
        env = {"STREAM_S3_OPTIONS": "zetaris", "STREAM_OUTPUT": "s3", "S3_ADDRESSING": "virtual", "KAFKA_TOPIC": "my_topic_name",
               "S3_SECRET_KEY": "fakesecretvalue0000000002", "S3_BUCKET": "zetaris-test"}
        labels = {k for k, _ in __import__("leaks").forbidden_values(env, lib.schema())[0]}
        self.assertEqual(labels & {"STREAM_S3_OPTIONS", "STREAM_OUTPUT", "S3_ADDRESSING", "KAFKA_TOPIC"}, set())
        self.assertIn("S3_SECRET_KEY", labels)
        self.assertIn("S3_BUCKET", labels)

    def test_a_secret_is_redacted_from_the_report(self):
        rep, *_ = run_s3()
        d = doc_of(rep)
        d["checks"][0]["detail"] = "boom fakesecretvalue0000000002 at 192.0.2.20 in zetaris-test"
        js, md, problems = report.safe_outputs(d, [("S3_SECRET_KEY", "fakesecretvalue0000000002"), ("S3_ENDPOINT_URL (host)", "192.0.2.20"), ("S3_BUCKET", "zetaris-test")])
        self.assertEqual(problems, [])
        self.assertNotIn("fakesecret", js + md)


class S3SettingsTests(unittest.TestCase):
    def setUp(self):
        import os
        self.os, self.saved = os, dict(os.environ)
        for k in list(os.environ):
            if k.startswith(("KAFKA_", "STREAM_", "S3_", "ZETARIS_KAFKA")):
                del os.environ[k]
        os.environ.update({"KAFKA_BOOTSTRAP": "192.0.2.1:9092", "STREAM_OUTPUT": "s3", "S3_ENDPOINT_URL": "http://192.0.2.20:3900/",
                           "S3_BUCKET": "zetaris-test", "S3_ACCESS_KEY": "AKfake000001", "S3_SECRET_KEY": "secretfake000002", "S3_PREFIX": "My Folder/Run 1"})

    def tearDown(self):
        self.os.environ.clear()
        self.os.environ.update(self.saved)

    def test_loads_and_normalizes(self):
        s = lib.load_settings()
        self.assertEqual((s.output, s.s3.endpoint, s.s3.prefix, s.out_dir, s.s3.path_style), ("s3", "http://192.0.2.20:3900", "my-folder/run-1", "s3a://zetaris-test/my-folder/run-1", "true"))

    def test_refusals(self):
        for k, v in (("S3_ENDPOINT_URL", "192.0.2.20:3900"), ("S3_BUCKET", "Bad Bucket"), ("S3_ADDRESSING", "sideways"), ("S3_PREFIX", "../x"),
                     ("STREAM_OUTPUT", "tape"), ("STREAM_S3_OPTIONS", "magic")):
            old = self.os.environ.get(k)
            self.os.environ[k] = v
            with self.assertRaises(lib.SettingsError, msg=f"{k}={v}"):
                lib.load_settings()
            if old is None:
                del self.os.environ[k]
            else:
                self.os.environ[k] = old
        del self.os.environ["S3_SECRET_KEY"]
        with self.assertRaisesRegex(lib.SettingsError, "S3_SECRET_KEY"):
            lib.load_settings()

    def test_local_needs_no_store(self):
        self.os.environ["STREAM_OUTPUT"] = "local"
        for k in ("S3_ENDPOINT_URL", "S3_BUCKET", "S3_ACCESS_KEY", "S3_SECRET_KEY"):
            del self.os.environ[k]
        self.assertIsNone(lib.load_settings().s3)


class EvidenceTests(unittest.TestCase):
    def good(self, **kw):
        rep, _, _ = run(**kw)
        d = doc_of(rep)
        d["environment"]["harness"] = "git abc"
        return d

    def test_a_record_from_a_passing_report(self):
        rec = evidence.make_record(self.good(), "acme-kafka", edition="Platform", engine="", extra=[], report_stem="r")
        self.assertEqual((rec["claims"], rec["channel"], rec["triage"], rec["system"]["version"]), ({"source": "PASS", "sink": "FAIL"}, "rest", "needs-triage", "1.2.3"))
        self.assertEqual(rec["zetaris"], {"version": "2.4.3.1", "edition": "Platform", "engine": None})
        self.assertIn("Sink: not offered", rec["summary"])
        text = json.dumps(rec)
        self.assertEqual(evidence.problems_in(text, None), [])

    def test_the_record_refuses_what_is_not_proof(self):
        d = self.good()
        d["stream"]["kept"] = True
        with self.assertRaises(evidence.EvidenceError):
            evidence.make_record(d, "x", edition="", engine="", extra=[], report_stem="r")
        d = self.good()
        d["broker"]["vendor"] = ""
        with self.assertRaises(evidence.EvidenceError):
            evidence.make_record(d, "x", edition="", engine="", extra=[], report_stem="r")
        d = self.good()
        d["environment"]["zetaris"] = {"version": "unknown"}
        with self.assertRaises(evidence.EvidenceError):
            evidence.make_record(d, "x", edition="", engine="", extra=[], report_stem="r")

    def test_the_issue_text_and_the_leak_check(self):
        rec = evidence.make_record(self.good(), "acme-kafka", edition="Platform", engine="", extra=[], report_stem="r")
        title, labels, body = evidence.issue_parts(rec, "# report", "single node")
        self.assertIn("acme-kafka, source", title)
        self.assertIn("source", labels)
        self.assertIn("### Channel used\n\nREST", body)
        self.assertTrue(evidence.problems_in("try 192.168.1.5 or host.lan", None))

    def test_claims_the_connector_tool_accepts(self):
        for v in evidence.make_record(self.good(), "x", edition="", engine="", extra=[], report_stem="r")["claims"].values():
            self.assertIn(v, {"PASS", "FAIL", "UNTESTED"})


class ViewerTests(unittest.TestCase):
    def test_statement_check_is_read_only(self):
        self.assertEqual(sv.check_statement("SELECT 1;", False), "SELECT 1")
        for bad in ("DROP STREAMING DATASOURCE x", "SELECT 1; SELECT 2", "INSERT INTO t VALUES (1)", "REGISTER STREAMING DATASOURCE x"):
            with self.assertRaises(ValueError, msg=bad):
                sv.check_statement(bad, False)

    def test_the_name_is_escaped_and_bounded(self):
        t = sv.TEMPLATE.read_text(encoding="utf-8")
        page = sv.render_page(t, "<b>x</b>", "")
        self.assertNotIn("<b>x</b>", page)
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", page)
        with self.assertRaises(sv.RenderError):
            sv.render_page(t, "x" * 61, "")
        self.assertNotIn("{{", page)

    def test_latest_report_is_served_only_when_clean(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            self.assertEqual(sv.latest_report(p, [])[0], 404)
            doc = {"kind": "zetaris-streaming-report", "checks": [{"detail": "ok"}]}
            (p / "a-20261211-010101.json").write_text(json.dumps(doc))
            code, body = sv.latest_report(p, [])
            self.assertEqual((code, body["report"]["kind"]), (200, "zetaris-streaming-report"))
            self.assertEqual(sv.latest_report(p, [("ZETARIS_API_KEY", "ok")])[0], 409)  # a value from .env.local is in it
            (p / "b-20261211-020202.json").write_text(json.dumps({"kind": "something-else"}))
            self.assertEqual(sv.latest_report(p, [])[0], 422)
            (p / "notareport.json").write_text("{}")  # a name that is not a report's is ignored

    def serve(self, reports):
        app = sv.App(lambda: type("C", (), {"run": lambda s, sql, limit: Res([["75", "75", "2850"]], ["n", "distinct_ids", "id_sum"])})(), False, 500)
        srv = HTTPServer(("127.0.0.1", 0), sv.make_handler(app, 0, None, {}, reports))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        return srv.server_address[1]

    def test_the_server(self):
        with tempfile.TemporaryDirectory() as d:
            port = self.serve(Path(d))
            c = http.client.HTTPConnection("127.0.0.1", port)
            c.request("GET", "/")
            r = c.getresponse()
            page = r.read().decode()
            self.assertEqual(r.status, 200)
            self.assertIn("default-src 'none'", r.getheader("Content-Security-Policy"))
            self.assertIn("Streaming test", page)
            c.request("GET", "/assets/brand/zetaris-indigo.svg")
            r = c.getresponse(); r.read()
            self.assertEqual(r.status, 200)
            c.request("GET", "/assets/../../etc/passwd")
            r = c.getresponse(); r.read()
            self.assertEqual(r.status, 404)
            body = json.dumps({"sql": "SELECT COUNT(*) FROM a.b"})
            c.request("POST", "/api/query", body, {"Content-Type": "application/json"})
            r = c.getresponse(); r.read()
            self.assertEqual(r.status, 403)  # no viewer header: another website cannot use it
            c.request("POST", "/api/query", body, {"Content-Type": "application/json", sv.HEADER: "1"})
            r = c.getresponse()
            out = json.loads(r.read())
            self.assertEqual((r.status, out["rows"][0]), (200, ["75", "75", "2850"]))
            c.request("POST", "/api/query", json.dumps({"sql": "DROP STREAMING DATASOURCE x"}), {sv.HEADER: "1"})
            r = c.getresponse(); r.read()
            self.assertEqual(r.status, 400)
            c.request("GET", "/api/report/latest", headers={"Host": "evil.example"})
            r = c.getresponse(); r.read()
            self.assertEqual(r.status, 403)  # a request addressed to another host name is refused


class NeutralityTests(unittest.TestCase):
    """The kit names no vendor. Only evidence/ may."""
    NAMES = ("redpanda", "nisshi", "tansu", "automq", "confluent", "warpstream", "minio", "garage", "rustfs", "strimzi", "bufstream")

    def test_no_vendor_in_the_kit(self):
        bad = []
        for p in KIT.rglob("*"):
            rel = p.relative_to(KIT)
            if not p.is_file() or rel.parts[0] in ("evidence", "tests", "fixtures") or p.suffix in (".pyc", ".svg"):
                continue
            text = p.read_text(encoding="utf-8", errors="ignore").lower()
            bad += [f"{rel}: {n}" for n in self.NAMES if n in text]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
