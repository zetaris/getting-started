> Status 2026-12-09: implemented in the object-store kit (`read_materialized.py`, `report.py`, `evidence.py`), except testing a storage-setting id on the read path. Kept as the record of why.

# Garage test harness: read the materialized tables back through Zetaris, and collect the evidence

Date: 2026-12-09. Applies to `tmp/zetaris-garage-object-store-test/systems/object_stores/`.

## Why

The 2026-12-08 conformance report (16 PASS) proves Zetaris **writes** Parquet to the store. Its read-back checks use `boto3` and `pyarrow` directly, so they do not show Zetaris can **read** from the store. Support for a connector row marked Source and Sink needs both.

## Result of the manual run (2026-12-09)

`garage_read_test.py` in this folder (not yet part of the harness). Result: **PASS**, 14 checks, report in `garage-read-test-20261209.json`.

- Registered `sic_code` and `company` with `CREATE LIGHTNING FILESTORE TABLE ... FORMAT PARQUET` on the materialized `s3a://` paths.
- `DESCRIBE` column names matched the Parquet footers (8 and 4 columns).
- `COUNT(*)` through Zetaris: 1,005 and 7, equal to the footers.
- All 1,005 `sic_code` values were identical, Zetaris versus Parquet.
- Cleanup: the test database and tables were dropped; `SHOW LIGHTNING DATABASES` no longer lists them.

What it needed: the same settings as the write path (path-style, `us-east-1`, an endpoint the containers can resolve) with `awsAccessKeyId`, `awsSecretAccessKey`, `s3Endpoint` and `useS3PathStyleAccess` passed inline in the statement. A storage-setting id on the read path was not tested.

## Changes to the harness

1. **New script `read_materialized.py`**, based on `garage_read_test.py`.
   - Reads the S3 settings through `s3_settings.py` and the channel through `zetaris_sql`, as the other scripts do.
   - Takes the table list from the same constants `report.py` uses (`sic_code`, `company`).
   - Options: `--channel jdbc|rest`, `--keep` (skip cleanup), `--dry-run` (print the statements with credentials masked, as `materialize_usl_table.py` does).
   - Uses a database name with a random suffix so two people on one instance do not collide. Drop it in a `finally` block.
2. **New group in `report.py`: "Read back through Zetaris"**, run after the `MATERIALIZE` and chain checks. Checks, each PASS/FAIL/SKIP:
   - register a filestore table on each materialized path
   - `DESCRIBE` equals the Parquet schema
   - `COUNT(*)` equals the footer count
   - key column values identical (`sic_code`, and `cik` for `company`)
   - bounded `SELECT ... LIMIT`
   - cleanup of the test database
   - **Stage 6 for `verify_chain.py`:** add "Zetaris read of Parquet" after stage 5, so the chain reads source API, view, USL, Parquet, Zetaris-over-Parquet. This closes the loop in one table.
3. **Result logic:** a failure in this group makes the report FAIL. If the write group failed, record SKIP with the reason (as the harness does today), so the result is INCOMPLETE rather than FAIL.
4. **Capture the context a triager needs** in a new `environment` block (no secrets):
   - Zetaris version and edition (ask the instance; fall back to a setting)
   - store vendor, product and version (add `S3_STORE_VERSION`, shown beside `S3_STORE_PRODUCT`)
   - addressing style, region, http or https
   - harness version (git SHA of the kit, from `SHA256SUMS`)
   - channel used (JDBC or REST)
5. **Add a `claims` block** to the JSON: `{"source": "PASS", "sink": "PASS"}`, derived from the groups above, so a script or a person can read the supported directions without parsing prose.
6. **Redaction:** keep the `leaks.py` scan over the new group's output. The new statements carry the keys inline, so assert that none of the `.env.local` values (including bucket and folder) appear in the report. The manual run scrubbed error text for the same reason.
7. **Docs:** add the group to the table in `README.md` ("The conformance report") and a HOWTO step after the materialize step. Add a finding to `issues/` (see below).

## Findings for `issues/` (for Zetaris engineering)

- Credentials sent inline in `CREATE LIGHTNING FILESTORE TABLE` and in `MATERIALIZE` may be kept in query history. Ask whether the read path can use a storage-setting id, as the manual's `MATERIALIZE` example does. Test it, then record the result either way.
- `MATERIALIZE` with only a storage-setting id fails with "No AWS Credentials provided" on this store (existing ISSUE-01). Check whether the read side has the same problem.

## How to collect the evidence

Use a GitHub issue in `zetaris/getting-started`, one per connector and version tested. An issue gives a dated, linkable record that can be triaged, reproduced and referenced from the connector list, which a file in a folder does not.

**Issue form** (`.github/ISSUE_TEMPLATE/connector-evidence.yml`), fields:

- Connector (the `hs_path` slug) and the claim: source, sink, or both.
- Zetaris version and edition (platform or OSS), and Spark or Presto engine.
- Store or system version, and how it was deployed.
- Channel (JDBC or REST) and harness version.
- The report: attach the `.md` and `.json`. They contain no keys, bucket, endpoint or folder; run the harness's leak check before attaching.
- Result: PASS, FAIL or INCOMPLETE, and the `claims` line.
- Anything that needed a workaround (for example `us-east-1`, an IP endpoint, inline credentials).

**Labels:** `connector-evidence`, then `needs-triage`, then `verified` or `failed`, plus `source`/`sink`, and the connector name.

**Triage checklist** (a maintainer ticks these in the issue):

1. The report validates: required checks present, no SKIP on a required check, no secret values.
2. The environment block names versions.
3. A second run reproduces it: ideally a maintainer on their own instance, or at minimum the same reporter on a second day.
4. The claim matches the checks: source needs the read-back group to PASS, sink needs `MATERIALIZE` to PASS.
5. Any workaround is written into the connector row's notes.

**Promotion:** when a maintainer closes the issue as `verified`, set the connector row's direction, versions and notes from it, and add the issue link to `evidence_html`. A `failed` issue links to the row's note instead, and the row's direction stays at what is proven. For a failure that points at Zetaris, reuse the repo's `known_to_fail/ISSUE-NN` write-up format.

**Rule for the list:** a direction is stated only when a closed, labeled evidence issue proves it. "Listed" or "documented" in kbase stays a different wording, as it does in the current rows ("write not evidenced").

First candidate: open one issue for Garage with the 2026-12-08 conformance report and the 2026-12-09 read-back report. The CSV's `garage-s3` row already says Source and Sink and cites no public link, so that issue is its evidence.
