# Compose files for the brokers that were tested

One Docker Compose file per broker, so a tester can reproduce a setup. They live under `evidence/` because they name the
products: the rest of the kit names no vendor. Each file's header says what it needs and what was verified, with the date.

| File | Broker | Status |
|---|---|---|
| `redpanda.yml` | Redpanda v26.3.2, port 19092 | Verified, 10-11 December 2026 |
| `nisshi.yml` | Nisshi 0.9.0, port 9092, SQLite storage | Verified, 11 December 2026 |
| `automq-s3.yml` | AutoMQ 1.7.3, port 9092, data on an S3-compatible store you already run | Verified, 11 December 2026 |
| `automq-minio.yml` | AutoMQ with a bundled MinIO | Not run by the kit |
| `kafka.yml` | Apache Kafka 3.9.1, KRaft | Not run yet; the baseline to add |

Every file reads `ADVERTISE_HOST` (the host's IP address, never a `.lan` name: the Zetaris containers cannot resolve those)
from the `.env.local` next to it. The Compose files are for the machine that runs the broker; the kit's own `.env.local`
(on the machine that runs the scripts) needs `KAFKA_BOOTSTRAP` set to that IP and the broker's port. Run one broker at a
time on a host, since most of them want port 9092.
