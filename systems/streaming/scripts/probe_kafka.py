"""Ask a broker which Kafka APIs and versions it speaks, with no Kafka client installed.

    python3 systems/streaming/scripts/probe_kafka.py                       # uses KAFKA_BOOTSTRAP from .env.local
    python3 systems/streaming/scripts/probe_kafka.py --bootstrap host:9092

Sends one ApiVersions (v0) request over a plain socket and prints the result: the compatibility fact to
record. Run it also from the host that runs Zetaris, since that is where the broker must be reachable.
Standard library only. Exit code 0 when Produce, Fetch, Metadata and ApiVersions are all offered.
"""

from __future__ import annotations

import argparse
import os
import socket
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = {0: "Produce", 1: "Fetch", 2: "ListOffsets", 3: "Metadata", 8: "OffsetCommit", 9: "OffsetFetch",
         10: "FindCoordinator", 11: "JoinGroup", 12: "Heartbeat", 13: "LeaveGroup", 14: "SyncGroup",
         17: "SaslHandshake", 18: "ApiVersions", 19: "CreateTopics", 20: "DeleteTopics", 22: "InitProducerId",
         36: "SaslAuthenticate"}
CORE = (0, 1, 3, 18)


def _read(s: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = s.recv(n - len(buf))
        if not chunk:
            raise RuntimeError("connection closed early")
        buf += chunk
    return buf


def api_versions(host: str, port: int, timeout: float = 8.0) -> dict[int, tuple[int, int]]:
    client = b"zetaris-probe"
    body = struct.pack(">hhi", 18, 0, 7) + struct.pack(">h", len(client)) + client
    with socket.create_connection((host, port), timeout=timeout) as s:
        s.settimeout(timeout)
        s.sendall(struct.pack(">i", len(body)) + body)
        size = struct.unpack(">i", _read(s, 4))[0]
        if not 10 <= size <= 1_000_000:
            raise RuntimeError("the reply is not a Kafka reply")
        data = _read(s, size)
    corr, err, n = struct.unpack(">ihi", data[:10])
    if corr != 7:
        raise RuntimeError("unexpected correlation id: this is not a Kafka reply")
    if err:
        raise RuntimeError(f"broker returned error code {err}")
    out, pos = {}, 10
    for _ in range(n):
        key, lo, hi = struct.unpack(">hhh", data[pos:pos + 6])
        out[key] = (lo, hi)
        pos += 6
    return out


def probe(bootstrap: str) -> dict[int, tuple[int, int]]:
    host, port = bootstrap.rsplit(":", 1)
    return api_versions(host, int(port))


def core_missing(apis: dict[int, tuple[int, int]]) -> list[str]:
    return [NAMES[k] for k in CORE if k not in apis]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bootstrap", default="", help="host:port (default: KAFKA_BOOTSTRAP from .env.local or the environment)")
    a = ap.parse_args()
    boot = a.bootstrap
    if not boot:
        sys.path.insert(0, HERE)
        import lib  # noqa: F401  (puts scripts/ on the path)
        import zetaris_sql as z
        z.load_env()
        boot = os.environ.get("KAFKA_BOOTSTRAP", "")
    if not boot or ":" not in boot:
        print("Give --bootstrap host:port, or set KAFKA_BOOTSTRAP in .env.local", file=sys.stderr)
        return 2
    try:
        apis = probe(boot)
    except (OSError, RuntimeError) as e:
        print(f"FAIL  the broker did not answer: {e}")
        return 1
    print(f"OK    the broker answered ApiVersions; {len(apis)} APIs")
    for key in sorted(apis):
        print(f"  {key:>3}  {NAMES.get(key, '-'):<16} v{apis[key][0]}..v{apis[key][1]}")
    missing = core_missing(apis)
    print("Core APIs (Produce, Fetch, Metadata, ApiVersions):", "present" if not missing else "MISSING " + ", ".join(missing))
    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
