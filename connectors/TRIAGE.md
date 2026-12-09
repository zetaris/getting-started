# Triage for `connector-evidence` issues

Maintainer checklist. Paste it into the issue as a comment, tick each item, then set the label.

- [ ] Reports attached, and required checks are present with no SKIP
- [ ] No secret values, bucket names or private endpoints in the reports or the issue text
- [ ] Zetaris version, engine, connected-system version and channel are filled in
- [ ] The claim matches the checks: **source** needs the read-back group to PASS; **sink** needs the write group to PASS
- [ ] Reproduced: a maintainer on their own instance, or the same reporter on a second day (link the second report)
- [ ] Workarounds are listed, and each is written into the connector row's notes

Outcome (one label): `verified`, `failed`, or `needs-info`. Also keep `source` / `sink` and the connector label.

On `verified`: update the row's direction, versions and notes, add this issue to `evidence_html`, close the issue.
On `failed`: leave the row's direction at what is proven, link the issue in the row's notes. If the cause looks like Zetaris, add a `known_to_fail/ISSUE-NN-<name>.md` write-up in the repo's format.

Labels to create once: `connector-evidence`, `needs-triage`, `verified`, `failed`, `needs-info`, `source`, `sink`.
