"""Read the materialized Garage Parquet back THROUGH Zetaris. Run from the harness root with its .venv.
Prints no keys, endpoint, bucket or folder name.  Usage: garage_read_test.py OUT.json [--keep]"""
import io, json, sys, time
from pathlib import Path

root = Path.cwd()
sys.path.insert(0, str(root / "systems/object_stores/scripts"))
sys.path.insert(0, str(root / "scripts"))
import pyarrow.parquet as pq
import s3_settings as s3
import zetaris_sql as z

z.load_env(str(root / ".env.local"))
st = s3.load()
folder = s3.base_prefix()
DB = "GARAGE_READTEST"
TABLES = {"sic_code": "usl_demo/sic_edgar_usl/sic_code", "company": "usl_demo/sic_edgar_usl/company"}
out = {"started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "checks": []}
ok = True


def rec(name, status, detail=""):
    global ok
    ok = ok and status != "FAIL"
    out["checks"].append({"check": name, "status": status, "detail": detail})
    print(f"{status:5} {name}: {detail}")


def scrub(t):
    for v in (st.access_key, st.secret_key, st.endpoint, st.bucket, folder.rstrip("/")):
        t = t.replace(v, "<redacted>")
    return t


# 1. Expected counts straight from the Parquet footers (not through Zetaris)
c3 = s3.make_client(st)
expected, cols = {}, {}
for t, rel in TABLES.items():
    keys = [o["Key"] for o in c3.list_objects_v2(Bucket=st.bucket, Prefix=f"{folder}{rel}/").get("Contents", [])
            if o["Key"].endswith(".parquet")]
    n, names = 0, None
    for k in keys:
        tb = pq.read_table(io.BytesIO(c3.get_object(Bucket=st.bucket, Key=k)["Body"].read()))
        n += tb.num_rows
        names = tb.column_names
    expected[t], cols[t] = n, names
    rec(f"Parquet footer, {t} (boto3 + pyarrow, not Zetaris)", "PASS" if n else "FAIL",
        f"{len(keys)} file(s), {n} rows, {len(names or [])} columns")

# 2. Through Zetaris
ch = z.open_channel("jdbc", None)
try:
    def run(sql, limit=100):
        try:
            return ch.run(sql, limit=limit)
        except Exception as e:
            raise RuntimeError(scrub(str(e)))

    rec("Zetaris connection", "PASS" if run("SELECT 1").rows[0][0] in (1, "1") else "FAIL", "SELECT 1")
    opts = (f'awsAccessKeyId "{st.access_key}", awsSecretAccessKey "{st.secret_key}", '
            f'useS3PathStyleAccess "{st.path_style}", s3Endpoint "{st.endpoint}", inferSchema "true"')
    run(f'CREATE LIGHTNING DATABASE {DB} DESCRIBE BY "Garage read-through test, safe to drop"')
    rec("Create test database", "PASS", DB)
    for t, rel in TABLES.items():
        path = f"s3a://{st.bucket}/{folder}{rel}"
        try:
            run(f'CREATE LIGHTNING FILESTORE TABLE {t} FROM {DB} FORMAT PARQUET OPTIONS (PATH "{path}", {opts})')
            rec(f"CREATE LIGHTNING FILESTORE TABLE {t} on the Garage path", "PASS", "registered")
        except RuntimeError as e:
            rec(f"CREATE LIGHTNING FILESTORE TABLE {t} on the Garage path", "FAIL", str(e)[:300])
            continue
        try:
            d = run(f"DESCRIBE {DB}.{t}", limit=200)
            names = [str(r[0]).lower() for r in d.rows]
            same = sorted(names) == sorted(c.lower() for c in cols[t])
            rec(f"DESCRIBE {t}", "PASS" if same else "FAIL", f"{len(names)} columns; names match footer: {same}")
            n = int(run(f"SELECT COUNT(*) FROM {DB}.{t}", limit=1).rows[0][0])
            rec(f"SELECT COUNT(*) {t} through Zetaris", "PASS" if n == expected[t] else "FAIL",
                f"Zetaris {n} vs Parquet footer {expected[t]}")
            r = run(f"SELECT * FROM {DB}.{t} LIMIT 5")
            rec(f"SELECT * LIMIT 5 {t}", "PASS" if len(r.rows) == min(5, expected[t]) else "FAIL", f"{len(r.rows)} rows")
        except RuntimeError as e:
            rec(f"Query {t} through Zetaris", "FAIL", str(e)[:300])
    # cross-check one value, not just counts
    try:
        zc = sorted(str(r[0]) for r in run(f"SELECT sic_code FROM {DB}.sic_code", limit=5000).rows)
        tb = []
        for o in c3.list_objects_v2(Bucket=st.bucket, Prefix=f"{folder}{TABLES['sic_code']}/").get("Contents", []):
            if o["Key"].endswith(".parquet"):
                tb += [str(v) for v in pq.read_table(io.BytesIO(c3.get_object(Bucket=st.bucket, Key=o["Key"])["Body"].read()),
                                                      columns=["sic_code"]).column("sic_code").to_pylist()]
        rec("sic_code values identical, Zetaris vs Parquet", "PASS" if zc == sorted(tb) else "FAIL", f"{len(zc)} vs {len(tb)} codes")
    except Exception as e:
        rec("sic_code values identical", "FAIL", scrub(str(e))[:300])
finally:
    if "--keep" not in sys.argv:
        for t in TABLES:
            try:
                ch.run(f"DROP LIGHTNING DATABASE TABLE {DB}.{t}")
            except Exception as e:
                rec(f"Cleanup: drop {t}", "INFO", scrub(str(e))[:200])
        try:
            ch.run(f"DROP LIGHTNING DATABASE {DB}")
            rec("Cleanup: drop test database", "PASS", DB)
        except Exception as e:
            rec("Cleanup: drop test database", "INFO", scrub(str(e))[:200])
    ch.close()

out["result"] = "PASS" if ok else "FAIL"
Path(sys.argv[1]).write_text(json.dumps(out, indent=1))
print("RESULT", out["result"])
