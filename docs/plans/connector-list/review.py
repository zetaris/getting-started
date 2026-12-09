"""Apply the 2026-12-08 review to the connectors CSV. Usage: python3 -I review.py IN.csv OUT.csv"""
import csv
import sys

src, dst = sys.argv[1], sys.argv[2]
rows = list(csv.DictReader(open(src, newline="")))
cols = list(rows[0].keys())
by = {r["hs_path"]: r for r in rows}

KB = "https://kbase.zetaris.com/knowledge/"
GH = "https://github.com/zetaris/getting-started/blob/main/"


def li(url, text):
    return f'<li><a href="{url}" target="_blank" rel="noopener">{text}</a></li>'


def ul(*items):
    return "<ul>" + "".join(items) + "</ul>"


def add_ev(r, *items):
    body = r["evidence_html"]
    if body.endswith("</ul>"):
        r["evidence_html"] = body[:-5] + "".join(items) + "</ul>"
    else:
        r["evidence_html"] = ul(*items)


# 1. Dead links -------------------------------------------------------------
r = by["apache-airflow"]
r["evidence_html"] = r["evidence_html"].replace(
    li(KB + "scheduling-workflows-in-zetaris-using-apache-airflow",
       "Scheduling workflows in Zetaris using Apache Airflow"), "")
add_ev(r, li(KB + "version-control-in-zetaris-using-github-and-airflow",
             "Version Control In Zetaris using Github and Airflow"))

BROKEN_LOGOS = {
    "amazon-redshift", "amazon-s3", "apache-iceberg", "apache-zeppelin",
    "aws-glue-metastore", "azure-blob-storage", "azure-data-factory",
    "h2-database", "ibm-db2", "microsoft-dynamics-365", "microsoft-excel",
    "microsoft-purview", "microsoft-sql-server", "netezza-ibm-pda",
    "oracle-database", "pdf", "power-bi", "salesforce", "sap-hana", "tableau",
}
for p in BROKEN_LOGOS:
    by[p]["logo_url"] = ""

by["hitachi-content-platform-hcp"]["data_source_url"] = (
    "https://www.hitachivantara.com/en-us/products/storage-platforms/object-storage")

# 2. HADB: Zetaris now documents it --------------------------------------------
r = by["hitachi-advanced-database-hadb"]
r["product_edition"] = "Zetaris Platform (kbase.zetaris.com)"
r["direction"] = "Source (documented); write not evidenced"
r["notes"] = (
    "kbase 'How to connect to HADB' shows HADB as a selectable type in the Virtual "
    "Database Source wizard (register tables). Driver class com.hitachi.hadb.jdbc.HADBDriver "
    "and URL pattern jdbc:hadb://host:port/?adb_clt_ap_name=... come from Hitachi's own "
    "product documentation, not Zetaris material. Write-back through Zetaris is not documented.")
r["evidence_html"] = ul(
    li(KB + "how-to-connect-to-hadb", "How to connect to HADB"),
    li("https://www.hitachi.com/products/it/software/prod/hadb/index.html",
       "Hitachi Advanced Database product page"),
    li("https://itpfdoc.hitachi.co.jp/manuals/3000/30006502H0e/HAPG0139.HTM",
       "HADB Application Development Guide - JDBC connection"),
)

# 3. HCP: kbase documents a lakehouse (write) connection ------------------------
r = by["hitachi-content-platform-hcp"]
r["direction"] = "Source and Sink (file tables read; Iceberg lakehouse on HCP documented)"
r["notes"] = ("Queried via SQL or Spark using HCP credentials and an s3a:// path. The same kbase "
              "article also documents a Data Lake Warehouse (Iceberg lakehouse) connection whose "
              "storage path is a folder inside the HCP bucket.")

# 4. Garage: what the evidence actually shows ----------------------------------
r = by["garage-s3"]
r["product_edition"] = "Zetaris Platform"
r["direction"] = "Source and Sink (both verified through Zetaris, 2026-12-08/09)"
r["versions"] = "Garage, tested 2026-12-08 and 2026-12-09 on Zetaris 2.4.3.1"
r["notes"] = (
    "Sink: MATERIALIZE USL TABLE wrote sic_code (1,005 rows) and company (7 rows) as Parquet "
    "(conformance run 2026-12-08, 16 PASS). Source: on 2026-12-09 a CREATE LIGHTNING FILESTORE "
    "TABLE on those s3a:// paths read them back through Zetaris; DESCRIBE, COUNT(*) (1,005 and 7) "
    "and all 1,005 sic_code values matched the Parquet footers. Needed: path-style addressing, "
    "Garage s3_region = us-east-1 (Zetaris S3A signs for us-east-1), an endpoint the Zetaris "
    "containers can resolve, and inline credentials in the statement. A storage-setting id on the "
    "read path was not tested. The harness and reports are not yet published in "
    "zetaris/getting-started, so there is no public evidence link.")
