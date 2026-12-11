"""Run the whole streaming test and write a PASS/FAIL report you can send back.

    python3 systems/streaming/scripts/report.py --dry-run     # print the plan and the statements; change nothing
    .venv/bin/python systems/streaming/scripts/report.py      # run it; everything it creates is removed at the end
    .venv/bin/python systems/streaming/scripts/report.py --keep   # leave the stream running so you can watch it in the viewer

The chain, with a count, the distinct ids and the sum of the ids compared at every hop:

    feed (saved REST snapshot) -> topic (created by the run) -> Zetaris streaming source -> continuous query -> Parquet,
    read back through Zetaris

It needs a broker you can reach with a plain Kafka client, and Zetaris over REST (ZETARIS_API_KEY). Each run has its own
topic and stream names, so an earlier run cannot disturb it. Each check is PASS, FAIL, SKIP (not run, with the reason) or
INFO (a fact, not a verdict). The result is PASS, FAIL (a required check failed) or INCOMPLETE (a required check was
skipped); the exit code is 0, 1 or 3, and 2 if the report was not written because it still held a value from .env.local.

It writes reports/<broker>-<date>-<time>.json (the contract) and a .md rendered from it. reports/ is gitignored.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import platform
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import feed  # noqa: E402
import lib  # noqa: E402
import probe_kafka  # noqa: E402
import s3out  # noqa: E402
import stream  # noqa: E402
import leaks  # noqa: E402  (shared from systems/object_stores/scripts)
from produce import KafkaError, KafkaOps  # noqa: E402

KIND = "zetaris-streaming-report"
SCHEMA_VERSION = 1
SOURCE_CHECKS = ("stream.register", "stream.aggregate", "data.batch1", "data.batch2", "broker.offsets")
OUTPUT_CHECKS = ("output.objects", "output.readback")  # added to the source claim when the output goes to an object store
LOCAL_CHECKS = ("output.readback",)  # and just the read-back for local output
POLL_SECONDS = 5


class Check:
    def __init__(self, id: str, title: str, status: str, detail: str = "", required: bool = True, data: dict | None = None) -> None:
        self.id, self.title, self.status, self.detail, self.required, self.data = id, title, status, detail, required, data or {}

    def to_dict(self) -> dict:
        return {"id": self.id, "title": self.title, "status": self.status, "required": self.required,
                "detail": self.detail, "data": self.data}


class RunReport:
    def __init__(self, broker: dict, names: lib.Names, feed_name: str, kept: bool, s3_output: bool = False, readback: bool = False) -> None:
        self.broker, self.names, self.feed_name, self.kept, self.s3_output = broker, names, feed_name, kept, s3_output
        self.readback = readback
        self.checks: list[Check] = []
        self.hops: list[dict] = []
        self.observations: list[str] = []

    def add(self, id: str, title: str, status: str, detail: str = "", *, required: bool = True, data: dict | None = None) -> Check:
        c = Check(id, title, status, detail, required, data)
        self.checks.append(c)
        return c

    def skip(self, id: str, title: str, reason: str, required: bool = True) -> Check:
        return self.add(id, title, "SKIP", reason, required=required)

    def get(self, id: str) -> Check | None:
        return next((c for c in self.checks if c.id == id), None)

    def observe(self, text: str) -> None:
        if text not in self.observations:
            self.observations.append(text)

    def overall(self) -> str:
        req = [c for c in self.checks if c.required]
        if any(c.status == "FAIL" for c in req):
            return "FAIL"
        return "INCOMPLETE" if any(c.status == "SKIP" for c in req) else "PASS"

    def claims(self) -> dict:
        needed = SOURCE_CHECKS + (OUTPUT_CHECKS if self.s3_output else LOCAL_CHECKS if self.readback else ())
        got = [(self.get(i).status if self.get(i) else "SKIP") for i in needed]
        source = "PASS" if all(s == "PASS" for s in got) else "FAIL" if "FAIL" in got else "UNTESTED"
        probe = self.get("sink.probe")
        sink = "FAIL" if probe is not None and probe.data.get("rejected") else "UNTESTED"
        return {"source": source, "sink": sink}

    def to_dict(self, when: datetime.datetime, environment: dict) -> dict:
        b = self.broker
        return {"kind": KIND, "schema_version": SCHEMA_VERSION, "generated_at": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "result": self.overall(), "claims": self.claims(),
                "broker": {"name": b["name"], "vendor": b["vendor"], "product": b["product"], "version": b["version"] or "not stated",
                           "partitions": b.get("partitions"), "apis": b.get("apis")},
                "feed": self.feed_name, "output": "s3" if self.s3_output else "local",
                "stream": {"run_id": self.names.run_id, "topic": self.names.topic, "source": self.names.source,
                           "aggregation": self.names.aggregation, "kept": self.kept},
                "environment": environment, "checks": [c.to_dict() for c in self.checks], "hops": self.hops,
                "observations": self.observations}


def short(e: BaseException, n: int = 700) -> str:
    text = re.sub(r"\s+", " ", str(e)).strip()
    return (text[:n] + "...") if len(text) > n else text


def _range(apis: dict, key: int) -> str:
    lo, hi = apis[key] if key in apis else (None, None)
    return "not offered" if lo is None else f"v{lo}..v{hi}"


def wait_for_rows(ch, sql: str, expected: int, wait: int, sleep, clock) -> tuple[dict | None, str, float]:
    """Poll a count query until `expected` rows have arrived or the time is up. Returns (last count, last error, seconds)."""
    start = clock()
    last, err = None, ""
    while True:
        try:
            last, err = stream.parse_count(ch.run(sql, 5).rows), ""
        except Exception as e:  # noqa: BLE001  (the table does not exist until the first micro-batch writes)
            err = short(e)
        if (last and last["rows"] >= expected) or clock() - start >= wait:
            return last, err, clock() - start
        sleep(POLL_SECONDS)


def run_chain(rep: RunReport, st: lib.Settings, ch, ops, *, readings: list[dict], probe=probe_kafka.probe,
              sleep=time.sleep, clock=time.monotonic, keep: bool = False, store=None) -> None:
    names = rep.names
    made = {"topic": False, "source": False, "aggregation": False, "readback": False, "readback_db": False}
    order = ("broker.probe", "zetaris.connect", "broker.topic", "stream.register", "stream.aggregate", "data.batch1", "data.batch2", "broker.offsets")
    titles = {"broker.probe": "The broker answers a Kafka client", "zetaris.connect": "Zetaris answers over REST",
              "broker.topic": "The run's topic is created", "stream.register": "Zetaris registers the topic as a streaming source",
              "stream.aggregate": "Zetaris starts the continuous query", "data.batch1": "First batch: the counts match at Zetaris",
              "data.batch2": "Second batch, sent while the query runs: the counts match", "broker.offsets": "The topic holds exactly what was sent",
              "output.objects": "Zetaris wrote Parquet files to the object store",
              "output.readback": ("Zetaris reads the Parquet back from the object store: the counts match" if st.s3
                                 else "Zetaris reads the Parquet back from the output folder: the counts match")}

    def stop_after(failed_id: str) -> None:
        for cid in order[order.index(failed_id) + 1:]:
            if rep.get(cid) is None:
                rep.skip(cid, titles[cid], f"not run: {titles[failed_id].lower()} failed")

    def step(cid: str, fn) -> bool:
        """Run one required step. fn returns (status, detail, data)."""
        try:
            status, detail, data = fn()
        except Exception as e:  # noqa: BLE001  (a broker, Zetaris or socket error: the text is what matters)
            status, detail, data = "FAIL", short(e), {}
        rep.add(cid, titles[cid], status, detail, data=data)
        if status != "PASS":
            if cid in order:  # the object store checks are not in the chain; they never skip the others
                stop_after(cid)
            return False
        return True

    sent: list[dict] = []

    def do_probe():
        apis = probe(st.bootstrap)
        missing = probe_kafka.core_missing(apis)
        rep.broker["apis"] = {"count": len(apis), "produce": _range(apis, 0), "fetch": _range(apis, 1), "metadata": _range(apis, 3)}
        if missing:
            return "FAIL", "the broker does not offer: " + ", ".join(missing), rep.broker["apis"]
        return "PASS", f"{len(apis)} Kafka APIs; Produce {rep.broker['apis']['produce']}, Fetch {rep.broker['apis']['fetch']}", rep.broker["apis"]

    def do_connect():
        r = ch.run("SELECT 1", 1)
        ok = bool(r.rows) and str(r.rows[0][0]) == "1"
        return ("PASS", "SELECT 1 returned 1", {}) if ok else ("FAIL", "SELECT 1 did not return 1", {})

    def do_topic():
        what = ops.create_topic(names.topic, st.partitions)
        made["topic"] = True
        rep.broker["partitions"] = st.partitions
        return "PASS", f"topic {what} with {st.partitions} partition(s)", {"partitions": st.partitions}

    def do_register():
        ch.run(stream.register_sql(names, st.zetaris_bootstrap, feed.messages(readings, 1, 1)[0]), 5)
        made["source"] = True
        return "PASS", "registered; Zetaris reached the broker and read the topic", {}

    def do_aggregate():
        ch.run(stream.aggregate_sql(names, st.s3, st.s3_style), 5)
        made["aggregation"] = True
        return "PASS", "the query is running", {}

    def batch(cid: str, first: int, count: int):
        def go():
            msgs = feed.messages(readings, first, count)
            ops.send(names.topic, msgs)
            sent.extend(msgs)
            want = feed.summary(sent)
            got, err, secs = wait_for_rows(ch, stream.count_sql(names), want["count"], st.wait, sleep, clock)
            expected = {"rows": want["count"], "distinct": want["distinct_ids"], "id_sum": want["id_sum"]}
            data = {"sent_in_batch": count, "expected": expected, "got": got, "seconds": round(secs, 1)}
            if got == expected:
                rep.hops = [{"hop": "feed", "label": "Sent", **expected},
                            {"hop": "zetaris", "label": "Zetaris", **got}]
                return "PASS", f"{expected['rows']} rows, {expected['distinct']} distinct ids, id sum {expected['id_sum']}, after {secs:.0f}s", data
            why = f"expected {expected}, got {got}" + (f" ({err})" if err and not got else "")
            return "FAIL", why, data
        return go

    def do_offsets():
        n, parts = ops.end_offsets(names.topic)
        want = len(sent)
        rep.hops.insert(1, {"hop": "topic", "label": "Topic", "rows": n, "distinct": None, "id_sum": None})
        if n == want:
            return "PASS", f"{n} messages across {parts} partition(s)", {"messages": n, "partitions": parts}
        return "FAIL", f"the topic holds {n} messages but {want} were sent", {"messages": n, "partitions": parts}

    ok = step("broker.probe", do_probe) and step("zetaris.connect", do_connect) and step("broker.topic", do_topic) \
        and step("stream.register", do_register) and step("stream.aggregate", do_aggregate) \
        and step("data.batch1", batch("data.batch1", 1, st.batch1))
    if ok and st.batch2 > 0:
        ok = step("data.batch2", batch("data.batch2", st.batch1 + 1, st.batch2))
    elif ok:
        rep.add("data.batch2", titles["data.batch2"], "PASS", "no second batch was asked for (STREAM_BATCH_2=0)")
    if ok:
        step("broker.offsets", do_offsets)

    def do_objects():
        prefix = s3out.run_prefix(st.s3, names)
        start, found = clock(), []
        while True:
            found = [o for o in store.list(prefix) if o["key"].endswith(".parquet") and o["size"] > 0]
            if found or clock() - start >= st.wait:
                break
            sleep(POLL_SECONDS)
        total = sum(o["size"] for o in found)
        data = {"files": len(found), "bytes": total}
        if not found:
            return "FAIL", f"no Parquet file appeared under this run's folder within {st.wait}s", data
        return "PASS", f"{len(found)} Parquet file(s), {total:,} bytes, under this run's folder", data

    def do_readback():
        ch.run(stream.readback_create_db_sql(names), 5)
        made["readback_db"] = True
        ch.run(stream.readback_register_sql(names, st.s3), 5)
        made["readback"] = True
        want = feed.summary(sent)
        got, err, secs = wait_for_rows(ch, stream.readback_count_sql(names), want["count"], st.wait, sleep, clock)
        expected = {"rows": want["count"], "distinct": want["distinct_ids"], "id_sum": want["id_sum"]}
        data = {"expected": expected, "got": got, "seconds": round(secs, 1)}
        if got == expected:
            rep.hops.append({"hop": "store", "label": "Object store" if st.s3 else "Output files", **got})
            return "PASS", f"{expected['rows']} rows, {expected['distinct']} distinct ids, id sum {expected['id_sum']}, read back from the output", data
        return "FAIL", f"expected {expected}, got {got}" + (f" ({err})" if err and not got else ""), data

    # The object store checks stand on their own: they run even when an earlier check failed, because they say where the chain broke.
    if st.s3 and store is not None and made["aggregation"]:
        step("output.objects", do_objects)
        if rep.get("output.objects").status == "PASS":
            step("output.readback", do_readback)
        else:
            rep.skip("output.readback", titles["output.readback"], "not run: no Parquet file was written to the store")
    elif st.s3 and made["aggregation"]:
        rep.add("output.objects", titles["output.objects"], "FAIL", "no object store client was available")
        rep.skip("output.readback", titles["output.readback"], "not run: no object store client was available")
    elif st.s3:
        rep.skip("output.objects", titles["output.objects"], "not run: the query was not started")
        rep.skip("output.readback", titles["output.readback"], "not run: the query was not started")
    elif st.readback and made["aggregation"]:
        step("output.readback", do_readback)
    elif st.readback:
        rep.skip("output.readback", titles["output.readback"], "not run: the query was not started")

    # Does anything write TO Kafka? Expected to be refused. INFO only: the answer is a fact, not a verdict.
    if made["source"]:
        try:
            ch.run(stream.sink_probe_sql(names, st.zetaris_bootstrap), 5)
            rep.add("sink.probe", "Zetaris Kafka output format (OUTPUT_FORMAT KAFKA)", "INFO",
                    "the statement was accepted. This kit does not check what it wrote, so the sink is not claimed.", required=False, data={"rejected": False})
            try:
                ch.run(stream.drop_sink_probe_sql(names), 5)
            except Exception as e:  # noqa: BLE001
                rep.observe(f"the sink probe's query could not be dropped: {short(e)}")
        except Exception as e:  # noqa: BLE001
            text = short(e)
            rejected = "Unsupported aggregation table type" in text
            rep.add("sink.probe", "Zetaris Kafka output format (OUTPUT_FORMAT KAFKA)", "INFO",
                    ("not offered: " if rejected else "refused for another reason: ") + text, required=False, data={"rejected": rejected})
    else:
        rep.skip("sink.probe", "Zetaris Kafka output format (OUTPUT_FORMAT KAFKA)", "not run: no streaming source was registered", required=False)

    # Cleanup: everything this run made, each on its own so one failure does not hide another.
    if keep:
        rep.add("cleanup", "Cleanup", "INFO", f"left in place (--keep). Remove it with: " + (f"stream.py readback-drop --run-id {names.run_id} --run, " if st.readback else "")
                + f"stream.py drop --run-id {names.run_id} --run, then produce.py --run-id {names.run_id} --delete-topic", required=False)
        return
    problems, deleted = [], []
    readback_drop = stream.readback_drop_sql(names) if st.readback else ["", ""]
    for what, made_it, action in (("the read-back table", made["readback"], lambda: ch.run(readback_drop[0], 5)),
                                  ("the read-back database", made["readback_db"], lambda: ch.run(readback_drop[1], 5)),
                                  ("the query", made["aggregation"], lambda: ch.run(stream.drop_sql(names)[0], 5)),
                                  ("the source", made["source"], lambda: ch.run(stream.drop_sql(names)[1], 5)),
                                  ("the topic", made["topic"], lambda: ops.delete_topic(names.topic)),
                                  ("the output files in the store", bool(st.s3 and store is not None and made["aggregation"]),
                                   lambda: deleted.append(store.delete(s3out.run_prefix(st.s3, names))))):
        if not made_it:
            continue
        try:
            action()
        except Exception as e:  # noqa: BLE001
            problems.append(f"{what}: {short(e)}")
    if problems:
        rep.add("cleanup", "Cleanup", "FAIL", "left behind: " + "; ".join(problems), required=False)
    else:
        rep.add("cleanup", "Cleanup", "PASS", "the query, the source and the topic are removed" + (
            f"; {deleted[0]} file(s) deleted from the store's run folder" if deleted else ""), required=False)
    if made["source"]:
        rep.observe("Zetaris keeps a stream's checkpoint on the Zetaris host after the stream is dropped"
                    + ("" if st.s3 else ", and a local Parquet output too") + ". "
                    "It is named after this run's id, so it cannot disturb another run; delete it by hand to reclaim the space.")


def zetaris_version(ch) -> dict:
    try:
        body = ch._call("/utility/version")
        api, drv = (body or {}).get("apiVersion") or {}, (body or {}).get("driverVersion") or {}
        return {"version": api.get("version") or "unknown", "driver_version": drv.get("version") or "unknown"}
    except Exception as e:  # noqa: BLE001
        return {"version": "unknown", "note": f"could not ask the instance: {type(e).__name__}"}


def environment(ch=None) -> dict:
    env = {"python": platform.python_version(), "platform": f"{platform.system()} {platform.machine()}",
           "harness": lib.harness_version(), "channel": "rest", "kit_schema": SCHEMA_VERSION,
           "zetaris": zetaris_version(ch) if ch is not None else {"version": "not asked"}}
    try:
        import kafka
        env["kafka_python"] = kafka.__version__
    except Exception:  # noqa: BLE001
        env["kafka_python"] = "not installed"
    return env


def render_markdown(doc: dict) -> str:
    b, c = doc["broker"], doc["claims"]
    lines = [f"# Streaming test report: {b['name']}", "",
             f"**Result: {doc['result']}**. Source (Zetaris reads from it): **{c['source']}**. Sink (Zetaris writes to it): **{c['sink']}**.", "",
             f"Broker version: {b['version']}. Partitions: {b.get('partitions') or 'n/a'}. Feed: {doc['feed']}. "
             f"Zetaris {doc['environment']['zetaris'].get('version', 'unknown')} over {doc['environment']['channel']}. "
             f"Kit {doc['environment']['harness']}. Generated {doc['generated_at']}.", "", "## Checks", "",
             "| Check | Status | Detail |", "|---|---|---|"]
    for k in doc["checks"]:
        lines.append(f"| `{k['id']}` {k['title']}{'' if k['required'] else ' (not required)'} | {k['status']} | {k['detail'].replace('|', '/')} |")
    if doc["hops"]:
        lines += ["", "## Counts at every hop", "", "| Hop | Rows | Distinct ids | Id sum |", "|---|---|---|---|"]
        for h in doc["hops"]:
            lines.append(f"| {h['label']} | {h['rows']} | {'' if h['distinct'] is None else h['distinct']} | {'' if h['id_sum'] is None else h['id_sum']} |")
    if doc["observations"]:
        lines += ["", "## Observations", ""] + [f"- {o}" for o in doc["observations"]]
    return "\n".join(lines) + "\n"


def redact_doc(node, values):
    if isinstance(node, str):
        return leaks.redact(node, values)
    if isinstance(node, list):
        return [redact_doc(x, values) for x in node]
    if isinstance(node, dict):
        return {k: redact_doc(v, values) for k, v in node.items()}
    return node


def safe_outputs(doc: dict, values: list[tuple[str, str]]) -> tuple[str, str, list[str]]:
    """(json text, markdown text, problems). Values are redacted first; anything still found afterwards is a
    problem and the files must not be written."""
    clean = redact_doc(doc, values)
    js, md = json.dumps(clean, indent=2, ensure_ascii=False) + "\n", render_markdown(clean)
    return js, md, sorted(set(leaks.found_in(js, values) + leaks.found_in(md, values)))


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "broker"


def plan_text(st: lib.Settings, names: lib.Names, readings: list[dict]) -> str:
    first = feed.messages(readings, 1, 1)[0]
    parts = ["Plan (nothing is sent):", f"  1. probe the broker's Kafka APIs, create topic {names.topic} ({st.partitions} partition(s))",
             f"  2. send {st.batch1} messages (ids 1..{st.batch1}) after registering; then {st.batch2} more while the query runs",
             f"  3. read the count back through Zetaris at {names.source}.{names.aggregation}; wait up to {st.wait}s per batch"]
    n = 4
    if st.readback and not st.s3:
        parts += [f"  {n}. read the Parquet back through Zetaris (a filestore table over the run's folder) and compare the counts"]
        n += 1
    if st.s3:
        parts += [f"  {n}. list the Parquet files Zetaris wrote to the object store's run folder, then read them back through Zetaris (a filestore table) and compare the counts"]
        n += 1
    parts += [f"  {n}. ask whether OUTPUT_FORMAT KAFKA is offered (expected: refused)",
              f"  {n + 1}. drop the query, the source and the topic" + ((", the read-back table, and delete this run's files from the store" if st.s3 else ", and the read-back table") if st.readback else "") + " (not with --keep)",
              "", "Statements sent to Zetaris" + (" (the store's key and secret are shown as <redacted>)" if st.s3 else "") + ":", ""]
    stmts = [stream.register_sql(names, st.zetaris_bootstrap, first), stream.aggregate_sql(names, st.s3, st.s3_style, mask=True), stream.count_sql(names)]
    if st.readback:
        stmts += [stream.readback_create_db_sql(names), stream.readback_register_sql(names, st.s3, mask=True), stream.readback_count_sql(names)]
    stmts += [stream.sink_probe_sql(names, st.zetaris_bootstrap), *stream.drop_sql(names)]
    if st.readback:
        stmts += stream.readback_drop_sql(names)
    for s in stmts:
        parts += [s, ""]
    return "\n".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="print the plan and the statements; change nothing")
    ap.add_argument("--keep", action="store_true", help="leave the stream running and the topic in place, for the viewer")
    ap.add_argument("--run-id", help="3 to 20 lower-case letters and digits (default: the time)")
    ap.add_argument("--env-file", help="settings file (default: .env.local)")
    ap.add_argument("--out", default=str(lib.ROOT / "reports"), help="folder for the report (default: reports/)")
    a = ap.parse_args()

    import zetaris_sql as z
    env_file = z.load_env(a.env_file)
    try:
        st = lib.load_settings()
        names = lib.make_names(st.topic_prefix, st.out_dir, a.run_id or lib.new_run_id())
        readings = feed.readings_for(st.feed)
    except (lib.SettingsError, OSError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    if a.dry_run:
        print(plan_text(st, names, readings))
        return 0

    schema = lib.schema()
    env = leaks.read_env(env_file) if env_file else {}
    env.update({s["name"]: os.environ[s["name"]] for s in schema["settings"] if os.environ.get(s["name"])})
    values, short_names = leaks.forbidden_values(env, schema)
    for label, boot in (("KAFKA_BOOTSTRAP (host)", st.bootstrap), ("ZETARIS_KAFKA_BOOTSTRAP (host)", st.zetaris_bootstrap)):
        host = boot.rsplit(":", 1)[0]
        if len(host) >= 5 and (label, host) not in values:
            values.append((label, host))

    broker = {"name": st.broker_name, "vendor": st.vendor, "product": st.product, "version": st.version}
    print(f"Running the streaming test against {st.broker_name} (run {names.run_id}). This takes a few minutes.", flush=True)
    try:
        ch = z.open_channel("rest")
        ops = KafkaOps(st.bootstrap)
        store = s3out.S3Store(st.s3) if st.s3 else None
    except (z.ZetarisError, KafkaError, SystemExit) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    rep = RunReport(broker, names, st.feed, a.keep, s3_output=bool(st.s3), readback=st.readback)
    run_chain(rep, st, ch, ops, readings=readings, keep=a.keep, store=store)
    when = datetime.datetime.now(datetime.timezone.utc)
    doc = rep.to_dict(when, environment(ch))
    js, md, problems = safe_outputs(doc, values)
    ch.close()
    if problems:
        print("\nNOT WRITTEN: the report still contains values from .env.local after redaction: " + ", ".join(problems), file=sys.stderr)
        return 2
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"{slug(st.broker_name)}-{when:%Y%m%d-%H%M%S}"
    (out / f"{stem}.json").write_text(js, encoding="utf-8")
    (out / f"{stem}.md").write_text(md, encoding="utf-8")
    print("\n" + md)
    if short_names:
        print(f"(Too short to check for leaks: {', '.join(short_names)})")
    print(f"Wrote {out / (stem + '.json')}\nWrote {out / (stem + '.md')}\nResult: {doc['result']}")
    print("To see it formatted, start serve_viewer.py and open http://127.0.0.1:8766: the Run tab shows the newest report by itself.")
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 3}[doc["result"]]


if __name__ == "__main__":
    raise SystemExit(main())
