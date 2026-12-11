"""Register a topic as a Zetaris streaming source, run a query over it, count what arrived, and tear it down.

    python3 systems/streaming/scripts/stream.py register   --run-id demo            # prints the statement (a dry run)
    python3 systems/streaming/scripts/stream.py register   --run-id demo --run      # sends it
    python3 systems/streaming/scripts/stream.py aggregate  --run-id demo --run
    python3 systems/streaming/scripts/stream.py count      --run-id demo --run      # rows, distinct ids, id sum
    python3 systems/streaming/scripts/stream.py show       --run-id demo --run
    python3 systems/streaming/scripts/stream.py sink-probe --run-id demo --run      # does anything write TO Kafka?
    python3 systems/streaming/scripts/stream.py drop       --run-id demo --run      # the query first, then the source

Dry run unless --run. The statements are the ones verified on Zetaris 2.4.3.1: the source exposes only the
columns `timestamp` and `json_body`, so the query is `SELECT timestamp, json_body.* FROM <source>`.
Zetaris keeps a stream's checkpoint after DROP, keyed by name, so every run uses its own names (a run id).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import feed  # noqa: E402
import lib  # noqa: E402

SINK_TOPIC_SUFFIX = "sink_probe"


def register_sql(names: lib.Names, bootstrap: str, sample: dict) -> str:
    return (f"REGISTER STREAMING DATASOURCE {names.source}\nINPUT_SOURCE KAFKA\nINPUT_FORMAT JSON\n"
            f"INPUT_OPTIONS(\n  inferSchema \"false\",\n  kafka.bootstrap.servers \"{bootstrap}\",\n"
            f"  kafka.topic \"{names.topic}\",\n  security.protocol \"PLAINTEXT\"\n)\n"
            f"INPUT_SAMPLE\n{json.dumps(sample, separators=(',', ':'))}")


NAMES_HADOOP_STYLE = ("fs.s3a.access.key", "fs.s3a.secret.key", "fs.s3a.endpoint", "fs.s3a.path.style.access")
NAMES_ZETARIS_STYLE = ("awsAccessKeyId", "awsSecretAccessKey", "s3Endpoint", "useS3PathStyleAccess")
HIDDEN = "<redacted>"


def s3_options(s3: lib.S3Cfg, style: str = "hadoop", mask: bool = False) -> str:
    """The store's credentials as OUTPUT_OPTIONS / OPTIONS text. `mask` hides the key and the secret, for anything shown."""
    keys = NAMES_HADOOP_STYLE if style == "hadoop" else NAMES_ZETARIS_STYLE
    vals = (HIDDEN if mask else s3.access_key, HIDDEN if mask else s3.secret_key, s3.endpoint, s3.path_style)
    return ", ".join(f'{k} "{v}"' for k, v in zip(keys, vals))


def aggregate_sql(names: lib.Names, s3: lib.S3Cfg | None = None, style: str = "hadoop", mask: bool = False) -> str:
    options = f'path "{names.out_path}"' + (", " + s3_options(s3, style, mask) if s3 else "")
    return (f"REGISTER STREAMING AGGREGATION {names.aggregation} FROM {names.source}\nOUTPUT_MODE APPEND\nOUTPUT_FORMAT PARQUET\n"
            f"OUTPUT_OPTIONS({options})\nAS SELECT timestamp, json_body.* FROM {names.source}")


READBACK_TABLE = "out"


def readback_db(names: lib.Names) -> str:
    return "ZSTREAM_" + names.run_id.upper()


def readback_register_sql(names: lib.Names, s3: lib.S3Cfg | None = None, mask: bool = False) -> str:
    """Register the run's output folder as a Lightning filestore table, so Zetaris reads the Parquet back itself.
    For an object store the credentials use Zetaris's own option names, the ones the object store kit's read-back uses;
    a local folder is addressed as file:// and needs none."""
    if s3 is None:
        return (f'CREATE LIGHTNING FILESTORE TABLE {READBACK_TABLE} FROM {readback_db(names)} FORMAT PARQUET OPTIONS '
                f'(PATH "file://{names.out_path}", inferSchema "true")')
    return (f'CREATE LIGHTNING FILESTORE TABLE {READBACK_TABLE} FROM {readback_db(names)} FORMAT PARQUET OPTIONS '
            f'(PATH "{names.out_path}", {s3_options(s3, "zetaris", mask)}, inferSchema "true")')


def readback_create_db_sql(names: lib.Names) -> str:
    return f'CREATE LIGHTNING DATABASE {readback_db(names)} DESCRIBE BY "Streaming test read-back, safe to drop"'


