# Connector list: review, evidence pools and merge tool (draft)

Status: draft, 2026-12-09. Inert: nothing here is wired into `scripts/`, `systems/` or `.github/`.

| File | What it is |
|---|---|
| `REVIEW.md` | Review of the 2026-12-08 connectors CSV: what held up, what changed, open items |
| `connectors-2026-12-08-reviewed.csv` | The reviewed list (85 rows, same columns as the HubSpot export) |
| `DESIGN.md` | Three evidence pools (curated, `open_data/`, `systems/`) merged by one tool; open questions |
| `tools/connectors.py`, `tools/csv_to_base.py`, `connectors/base.json` | The merge and check tool, the converter, and the curated pool. Try: `python3 -I tools/connectors.py build --root <repo root> --systems systems --out /tmp/c.csv` from this folder |
| `systems/object_stores/evidence/` | Example evidence record (Garage). Real records would live under `systems/<class>/evidence/` |
| `HARNESS-CHANGES.md` | Changes proposed to the object-store kit: read back through Zetaris, a `claims` block, how to collect evidence |
| `.github/ISSUE_TEMPLATE/connector-evidence.yml`, `TRIAGE.md`, `GARAGE-ISSUE.md` | Draft issue form, triage checklist, and the Garage evidence issue text |
| `garage_read_test.py`, `evidence-reports/` | The read-through test and the reports it and the 2026-12-08 conformance run produced (no keys, bucket, endpoint or folder) |
| `review.py` | Script that produced the reviewed CSV from the original export |

Open decisions are listed at the end of `DESIGN.md`. The vendor-neutral rule is already in `systems/README.md`.