r["evidence_html"] = ""

# 5. Database rows that the current kbase overview names -----------------------
connect = li(KB + "connect", "Connecting to your data overview")
for p in ("postgresql", "mysql", "mariadb"):
    r = by[p]
    r["product_edition"] = "Zetaris Platform + Lightning Catalog OSS"
    add_ev(r, connect)
by["postgresql"]["notes"] = (
    'Listed as "Posstgres" (typo) in the OSS supported_datasource.md table. The kbase overview '
    "'Connecting to your data overview' names PostgreSQL and uses it as the CREATE DATASOURCE "
    "example. PrestoDB also has a native postgresql connector.")
by["mysql"]["direction"] = "Source (named in kbase overview); write not evidenced"
by["mariadb"]["direction"] = "Source (named in kbase overview); write not evidenced"

# 6. Excel: the current overview drops it ---------------------------------------
r = by["microsoft-excel"]
r["notes"] = ("The older kbase Azure Blob article lists Excel among its file formats. The current "
              "kbase overview (updated 2026-10-28) lists CSV, JSON, XML, Parquet, ORC, Delta and "
              "Avro, without Excel. Confirm Excel is still offered before publishing.")
add_ev(r, connect)

# 7. File/storage rows: add the repo's live-tested public datasets --------------
pq = li(GH + "open_data/parquet_csv/parquet-csv-data-sources.md",
        "getting-started: Parquet & CSV data sources (verified live)")
add_ev(by["amazon-s3"], pq)
add_ev(by["parquet"], pq)
add_ev(by["csv"], li(GH + "open_data/parquet_csv/sql/02_noaa_ghcn_create.sql",
                     "getting-started: NOAA GHCN-Daily CSV on public S3 (verified live)"))
by["amazon-s3"]["notes"] += (" The getting-started repo registers seven public S3 datasets "
                             "(CSV, Parquet, GeoParquet) with CREATE LIGHTNING FILESTORE TABLE, all "
                             "verified live.")

# 8. Client rows: the repo is the missing evidence ------------------------------
r = by["generic-rest-api"]
r["direction"] = "N/A - client calls Zetaris (northbound). For REST sources Zetaris reads, see rest-api-endpoints-generic"
add_ev(r, li(GH + "scripts/zetaris_api.py", "getting-started: Python REST client"),
       li(GH + "scripts/zetaris_api.ts", "getting-started: Deno/TypeScript REST client"))

r = by["python-generic-via-rest-jdbc-odbc"]
r["notes"] = (
    "No official Zetaris Python SDK (the PyPI package 'zbpy' is for the unrelated Zetabase). "
    "The getting-started repo's own tooling is Python: REST calls to /sql-editor/sqls/run and "
    "JDBC through JayDeBeApi with the Zetaris driver, both used to verify every open_data source. "
    "kbase also shows Python inside Zetaris Notebook (Azure Analysis Services, bulk catalog load).")
r["wire_protocol"] = "REST API (requests) and JDBC (JayDeBeApi)"
add_ev(r, li(GH + "scripts/zetaris_sql.py", "getting-started: Python REST + JDBC runner"),
       li(GH + "scripts/HOWTO.md", "getting-started: scripts HOWTO"))

r = by["node-js-typescript-generic-via-rest"]
r["notes"] = (
    "No official Zetaris Node/TypeScript SDK. The getting-started repo has working TypeScript "
    "(Deno) clients over the bearer-token REST API: scripts/zetaris_api.ts and the help-app "
    "example. Node would use the same REST calls.")
add_ev(r, li(GH + "scripts/zetaris_api.ts", "getting-started: Deno/TypeScript REST client"),
       li(GH + "examples/help-app/core/zetaris.ts", "getting-started: help-app Zetaris client"))

# 9. New rows -----------------------------------------------------------------


def new(path, name, **kw):
    r = {c: "" for c in cols}
    r.update(hs_path=path, hs_name=name, connector=name, hs_child_table_id="0",
             status="Supported", roadmap_tier="")
    r.update(kw)
    rows.append(r)


REST = dict(
    category="Public REST API (open data)", data_type="Semi-structured",
    content_type="application/json", direction="Source (read-only HTTP GET)",
    wire_protocol="REST (HTTPS, JSON) via CREATE LIGHTNING REST TABLE + SchemaStore view",
    initiator="Spark", product_edition="Zetaris Platform",
)
catalog = GH + "open_data/rest_apis/rest-api-sources.md"