def readback_count_sql(names: lib.Names) -> str:
    return (f"SELECT COUNT(*) AS n, COUNT(DISTINCT id) AS distinct_ids, SUM(id) AS id_sum FROM {readback_db(names)}.{READBACK_TABLE}")


def readback_drop_sql(names: lib.Names) -> list[str]:
    return [f"DROP LIGHTNING DATABASE TABLE {readback_db(names)}.{READBACK_TABLE}", f"DROP LIGHTNING DATABASE {readback_db(names)}"]


def count_sql(names: lib.Names) -> str:
    return (f"SELECT COUNT(*) AS n, COUNT(DISTINCT id) AS distinct_ids, SUM(id) AS id_sum "
            f"FROM {names.source}.{names.aggregation}")


def show_sql(names: lib.Names) -> list[str]:
    return ["SHOW STREAMING DATASOURCE", f"SHOW STREAMING AGGREGATION TABLES {names.source}"]


def drop_sql(names: lib.Names) -> list[str]:
    return [f"DROP STREAMING AGGREGATION TABLE {names.source}.{names.aggregation}", f"DROP STREAMING DATASOURCE {names.source}"]


def sink_probe_sql(names: lib.Names, bootstrap: str) -> str:
    """The Kafka output format is in Zetaris's own code but rejected when a query is registered. This asks anyway,
    so the day it is switched on shows up in a report. It is expected to fail; the error text is the finding."""
    return (f"REGISTER STREAMING AGGREGATION {names.source}_kafka_out FROM {names.source}\nOUTPUT_MODE APPEND\nOUTPUT_FORMAT KAFKA\n"
            f"OUTPUT_OPTIONS(kafka.bootstrap.servers \"{bootstrap}\", kafka.topic \"{names.topic}_{SINK_TOPIC_SUFFIX}\")\n"
            f"AS SELECT timestamp, json_body.* FROM {names.source}")


def drop_sink_probe_sql(names: lib.Names) -> str:
    return f"DROP STREAMING AGGREGATION TABLE {names.source}.{names.source}_kafka_out"


def parse_count(rows: list) -> dict:
    """{'rows', 'distinct', 'id_sum'} from the count query's one row. An empty table gives nulls, read as zero."""
    r = rows[0] if rows else [0, 0, 0]
    num = lambda v: int(float(v)) if v not in (None, "", "null") else 0  # noqa: E731
    return {"rows": num(r[0]), "distinct": num(r[1]), "id_sum": num(r[2])}


def statements(cmd: str, names: lib.Names, st: lib.Settings, mask: bool = False) -> list[str]:
    """The statements for a command. `mask` hides the store's key and secret, for anything printed."""
    sample = feed.messages(feed.readings_for(st.feed), 1, 1)[0]
    if cmd in ("readback", "readback-drop") and not st.readback:
        raise ValueError("readback is off (STREAM_READBACK=no)")
    return {"register": lambda: [register_sql(names, st.zetaris_bootstrap, sample)],
            "aggregate": lambda: [aggregate_sql(names, st.s3, st.s3_style, mask)], "count": lambda: [count_sql(names)],
            "show": lambda: show_sql(names), "drop": lambda: drop_sql(names),
            "sink-probe": lambda: [sink_probe_sql(names, st.zetaris_bootstrap)],
            "readback": lambda: [readback_create_db_sql(names), readback_register_sql(names, st.s3, mask), readback_count_sql(names)],
            "readback-drop": lambda: readback_drop_sql(names)}[cmd]()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["register", "aggregate", "count", "show", "drop", "sink-probe", "readback", "readback-drop"])
    ap.add_argument("--run-id", required=True, help="3 to 20 lower-case letters and digits; names the topic, the stream and the folder")
    ap.add_argument("--run", action="store_true", help="send the statements (default: print them)")
    ap.add_argument("--env-file", help="settings file (default: .env.local)")
    a = ap.parse_args()
    import zetaris_sql as z
    z.load_env(a.env_file)
    try:
        st = lib.load_settings()
        names = lib.make_names(st.topic_prefix, st.out_dir, a.run_id)
        stmts = statements(a.command, names, st)
        shown = statements(a.command, names, st, mask=True)
    except (lib.SettingsError, OSError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    for i, s in enumerate(shown, 1):
        print(f"-- statement {i}/{len(shown)}\n{s}\n")
    if not a.run:
        print("Dry run: nothing sent. Add --run to send.")
        return 0
    ch = z.open_channel("rest")
    for s in stmts:
        try:
            r = ch.run(s, 20)
        except z.ZetarisError as e:
            print(f"FAIL  {e}")
            if a.command != "sink-probe":
                return 1
            continue
        print("OK   ", r.columns, r.rows[:10] if r.rows else "(no rows)")
    ch.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
