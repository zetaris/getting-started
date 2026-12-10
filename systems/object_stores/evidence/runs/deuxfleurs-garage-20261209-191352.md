# Object store conformance report: Deuxfleurs Garage

- **Result:** PASS
- **Generated:** 2026-12-09T19:13:52Z
- **Scope:** full; cleanup not requested
- **Settings:** path-style addressing, region us-east-1, http endpoint, CA default
- **Counts:** 19 PASS, 0 FAIL, 1 SKIP, 2 INFO
- **Store version:** 2.6.0
- **Supports:** source PASS, sink PASS

| Status | Check | Detail |
|---|---|---|
| PASS | Reach the bucket (head_bucket and list) | 2 of 6 style and region combinations worked |
| INFO | TLS certificate trusted | the endpoint is http://, so no TLS is used and the keys travel unencrypted |
| PASS | Addressing style | path-style works |
| PASS | Region name accepted | us-east-1 accepted |
| PASS | List objects (ListObjectsV2) | listed your folder (10 objects) |
| PASS | Put, get and delete an object | an object was written, read back identical and deleted |
| PASS | Batch delete (optional) | DeleteObjects removed 3 objects in one call |
| INFO | Object lock and versioning (optional) | object lock: not reported (NotImplemented); versioning: never enabled |
| PASS | Connect to Zetaris and run SELECT 1 | connected over JDBC |
| PASS | The sic_edgar_usl USL is present | sic_code: 1,005 rows, company: 7 rows |
| PASS | Create a storage setting | HTTP 200 |
| PASS | MATERIALIZE USL TABLE sic_code | the statement returned SUCCESS |
| PASS | MATERIALIZE USL TABLE company | the statement returned SUCCESS |
| PASS | Parquet files for sic_code are readable | 1 file(s), 1,005 rows, 8 columns |
| PASS | Parquet files for company are readable | 7 file(s), 7 rows, 4 columns |
| PASS | sic_code: row counts equal, API to Parquet | every stage matched |
| PASS | company: row counts equal, API to Parquet | every stage matched |
| PASS | Read sic_code back through Zetaris | registered; 8 columns, names match the Parquet footers; COUNT(*) 1,005 vs Parquet 1,005; first column identical; LIMIT 5 ok |
| PASS | Read company back through Zetaris | registered; 4 columns, names match the Parquet footers; COUNT(*) 7 vs Parquet 7; first column identical; LIMIT 5 ok |
| PASS | Drop the read-back test database (optional) | the test tables and database were dropped |
| PASS | Remove the storage setting this run created (optional) | HTTP 200 |
| SKIP | Clear your folder in the bucket (optional) | not requested: 10 object(s), 52,699 bytes would be deleted. Run with --cleanup. |

### sic_code: row counts equal, API to Parquet

| Stage | Rows | Result |
|---|---|---|
| 1a company-dns API V3 (live) | 1,005 | PASS  reference count |
| 1b company-dns API V4 (live) | 1,005 | PASS |
| 2  Lightning REST table | 1 | INFO  holds the whole API response as one JSON row |
| 3  SchemaStore view sic_codes_table | 1,005 | PASS |
| 4  USL table sic_code | 1,005 | PASS |
| API V3 codes vs view codes |  | PASS  identical |
| view codes vs USL codes |  | PASS  identical |
| 5  Parquet  usl-test-<user>/usl_demo/sic_edgar_usl/sic_code | 1,005 | PASS |
| USL rows vs Parquet rows (8 columns) |  | PASS  identical |

### company: row counts equal, API to Parquet

| Stage | Rows | Result |
|---|---|---|
| 1  SEC EDGAR submissions API (live) | 7 | PASS  7 CIKs from 11_edgar_company_profiles_create.sql |
| 2  Lightning REST tables (7) | 7 | INFO  one JSON document each: [1, 1, 1, 1, 1, 1, 1] |
| 3  SchemaStore view all_companies_profile_table | 6 | PASS  omits 1 company with SIC not in sic_code: ['0000051143'] |
| 4  USL table company | 7 | PASS |
| API CIKs vs USL CIKs |  | PASS  identical |
| API (cik, name, sic) vs USL |  | PASS  identical |
| expected view CIKs vs view CIKs |  | PASS  identical |
| 5  Parquet  usl-test-<user>/usl_demo/sic_edgar_usl/company | 7 | PASS |
| USL rows vs Parquet rows (4 columns) |  | PASS  identical |

## Observations

- company was written as 7 Parquet files (one per source query); that is expected for a UNION ALL.

## Environment

Zetaris 2.4.3.1 (driver 2.4.3.1), channel jdbc; harness git 084ced7b624d.
Python 3.14.7 on Darwin arm64; boto3 1.44.20, pyarrow 26.0.1.

This report holds no keys, passwords, bucket name, endpoint, folder name, user agent or login name.
