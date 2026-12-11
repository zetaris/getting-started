"""Merge the connector pools into the HubSpot CSV and check them.

Pools (kept separate, merged only here):
  base     connectors/base.json                curated facts from kbase, Lightning OSS, vendor docs (see connectors/README.md)
  datasets open_data/manifest.json             what the repo's data sources proved (rest, filestore)
  systems  systems/*/evidence/*.json           what a tested system proved (object store, Kafka, ...)

    python3 scripts/connectors.py build            # dist/connectors.csv and dist/merge-report.md
    python3 scripts/connectors.py check [--links] [--kbase DIR]

Offline by default. --links fetches every URL; --kbase DIR compares cited kbase slugs with a corpus.
Exit code: 0 clean, 1 errors, 2 warnings only.
"""
from __future__ import annotations

import argparse, csv, glob, json, os, re, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

GH = "https://github.com/zetaris/getting-started/blob/main/"
COLUMNS = ["hs_id", "hs_path", "hs_created_at", "hs_name", "hs_child_table_id", "hs_updated_at",
           "connector", "category", "data_type", "content_type", "direction", "wire_protocol",
           "initiator", "product_edition", "versions", "status", "roadmap_tier", "data_source_url",
           "logo_url", "notes", "doc_url", "evidence_html"]
STATUSES = {"Supported", "Roadmap"}
CLAIM = {"PASS", "FAIL", "UNTESTED"}
TRIAGE = {"verified": "verified", "needs-triage": "tested, awaiting triage"}
SECRETS = [r"\b(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+(?:\.\d+)?\b", r"\b[\w-]+\.lan\b", r"AKIA[0-9A-Z]{12,}",
           r"secret[_-]?key\s*[:=]", r"\b[0-9a-f]{32,}\b"]


def load(path):
    return json.loads(Path(path).read_text())


def evidence_html(items):
    return "<ul>" + "".join(
        f'<li><a href="{e["url"]}" target="_blank" rel="noopener">{e["title"]}</a></li>' for e in items) + "</ul>" if items else ""


