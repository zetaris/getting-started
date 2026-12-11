# Streaming systems: Kafka-compatible brokers, starting with Redpanda

**Status (10 December 2026): experiment stage.** Nothing here is built into the repo yet. A throwaway toolkit for the first experiment is in `tmp/kafka-experiment/` (not committed). If it works, we build `systems/streaming/` the way `systems/object_stores/` was built. If it does not, we write down why and stop.

This replaces the deferral in [recipes/11-kafka-streaming.md](recipes/11-kafka-streaming.md), which waited on one question: can a Zetaris instance read from a Kafka broker at all? The experiment answers it.

## What Zetaris documents today

- **Consumer only.** `REGISTER STREAMING DATASOURCE ... INPUT_SOURCE KAFKA` reads JSON messages from a topic, with the schema taken from one sample message. `REGISTER STREAMING AGGREGATION` runs a continuous query over it and writes Parquet, ORC, CSV or JDBC. Source: [SQL commands, section 7](../guides/zetaris-lightning-sql-commands.md) and the kbase article "Apache Kafka" (`streaming-data-sources`).
- **No producer.** The kbase says topic creation and publishing happen outside Zetaris. We found no Kafka sink anywhere in the SQL guide. So the likely claims for a streaming system are `source` and a `sink` that is UNTESTED, not PASS.
- **JSON only.** Only Kafka input and JSON messages are supported.
- **Two spellings, not settled.** The SQL guide shows `security.protocol "PLAINTEXT"`. The kbase shows `kafka.security.protocol` and `kafka.sasl.mechanism` both set to `PLAIN`, and queries `select timestamp, json_body.* from ...` where the guide selects the fields directly. The experiment tries both.
- **Client version, found in the driver container.** On Zetaris 2.4.3.1 (Spark 3.5.3) the driver's library folder holds `spark-sql-kafka-0-10_2.12-3.5.3.jar` and `kafka-clients-3.9.2.jar`, so the Kafka client is 3.9.2. Nisshi implements the Kafka 3.9.1 message descriptors, which is close. Re-check after a Zetaris upgrade.
- **A writer exists underneath, but is not exposed.** The Spark Kafka connector supports writing as well as reading, and it is on the classpath. The SQL guide registers Kafka only as an input; aggregation outputs are Parquet, ORC, CSV or JDBC. So the sink question for the product team is narrow: is there, or could there be, an `OUTPUT_FORMAT KAFKA`? Until then `sink` stays UNTESTED.
- **Not stated anywhere:** any start, stop or status command for a stream, and any limit on message size or rate. The probe in the experiment records what the broker accepts.
- **Reachability.** The broker must be reachable from inside the Lightning containers, and those could not resolve `.lan` names in the object store runs, so the broker is given by IP.

## Kafka-compatible systems

"Kafka-compatible" here means a client speaking the Kafka wire protocol can use it. It does not mean every API or feature is there: compatibility is the question the experiment answers, and the probe lists which APIs a broker accepts.

Checked on 10 December 2026 against each project's repository and the vendor's own pages.

### Open source (OSI-approved license)

