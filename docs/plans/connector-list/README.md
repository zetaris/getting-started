# Connector list: review, evidence pools and merge tool

Status: 2026-12-09. The tooling is in the repository (see "Where things went"). This folder keeps the review, the design notes and the scripts that produced the first reviewed list.

## Where things went

| Was here | Now |
|---|---|
| `tools/connectors.py` | `scripts/connectors.py` (`python3 scripts/connectors.py build`) |
| `connectors/base.json`, `TRIAGE.md` | `connectors/` (see `connectors/README.md`) |
| `.github/ISSUE_TEMPLATE/connector-evidence.yml` | the same path at the repository root |
| the Garage example evidence record | `systems/object_stores/evidence/garage-s3-20261209.json`, from the harness's own run, with its report under `evidence/runs/` |
| read-back test, `claims` block, versions, issue text (`HARNESS-CHANGES.md`) | built into the object-store kit: `read_materialized.py`, `report.py`, `evidence.py` |
| `GARAGE-ISSUE.md` | posted from the kit's report as [zetaris/getting-started#47](https://github.com/zetaris/getting-started/issues/47) |

## What stays here

| File | What it is |
|---|---|
| `REVIEW.md` | Review of the 2026-12-08 connectors CSV: what held up, what changed, open items |
| `connectors-2026-12-08-reviewed.csv` | The reviewed list (85 rows, same columns as the HubSpot export) |
| `review.py`, `tools/csv_to_base.py` | The scripts that produced the reviewed CSV and the curated pool from the original export |
| `DESIGN.md` | Three evidence pools (curated, `open_data/`, `systems/`) merged by one tool; open questions |
| `HARNESS-CHANGES.md` | The proposed kit changes; all are implemented except testing a storage-setting id on the read path |
| `garage_read_test.py`, `evidence-reports/` | The hand-run read-back test and the first reports (2026-12-08 and 2026-12-09). Superseded by the kit's `read_materialized.py` and the report under `systems/object_stores/evidence/runs/` |

Open decisions are listed at the end of `DESIGN.md`. The vendor-neutral rule is in `systems/README.md`.