def rest(path, name, scripts, versions, ds, notes, content_type="application/json"):
    ev = [li(GH + "open_data/rest_apis/sql/" + s, "getting-started: " + s.split("/")[-1])
          for s in scripts]
    ev.append(li(catalog, "getting-started: REST API data sources catalog"))
    new(path, name, versions=versions, data_source_url=ds, notes=notes,
        evidence_html=ul(*ev), **{**REST, "content_type": content_type})


V = "Verified live on Zetaris (getting-started repo)"
rest("sec-edgar-apis", "SEC EDGAR APIs (XBRL Company Facts, Submissions)",
     ["rate_limited/01_edgar_company_facts_create.sql",
      "rate_limited/11_edgar_company_profiles_create.sql"], V,
     "https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data",
     "Free, no key; needs a declared User-Agent with a contact e-mail and at most 10 requests/second. "
     "Licence ambiguous: query live, do not bulk-redistribute. Profiles join EDGAR to company_dns SIC.")
rest("company-dns-api", "company_dns (US SIC, EU NACE, Japan industry classification)",
     ["rate_limited/12_company_dns_create.sql", "rate_limited/13_company_dns_eu_nace_create.sql",
      "rate_limited/14_company_dns_japan_create.sql"],
     "V3 and V4 APIs; verified 2026-10-11",
     "https://company-dns.mediumroast.io/docs",
     "Apache 2.0 service; NACE and Japan data CC BY 4.0. Rate limited: send a User-Agent of the form "
     "app_name user@domain.tld for the higher tier. Also used as the source of the USL materialized "
     "to Garage.")
rest("pokeapi", "PokeAPI", ["non_rate_limited/02_pokeapi_create.sql"], V,
     "https://pokeapi.co/",
     "BSD-3-Clause API code; fair use, cache responses. Nested-JSON example. Pokemon names are "
     "Nintendo trademarks, so use for technical demos only.")
rest("open-food-facts-api", "Open Food Facts API",
     ["rate_limited/03_open_food_facts_live_create.sql"], V,
     "https://openfoodfacts.github.io/openfoodfacts-server/api/",
     "ODbL (attribute, share alike). Send a custom User-Agent; endpoint rate limits apply.")
rest("singapore-data-gov-sg-api", "Singapore data.gov.sg real-time APIs (PM2.5)",
     ["rate_limited/04_singapore_pm25_create.sql"], "Verified 2026-10-24 on Zetaris 2.4.3.1",
     "https://guide.data.gov.sg/developer-guide/real-time-apis",
     "Singapore Open Data Licence v1.0. Documented limit 5 requests/minute and a tighter burst "
     "limit, so the script caches the raw table.")
rest("nasa-open-apis", "NASA Open APIs (NeoWs)", ["rate_limited/05_nasa_neows_create.sql"], V,
     "https://api.nasa.gov/",
     "Public domain. DEMO_KEY: 30 requests/hour, 50/day per IP. DONKI (space weather) is a "
     "documented known-to-fail case: NASA's gateway returned HTTP 503, also outside Zetaris.")
rest("eurostat-api", "Eurostat API", ["non_rate_limited/07_eurostat_create.sql"], V,
     "https://wikis.ec.europa.eu/display/EUROSTATHELP/API+Statistics+-+data+query",
     "JSON-stat response with dynamic keys. No key. Licence commonly CC BY 4.0; confirm before reuse.")
rest("statistics-canada-wds", "Statistics Canada Web Data Service (WDS)",
     ["rate_limited/08_statcan_wds_create.sql"], V,
     "https://www.statcan.gc.ca/en/developers/wds/user-guide",
     "Statistics Canada Open Licence. No key; 50 requests/second system-wide, 25 per IP.")
rest("abs-data-api", "Australian Bureau of Statistics Data API",
     ["non_rate_limited/09_abs_data_api_create.sql"], V,
     "https://www.abs.gov.au/statistics/application-programming-interfaces-apis/data-api-user-guide/using-api",
     "SDMX-JSON response. No key. CC BY 3.0 AU by default (some datasets 4.0).",
     content_type="application/vnd.sdmx.data+json")
rest("cdc-places-socrata-api", "CDC PLACES (Socrata SODA API)",
     ["non_rate_limited/15_cdc_places_tracts_create.sql"], "Verified 2026-10-26 on Zetaris 2.4.3.1",
     "https://dev.socrata.com/docs/queries/",
     "Public domain. Socrata returns a bare JSON array; the same pattern applies to other Socrata "
     "open-data portals. 71 rows in Zetaris matched the source's own count.")