def merge(base, manifest, records, repo_gh=GH):
    """Return (rows, problems). A problem is (level, where, message)."""
    problems, rows = [], []
    ids = {s["id"]: s for s in manifest["sources"]}
    by_conn: dict[str, list] = {}
    for rec in records:
        by_conn.setdefault(rec["connector"], []).append(rec)
    slugs = {c["hs_path"] for c in base["connectors"]}
    for conn in by_conn:
        if conn not in slugs:
            problems.append(("error", conn, "evidence record names a connector that is not in base"))
    used = set()
    for c in base["connectors"]:
        r = {k: c.get(k, "") for k in COLUMNS}
        ev = list(c.get("evidence", []))
        notes = [c.get("notes", "")] if c.get("notes") else []
        # datasets pool
        verified, failing = [], []
        for sid in c.get("open_data", []):
            s = ids.get(sid)
            if not s:
                problems.append(("error", c["hs_path"], f"open_data id {sid!r} is not in manifest.json")); continue
            used.add(sid)
            if s["status"] == "verified":
                verified.append(sid)
                ev.append({"kind": "repo", "url": repo_gh + s["script"], "title": f"getting-started: {Path(s['script']).name} (verified)"})
            elif s["status"] == "known_to_fail":
                failing.append(sid)
                ev.append({"kind": "repo", "url": repo_gh + s["script"], "title": f"getting-started: {Path(s['script']).name} (known to fail)"})
            else:
                problems.append(("warning", c["hs_path"], f"open_data id {sid!r} is {s['status']}; not used as evidence"))
        if verified or failing:
            notes.append(f"Repo evidence: {len(verified)} verified source(s)" + (f", {len(failing)} known to fail" if failing else "") + ".")
        # systems pool
        recs = sorted(by_conn.get(c["hs_path"], []), key=lambda x: x["tested"])
        if recs:
            by_claim = {}
            for rec in recs:
                for claim, res in rec["claims"].items():
                    if res == "PASS":
                        by_claim[claim] = rec  # latest passing record wins
            states = {TRIAGE[rec["triage"]] for rec in by_claim.values() if rec["triage"] in TRIAGE}
            tag = "verified" if states == {"verified"} else ("tested, awaiting triage" if states else "")
            if by_claim:
                word = {"source": "Source", "sink": "Sink"}
                parts = " and ".join(word[k] for k in ("source", "sink") if k in by_claim)
                latest_claims = recs[-1]["claims"]
                failed = [word[k] for k in ("source", "sink") if k not in by_claim and latest_claims.get(k) == "FAIL"]
                missing = [word[k] for k in ("source", "sink") if k not in by_claim and word[k] not in failed]
                r["direction"] = f"{parts} ({tag}, {max(x['tested'] for x in by_claim.values())})" + (
                    f"; {' and '.join(missing).lower()} not tested" if missing else "") + (
                    f"; {' and '.join(failed).lower()} tested and not supported" if failed else "")
            latest = recs[-1]
            sysv = latest["system"].get("version") or "version not recorded"
            r["versions"] = (f"{c.get('versions', '')}; tested on Zetaris {latest['zetaris'].get('version') or 'version not recorded'}, "
                             f"{latest['system']['product']} {sysv}, {latest['tested']}").lstrip("; ")
            if latest.get("workarounds"):
                notes.append("Needed: " + "; ".join(latest["workarounds"]) + ".")
            for rec in recs:
                if rec.get("issue"):
                    ev.append({"kind": "issue", "url": rec["issue"], "title": f"Evidence issue, {rec['tested']}"})
        r["notes"] = " ".join(notes)
        r["evidence_html"] = evidence_html(ev)
        r["_ev"] = ev
        rows.append(r)
    # coverage: every verified dataset must be used by a connector row
    for sid, s in ids.items():
        if s["kind"] in ("rest", "filestore") and s["status"] in ("verified", "known_to_fail") and sid not in used:
            problems.append(("warning", sid, "manifest source has no connector row (add its id to a base row's open_data)"))
    return rows, problems


def check_rows(rows, records):
    p = []
    seen = set()
    for r in rows:
        w = r["hs_path"]
        if w in seen: p.append(("error", w, "duplicate hs_path"))
        seen.add(w)
        for k in ("hs_name", "connector", "category", "direction", "status"):
            if not r[k]: p.append(("error", w, f"empty {k}"))
        if r["status"] not in STATUSES: p.append(("error", w, f"status {r['status']!r}"))
        text = " ".join(str(v) for k, v in r.items() if k != "_ev")
        for pat in SECRETS:
            if re.search(pat, text): p.append(("error", w, f"matches the leak pattern {pat!r}"))
        if r["status"] != "Roadmap" and re.search(r"\bSink\b", r["direction"]) and not any(e["kind"] in ("kbase", "oss") for e in r["_ev"]) \
                and "verified" not in r["direction"] and "awaiting triage" not in r["direction"]:
            p.append(("warning", w, "direction mentions Sink without documentation or a test record"))
        if "awaiting triage" in r["direction"]:
            p.append(("warning", w, "direction rests on an evidence record that is not yet triaged"))
    for rec in records:
        w = f"{rec['connector']}@{rec['tested']}"
        for claim, res in rec["claims"].items():
            if res not in CLAIM: p.append(("error", w, f"claim {claim} = {res!r}"))
            if res == "PASS" and rec["result"] == "FAIL": p.append(("error", w, f"claim {claim} PASS but result FAIL"))
        if rec["triage"] == "verified" and not rec.get("issue"): p.append(("error", w, "verified needs an issue link"))
        if rec["triage"] not in ("verified", "needs-triage", "failed"): p.append(("error", w, f"triage {rec['triage']!r}"))
        if not rec["zetaris"].get("version"): p.append(("error", w, "Zetaris version missing"))
        if not rec["system"].get("version"): p.append(("warning", w, "system version not recorded"))
        for pat in SECRETS:
            if re.search(pat, json.dumps(rec)): p.append(("error", w, f"evidence record matches the leak pattern {pat!r}"))
    return p