| System | License | What it is | Notes |
|---|---|---|---|
| **[Apache Kafka](https://github.com/apache/kafka)** | Apache-2.0 | The reference broker. KRaft mode, no ZooKeeper. | The baseline. Always test against it, because it defines "compatible". |
| **[AutoMQ](https://github.com/AutoMQ/automq)** | Apache-2.0 | Fork of Kafka with object storage (S3) as the storage layer. | One comparison page says it was BSL until May 2025; the repository's LICENSE is Apache-2.0 today. Check the version you run. |
| **[Nisshi](https://github.com/nisshi-io/solace-nisshi)** (formerly Tansu; [docs](https://docs.nisshi.io/)) | Apache-2.0 | Stateless broker in Rust, storage in PostgreSQL, libSQL, S3 or memory. | Now part of Solace. Small project; a good second experiment because its S3 mode could share the object stores already tested. |
| **[Inkless](https://github.com/aiven/inkless)** (Aiven) | Fork of Kafka; the license file was not confirmed | Fork implementing KIP-1150 diskless topics. | Check the license text before relying on it. |
| **[Apache Pulsar](https://github.com/apache/pulsar)** with the Kafka protocol handler | Apache-2.0 | A different broker with a Kafka protocol layer. | The StreamNative KoP repository was archived in January 2024. Not recommended. |

Not brokers: Strimzi (Apache-2.0) is a Kubernetes operator for Kafka. Apache RocketMQ is not Kafka wire compatible.

### Source available, not open source

| System | License | Notes |
|---|---|---|
| **[Redpanda](https://docs.redpanda.com/streaming/current/get-started/quick-start/)** ([license](https://www.redpanda.com/legal/redpanda-community-edition-license), [archived source](https://github.com/redpanda-data/redpanda)) | Redpanda Community Edition License (updated 5 November 2026). Earlier docs say BSL 1.1. | Free for internal business use up to **50 cores in aggregate** across the whole legal entity, non-production included. No offering it as a streaming service, no embedding or redistributing it, no modifying it, no use to build a competing product. Enterprise features need a license key; a 30-day trial is built in. The software may send usage data to Redpanda. The source repository was archived and made read-only in November 2026; images remain. Not OSI open source. Older releases were under the Redpanda Business Source License 1.1 (copyright 2020), which turns each release into Apache-2.0 four years after its release date, so a release from before December 2022 is Apache-2.0 today. Check the release date in the GitHub releases list. Only the code under the BSL converts: the repository's `licenses/` folder also holds a second license (`rcl.md`) for enterprise-feature code, which does not. Docker images are not covered by the conversion; build from the old tag. We found no maintained fork of any older release (only one-star personal copies, mostly untouched since 2021 or 2022), so a four-year-old broker would also lack four years of fixes. The one community fork we found is Bento, an MIT fork of Benthos (now Redpanda Connect), which is a pipeline tool, not the broker. |

### Proprietary, for reference only

WarpStream (Confluent), Bufstream, Confluent Platform and Cloud, and Azure Event Hubs' Kafka endpoint. We do not plan to test these, and they do not belong in an open-source list.

## Why Redpanda first, and what it costs

You asked for Redpanda. It is the easiest to run (one container, no JVM, no ZooKeeper) and it is the Kafka-compatible system partners ask about. Two consequences of its license:

1. **We never ship it.** A partner package must not bundle or redistribute Redpanda. The kit links to its own quickstart, and any compose file we hold is our own configuration, not their software. Our experiment file only references their public image.
2. **It is not the "open source" answer.** For the list we publish, Apache Kafka stays the baseline. Redpanda goes in a section for source-available systems, and the evidence record says which license text applied on the test date.

Keep the experiment under 50 cores and do not turn on any enterprise feature.

## The experiment (tmp, not committed)

`tmp/kafka-experiment/` holds a single-node Redpanda compose file (development mode, no authentication, plain text), a probe that reads the broker's Kafka API versions with no client library, a producer that sends known messages through the HTTP Proxy, and a script that prints or sends the Zetaris statements. Its README has the steps. In order:

1. The broker speaks Kafka: the probe lists the API versions.
2. Zetaris can reach it by IP from inside its containers.
3. `REGISTER STREAMING DATASOURCE` is accepted over REST, with one of the two spellings.
4. Messages arrive: the Parquet output has the same count and the same `SUM(id)` as `produced.json`.
5. More messages sent after registration also arrive.
6. We look for any way to write back to Kafka and record what we find.

**Pass:** steps 1 to 4. **Stop:** if registration cannot be made to work with either spelling, or messages never arrive, we record the failure under `known_to_fail/` and revise this plan.

### First result: Redpanda to Zetaris (10 December 2026)

Redpanda v26.3.2, single node in Docker on a LAN host, plain text, no authentication. Zetaris 2.4.3.1 over REST.

| Step | Result |
|---|---|
| Broker speaks Kafka | PASS. ApiVersions answered with 46 APIs; Produce v0 to v10, Fetch v4 to v16, Metadata v0 to v13. |
| Reachable from the Zetaris driver container | PASS, by IP on port 19092. |
| `REGISTER STREAMING DATASOURCE` over REST | PASS with `security.protocol "PLAINTEXT"`. The topic had to exist first. |
| `REGISTER STREAMING AGGREGATION` to Parquet | PASS with `SELECT timestamp, json_body.* FROM <source>`. |
| Messages arrive, counted | PASS. 50 sent, Zetaris read 50 rows, 50 distinct ids, id sum 1,275. |
| Messages sent after registration also arrive | PASS. 25 more sent, 75 rows, 75 distinct ids, id sum 2,850. No loss and no duplicates. |

**Documentation bug.** The SQL guide's streaming example selects the message fields directly (`SELECT user_id, page ... FROM clickstream`). On 2.4.3.1 that fails with `UNRESOLVED_COLUMN`: a streaming source exposes only `timestamp` and `json_body`. The kbase form, `select timestamp, json_body.* from <source>`, is the one that works. Report it, and fix the guide's example.

**Settled.** Only the `PLAINTEXT` spelling was tried; the SASL spelling is still open. The two other brokers and the sink probe are still to do.

### Second result: outage and restart (10 to 11 December 2026)

The same Redpanda broker became unreachable for about two hours when the test computer left the LAN. What the Zetaris driver log and the counts showed:

- **The query dies silently.** At 22:46 the Kafka offset reader timed out, retried three times about a minute apart, and at 22:48:52 the log says `MicroBatchExecution: Query [...] terminated with error`. Nothing restarted it in the following two hours, with the driver up for 44 hours.
- **The catalog still lists it.** `SHOW STREAMING AGGREGATION TABLES` kept showing the dead aggregation, since it reads stored registration, not the running job. A health check has to look at output files or the driver log, not at `SHOW`.
- **Recovery is manual, and it loses nothing.** `DROP STREAMING AGGREGATION TABLE <source>.<table>` leaves the output files in place. Registering the same aggregation again, with the same name and output path, resumed from the saved offset: it read the 50 messages that arrived while the query was down plus 25 new ones. Final count 150 rows, 125 distinct ids, id sum 10,075, which is exactly what was on the topic (150 messages, ids 76 to 100 sent twice by a repeated command). No loss, and none added by the restart.
- **Option mapping.** The log shows Zetaris turning `kafka.topic` into Spark's `subscribe`, with `failOnDataLoss=false` and `security.protocol=PLAINTEXT`. The writer's option is `topic`, which is why the `USING kafka` write attempt fell into the reader path.
- **Kafka client.** `kafka-python` 3.0.13 produced to Redpanda over the Kafka protocol without error.

For the kit: add a check that kills the broker connection for a short time, confirm the query's output stops, re-register, and confirm the counts catch up with nothing lost. Record the time to failure.

### Is there a hidden Kafka sink? (read-only look at Zetaris 2.4.3.1, 10 December 2026)

We listed the class names and disassembled the streaming classes in the driver container's `com.zetaris.ndp-sql-2.4.3.1.jar`. We changed nothing and ran no statement.

- **The enum has a KAFKA output.** `com.zetaris.lightning.sql.streaming.OutputFormat` holds `PARQUET`, `ORC`, `CSV`, `JDBC`, `KAFKA` and `MEMORY`. The SQL guide documents only the first four.
- **It is a stub.** `StreamingTableRegister.registerStreamingAggrTable` checks for a Kafka output and throws `Unsupported aggregation table type: KAFKA`. A nearby branch rejects `MEMORY` with `Unsupported output format: MEMORY`. The writer is not wired up in this build.
- **Input also has a stub.** `InputSource` holds `KAFKA` and `FILE`, and `InputFormat` holds `JSON` and `CSV`, but the Kafka path says `Only JSON input format is supported`. A file input exists for aggregations.
- **Reader details worth knowing.** Registration probes the broker with a real Kafka consumer (`KafkaUtil`): it validates that the topic exists and reads recent records to infer the schema. So the topic must exist and the broker must be reachable when `REGISTER STREAMING DATASOURCE` runs. The options it reads are `kafka.bootstrap.servers` and `kafka.topic`. A `KafkaPlainLoginModule` class backs SASL/PLAIN.
- **The REST spec has nothing.** The OpenAPI spec has no Kafka or streaming endpoints; its `run-stream` route streams SQL results back to the caller.
- **Tried against a live broker (10 December 2026): no way to write.** Redpanda v26.3.2, topic `zetaris_sink_probe` created beforehand, Zetaris 2.4.3.1 over REST.
  1. `REGISTER STREAMING AGGREGATION ... OUTPUT_FORMAT KAFKA` returned `Unsupported aggregation table type: KAFKA`, as the code predicted.
  2. `CREATE TABLE ... USING kafka OPTIONS (...) AS SELECT ...` returned `One of the following options must be specified for Kafka source: subscribe, subscribepattern, assign`. The statement is opened as a Spark Kafka source, a reader, before any write. Tried with and without a created topic, and the topic's high watermark stayed 0.
  3. The same statement with `subscribe` added also left the watermark at 0, so no message was written.

Conclusion: `sink` is FAIL for Zetaris 2.4.3.1, not merely untested: there is no documented or hidden path that writes to Kafka. The product question is sharper: the `KAFKA` output format exists in the code and is switched off.

### Nisshi result (11 December 2026)

Nisshi 0.9.0 (image `ghcr.io/nisshi-io/nisshi:latest`, digest `sha256:1ed354df8f972f7b26378a099888512d9ad16d4609433389ff2f93cefb235c74`, SQLite storage) on the same host, no authentication, plain text, port 9092. Zetaris 2.4.3.1.

| Check | Result |
|---|---|
| API probe | OK, 37 APIs (Redpanda: 46): Produce v3..v11, Fetch v0..v17, Metadata v0..v12, ApiVersions, CreateTopics, InitProducerId, consumer groups, SASL |
| Reachable from the Zetaris driver container | PASS (by IP) |
| Register streaming source over REST (`PLAINTEXT`) | PASS |
| Produce with `kafka-python` 3.0.13 | PASS |
| Read, 3 partitions, 50 messages | PASS: 50 rows, 50 distinct ids, id sum 1275 (partition offsets 22, 17, 11) |
| Second batch of 25 while the query ran | PASS: 75 rows, 75 distinct ids, id sum 2850 |
| Write to Kafka (sink) | FAIL, same as Redpanda: not offered |

Notes:
- The binary is `/nisshi` and is not on the container's PATH, so `docker exec nisshi-experiment /nisshi topic create <name>` (the topic got 3 partitions by default; Redpanda's had 1).
- The Zetaris steps are identical to Redpanda's. Nothing broker-specific is needed, which is the point of testing the Kafka protocol and not a broker.

**Checkpoints survive `DROP` and are keyed by name (finding).** The first Nisshi attempt re-used the stream name `exp_stream` and failed with `_spark_metadata/0 doesn't exist (latestId: 6, compactInterval: 10)`. Zetaris keeps each streaming query's checkpoint under `/home/zetaris/customer-data/streaming/chkptr/<hash>/<source>/<aggregation>`, and `DROP STREAMING AGGREGATION TABLE` and `DROP STREAMING DATASOURCE` leave it behind. The new query resumed at the old batch number (5) with the old broker's offsets, while the new output folder had no earlier metadata. Using a new stream name and output path fixed it. For the kit: every run uses a unique stream name (for example with a run id), or deletes the checkpoint folder as part of cleanup, and cleanup reports the checkpoint folder as something only the Zetaris host can remove. The earlier clean-slate check looked only at the output folder.

### AutoMQ result (11 December 2026), storage on Garage

AutoMQ 1.7.3 (image `automqinc/automq:1.7.3`, digest `sha256:508dd941326dc301bf4ac6e823c21f05a7793d83488a6f041e730ac5cd60055c`, broker reports Kafka 3.9.1), one node, no authentication, plain text, port 9092. Its only storage was a Garage bucket pair (`automq-data`, `automq-ops`) on another host, reached by IP with region `us-east-1` and path-style addressing. Zetaris 2.4.3.1.

| Check | Result |
|---|---|
| API probe | OK, 82 APIs (Redpanda 46, Nisshi 37), Produce v0..v11, Fetch v0..v17 |
| Broker startup against Garage | PASS: its own bucket readiness check passed; objects appeared in both buckets (write-ahead log objects under `automq-data`, log and metrics batches under `automq-ops`) |
| Register streaming source over REST (`PLAINTEXT`) | PASS |
| Produce with `kafka-python` 3.0.13 | PASS |
| Read, 50 messages | PASS: 50 rows, 50 distinct ids, id sum 1275 |
| Second batch of 25 while the query ran | PASS: 75 rows, 75 distinct ids, id sum 2850 |
| Write to Kafka (sink) | FAIL, same as the other brokers: not offered (not retested; it is Spark's behavior) |

What the run showed about the setup:
- **Memory.** AutoMQ's default heap setting (`-Xmx4g` plus 1 GB direct memory) was killed (`OOMKilled`, exit 137) in a 2 GiB Docker VM, and so was a 768 MB heap, after about four minutes, because Java uses memory beyond the heap. It was stable after the Colima VM was raised to 8 GB. Plan for roughly 6 GB or more.
- **Access denied was the wrong key, not a Garage limit.** The first start stopped with `S3Exception: Forbidden (403)` from the bucket readiness check. Garage's reply was `No such key`: the access key in the broker's settings belonged to a different store, so Garage had never heard of it. The broker needs a key that exists on the store and has read, write and delete on both buckets. A listing with the same key (`aws s3 ls`) is the quick check.
- **The bundled MinIO variant was not needed** and was not run.
- **Compose files.** The script path `/opt/automq/kafka/bin` is confirmed. The heap is set with `AUTOMQ_HEAP_OPTS`.

### Why a SQL write to Kafka fails (11 December 2026)

Three variants of `CREATE TABLE ... USING kafka ... AS SELECT` were run against Zetaris 2.4.3.1, each with the topic's high watermark checked afterward (always 0, nothing written, no catalog entry left behind). Each failed at a different Spark check, in order:

1. **With `topic` only:** `One of the following options must be specified for Kafka source: subscribe, subscribepattern, assign`. Raised from `KafkaSourceProvider.createRelation` (the reader) via `FindDataSourceTable`. CTAS creates the table, then resolves it as a source.
2. **With `subscribe` added:** `The user-specified schema doesn't match the actual schema`. User-specified `key STRING, value STRING`; actual (fixed for the Kafka source) `key BINARY, value BINARY, topic STRING, partition INT, offset BIGINT, timestamp TIMESTAMP, timestampType INT`.
3. **With the SELECT matching that schema exactly (binary key and value plus the five other columns):** `[UNSUPPORTED_INSERT.NOT_ALLOWED] Can't insert into the target`, from `PreWriteCheck`. The target is a `KafkaRelation`, a read-only relation, so Spark refuses the insert before any write.

**Conclusion.** This is Spark's own behavior, not a Zetaris stub: through SQL a Kafka table resolves as a read-only relation, so neither CTAS nor `INSERT INTO` can reach the writer. Spark's Kafka writer is reachable only through the DataFrame writer (`CreatableRelationProvider`), which Zetaris does not expose. Together with `OUTPUT_FORMAT KAFKA` being a stub, `sink` stays FAIL. A sink would need Zetaris to implement the `KAFKA` output format.

### Order of the brokers

Run the same steps against each broker, one at a time, and keep the results side by side:

1. **Redpanda**, the broker partners ask about.
2. **Nisshi** ([nisshi.io](https://nisshi.io)). One Rust binary, Apache-2.0. Storage engines: memory, SQLite, PostgreSQL and S3. The docs rate PostgreSQL as production-ready, SQLite and memory as development-only, and S3 as experimental. No transactions on any engine, though the idempotent producer works. No HTTP produce endpoint; it has its own `nisshi cat produce` command. Its S3 engine is a chance to reuse the stores already tested. The docs name no release or image tag, only `latest`.
3. **AutoMQ**. Apache-2.0 fork of Kafka that keeps data on S3 and needs it even for one node (the compose bundles MinIO). The open source edition has no enterprise features and a produce latency the docs put at 600 ms or more. Needs about 4 GB. Its docs show no single stable tag (1.5.5 in the quick start, 1.7.3 in the cluster guide, 1.7.6-rc0 as the latest release).

Apache Kafka itself should be added as the baseline once the three above have run, because it defines what "compatible" means.

## Build: `systems/streaming/` (approved 11 December 2026)

The three brokers behaved the same through one protocol path, which is what a kit needs. It is built like `systems/object_stores/`, and no larger than that kit needs to be.

**Layout**

| Path | What it holds |
|---|---|
| `settings.json`, `.env.example`, `requirements.txt` | One source of truth for the settings; the example env file and the README table are generated from it. Needs `kafka-python` only; the rest uses the standard library. |
| `evidence/compose/` | One Docker Compose file per broker so a tester can reproduce the setup (under `evidence/` because they name products): `redpanda.yml`, `nisshi.yml`, `automq-minio.yml` (bundled MinIO, not run by the kit), `automq-s3.yml` (an S3 store you already run), `kafka.yml` (Apache Kafka, KRaft, an untested baseline, marked so). The files name no secret; the S3 keys come from `.env.local`. Each file's header says what it needs and what was verified. |
| `scripts/probe_kafka.py` | Asks the broker which Kafka APIs and versions it speaks (raw ApiVersions request), standard library only. |
| `scripts/feed.py` | Fetches the REST feed once, follows its paging, and saves a snapshot fixture; replays it offline; a synthetic generator as the fallback. Messages are IoT-shaped with a sequence `id`. |
| `scripts/produce.py` | Replays the fixture to a topic with `kafka-python` and records count, first and last id, and id sum. |
| `scripts/stream.py` | Prints or runs the Zetaris `REGISTER STREAMING ...` statements, with a unique stream name per run (checkpoints outlive `DROP`), and the matching teardown including the checkpoint folder. Dry run by default. |
| `scripts/report.py` | Runs the chain and writes a PASS, FAIL, SKIP or INFO report (JSON and Markdown), with a `claims` block. |
| `scripts/evidence.py` | `record` and `issue`, the same route as the object store kit into `connectors/` and the HubSpot CSV. |
| `scripts/serve_viewer.py`, `viewer/index.html.tmpl` | A small local web server and page that shows a tester that their run worked (see below). |
| `scripts/check_viewer.py`, `tests/` | Offline checks: no broker, no Zetaris, no network. |

Shared helpers (`leaks.py`, `quiet.py`, `render.py`) are imported from `systems/object_stores/scripts/` and not copied (only `leaks.py` is used). A partner package builder, `scripts/package.py` (a folder and a reproducible ZIP, with the same leak check, a `HOWTO.md` and an optional single Compose file), was added after the first cut.

**Claims.** `source` PASS or FAIL from the counted chain. `sink` is FAIL ("not offered"), with a permanent INFO probe of `OUTPUT_FORMAT KAFKA` so the day Zetaris switches it on shows up in a report.

**Checks.** Broker reachable (from the host and from the Zetaris driver); API versions recorded; Zetaris registration; the first batch arrives with count, distinct ids and id sum equal; a second batch arrives while the query runs; the Parquet output is read back through Zetaris; the sink probe (INFO); cleanup removes the query, the source, the checkpoint, the topic and the output.

**The viewer.** The object store viewer shows a USL, the proof and a live SQL tab. The streaming one has the same security model (127.0.0.1 only, keys stay on the server, read-only SQL, a custom request header, a Content-Security-Policy that loads nothing from another site) and three tabs:
1. **Run**: the chain as boxes (feed, topic, Zetaris stream, Parquet, read-back) with the row count, distinct ids and id sum at each hop, a green check or a red cross, and the claims (source PASS, sink not offered). It reads the newest report from `reports/`, so a tester sees their own run without a file picker.
2. **Live**: read-only SQL against the stream's output table, with a button that counts rows, so the tester can watch the count grow while they produce more messages.
3. **Recipe**: the commands for this run, with the broker named only by the settings.

**SQL guide changes (to be made with the build).**
- `docs/guides/zetaris-lightning-sql-commands.md` section 7: correct the example (the source exposes only `timestamp` and `json_body`; the query shape is `SELECT timestamp, json_body.* FROM <source>`); say that the output formats are PARQUET, ORC, CSV and JDBC, and that `KAFKA` and `MEMORY` are in the product's enum but rejected; note the consumer-only limit.
- `docs/guides/zetaris-lightning-sql-companion.md`: a new section, 12, "Streaming from Kafka-compatible brokers", holding only what was verified: the query shape; `kafka.topic` becomes Spark's `subscribe`; PLAINTEXT worked, SASL not tried; the topic must exist at registration; register before producing; the query dies after about two minutes without the broker and `SHOW` does not say so; manual recovery resumes with no loss; checkpoints survive `DROP` and are keyed by name, so use a unique name; the four ways a write to Kafka fails and why; brokers tested and their API counts. Its table of contents entry and "Related documents" row are added.

**Issue for engineering.** A Jira-ready write-up (the Kafka sink, the silent query death, the checkpoint behavior, the documentation bug, and the option questions) is kept outside the repository in `tmp/`, not committed.

**Feed.** Singapore NEA air temperature (chosen above); TfL BikePoint is the second source later.

**Not in the first cut:** TLS and SASL variants, Avro, schema registries, managed services, transactions, and Zetaris pipelines as a destination. Add them only when a real run needs them.

### The test chain (design, 10 December 2026)

Zetaris cannot write to Kafka, so the harness puts the data on the topic and Zetaris reads it out.

1. **REST to topic (harness).** Fetch a public REST feed once, keep the snapshot, and replay it as IoT-shaped JSON: `id` (sequence), `device_id`, `ts`, `metric`, `value`. A snapshot makes counts reproducible; a live feed drifts and rate-limits. Candidate: the Singapore real-time PM2.5 readings already in `open_data/`. Fallback: a synthetic generator.
2. **Topic to Zetaris.** Register the streaming source and start the continuous query **before** producing, since the reader may start from the latest offset. Then produce a second batch to show it keeps up.
3. **Zetaris to an object store.** `STREAM_OUTPUT=s3` writes the Parquet to an `s3a://` path on an S3-compatible store (Garage, bucket `zetaris-test`, in the live runs), with the store's credentials in the stream's `OUTPUT_OPTIONS` (`fs.s3a.*`, or Zetaris's own names with `STREAM_S3_OPTIONS=zetaris`). The report lists the files in the store and reads them back through Zetaris (a filestore table), and cleanup deletes only this run's folder. A local folder inside the driver container (`STREAM_OUTPUT=local`, the default) was the only output path verified before; **the first live run (Nisshi, Garage) showed it does not work on 2.4.3.1**: `fs.s3a.*` options never reach Spark's `_spark_metadata` log (`No AWS credentials in the Hadoop configuration`), and the `aws*` options apply the credentials but ignore the endpoint, so the request goes to Amazon S3 (a 403, and no connection attempt to a fake endpoint, 11 December 2026). This is a Zetaris finding, written up for Jira; until engineering answers, the complete unencrypted path runs with `STREAM_OUTPUT=local`, and the S3 checks stay in the kit to show the day it is fixed.
4. **Back out through Zetaris.** Register the Parquet folder as a filestore table (as `read_materialized.py` does) and compare.

At every hop three numbers must match: row count, distinct ids and id sum. Also recorded: broker version and license text with its date, the Kafka API versions the broker accepts, the Kafka client Zetaris uses (3.9.2), and time from produce to first row (INFO).

**Feed decision (11 December 2026): Singapore NEA air temperature** (`https://api-open.data.gov.sg/v2/real-time/api/air-temperature`).
- Anonymous requests worked. `?date=YYYY-MM-DD` returns a fixed past day, so the test can pin a date and get the same data every time. Without it, the call returns only the latest reading.
- 18 stations, one reading per station per minute: a full day is about 26,000 messages. A day comes in pages of 25 timestamps with a `paginationToken` (about 58 pages), so the loader follows the token and saves a fixture file once.
- Licence: Singapore Open Data Licence v1.0, the same as the repo's verified PM2.5 source. No key and no attribution string.
- The URL differs from the one in the older `04_singapore_pm25_create.sql`; check which the repo uses before reusing it.
- Message shape: `{"id": <sequence>, "device_id": "S109", "ts": "2026-12-09T10:00:00+08:00", "metric": "air_temperature", "value": 27.4}`. The harness assigns `id`.

Alternatives checked, same day, all answered without a key: TfL BikePoint (795 docking stations, state snapshot that changes only when bikes move, OGL attribution required) is the **second source**, for later. USGS earthquakes (stable event ids, sparse) is a possible unique-id check. UK Environment Agency flood monitoring and US NWS observations are fallbacks. Open-Meteo is non-commercial only; NASA NeoWs and DONKI are not stream-shaped.

**Claims.** `source` PASS or FAIL from the chain. `sink` is FAIL ("not offered") and stays in the report as a permanent INFO probe of `OUTPUT_FORMAT KAFKA`, so the day Zetaris switches it on shows up.

**Producer decision (agreed 10 December 2026): use a real Kafka client.** Redpanda's HTTP Proxy let the experiment skip one, but Nisshi and AutoMQ have no proxy, and a kit has to work for every broker. The kit uses `kafka-python` (3.0.13 on PyPI) in its own `.venv`, as the object store kit does for `boto3` and `pyarrow`. The experiment folder already has it (`produce.py --mode client`).

**Cleanup is longer than for objects:** stop the continuous query, drop the source, delete the topic, then delete the output objects.

**Left out of the first cut:** TLS and SASL, Avro and schema registries, transactions, and Zetaris pipelines as a destination.

We build `systems/streaming/` after the Nisshi and AutoMQ runs, because they show how much the kit must flex between brokers.

## Finish: commit, PR, then three issues

The work ends in this order, each step on the user's go-ahead:

1. Commit and push `systems/streaming-redpanda`, and open the PR.
2. Add base connector rows for the three tested brokers (Redpanda, Nisshi, AutoMQ), so evidence can name them.
3. Run each broker through the packaged kit (the Nisshi settings are prepared in the repository's `tmp/streaming/`) and create **three issues, one per broker**: Redpanda, Nisshi and AutoMQ. Each issue covers the **complete unencrypted path** for that broker: the packaged kit's live run with the Parquet written to, and read back from, the object store; the report and claims (source PASS, sink not offered); the viewer check; and the Compose file reproducing the setup. An issue is filed with `evidence.py issue ... --submit` only after that broker passes a live run of the packaged kit; the earlier hand-run experiments used the same checks but other scripts and do not replace it. A tester closes the issue when the unencrypted path is verified.

## The encrypted path (later, decided 11 December 2026)

Not part of the three issues, and not built now. It will cover **both** the Kafka brokers and the object stores, so one piece of work answers "does this run encrypted, end to end":

- **Brokers:** TLS and SASL (`security.protocol` set to `SSL`, `SASL_PLAINTEXT` or `SASL_SSL`), which have never been run. The kit must add the settings and a probe that reports what the broker offers.
- **Object stores:** TLS to the store (Zetaris reaches an `https://` endpoint with a certificate it must trust), for the object store kit and for the streaming output on `s3a://`.
- **Setup tooling.** A tester cannot be expected to configure TLS on each store by hand. The stores need instructions or tooling, as the Garage installer already does for a plain-text install, so a store can be stood up with a certificate Zetaris trusts. This is extra work: a generated test CA and server certificate, the store's TLS configuration, and importing the CA into the Zetaris containers' trust store (the part most likely to fail). It is a separate task from the kit.
- **The connector CSV.** Every record so far, and every one the three issues produce, tested plain text. The web team's CSV must not let a PASS read as "works encrypted". Decide before the next CSV is sent: either a third claim for transport (for example `tls`, PASS, FAIL or UNTESTED, shown in the row), or a fixed phrase in the notes column ("tested without TLS"). The first is cleaner but changes `scripts/connectors.py` and the evidence schema, so it is a decision for that work, not for this PR.

Until the encrypted path passes, any statement of support for a broker or store is "unencrypted only".

## Still untested after the three issues

Avro and the Apache Kafka baseline (`kafka.yml`). They are listed in section 12.4 of the SQL companion, with TLS and SASL.

## What this does not decide

- Whether to test Apache Kafka and a second open source system (Nisshi, AutoMQ) after Redpanda. Probably yes, with the same kit, to give the list a baseline.
- Whether a Zetaris Kafka sink is on the roadmap. Ask the product team.
- The recipes that depend on streaming (NASA DONKI, TfL, LTA replays) stay deferred until the experiment passes.

## Sources

Redpanda license text and quickstart (redpanda.com and docs.redpanda.com, read 10 December 2026); the repositories for Apache Kafka, AutoMQ, Nisshi, Inkless, Pulsar and KoP on GitHub; the Zetaris kbase article "Apache Kafka"; the AutoMQ comparison pages (for the AutoMQ license history and the proprietary list).
