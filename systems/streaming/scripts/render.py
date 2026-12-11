"""Fill the {{TOKENS}} in the step-by-step guide with generic wording, for the website.

The packager fills the same template with the name of the broker being tested. The website has no broker, so it gets
the generic name and a note that points at the repository's Compose files. Standard library only.

    python3 systems/streaming/scripts/render.py systems/streaming/HOWTO.md.tmpl
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

TOKEN = re.compile(r"\{\{\s*([A-Z_]+)\s*\}\}")
VALUES = {
    "BROKER_NAME": "your Kafka-compatible broker",
    "COMPOSE_NOTE": ("\nIf you need a broker to test against, start one the way your team normally does; the only requirement is the "
                     "Kafka protocol on a port both computers can reach. Docker Compose files for three brokers are in "
                     "`systems/streaming/evidence/compose/` (their header says what each needs). Put `ADVERTISE_HOST=<this computer's "
                     "IP address>` in a `.env.local` next to the file, then `docker compose -f <file> --env-file .env.local up -d`.\n"),
}


def render(text: str) -> str:
    def sub(m: re.Match) -> str:
        if m.group(1) not in VALUES:
            raise ValueError(f"unknown token {{{{{m.group(1)}}}}}")
        return VALUES[m.group(1)]

    out = TOKEN.sub(sub, text)
    if "{{" in out:
        raise ValueError("a '{{' is left in the result")
    return out.replace("# your Kafka-compatible broker streaming test", "# Kafka-compatible broker streaming test", 1)  # a heading starts with a capital


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        sys.stdout.write(render(Path(sys.argv[1]).read_text(encoding="utf-8")))
    except (ValueError, OSError) as e:
        print("render error:", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
