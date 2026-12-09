"""Turn a conformance report into an evidence record and a connector-evidence issue.

The report (reports/<store>-<date>.json) is what the kit proves. Two steps make it something the
connector list and the maintainers can use, so every system is tested and reported the same way:

    # 1. the evidence record: the small contract the connector-list merge tool reads
    .venv/bin/python systems/object_stores/scripts/evidence.py record reports/<report>.json --connector acme-s3

    # 2. the issue: title, labels and a body that matches .github/ISSUE_TEMPLATE/connector-evidence.yml
    .venv/bin/python systems/object_stores/scripts/evidence.py issue reports/<report>.json --connector acme-s3 --dry-run
    .venv/bin/python systems/object_stores/scripts/evidence.py issue reports/<report>.json --connector acme-s3 --submit

`issue` prints what it would post and sends nothing unless you pass --submit. Before anything is posted
the text is checked against the values in .env.local (keys, bucket, endpoint, folder, login name) and
against the shapes of private addresses; it refuses if any is found. --submit uses the GitHub CLI (`gh`).

The connector is the slug used in the connector list (for example acme-s3); it cannot be derived
from the report. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import leaks  # noqa: E402

REPO = "zetaris/getting-started"
SCHEMA_FILE = HERE.parent / "settings.json"
ISSUE_FORM = "connector-evidence"
SHAPES = [r"\b(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+(?:\.\d+)?\b", r"\b[\w-]+\.lan\b", r"AKIA[0-9A-Z]{12,}"]
CLAIM_TEXT = {("PASS", "PASS"): "Source and sink", ("PASS", "UNTESTED"): "Source (Zetaris reads from it)",
              ("UNTESTED", "PASS"): "Sink (Zetaris writes to it)"}
CHANNELS = {"jdbc": "JDBC", "rest": "REST"}


class EvidenceError(Exception):
    pass


def load_report(path: Path) -> dict:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise EvidenceError(f"cannot read {path}: {e}") from e
    if doc.get("kind") != "zetaris-object-store-report":
        raise EvidenceError(f"{path} is not an object store report")
    return doc


def workarounds(doc: dict, extra: list[str]) -> list[str]:
    """What was not the documented default, from the settings the report records, plus anything the person adds."""
    s, out = doc.get("settings", {}), []
    if s.get("addressing") == "path":
        out.append("path-style addressing")
    if s.get("region"):
        out.append(f"region name {s['region']}")
    if s.get("endpoint_scheme") == "http":
        out.append("plain http endpoint (the keys travel unencrypted)")
    if doc.get("claims", {}).get("sink") == "PASS":
        out.append("S3 credentials inline in the MATERIALIZE statement (a storage-setting id alone is refused)")
    if doc.get("claims", {}).get("source") == "PASS":
        out.append("S3 credentials inline in the filestore table statement (a storage-setting id on the read path is not tested)")
    return out + [w for w in extra if w]


def summary(doc: dict) -> str:
    by = {c["id"]: c for c in doc["checks"]}
    parts = []
    sink = [f"{t} ({by[f'parquet.{t}']['data'].get('rows', 0):,} rows)" for t in ("sic_code", "company")
            if f"parquet.{t}" in by and by[f"parquet.{t}"]["status"] == "PASS"]
    if doc["claims"]["sink"] == "PASS" and sink:
        parts.append("Sink: MATERIALIZE USL TABLE wrote " + " and ".join(sink) + " as Parquet; the files were read back directly and the row counts matched from the source API to the Parquet files.")
    read = [f"{t} ({by[f'read.{t}']['data'].get('zetaris_rows', 0):,} rows)" for t in ("sic_code", "company")
            if f"read.{t}" in by and by[f"read.{t}"]["status"] == "PASS"]
    if doc["claims"]["source"] == "PASS" and read:
        parts.append("Source: filestore tables registered on those paths and read back through Zetaris for " + " and ".join(read)
                     + "; DESCRIBE, COUNT(*) and the first column matched the Parquet footers.")
    return " ".join(parts) or "No claim is supported by this report."


def make_record(doc: dict, connector: str, *, edition: str, engine: str, extra: list[str], report_stem: str) -> dict:
    store, env = doc["store"], doc.get("environment", {})
    z = env.get("zetaris", {})
    if not store.get("vendor") or not store.get("product"):
        raise EvidenceError("the report does not name the store: set S3_STORE_VENDOR and S3_STORE_PRODUCT and run it again")
    if not z.get("version") or z["version"] in ("unknown", "not asked"):
        raise EvidenceError("the report has no Zetaris version (a store-only run, or the instance did not answer); run the full report")
    claims = doc.get("claims")
    if not claims:
        raise EvidenceError("the report has no claims block: it was made by an older kit; run it again")
    if doc["result"] == "FAIL" and "PASS" in claims.values():
        raise EvidenceError("the report failed overall but claims a PASS; fix the report before recording it")
    version = store.get("version")
    return {
        "schema_version": 1,
        "connector": connector,
        "origin": "harness",
        "system": {"vendor": store["vendor"], "product": store["product"], "version": None if version in (None, "", "not stated") else version},
        "zetaris": {"version": z["version"], "edition": edition or None, "engine": engine or None},
        "tested": doc["generated_at"][:10],
        "channel": env.get("channel") if env.get("channel") not in (None, "not used") else None,
        "harness": env.get("harness"),
        "claims": claims,
        "result": doc["result"],
        "triage": "needs-triage",
        "issue": None,
        "reports": [report_stem],
        "workarounds": workarounds(doc, extra),
        "summary": summary(doc),
    }


def issue_parts(rec: dict, report_md: str, deployment: str) -> tuple[str, list[str], str]:
    c = rec["claims"]
    which = "both" if c["source"] == "PASS" and c["sink"] == "PASS" else "source" if c["source"] == "PASS" else "sink"
    title = f"Connector evidence: {rec['connector']}, {which}, Zetaris {rec['zetaris']['version']}"
    labels = ["connector-evidence", "needs-triage", rec["connector"]] + [w for w in ("source", "sink") if which in (w, "both")]
    sysv, z = rec["system"], rec["zetaris"]
    name = sysv["vendor"] if sysv["vendor"].lower() == sysv["product"].lower() else f"{sysv['vendor']} {sysv['product']}"
    store = name + (f" {sysv['version']}" if sysv["version"] else " [version not stated]") + (f", {deployment}" if deployment else "")
    ver = z["version"] + (f", {z['edition']}" if z["edition"] else ", [edition: fill in]")
    sections = [
        ("Connector", rec["connector"]),
        ("What the evidence supports", CLAIM_TEXT.get((c["source"], c["sink"]), "Other, explained below")),
        ("Zetaris version and edition", ver),
        ("Engine", (z["engine"] or "Not stated")),
        ("Connected system and version", store),
        ("Channel used", CHANNELS.get(rec["channel"] or "", "Other")),
        ("Harness and version", f"object_stores kit, {rec['harness']}"),
        ("Overall result", rec["result"]),
        ("Reports", f"Report `{rec['reports'][0]}` (below). The sink claim rests on the `materialize.*` and `parquet.*` checks; "
                    f"the source claim on the `read.*` checks.\n\n{rec['summary']}\n\n<details><summary>The report</summary>\n\n{report_md.strip()}\n\n</details>"),
        ("Settings or workarounds that were needed", "\n".join(f"- {w}" for w in rec["workarounds"]) or "None."),
        ("Anything else", "Not yet done: reproduction by a second run or a maintainer."),
        ("Before submitting", "- [ ] The reports passed the leak check and contain no secrets, bucket names or private endpoints.\n"
                              "- [ ] I ran this against my own test data or a public dataset."),
    ]
    return title, labels, "\n\n".join(f"### {h}\n\n{b}" for h, b in sections) + "\n"


def default_env_file() -> Path | None:
    """.env.local at the repository root, or at the top-level checkout when this is a git worktree."""
    here = HERE.parents[2] / ".env.local"
    if here.is_file():
        return here
    try:
        out = subprocess.run(["git", "-C", str(HERE), "rev-parse", "--git-common-dir"], capture_output=True, text=True, timeout=10)
        if out.returncode == 0:
            common = (HERE / out.stdout.strip()).resolve()
            return common.parent / ".env.local"
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def problems_in(text: str, env_file: Path | None) -> list[str]:
    found = [f"a private address or key shape ({m.group(0)[:3]}...)" for p in SHAPES for m in [re.search(p, text)] if m]
    if env_file and env_file.is_file():
        schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
        values, _ = leaks.forbidden_values(leaks.read_env(env_file), schema)
        found += [f"the value of {label}" for label in leaks.found_in(text, values)]
    return found


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("record", "issue"):
        p = sub.add_parser(name)
        p.add_argument("report", help="reports/<store>-<date>.json")
        p.add_argument("--connector", required=True, help="the connector's slug in the connector list, for example acme-s3")
        p.add_argument("--edition", default="", help="Zetaris edition, for example Platform or Lightning OSS (the instance does not report it)")
        p.add_argument("--engine", default="", choices=["", "Spark", "Presto", "Both"])
        p.add_argument("--workaround", action="append", default=[], help="an extra setting or workaround to list (repeatable)")
        p.add_argument("--env-file", help="settings file used for the leak check (default: .env.local at the repository root)")
    sub.choices["record"].add_argument("--out", help="folder for the record (default: evidence/, beside reports/)")
    q = sub.choices["issue"]
    q.add_argument("--deployment", default="", help="how the store is deployed, for example 'single node on a LAN'")
    q.add_argument("--repo", default=REPO)
    q.add_argument("--dry-run", action="store_true", help="print the issue and send nothing (the default)")
    q.add_argument("--submit", action="store_true", help="create the issue with gh")
    a = ap.parse_args()

    rpath = Path(a.report)
    env_file = Path(a.env_file) if a.env_file else default_env_file()
    try:
        doc = load_report(rpath)
        rec = make_record(doc, a.connector, edition=a.edition, engine=a.engine, extra=a.workaround, report_stem=rpath.stem)
        if a.cmd == "record":
            text = json.dumps(rec, indent=2, ensure_ascii=False) + "\n"
            bad = problems_in(text, env_file)
            if bad:
                raise EvidenceError("not written, the record contains " + "; ".join(bad))
            out = Path(a.out) if a.out else rpath.parent.parent / "evidence"  # not reports/: the viewer reads the newest .json there
            out.mkdir(parents=True, exist_ok=True)
            dest = out / f"{a.connector}-{rec['tested'].replace('-', '')}.json"
            dest.write_text(text, encoding="utf-8")
            print(f"Wrote {dest}\nClaims: source {rec['claims']['source']}, sink {rec['claims']['sink']}; result {rec['result']}; triage {rec['triage']}")
            return 0
        title, labels, body = issue_parts(rec, rpath.with_suffix(".md").read_text(encoding="utf-8"), a.deployment)
        bad = problems_in(title + "\n" + body, env_file)
        if bad:
            raise EvidenceError("not posted, the issue text contains " + "; ".join(bad))
    except (EvidenceError, OSError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    print(f"Repository: {a.repo}\nTitle: {title}\nLabels: {', '.join(labels)}\n\n{body}")
    if not a.submit:
        print("(dry run: nothing was posted. Add --submit to create the issue.)")
        return 0
    if not shutil.which("gh"):
        print("ERROR: the GitHub CLI (gh) is not installed", file=sys.stderr)
        return 1
    cmd = ["gh", "issue", "create", "--repo", a.repo, "--title", title, "--body-file", "-"]
    for lab in labels:
        cmd += ["--label", lab]
    r = subprocess.run(cmd, input=body, text=True, capture_output=True)
    print(r.stdout.strip() or r.stderr.strip())
    return r.returncode


if __name__ == "__main__":
    raise SystemExit(main())
