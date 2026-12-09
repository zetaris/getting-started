# Connector list review, 2026-12-08

Input: `connectors-2026-12-08.csv` (69 rows). Output: `connectors-2026-12-08-reviewed.csv` (85 rows, same columns and quoting, so it can be re-imported). `review.py` reproduces the output from the input.

Sources checked:

- **Kbase:** the help-app's local corpus (172 articles, retrieved 2026-11-10), plus a live HTTP check of every link.
- **Lightning OSS:** `zetaris/lightning-catalog` master, `doc/doc/*.md`.
- **This repo:** `open_data/`, `scripts/`, and the Garage test package in `tmp/`.

## What held up

- Every Lightning OSS doc link exists, and the tested driver versions match `supported_datasource.md` exactly.
- 64 of 65 kbase links resolve.
- These specific claims were confirmed in the source text:
  - Zetaris JDBC 2.1.0.10 (Zeppelin, Dataiku)
  - ODBC 1.1.0, Windows only
  - MinIO `useS3PathStyleAccess`
  - Kafka consumer-only
  - Elasticsearch `EsDriver` / `jdbc:es://`
  - The Teradata article's Snowflake copy-paste defect (7 mentions)
  - The OSS API server on port 8080

## Corrections made

| Row | Change | Evidence |
|---|---|---|
| hitachi-advanced-database-hadb | Removed "no public Zetaris documentation". Edition set to Zetaris Platform. Direction set to source only, because write-back is not documented. Removed the personal-name evidence item. | kbase `how-to-connect-to-hadb` (HADB is a type in the database wizard) |
| hitachi-content-platform-hcp | Direction set to Source and Sink. Vendor URL replaced (the old one returns 404). | kbase `hcp` documents a Data Lake Warehouse (Iceberg) connection on HCP |
| garage-s3 | Direction set to *sink verified; Zetaris read not tested*. Edition set to Zetaris Platform. Added the settings it needs. Evidence cleared. | 2026-12-08 conformance report: 16 PASS, MATERIALIZE USL TABLE to Parquet. The Parquet files were read back with pyarrow, not through Zetaris. |
| postgresql, mysql, mariadb | Edition now includes Zetaris Platform. Removed "not separately listed in kbase". | kbase `connect` (updated 2026-10-28) names all three; PostgreSQL is its worked example |
| microsoft-excel | Added a note: the current kbase overview leaves Excel out of its file formats. Status is unchanged. | kbase `connect` compared with the older `azure-blob` article |
| apache-airflow | Removed a dead link (404). Added the GitHub + Airflow article. | Live check |
| generic-rest-api | Clarified that this row is northbound only. Added the repo's REST clients. | `scripts/zetaris_api.py`, `.ts` |
| python-…, node-js-typescript-… | Replaced "inference only" with repo evidence: Python REST + JayDeBeApi, and Deno/TypeScript REST clients. | `scripts/zetaris_sql.py`, `scripts/zetaris_api.ts`, `examples/help-app/core/zetaris.ts` |
| amazon-s3, csv, parquet | Added the repo's seven live-verified public S3 datasets as evidence. | `open_data/parquet_csv/` |
| 20 rows | Cleared `logo_url`: these Simple Icons slugs return 404 because the brands were removed from Simple Icons. | Live check |

## Rows added (16)

**Public REST APIs (11), all verified live in `open_data/rest_apis/`:**

- SEC EDGAR
- company_dns (US SIC, EU NACE, Japan)
- PokeAPI
- Open Food Facts
- Singapore data.gov.sg
- NASA NeoWs
- Eurostat
- Statistics Canada WDS
- ABS Data API
- CDC PLACES (Socrata)
- Census TIGERweb (ArcGIS REST)

Each new row links to its create script and to `rest-api-sources.md`. The deprecated `company_dns` V3 script and the known-to-fail NASA DONKI script are not listed separately. DONKI is mentioned in the NASA row's notes.

**Other additions (5):**

- **rest-api-endpoints-generic:** the southbound REST mechanism (`CREATE LIGHTNING REST TABLE`, or File Source & API > API in the GUI). The list had no row for Zetaris reading from an API.
- **google-cloud-storage:** a File Source provider in the kbase overview. Release 2.3.2.0 added read and write.
- **databricks-unity-catalog:** its own Register Data Source type in the kbase overview.
- **google-secret-manager:** release 2.3.2.0.
- **azure-analysis-services:** a notebook pattern only, labeled as such.

## Open items for you to decide

1. **PrestoDB in `initiator`.** Kbase confirms that Presto compute engines exist (`how-to-create-spark-and-presto-engines`). Every "Spark + PrestoDB" row, however, relies on PrestoDB's own connector docs (0.290+). Nothing in Zetaris material says which Presto version ships or which Presto connectors are enabled. I left these rows unchanged.
2. **Garage evidence is not public.** The kit and report sit in gitignored `tmp/`. Publishing them in the repo would give the row a link.
3. **Excel:** is it still offered in the current GUI?
4. **Greenplum:** `greenplum.org` does not respond. The project went closed source in 2024. I left the URL as it was.
5. **Not added, mentioned for completeness:**
   - Azure IoT / Event Hubs: the kbase guide routes through a Kafka VM, so the Kafka row covers it.
   - Debezium CDC: the article routes through Kafka.
6. **Doc defects outside this list:**
   - The OSS `release-notes.md` dates ver 0.2 "January 9, 2024", before ver 0.1 (April 22, 2024).
   - This repo cites `https://pokeapi.co/docs/v2`, which returned 404 to a scripted check. The new row uses `https://pokeapi.co/`.

Some vendor pages returned 403 to the link checker: Microsoft, SAP, Snowflake, Splunk, Tableau, Vertica, MySQL, ISO, Experian, SEC and prestodb.io. This is bot blocking, not a dead link. The SEC page returns 200 when the request sends a declared User-Agent.
