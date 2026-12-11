"""Static checks of the viewer template. Needs no browser, no broker and no Zetaris.

    python3 systems/streaming/scripts/check_viewer.py

It checks that the template renders; that a hostile broker name is escaped and never reaches the page as markup;
that nothing loads from another site; that the page never writes data into the document as markup (it builds the
page with textContent only); that every element id the script asks for exists; and that every {{token}} is filled.
Exit code 0 when everything holds.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import serve_viewer as sv  # noqa: E402

HOSTILE = '<script>alert(1)</script>"\'&'


def problems() -> list[str]:
    out: list[str] = []
    text = sv.TEMPLATE.read_text(encoding="utf-8")
    try:
        page = sv.render_page(text, "Acme", "Broker")
        sv.render_page(text, "", "")
        hostile = sv.render_page(text, HOSTILE[:30], "")
    except sv.RenderError as e:
        return [f"the template does not render: {e}"]
    if "Acme Broker" not in page:
        out.append("the broker name does not reach the page")
    if "<script>alert(1)" in hostile:
        out.append("a hostile broker name reached the page as markup")
    if re.search(r"https?://", text):
        out.append("the template names another site; the page may load nothing from one (CSP)")
    for bad in (".innerHTML", "insertAdjacentHTML", "document.write", "outerHTML", "eval(", "new Function"):
        if bad in text:
            out.append(f"the script uses {bad}; build the page with textContent")
    ids = set(re.findall(r'\bid="([^"]+)"', text))
    for used in set(re.findall(r'\$\("([^"]+)"\)', text)) | set(re.findall(r'getElementById\("([^"]+)"\)', text)):
        if used not in ids and not used.startswith(("tab-", "panel-")):
            out.append(f'the script asks for #{used}, which does not exist')
    for name in ("run", "live", "recipe"):
        if f"tab-{name}" not in ids or f"panel-{name}" not in ids:
            out.append(f"tab {name} has no matching panel")
    for m in re.finditer(r'url\("assets/([^"]+)"\)|src="assets/([^"]+)"', text):
        rel = m.group(1) or m.group(2)
        if sv.read_asset(rel) is None:
            out.append(f"the asset {rel} is not one the server can serve")
    if len(set(re.findall(r'\bid="([^"]+)"', text))) != len(re.findall(r'\bid="([^"]+)"', text)):
        out.append("an element id is used twice")
    return out


def main() -> int:
    found = problems()
    if found:
        print("FAIL:\n  " + "\n  ".join(found))
        return 1
    print("OK: the viewer renders, escapes names, loads nothing from another site, and every id it uses exists.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
