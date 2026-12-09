# Connector list

The list of connectors on the Zetaris website is kept in HubSpot. This folder holds what the repository knows about it, and one command builds the CSV that goes back into HubSpot.

| File | What it is |
|---|---|
| `base.json` | The curated pool: category, protocol, versions, vendor links and notes for each connector, from kbase, the Lightning OSS docs and vendor pages. It holds no test outcomes. A person edits it, and a reviewer checks the change. |
| `TRIAGE.md` | The checklist a maintainer follows for a `connector-evidence` issue. |
| `test_connectors.py` | Tests for the merge tool. |

The other two pools are the repository's own evidence: `open_data/manifest.json` (public data sources, each `verified`, `known_to_fail` or `deprecated`) and `systems/<class>/evidence/*.json` (what a tested system proved, written by that kit's `evidence.py`). `scripts/connectors.py` reads all three. It never edits them, so a re-run gives the same CSV.

## Build the CSV

```bash
python3 scripts/connectors.py build
```

This writes `dist/connectors.csv` (gitignored) and `dist/merge-report.md`. The exit code is 0 when clean, 1 for errors and 2 for warnings only. The CSV has the same columns and quoting as the HubSpot export, and keeps `hs_id`, `hs_created_at` and `hs_updated_at` so that a re-import updates rows. A new row has none until HubSpot assigns them.

`python3 scripts/connectors.py check` runs the same checks without writing the CSV. Add `--links` to fetch every URL (a 403 is reported as probable bot blocking), or `--kbase DIR` to compare cited kbase articles with the help app's corpus.

## What decides a row's direction

- A connector's **Direction** (Source, Sink, or both) comes from test evidence, never from documentation alone.
- With an evidence record, the row reads `Source and Sink (tested, awaiting triage, <date>)`. It reads `(verified, <date>)` once a maintainer has triaged the record's issue and set `triage` to `verified`. An untested direction is named, for example `; source not tested`.
- The row also gets the Zetaris version, the system and its version, the workarounds the test needed, and a link to the evidence issue.
- With no record, the curated direction stands, and a row that mentions Sink with neither documentation nor a record gets a warning.

## What the tool checks

Errors: a row without a name, connector, category, direction or status; a duplicate `hs_path`; an evidence record for a connector that is not in `base.json`; a `PASS` claim from a run that failed; a `verified` record without an issue link; a record without a Zetaris version; and any text that looks like a private address, a `.lan` name or an access key.

Warnings: a direction that rests on an untriaged record, a manifest source that no row uses, and a `*_create.sql` script that is not in `open_data/manifest.json`.

## Reporting a tested result

Run the kit for the system (for example `systems/object_stores/`), then `evidence.py record` and `evidence.py issue`. A maintainer triages the issue with `TRIAGE.md`, copies the record into the kit's `evidence/` folder with the issue link, and rebuilds the CSV. The HubSpot import itself stays a manual step.
