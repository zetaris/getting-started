"""The read-only statement check for the viewer's Live tab.

A pure function with no dependencies, so the kit stands alone (it is also what a package ships). The same rules
guard the object store viewer.
"""

from __future__ import annotations

import re

READ_ONLY_START = {"select", "with", "show", "describe", "desc", "explain", "list"}
WRITE_WORDS = re.compile(
    r"\b(insert|update|delete|merge|drop|create|alter|truncate|grant|revoke|materialize|"
    r"activate|compile|remove|register|cache|uncache|set|export|refresh|run)\b",
    re.I,
)


def strip_literals(sql: str) -> str:
    """The statement with quoted strings and comments blanked, for keyword checks."""
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    sql = re.sub(r"--[^\n]*", " ", sql)
    sql = re.sub(r"'(?:[^'\\]|\\.|'')*'", "''", sql)
    sql = re.sub(r'"(?:[^"\\]|\\.)*"', '""', sql)
    return re.sub(r"`[^`]*`", "``", sql)


def check_statement(sql: str, allow_write: bool) -> str:
    """Return the cleaned statement, or raise ValueError with a reason."""
    sql = sql.strip().rstrip(";").strip()
    if not sql:
        raise ValueError("Type a statement first.")
    plain = strip_literals(sql)
    if ";" in plain:
        raise ValueError("One statement per call: remove the extra semicolon.")
    first = plain.split(None, 1)[0].lower()
    if allow_write:
        return sql
    if first not in READ_ONLY_START:
        raise ValueError(
            f"'{first.upper()}' is not allowed. This viewer is read-only: use SELECT, WITH, SHOW, "
            "DESCRIBE, EXPLAIN or LIST. Start the server with --allow-write to change this."
        )
    bad = WRITE_WORDS.search(plain)
    if bad and first in {"select", "with"}:
        raise ValueError(f"'{bad.group(1).upper()}' is not allowed in a read-only query.")
    return sql