def check_links(rows):
    p, seen = [], {}
    for r in rows:
        urls = [e["url"] for e in r["_ev"]] + [u for u in (r["data_source_url"], r["logo_url"]) if u.startswith("http")]
        for u in urls:
            if u in seen: continue
            try:
                req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (connector link check)"})
                seen[u] = urllib.request.urlopen(req, timeout=20).status
            except Exception as e:
                seen[u] = getattr(e, "code", 0)
            if seen[u] == 403: p.append(("info", r["hs_path"], f"403 (probably bot blocking): {u}"))
            elif seen[u] != 200: p.append(("warning", r["hs_path"], f"{seen[u]} {u}"))
    return p


def check_kbase(rows, corpus):
    have = {f[:-3] for f in os.listdir(corpus) if f.endswith(".md")}
    cited, p = set(), []
    for r in rows:
        for e in r["_ev"]:
            m = re.match(r"https://kbase\.zetaris\.com/knowledge/([^/#?]+)", e["url"])
            if m:
                cited.add(m.group(1))
                if m.group(1) not in have: p.append(("warning", r["hs_path"], f"kbase slug not in corpus: {m.group(1)}"))
    uncited = sorted(have - cited)
    p.append(("info", "kbase", f"{len(uncited)} corpus articles are not cited; review titles for new connectors"))
    return p, uncited


def unlisted_scripts(root, manifest):
    listed = {s["script"] for s in manifest["sources"]}
    found = {str(Path(f).relative_to(root)) for f in glob.glob(str(root / "open_data/**/*_create.sql"), recursive=True)}
    return [("warning", s, "create script is not in manifest.json") for s in sorted(found - listed)]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["build", "check"])
    ap.add_argument("--root", default=str(ROOT), help="repo root holding open_data/ and systems/ (default: this repository)")
    ap.add_argument("--base", help="the curated pool (default: <root>/connectors/base.json)")
    ap.add_argument("--systems", help="folder holding */evidence/*.json (default: <root>/systems)")
    ap.add_argument("--out", help="the HubSpot CSV (default: <root>/dist/connectors.csv)")
    ap.add_argument("--report", help="the merge report (default: <root>/dist/merge-report.md)")
    ap.add_argument("--links", action="store_true")
    ap.add_argument("--kbase")
    a = ap.parse_args()
    root = Path(a.root).resolve()
    base_path = Path(a.base) if a.base else root / "connectors/base.json"
    out_path = Path(a.out) if a.out else root / "dist/connectors.csv"
    report_path = Path(a.report) if a.report else root / "dist/merge-report.md"
    manifest = load(root / "open_data/manifest.json")
    records = [load(f) for f in sorted(glob.glob(str((Path(a.systems) if a.systems else root / "systems") / "*/evidence/*.json")))]
    rows, problems = merge(load(base_path), manifest, records)
    problems += check_rows(rows, records) + unlisted_scripts(root, manifest)
    if a.links: problems += check_links(rows)
    if a.kbase: problems += check_kbase(rows, a.kbase)[0]
    if a.cmd == "build":
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS, quoting=csv.QUOTE_ALL, extrasaction="ignore")
            w.writeheader(); w.writerows(rows)
    lines = [f"# Connector merge report", "", f"{len(rows)} connectors, {len(records)} system evidence record(s), "
             f"{len(manifest['sources'])} open_data sources.", ""]
    for lvl in ("error", "warning", "info"):
        items = [x for x in problems if x[0] == lvl]
        lines += [f"## {lvl.title()}s ({len(items)})", ""] + [f"- `{w}`: {m}" for _, w, m in items] + [""]
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines))
    errs = sum(1 for x in problems if x[0] == "error"); warns = sum(1 for x in problems if x[0] == "warning")
    print(f"{len(rows)} rows; {errs} error(s), {warns} warning(s); report {report_path}" + (f"; csv {out_path}" if a.cmd == "build" else ""))
    return 1 if errs else (2 if warns else 0)


if __name__ == "__main__":
    sys.exit(main())
