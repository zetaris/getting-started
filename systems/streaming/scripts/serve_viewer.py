"""Serve the streaming viewer, so a tester can see that their run worked.

A browser cannot hold your API key, so this small local server sits between the page and Zetaris. It renders
viewer/index.html.tmpl for each page request and serves three things:

  * GET /api/report/latest   the newest report from reports/ (written by report.py), so the Run tab shows your own
                             run without a file picker. Only a file named like report.py names them, at most 1 MB,
                             parsed as a streaming report, and checked again against every value in .env.local
                             before it is sent; a report that fails any of this is refused, not served.
  * POST /api/query          one read-only statement over REST, for the Live tab.
  * GET /assets/...          three named files: the font, its licence and the Zetaris logo.

Safety, by design: it listens on 127.0.0.1 only; the key stays on the server; only SELECT, WITH, SHOW, DESCRIBE,
EXPLAIN and LIST are accepted, one statement per call (unless you pass --allow-write); requests must carry the
page's own header, so another website open in your browser cannot send queries through it; and the page may load
nothing from another site (Content-Security-Policy).

    .venv/bin/python systems/streaming/scripts/serve_viewer.py      # then open http://127.0.0.1:8766
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import lib  # noqa: E402
import leaks  # noqa: E402
import zetaris_sql as z  # noqa: E402
from serve_viewer_shared import check_statement  # noqa: E402

VIEWER_DIR = lib.KIT / "viewer"
TEMPLATE = VIEWER_DIR / "index.html.tmpl"
ASSET_DIRS = [VIEWER_DIR / "assets", lib.ROOT / "website" / "assets"]
ASSETS = {"fonts/plus-jakarta-sans.ttf": "font/ttf", "fonts/OFL.txt": "text/plain; charset=utf-8",
          "brand/zetaris-indigo.svg": "image/svg+xml"}
CSP = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src 'self' data:; "
       "font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
NAME_KEYS = ("KAFKA_BROKER_VENDOR", "KAFKA_BROKER_PRODUCT")
HEADER = "X-Stream-Viewer"
MAX_BODY = 64 * 1024
MAX_REPORT = 1024 * 1024
MAX_NAME = 60
REPORT_NAME = re.compile(r"[a-z0-9][a-z0-9-]*-\d{8}-\d{6}\.json")
REPORT_KIND = "zetaris-streaming-report"


class RenderError(ValueError):
    pass


def broker_name(vendor: str, product: str) -> str:
    vendor, product = (vendor or "").strip(), (product or "").strip()
    for label, v in (("vendor", vendor), ("product", product)):
        if len(v) > MAX_NAME or re.search(r"[\x00-\x1f\x7f]", v):
            raise RenderError(f"the broker {label} must be at most {MAX_NAME} characters and hold no control characters")
    if vendor and product and vendor.lower() != product.lower():
        return f"{vendor} {product}"
    return vendor or product or "your Kafka-compatible broker"


def render_page(template: str, vendor: str = "", product: str = "") -> str:
    """The page with the broker's name filled in and escaped. Fails, rather than leaving a token behind."""
    out = template.replace("{{BROKER_NAME}}", html.escape(broker_name(vendor, product), quote=True)) \
                  .replace("{{KIT_VERSION}}", str(lib.schema()["version"]))
    if "{{" in out:
        raise RenderError("the template still holds an unfilled {{token}}")
    return out


def read_names(env_file: Path | None, shell: dict[str, str]) -> tuple[str, str]:
    """The two display names. A value set in the shell wins; otherwise the file is read now, so edits show up."""
    found: dict[str, str] = {}
    if env_file and env_file.is_file():
        for k, v in leaks.read_env(env_file).items():
            if k in NAME_KEYS:
                found[k] = v
    got = {k: shell.get(k) or found.get(k, "") for k in NAME_KEYS}
    return got["KAFKA_BROKER_VENDOR"], got["KAFKA_BROKER_PRODUCT"]


