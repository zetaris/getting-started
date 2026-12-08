# Help app: a RAG example you run yourself

The [help app](../../examples/help-app/README.md) is a worked example of retrieval-augmented generation (RAG) on Zetaris. It indexes this repository's Markdown and SQL, plus a snapshot of the Zetaris Kbase, and answers questions about them. You can use it from a web page or from a coding agent over MCP. Most of the work runs inside Zetaris pipelines. The app cuts the files into segments, reranks the results, and serves the pages.

Nothing is hosted. You run it on your own machine against your own Zetaris instance. This page tells you what it does and what to expect. The [example's README](../../examples/help-app/README.md) has the full setup, and [section 9 of the SQL companion guide](zetaris-lightning-sql-companion.md#9-rag-on-zetaris-chunking-embeddings-search-and-answers) covers the pipeline rules it relies on.

> **Status.** The app was built and tested on Zetaris Lightning 2.4.3.1 in local Docker, with Milvus, Postgres and an Ollama server on another machine on the same network. The sample results below come from one run on 2026-12-08 against an index of 2,845 segments. Expect different numbers on a different corpus, model or machine. [S]

## What you get

| Mode | What it does | Calls the model? |
| --- | --- | --- |
| **Search** | Ranks passages from the index for a question and links to the file or Kbase page. | No |
| **Answer** | Writes an answer from the top passages and cites them. It offers a pinned answer first when a close one exists. | Yes, unless a pinned answer is used |
| **Example** | Writes a new SQL example based on the repo's scripts. Zetaris `EXPLAIN` checks `SELECT` and `WITH` queries; nothing is executed. | Yes |
| **Docs** | Browse and search the indexed files. | No |
| **Pinned** | Answers people chose to keep, ordered by likes. A pin is flagged when a file it cites changes. | No |
| **Status** (`/admin`) | Checks Zetaris, the saved relations, the USL, Milvus and the model, and shows the last ingest. | Lists models only |

A coding agent gets the same functions over MCP at `POST /api/mcp`. See [Use it from a coding agent](#use-it-from-a-coding-agent).

## How it is built

| Step | Where it runs |
| --- | --- |
| Cut each file into segments of about 1,000 characters, at headings | App (Deno). The Chunking node puts its `REPO/FILE` header on a document's first chunk only, so the app does the split itself. |
| Embed and write to Milvus | Zetaris pipeline `SQLTable → Chunking → Embedding → VectorStoreSink`, model `e5-small-v2` |
| Create the Milvus collection | App, through the Milvus REST API. The sink does not create it. |
| Search for a question | Zetaris `VectorStoreSearch`, a new unsaved pipeline for each question |
| Rerank the hits | App: similarity plus a small keyword bonus |
| Write an answer or an example | Zetaris LLM node, calling Ollama |
| Check generated SQL | Zetaris `EXPLAIN` |
| Doc catalog, pins, logs | Postgres, read and written through Zetaris, with a USL (`help_usl`) and a data mart (`help_mart`) over it |

The [README's "How it works"](../../examples/help-app/README.md#how-it-works) has diagrams of both flows.

## What you need

- A Zetaris instance you can reach over REST, with a REST key in `.env.local` (see [Connect to Zetaris](../connections/README.md)).
- Deno 2.9 or later.
- Docker, for Milvus, Postgres and the app (one compose file).
- An Ollama server, only for Answer and Example. Search works without one. The Zetaris containers must be able to reach it.

Indexing this repository took about 6 minutes in the setup above. The [README's quick start](../../examples/help-app/README.md#quick-start) has the steps, and `deno task help:doctor` checks what is still missing without changing anything.

## Use it from a coding agent

Start the app, then add its MCP endpoint to your editor's MCP settings:

```json
{
  "mcpServers": {
    "zetaris-help": { "url": "http://127.0.0.1:8000/api/mcp" }
  }
}
```

| Tool | Input | Returns | Model call |
| --- | --- | --- | --- |
| `search_help` | `question` | Ranked sources with an excerpt, section and score, plus any past answers to similar questions | No |
| `read_help` | `files` (up to 3, from `search_help`) | Title and full text of each file, or a null body when the file is not in the catalog | No |
| `answer_help` | `question`, optional `fresh` | An answer with sources, or a close pinned answer instead (unless `fresh` is true) | Yes, unless pinned |
| `example_sql` | `request` | Generated SQL, notes, a check status and the source scripts | Yes |

There is no authentication. Each POST is one JSON-RPC message. An agent can identify itself with an `X-Help-Actor: agent:<16 hex digits>` header, which is used to label its rows in the activity log. Your `ZETARIS_API_KEY` stays on the server and is never part of these calls.

## Sample results

These are calls made through the MCP endpoint on 2026-12-08, one run each. Times are round trips from a second machine on the same network. [S]

### Search

A request and the first source returned:

```bash
curl -s http://127.0.0.1:8000/api/mcp -H 'Content-Type: application/json' \
  -H 'X-Help-Actor: agent:5a3c0e1f9b2d4a67' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"search_help","arguments":{"question":"How do I onboard a REST API source?"}}}'
```

```json
{
  "file": "open_data/rest_apis/HOWTO.md",
  "section": "HOWTO: onboard these REST API sources into Zetaris",
  "score": 0.9369,
  "excerpt": "- `sql/deprecated/` — scripts that a newer script replaced …",
  "docHref": "/docs/open_data/rest_apis/HOWTO.md"
}
```

The right file came first, but the excerpt is the segment that scored best, which is not always the most useful part of the file. Use `read_help` to get the whole file.

Six questions, top three sources each:

| Question | Time | Top sources (score) |
| --- | --- | --- |
| How do I connect to a CSV file? | 1.2 s | Kbase "How to Connect to a json/csv file from local machine" (0.93), Kbase "How do I connect to test data sources?" (0.90), `open_data/parquet_csv/HOWTO.md` §1 (0.90) |
| How do I onboard a REST API source? | 2.0 s | `open_data/rest_apis/HOWTO.md` (0.94), `open_data/rest_apis/rest-api-sources.md` (0.93), `open_data/rest_apis/sql/known_to_fail/README.md` (0.92) |
| What does SHOW DQ ALL INVALID TABLE need? | 0.6 s | Command reference §14.3 (0.91), companion guide §8.6 (0.90), a Kbase data-quality page (0.90) |
| How do I compile a USL with several tables? | 1.0 s | Command reference §13.1 COMPILE USL (0.91), `open_data/usl/HOWTO.md` §2 (0.91), companion guide §8 (0.91) |
| Why does my RUN PIPELINE write only part of the data? | 1.1 s | Kbase "Virtual Pipeline Guide" (0.91), Kbase "Features of Data Pipeline Nodes" (0.90), the help-app README (0.90) |
| How do I install Zetaris with Docker? | 1.1 s | Install guide §2 Local Docker Compose (0.96), Kbase Docker Desktop installation (0.96), Codespaces guide (0.96) |

What to take from this:

- Search returns 20 to 40 sources, and scores are close together: unrelated text scores about 0.77 and good matches about 0.90 to 0.96. Rank order matters more than the score.
- Repo and Kbase sources are mixed in one ranking.
- The partial-write question shows a miss. The rule it needs (`RUN PIPELINE ON '<sink>'` needs `LIMIT 100000`) is in companion guide section 9.5, but the closest companion passage came 6th, and it was a different section (9.8). Vague questions find general pages before specific rules.
- A question that names `SHOW DQ` works. In a raw `RUN PIPELINE` spec that phrase fails to parse (companion section 9.5); the app escapes it for you.

### Read

`read_help` with the command reference, a Kbase URL, and a path that does not exist returned two full bodies and `{"file": "docs/nope.md", "title": null, "body": null}` in 0.5 s. Kbase bodies can contain leftover HTML from tables in the original pages.

### Answer

- **"Show me how to connect to a CSV file."** A pinned answer to the same question exists, so the call returned it under `pastAnswers` with `answer: null` and did not call the model (1.6 s).
- **"How do I compile a USL with several tables?" with `fresh: true`** called `gpt-oss:20b` and took 19 s. The answer said to put every `CREATE TABLE` in one `COMPILE USL` statement and send it whole, and it quoted and cited command reference §13.1. That matches the reference.

Answers are written by a language model. Read the cited files before acting on one. An [earlier evaluation](../../examples/help-app/docs/evidence.md) found answers that mixed up what a statement does (for example, what `ACTIVATE USL TABLE` loads).

### Example

`example_sql` with "Count the rows in each table of the help_usl namespace" took 49 s on `gpt-oss:20b` and returned 11 `SELECT count(*)` statements with the status "dry-run passed", based on `examples/help-app/sql/01_help_usl_create.sql`.

"Dry-run passed" means `EXPLAIN` accepted the SQL, not that the SQL is safe or right to run. This output includes `help_usl.search` and `help_usl.answers`, which are backed by saved pipelines. Counting them runs the search pipeline, and `answers` calls the model on every run. Read generated SQL before running it.

## Known limits

- **Single question per pipeline.** Each search builds a new pipeline with the question inside it, because the search node takes its question from its own `prompt`. The saved `help_search` and `help_answer` relations each have one fixed question.
- **At most 100 hits** come back from the search node, whatever the `LIMIT`.
- **Retrieval misses.** On the app's 12-question test set, the expected file was in the top 3 for 10 questions. A question about release notes and one about `COMPILE USL` miss. Neither a reranking model nor a different split fixed them ([chunking](../planning/help-app/experimental/chunking.md), [LLM rerank](../planning/help-app/experimental/llm-rerank.md)).
- **No authentication** on the pages or on `/api/mcp`. Run it on a machine and network you trust.
- **Re-index after the docs change.** Ingest is a command, not something the app does on its own. The Status page shows when it last ran.

## Related

- [Example README](../../examples/help-app/README.md): setup, configuration, troubleshooting
- [Status and test notes](../../examples/help-app/docs/STATUS.md) and [evidence](../../examples/help-app/docs/evidence.md)
- [SQL companion, section 9](zetaris-lightning-sql-companion.md#9-rag-on-zetaris-chunking-embeddings-search-and-answers): the RAG pipeline rules
- [Choose your project](project-paths.md): other app and chart examples
