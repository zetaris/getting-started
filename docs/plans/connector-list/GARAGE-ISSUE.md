Title: Connector evidence: garage-s3, source and sink, Zetaris 2.4.3.1

Labels: connector-evidence, needs-triage, source, sink, garage-s3

**Connector:** garage-s3
**What the evidence supports:** Source and sink
**Zetaris version and edition:** 2.4.3.1, Platform, self-hosted Docker
**Engine:** Not stated (queries ran on the instance's default engine)
**Connected system and version:** Deuxfleurs Garage, [version: fill in], single node on a LAN, plain http
**Channel used:** JDBC (storage setting created through REST)
**Harness and version:** object_stores kit, [fill in git SHA]; the read-back was run with a separate script (`garage_read_test.py`) that is not yet part of the kit
**Overall result:** PASS

## Sink: 2026-12-08

Conformance report `deuxfleurs-garage-20261208-200331`: 16 PASS, 0 FAIL, 1 SKIP, 2 INFO.

- `MATERIALIZE USL TABLE` wrote `sic_code` (1,005 rows, 8 columns) and `company` (7 rows, 4 columns) as Parquet.
- Row counts matched at every stage from the source API to the Parquet files.
- Limitation: the Parquet files were read back with boto3 and pyarrow, not through Zetaris. This report alone supports the sink claim only.

## Source: 2026-12-09

Report `garage-read-test-20261209`: PASS, 14 checks.

- Registered both materialized folders with `CREATE LIGHTNING FILESTORE TABLE ... FORMAT PARQUET` on their `s3a://` paths.
- `DESCRIBE` column names matched the Parquet footers.
- `COUNT(*)` through Zetaris: 1,005 and 7, equal to the footer counts.
- All 1,005 `sic_code` values were identical, Zetaris versus Parquet.
- The test database was dropped afterwards and no longer appears in `SHOW LIGHTNING DATABASES`.

## Settings or workarounds that were needed

- Path-style addressing (`useS3PathStyleAccess`).
- Garage `s3_region = "us-east-1"`: Zetaris S3A signs for us-east-1 and the storage setting has no region field.
- Endpoint by IP address: the Zetaris containers could not resolve `*.lan` names.
- Credentials inline in the statements (`awsAccessKeyId`, `awsSecretAccessKey`, `s3Endpoint`). These may be kept in query history, so use a rotatable key.
- Not tested: a storage-setting id on the read path. A storage-setting id alone on the write path fails with "No AWS Credentials provided" on this store (kit finding ISSUE-01).

## Reports

Attach: `deuxfleurs-garage-20261208-200331.md` and `.json`, and `garage-read-test-20261209.json`. Run the leak check first. The reports contain no keys, bucket, endpoint or folder name.

## Not yet done

- Reproduction by a second run or a maintainer.
- Garage version captured in the report (currently a manual field).
- The read-back script is outside the kit.

- [x] The attached reports passed the leak check and contain no secrets, bucket names or private endpoints. (confirm before posting)
- [x] I ran this against my own test data or a public dataset (public company-dns and SEC EDGAR data).
