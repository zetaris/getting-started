# Kafka-compatible streaming: topic, streaming source, query, verify

Scripts for testing that Zetaris can read from any Kafka-compatible broker, and for proving the result with counts. Verified
against Zetaris 2.4.3.1. Run them from the repository root. The kit names no vendor.
<!--repo-only-start-->
The brokers that were tested, with their versions and Compose files, are under [`evidence/`](evidence/compose/README.md).
<!--repo-only-end-->

**What it proves.** A REST feed (a saved snapshot, replayed from a file) is sent to a topic. Zetaris registers the topic as a
streaming source, a continuous query writes it to Parquet in an S3-compatible object store (`STREAM_OUTPUT=s3`, the complete
test; or a local folder), and the count, the distinct ids and the sum of the ids are compared at every hop: the feed, the topic,
Zetaris, and the Parquet files read back from the store. A second batch is sent while the query runs. **What it does not prove:** that Zetaris can write to Kafka. It cannot
on 2.4.3.1 (see "What was found"), and the report records that as `sink`, not offered.

## Settings

Set these in `.env.local` (gitignored). The scripts never print the key. The table below is generated from [`settings.json`](settings.json), and [`.env.example`](.env.example) is generated from the same file, so copy that to start.

<!-- settings-table:start -->
| Setting | Required | Secret | Default | Meaning |
|---|---|---|---|---|
| `ZETARIS_API_KEY` | yes | yes |  | An API key you create yourself in the Zetaris GUI. The scripts never create one. |
| `ZETARIS_REST_URL` | no | no | `http://localhost:8888/api/v1.0` | REST API base URL of the instance. |
| `ZETARIS_ORG_ID` | no | no | `1` | Organization id sent with REST calls. |
| `KAFKA_BOOTSTRAP` | yes | no |  | host:port of the broker as seen from the computer that runs the scripts. Plain text, no authentication (TLS and SASL are not part of the first version of this kit). |
| `ZETARIS_KAFKA_BOOTSTRAP` | no | no |  | host:port of the same broker as seen from Zetaris, if that differs from KAFKA_BOOTSTRAP. Blank means the same. |
| `KAFKA_TOPIC` | no | no | `zetaris_stream_test` | Prefix for the topic each run creates. The run id is added, so a run never sees an earlier run's messages. Letters, digits and underscores. |
| `KAFKA_PARTITIONS` | no | no | `1` | Partitions for the topic the run creates. |
| `STREAM_FEED` | no | no | `singapore-air-temperature` | Where the messages come from: singapore-air-temperature (a saved snapshot of a public REST feed, replayed from a file) or synthetic. |
| `STREAM_BATCH_1` | no | no | `50` | Messages in the first batch, sent after the stream is registered. |
| `STREAM_BATCH_2` | no | no | `25` | Messages in the second batch, sent while the query is running. |
| `STREAM_OUT_DIR` | no | no | `/home/zetaris/customer-data/shared/local-store/streaming` | Folder, on the Zetaris host, that the streaming query writes Parquet to. Each run adds its own subfolder. It must be writable by Zetaris. The default is inside the optional local store mount (install guide, section 2.5), so the files appear in ~/zetaris-local-store/streaming/ on your computer; without the mount they stay inside the Zetaris containers. |
| `STREAM_WAIT_SECONDS` | no | no | `120` | How long to wait for each batch to reach the output before the check fails. |
| `STREAM_OUTPUT` | no | no | `local` | Where Zetaris writes the Parquet output: local (a folder inside the Zetaris driver container, STREAM_OUT_DIR) or s3 (the object store below, the complete test). |
| `STREAM_S3_OPTIONS` | no | no | `hadoop` | How the store's credentials are named in the stream's OUTPUT_OPTIONS: hadoop (fs.s3a.*) or zetaris (awsAccessKeyId and so on). Only used when STREAM_OUTPUT is s3. |
| `STREAM_READBACK` | no | no | `yes` | With local output, read the Parquet back through Zetaris (a filestore table over the run's folder) and compare the counts. yes or no. With STREAM_OUTPUT=s3 the read-back always runs. |
| `S3_ENDPOINT_URL` | no | no |  | The store's endpoint URL, with http:// or https:// and no bucket. Zetaris must reach it by this address, so use an IP address. |
| `S3_BUCKET` | no | no |  | An existing bucket. Required when STREAM_OUTPUT is s3. |
| `S3_ACCESS_KEY` | no | yes |  | Access key id with read, write and delete on the bucket. Required when STREAM_OUTPUT is s3. |
| `S3_SECRET_KEY` | no | yes |  | The key's secret. The statements that register the stream and read it back carry it, and the instance may keep them in query history, so use a key you can rotate. |
| `S3_PREFIX` | no | no |  | Your own folder in the bucket; every run writes under <prefix>/<run>/. Blank means stream-test- plus your login name. Letters, digits, - _ . and / only; it is lower-cased. |
| `S3_REGION` | no | no | `us-east-1` | Region name sent to the store. Most non-AWS stores ignore it. |
| `S3_ADDRESSING` | no | no | `path` | path or virtual. Also sets path-style access for Zetaris. |
| `KAFKA_BROKER_VENDOR` | no | no |  | Vendor of the broker, shown in the viewer, the report and the evidence record. Blank leaves it out. |
| `KAFKA_BROKER_PRODUCT` | no | no |  | Product name of the broker, shown in the viewer, the report and the evidence record. Blank shows a generic name. |
| `KAFKA_BROKER_VERSION` | no | no |  | Version of the broker you tested, recorded in the report and the evidence record so a result can be tied to a release. Blank records it as not stated. |
<!-- settings-table:end -->

Install the Kafka client in the venv: `.venv/bin/pip install -r systems/streaming/requirements.txt`.

<!--repo-only-start-->
After editing `settings.json`, run `python3 systems/streaming/scripts/settings_docs.py --write`; `--check` fails if the example env file, this table or the setting names used in the scripts have drifted.
<!--repo-only-end-->

## The scripts

| Script | What it does | Writes? |
|---|---|---|
| `probe_kafka.py` | Asks the broker which Kafka APIs and versions it speaks, with no client library. Run it from the Zetaris host too. | No |
| `feed.py` | `show` prints the messages; `fetch` refreshes the saved snapshot from the public REST feed (two calls). | `fetch` writes the snapshot file |
| `produce.py` | Creates the run's topic and sends messages with a real Kafka client; `--delete-topic` removes it. `--dry-run` sends nothing. | Broker topic and messages |
| `stream.py` | Prints or sends the Zetaris `REGISTER STREAMING ...` statements, counts the output, and tears it down. Dry run unless `--run`. | Zetaris stream, with `--run` |
| `s3out.py` | Lists, and deletes, one run's own folder in the object store (`STREAM_OUTPUT=s3`). | Deletes the run's files |
| `report.py` | Runs the whole chain and writes a PASS, FAIL, SKIP or INFO report (JSON and Markdown). `--dry-run` prints the plan; `--keep` leaves the stream for the viewer. | Broker topic, Zetaris stream (both removed at the end unless `--keep`) |
| `evidence.py` | Turns a report into an evidence record and a connector-evidence issue (`record`, `issue`). Dry run unless `--submit`. | The record file |
| `serve_viewer.py` | A small local web server and page that show a tester that their run worked. | No (read-only SQL) |
| `check_viewer.py`, `settings_docs.py`, `package.py` | Repository only: the viewer and settings checks, and the builder of a test package for a partner. | No |<!--repo-only-->
| `lib.py`, `serve_viewer_shared.py` | Settings and names for a run; the read-only statement check the viewer uses. | No |

`leaks.py`, the check that no value from `.env.local` reaches a report, is shared from `systems/object_stores/scripts/`, not copied.

## Run order

```bash
python3 systems/streaming/scripts/probe_kafka.py                          # is the broker speaking Kafka?
python3 systems/streaming/scripts/report.py --dry-run                     # the plan and the exact statements; changes nothing
.venv/bin/python systems/streaming/scripts/report.py                      # the whole test, then cleanup; about two to five minutes
.venv/bin/python systems/streaming/scripts/serve_viewer.py                # then open http://127.0.0.1:8766
```

Each run has a unique id, and the topic, the stream and the output folder are named after it, so a run cannot disturb an earlier one. To step through by hand, give every command the same `--run-id`: `produce.py --create-topic --first-id 1 --count 50`, then `stream.py register --run`, `stream.py aggregate --run`, `produce.py --first-id 51 --count 25`, `stream.py count --run`, and finally `stream.py drop --run` and `produce.py --delete-topic`. **Register the stream before sending the first message**, so the first batch cannot be missed.

## The report

Each check is **PASS**, **FAIL**, **SKIP** (not run, with the reason) or **INFO** (a fact, not a verdict).

| Check | What it proves |
|---|---|
| `broker.probe` | The broker answers a Kafka client and offers Produce, Fetch, Metadata and ApiVersions. Records how many APIs and which versions. |
| `zetaris.connect` | Zetaris answers over REST. |
| `broker.topic` | The run's topic is created. |
| `stream.register` | Zetaris registers the topic as a streaming source. This is also the proof that Zetaris can reach the broker: registration reads the topic. |
| `stream.aggregate` | Zetaris starts the continuous query. |
| `data.batch1`, `data.batch2` | After each batch, the row count, the distinct ids and the id sum at Zetaris equal what was sent. The second batch is sent while the query runs. |
| `broker.offsets` | The topic holds exactly what was sent (the sum of its partitions' offsets). |
| `output.readback` (local output) | Zetaris reads the Parquet back from the run's output folder (a filestore table over `file://...`), with the counts equal to what was sent. Turn off with `STREAM_READBACK=no`. |
| `output.objects`, `output.readback` | With `STREAM_OUTPUT=s3`: Parquet files exist under the run's folder in the store, and Zetaris reads them back from the store with the counts equal to what was sent. They run even when an earlier check failed, to show where the chain broke. |
| `sink.probe` (INFO) | Whether `OUTPUT_FORMAT KAFKA` is offered. It is refused on 2.4.3.1; the check stays so the day it is switched on shows up. |
| `cleanup` | The query, the source and the topic are removed. |

A failure that makes later steps meaningless is followed by SKIP for them, and cleanup still runs. The result is **PASS**, **FAIL** (a required check failed) or **INCOMPLETE** (a required check was skipped); the exit code is 0, 1 or 3. The `claims` block says `source` PASS when the chain passed, and `sink` FAIL when the Kafka output format was refused.

**The report is safe to send.** Keys, the broker's address, the output folder, your login name and home folder from `.env.local` are replaced by placeholders, and the report is not written at all (exit code 2) if one is still found afterwards. The broker is named only by `KAFKA_BROKER_VENDOR` and `KAFKA_BROKER_PRODUCT`; set them (and `KAFKA_BROKER_VERSION`) so the report can become evidence.

## Reporting the result

```bash
python3 systems/streaming/scripts/evidence.py record reports/<report>.json --connector <slug> --edition Platform
python3 systems/streaming/scripts/evidence.py issue  reports/<report>.json --connector <slug> --edition Platform --dry-run
```

`record` writes the evidence record into `evidence/`, the folder the connector list reads. `issue` prints a connector-evidence issue and posts nothing unless you pass `--submit`; both refuse if the text holds a value from `.env.local` or a private address. `<slug>` is the connector's name in the connector list, and a report made with `--keep` is refused, because its cleanup was not checked.

## The viewer

`viewer/index.html.tmpl` is a three-tab page in the Zetaris light theme: **Run** (did it work: the verdict, the claims, the counts at every hop, both batches and every check), **Live** (count the stream's rows, once or every five seconds, and ask read-only questions), and **Recipe** (the commands for your run). Run `report.py --keep`, open the page, then send more messages with `produce.py` and watch the count on the Live tab grow; when you are done, remove the stream with `stream.py drop` and the topic with `produce.py --delete-topic`.

The server listens on 127.0.0.1 only, keeps the API key on the server, accepts one read-only statement per call, requires its own request header, and serves a report only after checking it against every value in `.env.local`. The page loads nothing from another site.

## What was found

- **A streaming source exposes only `timestamp` and `json_body`.** The query that works is `SELECT timestamp, json_body.* FROM <source>`. The SQL guide's example, which selects the fields directly, fails with `UNRESOLVED_COLUMN`.
- **The topic must exist when the source is registered.** Registration reads recent messages to infer the schema.
- **Zetaris keeps a stream's checkpoint after `DROP`, keyed by name.** Re-using a name against a new topic or folder fails with `_spark_metadata/0 doesn't exist` or silently starts from the wrong offsets, so every run uses a unique name.
- **A query dies after about two minutes without the broker, and nothing restarts it.** `SHOW STREAMING AGGREGATION TABLES` keeps listing it. Dropping the aggregation and registering it again resumes from the saved offset with nothing lost.
- **S3 output:** the store's credentials travel in the statements (`fs.s3a.*` in the stream's `OUTPUT_OPTIONS` by default; `STREAM_S3_OPTIONS=zetaris` uses Zetaris's own names) and may be kept in query history, so use a key you can rotate. Whether Zetaris can read the stream's own table from the store is one of the things this run shows.
- **Zetaris cannot write to Kafka.** `OUTPUT_FORMAT KAFKA` is in its code but refused (`Unsupported aggregation table type: KAFKA`); `CREATE TABLE ... USING kafka AS SELECT` and `INSERT` fail in Spark because a SQL Kafka table is a read-only relation. Plain text (`security.protocol "PLAINTEXT"`) was tested; TLS and SASL were not.

The longer write-up, with the exact errors, is in the [SQL companion](../../docs/guides/zetaris-lightning-sql-companion.md#12-streaming-from-kafka-compatible-brokers).

<!--repo-only-start-->
## Tests

No broker, no Zetaris and no network are needed:

```bash
python3 -m unittest discover systems/streaming/tests
python3 systems/streaming/scripts/check_viewer.py
python3 systems/streaming/scripts/settings_docs.py --check
```

## Building a package for a partner

`scripts/package.py` builds a test package of this kit for one partner, as a folder and a ZIP. It reads `.env.local` (or `--env-file`); add these lines to it:

```bash
PACKAGE_PARTNER=acme              # required: letters, digits, hyphens; part of the ZIP name
KAFKA_BROKER_VENDOR=Acme          # optional: the broker's name, baked into the documents, the viewer and .env.example
KAFKA_BROKER_PRODUCT=BrokerX
KAFKA_BROKER_VERSION=1.2.3        # optional: baked into .env.example
PACKAGE_COMPOSE=<name>            # optional: ship evidence/compose/<name>.yml (comma-separated). Unset: the file named like the product, if any
PACKAGE_DENY_WORDS=Other,Names    # optional: words that must not appear anywhere
```

```bash
python3 systems/streaming/scripts/package.py --dry-run               # build and check in memory; write nothing
python3 systems/streaming/scripts/package.py --out tmp/streaming     # write <out>/<name>/ and the ZIP
```

Any of those settings can be overridden for one build with `--set NAME=value` (repeatable), so one `.env.local` builds a package for each broker, for example `--set KAFKA_BROKER_PRODUCT=<name> --set KAFKA_BROKER_VERSION=<version>`.

The package keeps this repository's paths, so every command runs the same there. It holds the kit, the helper scripts it uses, the two SQL guides, the feed snapshot, the Zetaris font and logo, a `HOWTO.md` for the live run, a `MANIFEST.txt` and `SHA256SUMS`. Every other value in `.env.local` (the key, the broker's address, the output folder, your login name and home folder) is never copied, and **the build fails and writes nothing if any of them appears in any file**, in memory or in the ZIP read back from disk. It also fails on a file that must never be packaged, an unresolved template token, a path a document names that the package lacks, and a denied word. The same inputs and `--date` give the same ZIP.
<!--repo-only-end-->
