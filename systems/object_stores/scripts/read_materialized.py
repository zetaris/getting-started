"""Read the materialized USL tables back THROUGH Zetaris.

The conformance report's first checks prove Zetaris can write Parquet to the store. They read the files
back with boto3 and pyarrow, which does not show that Zetaris can read from the store. This script
registers each materialized folder as a Lightning filestore table, then checks, through Zetaris:

    registered     CREATE LIGHTNING FILESTORE TABLE ... FORMAT PARQUET on the s3a:// path
    schema         DESCRIBE lists the same column names as the Parquet footers
    row count      COUNT(*) equals the Parquet row count
    values         the first column holds the same values, Zetaris versus Parquet
    select         a bounded SELECT ... LIMIT returns rows

It then drops the test database. The database name has a random suffix so two people on one
instance do not collide. report.py runs the same checks as its "read back" group.

    .venv/bin/python systems/object_stores/scripts/read_materialized.py --dry-run   # print the statements, send nothing
    .venv/bin/python systems/object_stores/scripts/read_materialized.py             # run it
    .venv/bin/python systems/object_stores/scripts/read_materialized.py --keep      # leave the test database

The S3 credentials go inline in the statement (the same four options as the MATERIALIZE variant
that works) and are masked everywhere this script prints. They may be kept in Zetaris query
history, so use a key you can rotate. Whether the read path accepts a storage-setting id instead
has not been tested on any store.

Exit code: 0 PASS, 1 FAIL, 3 INCOMPLETE.
"""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import s3_settings as s3  # noqa: E402
import verify_chain as vc  # noqa: E402
import zetaris_sql as z  # noqa: E402

TABLES = ("sic_code", "company")
SELECT_LIMIT = 5
MAX_VALUES = 5000  # the most rows compared value by value (sic_code has about a thousand)


def db_name() -> str:
    return "ZREAD_" + uuid.uuid4().hex[:8].upper()


def options(st: s3.Settings) -> str:
    return (f'awsAccessKeyId "{st.access_key}", awsSecretAccessKey "{st.secret_key}", '
            f'useS3PathStyleAccess "{st.path_style}", s3Endpoint "{st.endpoint}", inferSchema "true"')


def register_sql(st: s3.Settings, db: str, table: str, path: str) -> str:
    return f'CREATE LIGHTNING FILESTORE TABLE {table} FROM {db} FORMAT PARQUET OPTIONS (PATH "{path}", {options(st)})'


def mask(text: str, st: s3.Settings, folder: str = "") -> str:
    """Remove every value that must not be shown. Shorter secrets still go, since this is only a scrub."""
    for v in (st.access_key, st.secret_key, st.endpoint, st.bucket, folder.rstrip("/")):
        if v:
            text = text.replace(v, "<redacted>")
    return text


def _parquet_side(c, st: s3.Settings, objs: list[dict], table: str):
    """(column names, row count, first-column values) from the Parquet files, read directly."""
    found = vc.parquet_rows(c, st.bucket, objs, table)
    cols, rows = None, []
    for fcols, frows in found.values():
        cols = cols or fcols
        rows += frows
    return cols, len(rows), sorted(r[0] for r in rows) if rows else []


