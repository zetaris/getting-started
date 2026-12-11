# Cookbooks

Choose a task and follow its cookbook. Verified means it worked in a recorded run; check it on your instance too.

## Start small

| Task | Cookbook | What you need |
|---|---|---|
| Query the supplied NY Taxi and TPCDS tables | [First SQL commands](../connections/lightning-recipe-reference.md) | Login and query permission |
| Connect PokéAPI and find Pikachu's abilities | [PokéAPI cookbook](first-dataset.md) | Creation permission, team names and API access from Zetaris |

Run recipes on your own local or AWS Zetaris instance.

## Find a recipe

- [REST cookbook](../../open_data/rest_apis/HOWTO.md): connect, flatten and query API data, including SIC industry classifications. The [REST catalog](../../open_data/rest_apis/rest-api-sources.md) records readiness; NASA DONKI is known to fail; Singapore PM2.5 is verified, with a tight burst limit.
- [File cookbook](../../open_data/parquet_csv/HOWTO.md): register and query files such as NOAA weather and AWS Public Blockchain. Check the [file catalog](../../open_data/parquet_csv/parquet-csv-data-sources.md) for failures, size and licensing.
- [Upload a PDF](upload-pdf.md): register your own PDF in File Store, read its text preview and extract text from its bytes.
- [Object store cookbook](object-store-cookbook.md): write USL tables to an S3-compatible bucket as Parquet and verify them from the source API to the file. It ends with a report you can send to someone else. Verified on Zetaris 2.4.3.1 against one S3-compatible store.
- [Streaming step by step](../../systems/streaming/HOWTO.md.tmpl): read a topic on a Kafka-compatible broker as a streaming source, write it to Parquet and prove the count at every hop. Verified on Zetaris 2.4.3.1 against three brokers, unencrypted, with local output. Zetaris has no Kafka sink; see [SQL gotchas and limits](zetaris-lightning-sql-companion.md).
- [USL cookbook](../../open_data/usl/HOWTO.md): build SIC and SIC/EDGAR models. The [model catalog](../../open_data/usl/usl-sources.md) records a foreign-key data-quality failure and open materialisation questions.

Check size, rate limits, licence and setup before adding each source.

Using scripts? See [client scripts](../../scripts/HOWTO.md) for recipe IDs, dependency planning and a dry-run before creating objects.

## Leave these for later

| Recipe | Current limit |
|---|---|
| NASA DONKI | Connector and response format still need checking |
| Singapore housing and Open Food Facts bulk downloads | Fetchers only. Put the files where Zetaris can reach them; bulk delimiter support still needs checking. |
| Large tables and full-dataset scans | Check size and permissions first |
| Kafka | Ingestion still needs checking |
| SQL databases, logs, PDF source collections and other planned recipes | Not ready for onboarding; for your own PDF, use the upload guide above. |

Known-to-fail recipes require an explicit runner override; they remain failures. See the [roadmap](../plans/FUTURES.md) for planned work.

## If a source fails

Use [troubleshooting](troubleshooting.md) before retrying. If a source is blocked, choose another verified recipe. Record unresolved failures in your demo notes.