rest("census-tigerweb-arcgis-api", "US Census TIGERweb (ArcGIS REST MapServer)",
     ["non_rate_limited/16_census_tigerweb_create.sql"], "Verified 2026-10-26 on Zetaris 2.4.3.1",
     "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/Tracts_Blocks/MapServer/0",
     "Public domain; credit the Census Bureau. ArcGIS 'features' array exploded into rows; the same "
     "pattern applies to other ArcGIS REST services. 71 rows matched the source's count.")

new("rest-api-endpoints-generic", "REST API endpoints (generic source)",
    category="Generic Protocol", data_type="Semi-structured", content_type="application/json",
    direction="Source (read)", initiator="Spark", product_edition="Zetaris Platform",
    wire_protocol="HTTP(S) GET/POST, JSON; request, header and body parameters, OAuth profiles",
    versions="N/A - generic mechanism",
    notes=("Southbound REST: Zetaris calls an API and exposes the response as a table "
           "(File Source & API > API in the GUI, or CREATE LIGHTNING REST TABLE in SQL). Distinct from "
           "generic-rest-api, where clients call Zetaris. Eleven public APIs are verified in "
           "zetaris/getting-started."),
    evidence_html=ul(connect,
                     li(GH + "open_data/rest_apis/HOWTO.md", "getting-started: REST onboarding HOWTO"),
                     li(catalog, "getting-started: REST API data sources catalog"),
                     li(GH + "docs/guides/zetaris-lightning-sql-commands.md",
                        "getting-started: Lightning SQL commands (6.2 CREATE LIGHTNING REST TABLE)")))

new("google-cloud-storage", "Google Cloud Storage",
    category="Object / Cloud Storage", data_type="N/A (storage backend)", content_type="N/A",
    direction="Source and Sink (read and write per release 2.3.2.0)", wire_protocol="GCS API",
    initiator="Spark", product_edition="Zetaris Platform (kbase.zetaris.com)",
    versions="Since Zetaris 2.3.2.0 (Aug 2023)", data_source_url="https://cloud.google.com/storage",
    notes="Named as a File Source storage provider in the current kbase overview.",
    evidence_html=ul(connect, li(KB + "product-version-2.3.2.0-14th-aug-2023",
                                 "Product Version 2.3.2.0 release note"),
                     li(KB + "google-integrations", "Google integrations")))

new("databricks-unity-catalog", "Databricks Unity Catalog",
    category="External Metastore", data_type="N/A (metadata)", content_type="N/A",
    direction="Source (metadata); write not evidenced", wire_protocol="Unity Catalog REST API (URI + token)",
    initiator="Spark", product_edition="Zetaris Platform (kbase.zetaris.com)",
    versions="Not version-specific", data_source_url="https://www.unitycatalog.io/",
    notes="A separate Register Data Source type in the current kbase overview: catalog alias, catalog name, URI, optional token.",
    evidence_html=ul(connect))

new("google-secret-manager", "Google Secret Manager",
    category="Security Integration", data_type="N/A", content_type="N/A",
    direction="N/A - secrets store, not a data source/sink", wire_protocol="GCP Secret Manager API",
    initiator="N/A", product_edition="Zetaris Platform (kbase.zetaris.com)",
    versions="Since Zetaris 2.3.2.0 (Aug 2023)", data_source_url="https://cloud.google.com/secret-manager",
    notes="Lets users register sources without typing passwords. Release note and overview only; no how-to.",
    evidence_html=ul(li(KB + "product-version-2.3.2.0-14th-aug-2023", "Product Version 2.3.2.0 release note"),
                     li(KB + "google-integrations", "Google integrations")))

new("azure-analysis-services", "Azure Analysis Services",
    category="Notebook Integration", data_type="Structured (tabular and OLAP cubes)", content_type="N/A",
    direction="Source (DAX/MDX queries from Zetaris Notebook); not a registered datasource",
    wire_protocol="ADOMD via Python (pyadomd + MSAL) in Zetaris Notebook",
    initiator="N/A (notebook)", product_edition="Zetaris Platform (kbase.zetaris.com)",
    versions="Python 3.10+, .NET 8 runtime", data_source_url="https://azure.microsoft.com/products/analysis-services",
    notes="Notebook code pattern, not a GUI or SQL connector.",
    evidence_html=ul(li(KB + "connecting-zetaris-notebook-to-azure-analysis-services-aas",
                        "Connecting Zetaris Notebook to Azure Analysis Services (AAS)")))

with open(dst, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=cols, quoting=csv.QUOTE_ALL)
    w.writeheader()
    w.writerows(rows)
print(len(rows), "rows written")