def read_asset(rel: str) -> tuple[bytes, str] | None:
    ctype = ASSETS.get(rel)  # exact names only, so no path can reach another file
    if not ctype:
        return None
    for d in ASSET_DIRS:
        f = d / rel
        if f.is_file():
            return f.read_bytes(), ctype
    return None


def forbidden(env_file: Path | None) -> list[tuple[str, str]]:
    schema = lib.schema()
    env = leaks.read_env(env_file) if env_file and env_file.is_file() else {}
    env.update({s["name"]: os.environ[s["name"]] for s in schema["settings"] if os.environ.get(s["name"])})
    values = leaks.forbidden_values(env, schema)[0]
    for boot in (env.get("KAFKA_BOOTSTRAP", ""), env.get("ZETARIS_KAFKA_BOOTSTRAP", "")):
        host = boot.rsplit(":", 1)[0]
        if len(host) >= 5 and ("host", host) not in values:
            values.append(("broker host", host))
    return values


def latest_report(reports_dir: Path, values: list[tuple[str, str]]) -> tuple[int, dict]:
    try:
        files = [f for f in reports_dir.iterdir() if REPORT_NAME.fullmatch(f.name) and f.is_file() and not f.is_symlink()]
    except OSError:
        files = []
    if not files:
        return 404, {"ok": False, "error": "No report yet. Run report.py first."}
    f = max(files, key=lambda p: (p.stat().st_mtime, p.name))
    if f.stat().st_size > MAX_REPORT:
        return 422, {"ok": False, "error": f"{f.name} is larger than 1 MB, so it is not served."}
    text = f.read_text(encoding="utf-8", errors="replace")
    try:
        doc = json.loads(text)
    except ValueError:
        return 422, {"ok": False, "error": f"{f.name} is not valid JSON."}
    if not isinstance(doc, dict) or doc.get("kind") != REPORT_KIND:
        return 422, {"ok": False, "error": f"{f.name} is not a streaming report."}
    hits = leaks.found_in(text, values)
    if hits:
        return 409, {"ok": False, "error": f"{f.name} was not served: it still contains values from .env.local ({', '.join(hits)}). Delete it and run report.py again."}
    return 200, {"ok": True, "name": f.name, "report": doc}


class App:
    def __init__(self, open_channel, allow_write: bool, row_limit: int) -> None:
        self.open_channel, self.allow_write, self.row_limit = open_channel, allow_write, row_limit
        self.channel = None

    def channel_ready(self):
        if self.channel is None:
            self.channel = self.open_channel()
        return self.channel

    def run(self, sql: str, limit) -> dict:
        sql = check_statement(sql, self.allow_write)
        limit = max(1, min(int(limit or self.row_limit), 5000))
        started = time.time()
        try:
            res = self.channel_ready().run(sql, limit + 1)
        except z.ZetarisError:
            self.channel = None  # reopen next time, in case the connection dropped
            raise
        rows = res.rows
        truncated = len(rows) > limit
        rows = rows[:limit]
        columns = (res.columns or [f"col{i + 1}" for i in range(len(rows[0]))]) if rows else (res.columns or [])
        return {"ok": True, "columns": columns,
                "rows": [[None if v is None else (v if isinstance(v, (int, float, bool)) else str(v)) for v in r] for r in rows],
                "rowCount": len(rows), "truncated": truncated, "limit": limit, "ms": int((time.time() - started) * 1000)}


