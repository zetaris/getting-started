# Keeping the connector list current: three pools, one merge

Draft, 2026-12-09. Nothing here is in the repo yet.

## The pools

| Pool | Where | Holds | Written by |
|---|---|---|---|
| **Curated** | `connectors/base.json` | Facts from kbase, Lightning OSS and vendor docs: category, protocol, versions, vendor URLs, notes. No test outcomes. | A person, reviewed |
| **Data sets** | `open_data/manifest.json` (exists) | Which public sources and files were registered and verified, with status `verified`, `known_to_fail` or `deprecated` | The onboarding scripts' authors |
| **Systems** | `systems/<class>/evidence/*.json` | What a tested system proved: source, sink, both, with versions, workarounds, triage state, issue link | The test kits, then triage |

`tools/connectors.py` (proposed home: `scripts/connectors.py`) reads all three and writes the HubSpot CSV and a report. Neither evidence pool is edited by the merge, and the curated pool never holds a test outcome, so a re-run gives the same CSV.

## How a row is built

- **Curated fields** come from `base.json`.
- **Data set evidence:** a base row lists the manifest ids that prove it (`"open_data": ["pudl", "gbif"]`). The tool adds a link to each create script and a count of verified and known-to-fail sources. It errors on an id that is not in the manifest.
- **System evidence:** the tool derives `direction` from the `PASS` claims in the records for that connector. It writes `Source and Sink (verified, <date>)` when every claim is from a record with `triage: verified`, and `(tested, awaiting triage, <date>)` otherwise. An untested direction is named (`; sink not tested`). It appends the Zetaris version, the system and its version, and the workarounds, and links the evidence issue.
- **Precedence:** test evidence sets direction. Documentation never sets it above what was tested, and a doc-only claim keeps the wording "documented; write not evidenced".

## Evidence record (the contract every kit produces)

See `systems/object_stores/evidence/garage-s3-20261209.json`. Required: `connector` (slug in base), `system` (vendor, product, version), `zetaris` (version, edition, engine), `tested`, `channel`, `claims` (`source`, `sink`: `PASS`, `FAIL` or `UNTESTED`), `result`, `triage` (`needs-triage`, `verified`, `failed`), `reports`. Optional: `issue`, `workarounds`, `summary`, and `origin` (`harness`, `hackathon`, `customer`; not yet read by the tool, proposed so a hackathon entry is never confused with a harness run).

A kit's report JSON already carries most of this (`store`, `environment`, `result`, `checks`). Each kit should end by writing its evidence record, so people do not hand-write one. That is the "claims" block already proposed in `HARNESS-CHANGES.md`.

## What the tool checks

Errors: duplicate or missing fields, a status outside `Supported`/`Roadmap`, an evidence record naming a connector that is not in base, a claim that is `PASS` while the run result is `FAIL`, `verified` without an issue link, a missing Zetaris version, and the leak patterns (private IP ranges, `*.lan` hostnames, access-key shapes, long hex strings).
Warnings: a direction resting on an untriaged record, a missing system version, a row mentioning Sink with neither documentation nor a test record (skipped for Roadmap rows), a manifest source no row uses, and a `*_create.sql` not in the manifest.
Optional: `--links` fetches every URL (403 reported as probable bot blocking), `--kbase DIR` compares cited slugs with the help-app corpus.

Not built yet: the Lightning OSS diff (`supported_datasource.md` against tested versions), flagging kbase articles that changed (needs the corpus `sha256` stored with each citation), titles of uncited kbase articles that look like connectors, and the schedule.

## Run on today's data

Merged output: 85 rows, 0 errors, 4 warnings (`merge-report.md`):
- Garage's direction rests on an untriaged record.
- The Garage record has no system version.
- **Two real gaps in the repo:** `10_demo_bank_create.sql` (parquet_csv) and `03_demo_bank_usl_create.sql` (usl) are not in `open_data/manifest.json`.
- 120 kbase articles are not cited (informational).

## Upcoming systems

| System | Pool entry | Scaffolding |
|---|---|---|
| **RustFS** (object store) | A second record under `systems/object_stores/evidence/` | None: the existing kit runs unchanged. Its report becomes the record. Check addressing style and region first, as Garage needed. |
| **Redpanda** (Kafka-compatible) | New class `systems/streaming/` | A new kit. Kbase documents Zetaris only as a Kafka **consumer** (SASL/PLAIN on 9092 in the example), so the likely claims are `source` PASS and `sink` UNTESTED. The kit needs a producer to put known messages on a topic, a streaming source registration, a row-count comparison against what was produced, and cleanup of topic and source. Compatibility is the question, so record the Kafka client and protocol version Zetaris used, not only Redpanda's. |
| **Supabase** (Postgres variant) | New class, for example `systems/databases/` | A kit with a Postgres schema seeded with known rows, a `CREATE DATASOURCE` with the Postgres JDBC driver, and counts and values compared through Zetaris. Supabase-specific things to test and record: TLS requirement, direct versus pooled connection strings, and any schema or role restrictions. Reuse this for other Postgres variants. |

For the Supabase hackathon entries, each should become a record with `origin: hackathon` and `needs-triage`, so it adds a lead and a claim but not a verified row until a harness run reproduces it.

## Open questions

1. **Vendor neutrality.** `systems/README.md` says nothing there names a vendor, with names supplied when a package is built. Evidence records name the tested system. Either amend that sentence (code and docs stay neutral; evidence records name systems), or keep records outside `systems/` or ignored by the packager. This needs a decision before the first record is committed.
2. **Where evidence records live when the kit is packaged for a partner.** A record from a partner's run needs to come back as an attachment on the issue, then be committed by a maintainer.
3. **Who runs the merge.** A monthly scheduled run that opens one summary issue, and a manual run before each HubSpot import. HubSpot import stays a human step.
4. **IDs.** Base keeps `hs_id`, `hs_created_at` and `hs_updated_at` from the export so a re-import updates rows rather than duplicating them; new rows have none until HubSpot assigns them.