def check_read_back(rep, st: s3.Settings, c, folder: str, usl: str, ch, objs: list[dict], *, keep: bool = False) -> None:
    """Add one check per table, read.<table>, and read.cleanup. `rep` is a report.RunReport; `ch` is an open
    Zetaris channel; `c` an S3 client; `objs` the objects under the folder."""
    db = db_name()
    ns = usl.split(".")
    made_db, made = False, []

    def run(sql: str, limit: int = 100):
        try:
            return ch.run(sql, limit=limit)
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(mask(f"{type(e).__name__}: {e}", st, folder)[:300]) from None

    try:
        run(f'CREATE LIGHTNING DATABASE {db} DESCRIBE BY "Object store read-back test, safe to drop"')
        made_db = True
    except RuntimeError as e:
        for t in TABLES:
            rep.add(f"read.{t}", f"Read {t} back through Zetaris", "FAIL", f"could not create the test database: {e}")
        return

    for t in TABLES:
        title, steps = f"Read {t} back through Zetaris", {}
        try:
            pcols, pcount, pvalues = _parquet_side(c, st, objs, t)
            if not pcols:
                raise RuntimeError("no Parquet file to compare with")
            path = f"s3a://{st.bucket}/{folder}{ns[-2]}/{ns[-1]}/{t}"
            run(register_sql(st, db, t, path))
            made.append(t)
            steps["registered"] = True
            names = [str(r[0]).lower() for r in run(f"DESCRIBE {db}.{t}", limit=200).rows]
            steps["schema"] = sorted(names) == sorted(x.lower() for x in pcols)
            zcount = int(run(f"SELECT COUNT(*) FROM {db}.{t}", limit=1).rows[0][0])
            steps["count"] = zcount == pcount
            first = pcols[0]
            zvalues = sorted(str(r[0]) for r in run(f"SELECT {first} FROM {db}.{t}", limit=MAX_VALUES).rows)
            steps["values"] = zvalues == pvalues
            steps["select"] = len(run(f"SELECT * FROM {db}.{t} LIMIT {SELECT_LIMIT}", limit=SELECT_LIMIT).rows) == min(SELECT_LIMIT, pcount)
            ok = all(steps.values())
            detail = (f"registered; {len(names)} columns, names {'match' if steps['schema'] else 'DIFFER from'} the Parquet footers; "
                      f"COUNT(*) {zcount:,} vs Parquet {pcount:,}; first column {'identical' if steps['values'] else 'DIFFERS'}; "
                      f"LIMIT {SELECT_LIMIT} {'ok' if steps['select'] else 'wrong'}")
            rep.add(f"read.{t}", title, "PASS" if ok else "FAIL", detail,
                    data={"steps": steps, "zetaris_rows": zcount, "parquet_rows": pcount, "columns": len(names)})
        except RuntimeError as e:
            rep.add(f"read.{t}", title, "FAIL", str(e), data={"steps": steps})
        except Exception as e:  # noqa: BLE001
            rep.add(f"read.{t}", title, "FAIL", mask(f"{type(e).__name__}: {e}", st, folder)[:300], data={"steps": steps})

    if keep:
        rep.add("read.cleanup", "Drop the read-back test database", "SKIP", f"--keep: {db} was left on the instance", required=False)
        return
    problems = []
    for t in made:
        try:
            ch.run(f"DROP LIGHTNING DATABASE TABLE {db}.{t}")
        except Exception as e:  # noqa: BLE001
            problems.append(f"table {t}: {mask(str(e), st, folder)[:100]}")
    if made_db:
        try:
            ch.run(f"DROP LIGHTNING DATABASE {db}")
        except Exception as e:  # noqa: BLE001
            problems.append(f"database: {mask(str(e), st, folder)[:100]}")
    if problems:
        rep.add("read.cleanup", "Drop the read-back test database", "FAIL", "; ".join(problems), required=False,
                notes=["Drop it by hand in the Zetaris Data Explorer: the database name starts with ZREAD_."])
    else:
        rep.add("read.cleanup", "Drop the read-back test database", "PASS", "the test tables and database were dropped", required=False)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--usl", default=vc.DEFAULT_USL)
    ap.add_argument("--channel", default="jdbc", choices=["jdbc", "rest"])
    ap.add_argument("--jar", help="driver JAR for JDBC (default: ZETARIS_JDBC_JAR)")
    ap.add_argument("--keep", action="store_true", help="leave the test database on the instance")
    ap.add_argument("--dry-run", action="store_true", help="print the statements with credentials masked; send nothing")
    ap.add_argument("--env-file", help="settings file (default: .env.local)")
    a = ap.parse_args()

    z.load_env(a.env_file)
    st, folder = s3.load(), s3.base_prefix()
    ns = a.usl.split(".")
    if a.dry_run:
        db = "ZREAD_<random>"
        print(mask(f'CREATE LIGHTNING DATABASE {db} DESCRIBE BY "Object store read-back test, safe to drop"', st, folder))
        for t in TABLES:
            print(mask(register_sql(st, db, t, f"s3a://{st.bucket}/{folder}{ns[-2]}/{ns[-1]}/{t}"), st, folder))
            print(f"DESCRIBE {db}.{t}\nSELECT COUNT(*) FROM {db}.{t}\nSELECT <first column> FROM {db}.{t}\nSELECT * FROM {db}.{t} LIMIT {SELECT_LIMIT}")
        print(f"DROP LIGHTNING DATABASE TABLE {db}.<table>\nDROP LIGHTNING DATABASE {db}\n\n(dry run: nothing sent)")
        return 0

    import report  # imported here: report.py imports this module
    z.reexec_in_venv_if_needed(a.channel)
    c = s3.make_client(st)
    objs = report.cleanup_bucket.list_prefix(c, st.bucket, folder)
    rep = report.RunReport({"name": "read-back"}, "read-back", False)
    ch = z.open_channel(a.channel, a.jar or os.environ.get("ZETARIS_JDBC_JAR"))
    try:
        check_read_back(rep, st, c, folder, a.usl, ch, objs, keep=a.keep)
    finally:
        ch.close()
    for k in rep.checks:
        print(f"{k.status:5} {k.title}: {k.detail}")
    print("Result:", rep.overall())
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 3}[rep.overall()]


if __name__ == "__main__":
    raise SystemExit(main())
