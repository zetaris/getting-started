# Systems

Where Zetaris is run on, or against, a specific class of system, with the
documents, scripts and tests for it. Each system has its own folder.

**Vendor neutral code, named evidence.** The scripts, documents, templates and
defaults in a system folder name no vendor or product, so one kit works for any
system of its class. Vendor and partner names are supplied when a run or a package
is made (for example `S3_STORE_VENDOR` and `S3_STORE_PRODUCT`). The result of a
run is the one place a tested system is named: each `evidence/` folder holds one
record per run (system, version, what passed), and that is what the connector list
is built from. Evidence never holds keys, endpoints, bucket names or hostnames.

| Folder | What it covers |
|---|---|
| [`object_stores/`](object_stores/README.md) | Materializing a USL to an S3-compatible object store, and proving the result from the source API to the Parquet file. Includes a step-by-step test, the scripts, and a packager for handing the test to a partner. |
| [`streaming/`](streaming/README.md) | Reading a topic on any Kafka-compatible broker as a streaming source, and proving the count at every hop from the feed to the Parquet output. Includes the scripts, a viewer, and (under `evidence/`) the Compose files of the brokers tested. Zetaris cannot write to Kafka on 2.4.3.1; the kit records that. |

Shared helpers stay where they are: `scripts/` (SQL runner, onboarding, preflight)
and `open_data/` (the sources and the USL the tests use).
