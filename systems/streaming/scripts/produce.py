"""Create the run's topic and send the test messages to it, with a real Kafka client.

    .venv/bin/python systems/streaming/scripts/produce.py --run-id demo --create-topic --first-id 1 --count 50
    .venv/bin/python systems/streaming/scripts/produce.py --run-id demo --first-id 51 --count 25      # a second batch
    .venv/bin/python systems/streaming/scripts/produce.py --run-id demo --delete-topic

The topic is `<KAFKA_TOPIC>_<run id>`, the same one stream.py registers. Messages come from the feed (feed.py)
with ids that count up from --first-id, so any two batches never repeat an id. Plain text, no authentication.
Needs kafka-python: .venv/bin/pip install -r systems/streaming/requirements.txt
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


class KafkaError(RuntimeError):
    pass


class KafkaOps:
    """What the report needs from a broker, over the Kafka protocol. Tests replace this with a fake."""

    def __init__(self, bootstrap: str) -> None:
        self.bootstrap = bootstrap
        try:
            import kafka  # noqa: F401
        except ImportError as e:
            raise KafkaError("kafka-python is not installed. Run: .venv/bin/pip install -r systems/streaming/requirements.txt") from e

    def create_topic(self, topic: str, partitions: int) -> str:
        from kafka.admin import KafkaAdminClient, NewTopic
        from kafka.errors import TopicAlreadyExistsError
        admin = KafkaAdminClient(bootstrap_servers=self.bootstrap, request_timeout_ms=20000)
        try:
            admin.create_topics([NewTopic(topic, num_partitions=partitions, replication_factor=1)])
            return "created"
        except TopicAlreadyExistsError:
            return "exists"
        except Exception as e:  # noqa: BLE001
            raise KafkaError(f"could not create the topic: {type(e).__name__}: {e}") from e
        finally:
            admin.close()

    def delete_topic(self, topic: str) -> None:
        from kafka.admin import KafkaAdminClient
        admin = KafkaAdminClient(bootstrap_servers=self.bootstrap, request_timeout_ms=20000)
        try:
            admin.delete_topics([topic])
        except Exception as e:  # noqa: BLE001
            raise KafkaError(f"could not delete the topic: {type(e).__name__}: {e}") from e
        finally:
            admin.close()

    def send(self, topic: str, msgs: list[dict]) -> dict:
        from kafka import KafkaProducer
        prod = None
        try:
            prod = KafkaProducer(bootstrap_servers=self.bootstrap, acks="all", request_timeout_ms=15000)
            futures = [prod.send(topic, key=str(m["id"]).encode(), value=json.dumps(m, separators=(",", ":")).encode()) for m in msgs]
            prod.flush(30)
            for f in futures:
                f.get(timeout=10)
        except Exception as e:  # noqa: BLE001
            raise KafkaError(f"could not send: {type(e).__name__}: {e}") from e
        finally:
            if prod is not None:
                prod.close()
        return feed.summary(msgs)

    def end_offsets(self, topic: str) -> tuple[int, int]:
        """(messages on the topic, partitions): the sum of end minus beginning offsets."""
        from kafka import KafkaConsumer, TopicPartition
        c = None
        try:
            c = KafkaConsumer(bootstrap_servers=self.bootstrap, request_timeout_ms=15000)
            parts = sorted(c.partitions_for_topic(topic) or [])
            tps = [TopicPartition(topic, p) for p in parts]
            begin, end = c.beginning_offsets(tps), c.end_offsets(tps)
            return sum(end[tp] - begin[tp] for tp in tps), len(parts)
        except Exception as e:  # noqa: BLE001
            raise KafkaError(f"could not read the topic's offsets: {type(e).__name__}: {e}") from e
        finally:
            if c is not None:
                c.close()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--create-topic", action="store_true")
    ap.add_argument("--delete-topic", action="store_true")
    ap.add_argument("--first-id", type=int, default=1)
    ap.add_argument("--count", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true", help="print what would be sent and send nothing")
    ap.add_argument("--env-file")
    a = ap.parse_args()
    import zetaris_sql as z
    z.load_env(a.env_file)
    try:
        st = lib.load_settings()
        names = lib.make_names(st.topic_prefix, st.out_dir, a.run_id)
        msgs = feed.messages(feed.readings_for(st.feed), a.first_id, a.count) if a.count else []
    except (lib.SettingsError, ValueError, OSError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    print(f"Topic {names.topic}: {len(msgs)} message(s) from id {a.first_id}" + (f"; first {json.dumps(msgs[0])}" if msgs else ""))
    if a.dry_run:
        print("Dry run: nothing sent.")
        return 0
    try:
        ops = KafkaOps(st.bootstrap)
        if a.create_topic:
            print("Topic", ops.create_topic(names.topic, st.partitions))
        if msgs:
            s = ops.send(names.topic, msgs)
            n, parts = ops.end_offsets(names.topic)
            print(f"Sent {s['count']} messages, id sum {s['id_sum']}. The topic now holds {n} across {parts} partition(s).")
        if a.delete_topic:
            ops.delete_topic(names.topic)
            print("Topic deleted")
    except KafkaError as e:
        print(f"FAIL  {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
