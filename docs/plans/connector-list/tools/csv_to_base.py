"""One-off: turn the reviewed CSV into connectors/base.json (the curated pool).
Usage: python3 -I csv_to_base.py REVIEWED.csv connectors/base.json
Evidence that the open_data and systems pools now generate is removed from base."""
import csv, json, re, sys

OPEN_DATA = {  # connector slug -> manifest ids it is evidenced by
    "sec-edgar-apis": ["edgar_facts", "edgar_profiles"],
    "company-dns-api": ["company_dns", "company_dns_eu_nace", "company_dns_japan"],
    "pokeapi": ["pokeapi"], "open-food-facts-api": ["open_food_facts"],
    "singapore-data-gov-sg-api": ["singapore_pm25"], "nasa-open-apis": ["nasa_neows", "nasa_donki"],
    "eurostat-api": ["eurostat"], "statistics-canada-wds": ["statcan_wds"],
    "abs-data-api": ["abs_data_api"], "cdc-places-socrata-api": ["cdc_places_tracts"],
    "census-tigerweb-arcgis-api": ["census_tigerweb"],
    "amazon-s3": ["noaa_ghcn", "aws_public_blockchain", "pudl", "foursquare_places",
                  "overture_maps", "ookla_speedtest", "gbif"],
    "csv": ["noaa_ghcn"],
    "parquet": ["aws_public_blockchain", "pudl", "foursquare_places", "overture_maps",
                "ookla_speedtest", "gbif"],
}


def kind(url):
    if "kbase.zetaris.com" in url: return "kbase"
    if "zetaris/lightning-catalog" in url: return "oss"
    if "zetaris/getting-started" in url: return "repo"
    if "/issues/" in url: return "issue"
    return "vendor"


rows = list(csv.DictReader(open(sys.argv[1], newline="")))
out = []
for r in rows:
    ev = [{"kind": kind(u), "url": u, "title": t.strip()}
          for u, t in re.findall(r'href="([^"]+)"[^>]*>([^<]+)<', r.pop("evidence_html"))]
    slug = r["hs_path"]
    if slug in OPEN_DATA:  # generated from open_data/manifest.json instead
        ev = [e for e in ev if not re.search(r"/open_data/.*\.sql$", e["url"])]
        r["open_data"] = OPEN_DATA[slug]
        r["notes"] = r["notes"].split(" The getting-started repo registers")[0]
    if slug == "garage-s3":  # test outcomes now come from the systems pool
        r["direction"] = "Not evidenced"
        r["versions"] = "Not version-specific"
        r["notes"] = ""
    r["evidence"] = ev
    out.append(r)
json.dump({"version": 1, "about": "Curated pool: facts from kbase, Lightning OSS and vendor docs. "
           "Test outcomes come from open_data/manifest.json and systems/*/evidence/ at merge time.",
           "connectors": out}, open(sys.argv[2], "w"), indent=1)
print(len(out), "connectors")
