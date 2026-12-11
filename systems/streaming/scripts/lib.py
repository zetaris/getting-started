"""Shared helpers for the streaming kit: the settings, the names for one run, the kit version.

Standard library only. Nothing here talks to a broker or to Zetaris.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = HERE.parent
ROOT = KIT.parents[1]  # the repository (or a package that keeps its paths)
SCHEMA_FILE = KIT / "settings.json"
sys.path.append(str(ROOT / "scripts"))  # zetaris_sql.py; appended, so this kit's own report.py and evidence.py are never shadowed
sys.path.append(str(ROOT / "systems" / "object_stores" / "scripts"))  # leaks.py, quiet.py (shared, not copied)

TOPIC_RE = re.compile(r"^[A-Za-z0-9_]{1,60}$")
PATH_RE = re.compile(r"^/[A-Za-z0-9_./-]{1,120}$")
RUN_ID_RE = re.compile(r"^[a-z0-9]{3,20}$")


class SettingsError(ValueError):
    pass


def schema() -> dict:
    return json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))


def _setting(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if value:
        return value
    for s in schema()["settings"]:
        if s["name"] == name:
            return s["default"] or ""
    return ""


def _int(name: str, low: int, high: int) -> int:
    raw = _setting(name)
    try:
        value = int(raw)
    except ValueError:
        raise SettingsError(f"{name} must be a whole number, not {raw!r}") from None
    if not low <= value <= high:
        raise SettingsError(f"{name} must be between {low} and {high}")
    return value


@dataclass(frozen=True)
class Settings:
    bootstrap: str
    zetaris_bootstrap: str
    topic_prefix: str
    partitions: int
    feed: str
    batch1: int
    batch2: int
    out_dir: str
    wait: int
    vendor: str
    product: str
    version: str

    @property
    def broker_name(self) -> str:
        v, p = self.vendor, self.product
        if v and p and v.lower() != p.lower():
            return f"{v} {p}"
        return v or p or "Kafka-compatible broker"


def load_settings() -> Settings:
    """Read the settings from the environment (load .env.local first with zetaris_sql.load_env)."""
    bootstrap = _setting("KAFKA_BOOTSTRAP")
    if not re.fullmatch(r"[^\s:]+:\d{1,5}", bootstrap):
        raise SettingsError("KAFKA_BOOTSTRAP must look like host:port (use the broker's IP address)")
    zb = _setting("ZETARIS_KAFKA_BOOTSTRAP") or bootstrap
    if not re.fullmatch(r"[^\s:]+:\d{1,5}", zb):
        raise SettingsError("ZETARIS_KAFKA_BOOTSTRAP must look like host:port")
    prefix = _setting("KAFKA_TOPIC")
    if not TOPIC_RE.match(prefix):
        raise SettingsError("KAFKA_TOPIC may hold only letters, digits and underscores (up to 60)")
    out_dir = _setting("STREAM_OUT_DIR").rstrip("/")
    if not PATH_RE.match(out_dir) or ".." in out_dir:
        raise SettingsError("STREAM_OUT_DIR must be an absolute path of letters, digits and _ . / -")
    feed = _setting("STREAM_FEED")
    if feed not in ("singapore-air-temperature", "synthetic"):
        raise SettingsError("STREAM_FEED must be singapore-air-temperature or synthetic")
    return Settings(bootstrap, zb, prefix, _int("KAFKA_PARTITIONS", 1, 12), feed, _int("STREAM_BATCH_1", 1, 5000),
                    _int("STREAM_BATCH_2", 0, 5000), out_dir, _int("STREAM_WAIT_SECONDS", 10, 1800),
                    _setting("KAFKA_BROKER_VENDOR"), _setting("KAFKA_BROKER_PRODUCT"), _setting("KAFKA_BROKER_VERSION"))


@dataclass(frozen=True)
class Names:
    """Everything one run creates. The run id is in every name, so two runs never share a topic,
    a stream or a checkpoint (Zetaris keeps a stream's checkpoint after a DROP, keyed by name)."""
    run_id: str
    topic: str
    source: str
    aggregation: str
    out_path: str


def new_run_id(now: datetime.datetime | None = None) -> str:
    return (now or datetime.datetime.now(datetime.timezone.utc)).strftime("%y%m%d%H%M%S")


def make_names(prefix: str, out_dir: str, run_id: str) -> Names:
    if not RUN_ID_RE.match(run_id):
        raise SettingsError("a run id is 3 to 20 lower-case letters and digits")
    source = f"st_{run_id}"
    return Names(run_id, f"{prefix}_{run_id}", source, f"{source}_out", f"{out_dir}/{source}")


def harness_version() -> str:
    """Which copy of the kit produced a report: the git commit, with a mark when the kit has local changes."""
    try:
        out = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short=12", "HEAD"], capture_output=True, text=True, timeout=10)
        if out.returncode == 0 and out.stdout.strip():
            dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", "systems/streaming"],
                                   capture_output=True, text=True, timeout=10).stdout.strip()
            return "git " + out.stdout.strip() + (" (modified)" if dirty else "")
    except (OSError, subprocess.SubprocessError):
        pass
    return "unknown"