def make_handler(app: App, port: int, env_file: Path | None, shell: dict[str, str], reports_dir: Path):
    class Handler(BaseHTTPRequestHandler):
        server_version = "StreamViewer/1"

        def log_message(self, fmt, *args):  # one short line per request, never the SQL
            sys.stderr.write("  %s %s\n" % (self.command, self.path.split("?")[0]))

        def _send(self, code: int, body: bytes, ctype: str, page: bool = False, asset: bool = False) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if asset:  # an SVG opened on its own must not run anything
                self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
            if page:
                self.send_header("Content-Security-Policy", CSP)
                self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj: dict) -> None:
            self._send(code, json.dumps(obj).encode(), "application/json")

        def _host_ok(self) -> bool:
            return (self.headers.get("Host") or "").split(":")[0] in ("127.0.0.1", "localhost")

        def do_GET(self):
            path = self.path.split("?")[0]
            if not self._host_ok():
                return self._json(403, {"ok": False, "error": "Open the viewer at http://127.0.0.1:%d" % port})
            if path in ("/", "/index.html"):
                try:
                    page = render_page(TEMPLATE.read_text(encoding="utf-8"), *read_names(env_file, shell))
                except RenderError as e:
                    return self._json(500, {"ok": False, "error": f"Cannot render the viewer: {e}"})
                except OSError:
                    return self._json(404, {"ok": False, "error": "viewer/index.html.tmpl is missing"})
                return self._send(200, page.encode("utf-8"), "text/html; charset=utf-8", page=True)
            if path.startswith("/assets/"):
                asset = read_asset(path[len("/assets/"):])
                return self._send(200, asset[0], asset[1], asset=True) if asset else self._json(404, {"ok": False, "error": "Not found"})
            if path == "/api/report/latest":
                if self.headers.get(HEADER) != "1":
                    return self._json(403, {"ok": False, "error": "Forbidden"})
                code, body = latest_report(reports_dir, forbidden(env_file))
                return self._json(code, body)
            if path == "/api/health":
                return self._json(200, {"ok": True, "readOnly": not app.allow_write})
            return self._json(404, {"ok": False, "error": "Not found"})

        def do_POST(self):
            if self.path.split("?")[0] != "/api/query":
                return self._json(404, {"ok": False, "error": "Not found"})
            if not self._host_ok() or self.headers.get(HEADER) != "1":
                return self._json(403, {"ok": False, "error": "Forbidden"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > MAX_BODY:
                    raise ValueError("Request body is empty or too large.")
                body = json.loads(self.rfile.read(n).decode("utf-8"))
                return self._json(200, app.run(str(body.get("sql", "")), body.get("limit")))
            except ValueError as e:
                return self._json(400, {"ok": False, "error": str(e)})
            except z.ZetarisError as e:
                return self._json(502, {"ok": False, "error": str(e)})
            except Exception as e:  # keep the server alive; show the reason in the viewer
                return self._json(500, {"ok": False, "error": f"{type(e).__name__}: {e}"[:400]})

    return Handler


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--limit", type=int, default=500, help="default rows returned (max 5000)")
    ap.add_argument("--reports", default=str(lib.ROOT / "reports"), help="folder holding the reports (default: reports/)")
    ap.add_argument("--env-file", help="settings file (default: .env.local)")
    ap.add_argument("--allow-write", action="store_true", help="also allow statements that change the instance")
    a = ap.parse_args()

    shell = {k: os.environ[k] for k in NAME_KEYS if os.environ.get(k)}  # before .env.local is loaded
    env = z.load_env(a.env_file)
    try:
        render_page(TEMPLATE.read_text(encoding="utf-8"), *read_names(env, shell))
    except (RenderError, OSError) as e:
        print(f"Cannot render the viewer: {e}", file=sys.stderr)
        return 2
    app = App(lambda: z.open_channel("rest"), a.allow_write, a.limit)
    try:
        app.run("SELECT 1", 1)
    except (z.ZetarisError, ValueError, SystemExit) as e:
        print(f"Cannot connect over REST: {e}", file=sys.stderr)
        return 2
    srv = HTTPServer(("127.0.0.1", a.port), make_handler(app, a.port, env, shell, Path(a.reports)))
    print(f"Connected over REST (settings from {env or 'the environment'}).", flush=True)
    print(f"Mode: {'READ-WRITE' if a.allow_write else 'read-only'}.  Viewer: http://127.0.0.1:{a.port}   (Ctrl+C to stop)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
