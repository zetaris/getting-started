# Streaming test report: Redpanda Data Redpanda

**Result: PASS**. Source (Zetaris reads from it): **PASS**. Sink (Zetaris writes to it): **FAIL**.

Broker version: v26.3.2. Partitions: 1. Feed: singapore-air-temperature. Zetaris 2.4.3.1 over rest. Kit git cf8606047a5a. Generated 2026-12-11T21:01:28Z.

## Checks

| Check | Status | Detail |
|---|---|---|
| `broker.probe` The broker answers a Kafka client | PASS | 46 Kafka APIs; Produce v0..v10, Fetch v4..v16 |
| `zetaris.connect` Zetaris answers over REST | PASS | SELECT 1 returned 1 |
| `broker.topic` The run's topic is created | PASS | topic created with 1 partition(s) |
| `stream.register` Zetaris registers the topic as a streaming source | PASS | registered; Zetaris reached the broker and read the topic |
| `stream.aggregate` Zetaris starts the continuous query | PASS | the query is running |
| `data.batch1` First batch: the counts match at Zetaris | PASS | 50 rows, 50 distinct ids, id sum 1275, after 11s |
| `data.batch2` Second batch, sent while the query runs: the counts match | PASS | 75 rows, 75 distinct ids, id sum 2850, after 11s |
| `broker.offsets` The topic holds exactly what was sent | PASS | 75 messages across 1 partition(s) |
| `output.readback` Zetaris reads the Parquet back from the output folder: the counts match | PASS | 75 rows, 75 distinct ids, id sum 2850, read back from the output |
| `sink.probe` Zetaris Kafka output format (OUTPUT_FORMAT KAFKA) (not required) | INFO | not offered: HTTP 400: {"msg":"Unsupported aggregation table type: KAFKA"} |
| `cleanup` Cleanup (not required) | PASS | the query, the source and the topic are removed |

## Counts at every hop

| Hop | Rows | Distinct ids | Id sum |
|---|---|---|---|
| Sent | 75 | 75 | 2850 |
| Topic | 75 |  |  |
| Zetaris | 75 | 75 | 2850 |
| Output files | 75 | 75 | 2850 |

## Observations

- Zetaris keeps a stream's checkpoint on the Zetaris host after the stream is dropped, and a local Parquet output too. It is named after this run's id, so it cannot disturb another run; delete it by hand to reclaim the space.
