"""Build a test package of the streaming kit for one partner, and check it for leaks.

    python3 systems/streaming/scripts/package.py --dry-run             # build in memory, check, print; write nothing
    python3 systems/streaming/scripts/package.py --out tmp/streaming   # write <out>/<name>/ and the ZIP

It reads .env.local (or --env-file). Only these settings shape the package:

    PACKAGE_PARTNER        short name for the ZIP (letters, digits, hyphens), required
    KAFKA_BROKER_VENDOR    names baked into the documents, the viewer and .env.example (optional)
    KAFKA_BROKER_PRODUCT
    KAFKA_BROKER_VERSION   baked into .env.example (optional)
    PACKAGE_COMPOSE        evidence/compose files to ship, file name stems (optional; none by default)
    PACKAGE_DENY_WORDS     comma-separated words that must not appear anywhere (optional)

Any of these can be overridden on the command line, for one build, with --set NAME=value (repeatable), so one
.env.local can build a package for each broker. Every other value in .env.local (the key, the broker's address, the output folder, your login name, paths) is
never copied. It is collected so the build can prove it did not leak: the build fails, and writes nothing, if any
of them appears in any file, in memory or in the ZIP read back from disk.

The package keeps the repository's own paths, so every command in its documents runs the same in a package and
in the repository. The same inputs and date give the same ZIP, byte for byte.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import lib  # noqa: E402
import leaks  # noqa: E402
import serve_viewer as sv  # noqa: E402  (its render_page fills the broker's name into the viewer)
import settings_docs as sd  # noqa: E402
import zetaris_sql as z  # noqa: E402

KIT, ROOT = lib.KIT, lib.ROOT
HELPER_SCRIPTS = ["preflight.py", "zetaris_sql.py"]
SHARED = ["systems/object_stores/scripts/leaks.py"]  # the one helper the kit shares with the object store kit
DOCS = ["docs/guides/zetaris-lightning-sql-commands.md", "docs/guides/zetaris-lightning-sql-companion.md"]
MAINTAINER_SCRIPTS = {"package.py", "settings_docs.py", "check_viewer.py", "render.py"}  # repository only (render.py feeds the website)
ASSETS = {  # website/assets/<from> -> viewer/assets/<to>, copied unmodified
    "fonts/plus-jakarta-sans.ttf": "fonts/plus-jakarta-sans.ttf",
    "fonts/OFL.txt": "fonts/OFL.txt",
    "brand/zetaris-indigo.svg": "brand/zetaris-indigo.svg",
}
FORBIDDEN_NAMES = {".env", ".env.local", ".envrc", ".venv", "__pycache__", ".DS_Store", ".git", ".gitignore"}
FORBIDDEN_SUFFIXES = (".pyc", ".swp", ".swo", "~", ".pem", ".key")
SLUG = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?")
COMPOSE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,30}")
HEADER = "Zetaris streaming test package"
KEEP_ON_REBUILD = {".env.local", ".venv", "reports"}  # things a person adds to an unzipped package
REPO_ONLY_LINE = "<!--repo-only-->"
REPO_ONLY_START, REPO_ONLY_END = "<!--repo-only-start-->", "<!--repo-only-end-->"


OVERRIDABLE = {"PACKAGE_PARTNER", "PACKAGE_COMPOSE", "PACKAGE_DENY_WORDS", "KAFKA_BROKER_VENDOR", "KAFKA_BROKER_PRODUCT", "KAFKA_BROKER_VERSION"}


class BuildError(Exception):
    pass


read_env = leaks.read_env


class Config:
    """What shapes the package, validated."""

    def __init__(self, env: dict[str, str], partner: str | None, date: datetime.date) -> None:
        self.env = env
        self.partner = (partner or env.get("PACKAGE_PARTNER", "")).strip()
        if not SLUG.fullmatch(self.partner):
            raise BuildError("Set PACKAGE_PARTNER in .env.local (or pass --partner): lowercase letters, digits and hyphens, up to 40 characters.")
        self.date = date
        self.vendor = env.get("KAFKA_BROKER_VENDOR", "").strip()
        self.product = env.get("KAFKA_BROKER_PRODUCT", "").strip()
        self.version = env.get("KAFKA_BROKER_VERSION", "").strip()
        try:
            self.broker_name = sv.broker_name(self.vendor, self.product)
        except sv.RenderError as e:
            raise BuildError(str(e)) from e
        if len(self.version) > 40 or re.search(r"[\x00-\x1f\x7f]", self.version):
            raise BuildError("KAFKA_BROKER_VERSION must be at most 40 characters with no control characters.")
        self.compose = [c.strip() for c in env.get("PACKAGE_COMPOSE", "").split(",") if c.strip()]
        self.compose_inferred = False
        if "PACKAGE_COMPOSE" not in env and self.product:  # key off the broker's name: a product named X ships X.yml, when such a file exists
            stem = re.sub(r"[^a-z0-9]", "", self.product.lower())
            if (KIT / "evidence" / "compose" / f"{stem}.yml").is_file():
                self.compose, self.compose_inferred = [stem], True
        for c in self.compose:
            if not COMPOSE_NAME.fullmatch(c):
                raise BuildError(f"PACKAGE_COMPOSE entry {c!r} is not a file name stem.")
            if not (KIT / "evidence" / "compose" / f"{c}.yml").is_file():
                raise BuildError(f"PACKAGE_COMPOSE names {c}, but evidence/compose/{c}.yml does not exist.")
        self.deny = [w.strip() for w in env.get("PACKAGE_DENY_WORDS", "").split(",") if w.strip()]
        if any(len(w) < 2 for w in self.deny):
            raise BuildError("Each PACKAGE_DENY_WORDS entry must be at least 2 characters.")

    @property
    def top(self) -> str:
        return f"zetaris-{self.partner}-streaming-test"

    @property
    def zip_name(self) -> str:
        return f"{self.top}-{self.date:%Y%m%d}.zip"

    @property
    def overrides(self) -> dict[str, str]:
        return {k: v for k, v in {"KAFKA_BROKER_VENDOR": self.vendor, "KAFKA_BROKER_PRODUCT": self.product,
                                  "KAFKA_BROKER_VERSION": self.version}.items() if v}


def strip_repo_only(text: str) -> str:
    """The README without the parts about maintaining this repository, which name files a package lacks."""
    out, skipping = [], False
    for line in text.split("\n"):
        if line.strip() == REPO_ONLY_START:
            if skipping:
                raise BuildError("README.md has a repo-only block inside another")
            skipping = True
        elif line.strip() == REPO_ONLY_END:
            if not skipping:
                raise BuildError("README.md has a repo-only end without a start")
            skipping = False
        elif not skipping and not line.rstrip().endswith(REPO_ONLY_LINE):
            out.append(line)
    if skipping:
        raise BuildError("README.md has a repo-only start without an end")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out))


PATH_REF = re.compile(r"(?<![\w./<-])((?:scripts|systems|open_data|docs|website|reports|examples)/[A-Za-z0-9_./*<>{}-]*[A-Za-z0-9_])")
PATH_CHECKED = (".md", ".py", ".html", ".json", ".txt", ".example")
PATH_EXEMPT_FILES = {"MANIFEST.txt", "SHA256SUMS"}
PATH_EXEMPT_REFS = {
    ("scripts/zetaris_sql.py", "scripts/requirements.txt"),
    ("scripts/zetaris_sql.py", "systems/object_stores/requirements.txt"),  # a fallback branch, taken only where the file exists
    ("scripts/preflight.py", "systems/object_stores/settings.json"),  # the object store check, reported as missing when not run there
    ("docs/guides/zetaris-lightning-sql-companion.md", "open_data/usl"),
    ("docs/guides/zetaris-lightning-sql-companion.md", "open_data/rest_apis/sql/rate_limited/12_company_dns_create.sql"),
    # The shipped guides cite worked examples that live in the full repository; they are to read there.
    ("docs/guides/zetaris-lightning-sql-companion.md", "examples/help-app"),
    ("docs/guides/zetaris-lightning-sql-companion.md", "examples/help-app/docs"),
    ("docs/guides/zetaris-lightning-sql-companion.md", "examples/pudl-chart/query.sql"),
}
PATH_MADE_AT_RUN_TIME = ("reports",)


def dangling_paths(files: dict[str, bytes]) -> list[str]:
    """Paths a shipped document, script or message names but the package does not hold, as 'file: path'."""
    names = set(files)
    dirs = {"/".join(n.split("/")[:i]) for n in names for i in range(1, n.count("/") + 1)}
    bad: list[str] = []
    for name in sorted(files):
        if name in PATH_EXEMPT_FILES or not name.endswith(PATH_CHECKED):
            continue
        for m in PATH_REF.finditer(files[name].decode("utf-8", "replace")):
            ref = m.group(1)
            if any(c in ref for c in "<>{}*") or ref in names or ref in dirs or ref.split("/")[0] in PATH_MADE_AT_RUN_TIME:
                continue
            if (name, ref) in PATH_EXEMPT_REFS:
                continue
            bad.append(f"{name}: {ref}")
    return sorted(set(bad))


def kit_files(cfg: Config) -> dict[str, bytes]:
    base = "systems/streaming/"
    out: dict[str, bytes] = {}
    out[base + "requirements.txt"] = (KIT / "requirements.txt").read_bytes()
    out[base + "settings.json"] = (KIT / "settings.json").read_bytes()
    out[base + "README.md"] = strip_repo_only((KIT / "README.md").read_text(encoding="utf-8")).encode()
    for p in sorted((KIT / "scripts").glob("*.py")):
        if p.name not in MAINTAINER_SCRIPTS:
            out[base + "scripts/" + p.name] = p.read_bytes()
    out[base + "viewer/index.html.tmpl"] = (KIT / "viewer" / "index.html.tmpl").read_bytes()
    for p in sorted((KIT / "fixtures").glob("*")):
        out[base + "fixtures/" + p.name] = p.read_bytes()
    for name in cfg.compose:
        out[base + f"compose/{name}.yml"] = (KIT / "evidence" / "compose" / f"{name}.yml").read_bytes()
    return out


def compose_note(cfg: Config) -> str:
    if not cfg.compose:
        return "\nIf you need a broker to test against, start one the way your team normally does; the only requirement is the Kafka protocol on a port both computers can reach.\n"
    names = ", ".join(f"`systems/streaming/compose/{c}.yml`" for c in cfg.compose)
    return (f"\nA Docker Compose file to start the broker is in {names}. Its header says what it needs. Put `ADVERTISE_HOST=<this "
            "computer's IP address>` in a `.env.local` next to it, then `docker compose -f <file> --env-file .env.local up -d`.\n")


def package_readme(cfg: Config) -> str:
    return (f"# {HEADER}: {cfg.broker_name}\n\n"
            f"Built {cfg.date:%Y-%m-%d} for {cfg.partner}. This folder tests that Zetaris reads from {cfg.broker_name} as a streaming source and "
            "proves the result with counts at every hop.\n\n"
            "1. Follow [HOWTO.md](HOWTO.md), step by step.\n"
            "2. Read [systems/streaming/README.md](systems/streaming/README.md) for what each script does and what the report checks.\n\n"
            "Keep `.env.local` (your Zetaris key and the broker's address) out of any ZIP you send back. The reports in `reports/` are safe to send: "
            "every key, address, folder and login name is replaced by a placeholder, or the report is not written.\n")


def build_files(cfg: Config) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    files.update(kit_files(cfg))
    for name in HELPER_SCRIPTS:
        files["scripts/" + name] = (ROOT / "scripts" / name).read_bytes()
    for rel in SHARED + DOCS:
        files[rel] = (ROOT / rel).read_bytes()
    for src, dst in ASSETS.items():
        files["systems/streaming/viewer/assets/" + dst] = (ROOT / "website" / "assets" / src).read_bytes()
    howto = (KIT / "HOWTO.md.tmpl").read_text(encoding="utf-8")
    howto = howto.replace("{{BROKER_NAME}}", cfg.broker_name).replace("{{COMPOSE_NOTE}}", compose_note(cfg))
    files["HOWTO.md"] = howto.encode()
    files["README.md"] = package_readme(cfg).encode()
    files["systems/streaming/.env.example"] = sd.env_example(sd.load(), cfg.overrides).encode()
    files["systems/streaming/KIT_COMMIT"] = (kit_commit() + "\n").encode()
    files["MANIFEST.txt"] = manifest_text(cfg, files).encode()
    files["SHA256SUMS"] = "".join(f"{hashlib.sha256(files[n]).hexdigest()}  {n}\n" for n in sorted(files)).encode()
    return files


RENDERED = {"README.md", "HOWTO.md", "systems/streaming/.env.example"}


def kit_commit() -> str:
    """The commit this package is built from, with a mark when the kit has uncommitted changes (what harness_version reports)."""
    try:
        head = subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=10).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "systems/streaming"], cwd=ROOT, capture_output=True, text=True, timeout=10).stdout.strip()
        return head + (" (modified)" if dirty else "") if head else "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def git_state() -> str:
    try:
        head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=10).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "systems", "scripts", "docs/guides", "website/assets"],
                               cwd=ROOT, capture_output=True, text=True, timeout=10).stdout.strip()
        return f"{head} ({'with uncommitted changes' if dirty else 'clean'})" if head else "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def manifest_text(cfg: Config, files: dict[str, bytes]) -> str:
    lines = [HEADER, f"Built by systems/streaming/scripts/package.py on {cfg.date:%Y-%m-%d}",
             f"Partner: {cfg.partner}", f"Broker: {cfg.broker_name}", f"Source: {git_state()}",
             f"Files: {len(files) + 2} (including this file and SHA256SUMS)", "", "Contents:"]
    lines += [f"  {len(files[n]):>9,}  {n}" for n in sorted(files)]
    return "\n".join(lines) + "\n"


def forbidden_values(env: dict[str, str]) -> tuple[list[tuple[str, str]], list[str]]:
    """Every .env.local value that must not appear, as leaks defines it, plus the broker host."""
    values, short = leaks.forbidden_values(env, lib.schema())
    for key in ("KAFKA_BOOTSTRAP", "ZETARIS_KAFKA_BOOTSTRAP"):
        host = env.get(key, "").rsplit(":", 1)[0].strip()
        if len(host) >= leaks.MIN_IDENTITY and all(host != v for _, v in values):
            values.append((f"{key} (host)", host))
    return values, short


def leak_check(files: dict[str, bytes], values: list[tuple[str, str]], deny: list[str]) -> list[str]:
    problems: list[str] = []
    for name in sorted(files):
        parts = name.split("/")
        if any(p in FORBIDDEN_NAMES for p in parts) or name.endswith(FORBIDDEN_SUFFIXES):
            problems.append(f"{name}: a file that must never be in a package")
        data = files[name]
        low = data.lower()
        for label, value in values:
            if value.encode() in data:
                problems.append(f"{name}: contains the value of {label}")
        for word in deny:
            if word.lower().encode() in low:
                problems.append(f"{name}: contains the denied word {word!r}")
        if name in RENDERED:
            text = data.decode("utf-8", "replace")
            if "{{" in text or "<!--repo-only" in text:
                problems.append(f"{name}: an unresolved template token is left")
    return problems


def zip_bytes(files: dict[str, bytes], cfg: Config) -> bytes:
    stamp = (cfg.date.year, cfg.date.month, cfg.date.day, 0, 0, 0)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for name in sorted(files):
            info = zipfile.ZipInfo(f"{cfg.top}/{name}", date_time=stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o644 << 16
            zf.writestr(info, files[name])
    return buf.getvalue()


def read_back(data: bytes, cfg: Config) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        bad = zf.testzip()
        if bad:
            raise BuildError(f"the ZIP failed its own integrity check at {bad}")
        for info in zf.infolist():
            if not info.filename.startswith(cfg.top + "/"):
                raise BuildError(f"unexpected entry in the ZIP: {info.filename}")
            out[info.filename[len(cfg.top) + 1:]] = zf.read(info)
    return out


def write_tree(files: dict[str, bytes], dest: Path) -> None:
    marker = dest / "MANIFEST.txt"
    if dest.exists():
        if not (marker.is_file() and marker.read_text(encoding="utf-8", errors="replace").startswith(HEADER)):
            raise BuildError(f"{dest} exists and was not built by this script; move it away first.")
        for child in dest.iterdir():  # the person's own working files survive a rebuild
            if child.name in KEEP_ON_REBUILD:
                continue
            shutil.rmtree(child) if child.is_dir() and not child.is_symlink() else child.unlink()
    for name, data in files.items():
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def build(env: dict[str, str], partner: str | None, date: datetime.date, out_dir: Path, dry_run: bool, log=print) -> int:
    problems = sd.validate(sd.load())
    if problems:
        raise BuildError("settings.json has problems: " + "; ".join(problems))
    cfg = Config(env, partner, date)
    files = build_files(cfg)
    dangling = dangling_paths(files)
    if dangling:
        raise BuildError("the package names files it does not hold (fix the document or ship the file):\n  " + "\n  ".join(dangling))
    values, short = forbidden_values(env)
    found = leak_check(files, values, cfg.deny)
    zdata = zip_bytes(files, cfg)
    found += [f"(ZIP) {p}" for p in leak_check(read_back(zdata, cfg), values, cfg.deny)]

    log(f"Package    {cfg.top}  ({cfg.date:%Y-%m-%d})")
    log(f"Broker     {cfg.broker_name}" + (f" {cfg.version}" if cfg.version else ""))
    log(f"Files      {len(files)}, {sum(len(v) for v in files.values()) / 1024:,.0f} KB; ZIP {len(zdata) / 1024:,.0f} KB"
        + (f"; compose: {', '.join(cfg.compose)}{' (from the broker name)' if cfg.compose_inferred else ''}" if cfg.compose else "; no compose file"))
    log(f"Checked    {len(values)} value(s) from .env.local and {len(cfg.deny)} denied word(s) against every file and the ZIP")
    if short:
        log(f"Skipped    too short to check reliably: {', '.join(short)}")
    if found:
        log("\nLEAK CHECK FAILED. Nothing was written.")
        for p in found:
            log("  " + p)
        return 1
    log("Leak check passed.")
    if dry_run:
        log("\nDry run: nothing was written. Files:")
        for n in sorted(files):
            log(f"  {len(files[n]):>9,}  {n}")
        return 0

    out_dir.mkdir(parents=True, exist_ok=True)
    tree, zpath = out_dir / cfg.top, out_dir / cfg.zip_name
    write_tree(files, tree)
    zpath.write_bytes(zdata)
    again = leak_check(read_back(zpath.read_bytes(), cfg), values, cfg.deny)
    if again:  # defense in depth: the file on disk, not just the bytes in memory
        zpath.unlink()
        shutil.rmtree(tree, ignore_errors=True)
        log("\nLEAK CHECK FAILED on the written ZIP; it was deleted.")
        for p in again:
            log("  " + p)
        return 1
    log(f"\nWrote      {tree}/")
    log(f"Wrote      {zpath}")
    log(f"SHA-256    {hashlib.sha256(zdata).hexdigest()}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env-file", help="settings file (default: .env.local in the repository root or top-level checkout)")
    ap.add_argument("--partner", help="override PACKAGE_PARTNER")
    ap.add_argument("--date", help="build date YYYYMMDD (default: today); the same date gives the same ZIP")
    ap.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                    help="override one of: " + ", ".join(sorted(OVERRIDABLE)) + " (repeatable)")
    ap.add_argument("--out", default=str(ROOT / "dist"), help="output folder (default: dist/)")
    ap.add_argument("--dry-run", action="store_true", help="build and check in memory, write nothing")
    a = ap.parse_args()
    env_file = Path(a.env_file) if a.env_file else next((p for p in z.env_file_candidates() if p.is_file()), None)
    if not env_file or not env_file.is_file():
        print("No .env.local found. Create one, or pass --env-file.", file=sys.stderr)
        return 2
    try:
        date = datetime.datetime.strptime(a.date, "%Y%m%d").date() if a.date else datetime.date.today()
        print(f"Settings   {env_file}")
        env = read_env(env_file)
        for item in a.set:
            name, sep, value = item.partition("=")
            if not sep or name not in OVERRIDABLE:
                raise BuildError(f"--set takes NAME=VALUE with NAME one of: {', '.join(sorted(OVERRIDABLE))}")
            env[name] = value
            print(f"Override   {name} (from the command line)")
        return build(env, a.partner, date, Path(a.out), a.dry_run)
    except (BuildError, ValueError) as e:
        print(f"Cannot build: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
