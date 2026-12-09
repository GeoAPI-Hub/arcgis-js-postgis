"""
Copy one ArcGIS feature service layer (ArcGIS Enterprise / ArcGIS Server / ArcGIS Online) into PostGIS,
and prove nothing went missing.

    python pull_feature_service.py URL TABLE [--drop F1,F2] [--where SQL] [--recreate]

    python pull_feature_service.py \
        https://maps2.dcgis.dc.gov/dcgis/rest/services/DDOT/UFATrees2/FeatureServer/0 trees \
        --drop CREATED_USER,LAST_EDITED_USER,EDITEDBY,PLANTED_BY

What it does, and why:
  1. Reads the layer's JSON: fields, coded-value domains, object ID field, spatial reference.
  2. Asks the server for every object ID (returnIdsOnly). That list is the answer key.
  3. Pages by object ID ranges (WHERE oid > last ORDER BY oid), not by offset. Each row lands once,
     however the server sorts a page. Geometry comes as GeoJSON in the layer's own spatial reference.
  4. Creates a typed table (dates -> timestamptz, GlobalID -> uuid, the source object ID as the key),
     a <table>_domains lookup table with every coded value, and a <table>_labeled view that shows the
     label wherever a domain code differs from its label (for example 1/2 -> Yes/No).
  5. Checks the result against the answer key: rows, distinct IDs, missing IDs, extra IDs.
     Writes <table>_report.json and exits with code 1 if anything is missing.

Needs Python 3.10+ and psycopg2 (pip install psycopg2-binary). Database settings come from
PGHOST PGPORT PGDATABASE PGUSER PGPASSWORD (defaults: localhost 5432 arcgis_migration postgres postgres).
Public layers only: no token handling. Be kind to the server: one full pull, then work from PostGIS.
"""
import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import psycopg2
from psycopg2.extras import execute_values

PG_TYPES = {
    "esriFieldTypeOID": "integer", "esriFieldTypeSmallInteger": "smallint", "esriFieldTypeInteger": "integer",
    "esriFieldTypeBigInteger": "bigint", "esriFieldTypeSingle": "real", "esriFieldTypeDouble": "double precision",
    "esriFieldTypeString": "text", "esriFieldTypeDate": "timestamptz", "esriFieldTypeDateOnly": "date",
    "esriFieldTypeTimeOnly": "time", "esriFieldTypeTimestampOffset": "timestamptz",
    "esriFieldTypeGlobalID": "uuid", "esriFieldTypeGUID": "uuid",
}
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
GEOM_TYPES = {"esriGeometryPoint": "Point", "esriGeometryMultipoint": "MultiPoint",
              "esriGeometryPolyline": "MultiLineString", "esriGeometryPolygon": "MultiPolygon"}


def get(url, **params):
    params["f"] = params.get("f", "json")
    full = url + "?" + urllib.parse.urlencode(params)
    for attempt in range(5):
        try:
            with urllib.request.urlopen(full, timeout=180) as r:
                data = json.load(r)
            if "error" in data:
                raise RuntimeError(data["error"])
            return data
        except Exception as e:  # network hiccup or server busy: back off and retry
            if attempt == 4:
                raise
            print(f"  retry {attempt + 1} after {e}", file=sys.stderr)
            time.sleep(5 * (attempt + 1))


def value(field, v):
    if v is None:
        return None
    t = field["type"]
    if t in ("esriFieldTypeDate", "esriFieldTypeTimestampOffset") and isinstance(v, (int, float)):
        # ArcGIS dates are epoch milliseconds, UTC. Negative = before 1970 (fromtimestamp() fails on those on Windows)
        return EPOCH + timedelta(milliseconds=v)
    if t in ("esriFieldTypeGlobalID", "esriFieldTypeGUID"):
        return v.strip("{}")
    return v


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url", help="layer URL, ending in /FeatureServer/N or /MapServer/N")
    ap.add_argument("table")
    ap.add_argument("--drop", default="", help="comma-separated fields not to copy (e.g. staff names)")
    ap.add_argument("--where", default="1=1")
    ap.add_argument("--recreate", action="store_true", help="drop the table first")
    a = ap.parse_args()
    url, table = a.url.rstrip("/"), a.table
    drop = {d.strip().upper() for d in a.drop.split(",") if d.strip()}

    t0 = time.time()
    meta = get(url)
    oid = meta.get("objectIdField") or next(f["name"] for f in meta["fields"] if f["type"] == "esriFieldTypeOID")
    sr = meta.get("extent", {}).get("spatialReference") or meta.get("sourceSpatialReference") or {}
    srid = sr.get("latestWkid") or sr.get("wkid") or 4326
    gtype = GEOM_TYPES.get(meta.get("geometryType"))
    page = min(meta.get("maxRecordCount") or 1000, 2000)
    fields = [f for f in meta["fields"] if f["name"].upper() not in drop and f["type"] in PG_TYPES]
    print(f"{meta.get('name')}: {len(fields)} fields kept ({len(drop)} dropped), {gtype or 'no geometry'}, "
          f"EPSG {srid}, pages of {page}")

    # 1. the answer key
    ids = get(url + "/query", where=a.where, returnIdsOnly="true")["objectIds"] or []
    truth = set(ids)
    print(f"server says {len(truth):,} object IDs")

    con = psycopg2.connect(host=os.getenv("PGHOST", "localhost"), port=os.getenv("PGPORT", "5432"),
                           dbname=os.getenv("PGDATABASE", "arcgis_migration"), user=os.getenv("PGUSER", "postgres"),
                           password=os.getenv("PGPASSWORD", "postgres"))
    con.autocommit = True
    cur = con.cursor()
    cur.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    if a.recreate:
        cur.execute(f'DROP VIEW IF EXISTS "{table}_labeled"; DROP TABLE IF EXISTS "{table}", "{table}_domains"')
    cols = [f'"{f["name"].lower()}" {PG_TYPES[f["type"]]}' + (" PRIMARY KEY" if f["name"] == oid else "") for f in fields]
    if gtype:
        cols.append(f"geom geometry({gtype}, {srid})")
    cur.execute(f'CREATE TABLE "{table}" ({", ".join(cols)})')

    # 2. coded-value domains -> lookup table
    cur.execute(f'CREATE TABLE "{table}_domains" (field text, code text, label text, PRIMARY KEY (field, code))')
    dom_rows = [(f["name"].lower(), str(c["code"]), c["name"]) for f in fields
                if (f.get("domain") or {}).get("type") == "codedValue" for c in f["domain"]["codedValues"]]
    execute_values(cur, f'INSERT INTO "{table}_domains" VALUES %s ON CONFLICT DO NOTHING', dom_rows)

    # 3. page by object ID ranges
    names = [f["name"] for f in fields]
    cols_sql = ", ".join(f'"{n.lower()}"' for n in names) + (", geom" if gtype else "")
    tmpl = "(" + ", ".join(["%s"] * len(names)) + (", ST_Multi(ST_SetSRID(ST_GeomFromGeoJSON(%s), %s))" if gtype else "") + ")"
    if gtype == "Point":
        tmpl = tmpl.replace("ST_Multi(", "(")
    last, pages, rows_in, dupes = None, 0, 0, 0
    while True:
        w = f"({a.where})" + (f" AND {oid} > {last}" if last is not None else "")
        data = get(url + "/query", f="geojson", where=w, outFields=",".join(names), orderByFields=oid,
                   resultRecordCount=page, outSR=srid, returnGeometry="true" if gtype else "false")
        feats = data.get("features", [])
        if not feats:
            break
        rows = []
        for ft in feats:
            p = {k.upper(): v for k, v in ft["properties"].items()}
            r = [value(f, p.get(f["name"].upper())) for f in fields]
            if gtype:
                g = ft.get("geometry")
                r += [json.dumps(g) if g else None, srid]
            rows.append(r)
        added = len(execute_values(cur, f'INSERT INTO "{table}" ({cols_sql}) VALUES %s ON CONFLICT DO NOTHING RETURNING 1',
                                   rows, template=tmpl, page_size=len(rows), fetch=True))
        dupes += len(rows) - added
        rows_in += added
        pages += 1
        last = max(ft["properties"].get(oid, ft["properties"].get(oid.lower())) for ft in feats)
        print(f"\r  page {pages}: {rows_in:,} rows", end="", flush=True)
        if len(feats) < page and not data.get("exceededTransferLimit") and not (data.get("properties") or {}).get("exceededTransferLimit"):
            break
    print()

    # 4. labeled view: label wherever a code differs from its label
    differ = sorted({f for f, c, l in dom_rows if c != l})
    sel = []
    for n in names:
        c = n.lower()
        if c in differ:
            sel.append(f'COALESCE((SELECT label FROM "{table}_domains" d WHERE d.field = \'{c}\' AND d.code = t."{c}"::text), t."{c}"::text) AS "{c}"')
        else:
            sel.append(f't."{c}"')
    if gtype:
        sel.append("t.geom")
    cur.execute(f'CREATE OR REPLACE VIEW "{table}_labeled" AS SELECT {", ".join(sel)} FROM "{table}" t')
    if gtype:
        cur.execute(f'CREATE INDEX ON "{table}" USING gist (geom)')
    cur.execute(f'ANALYZE "{table}"')

    # 5. check against the answer key
    cur.execute(f'SELECT "{oid.lower()}" FROM "{table}"')
    got = {r[0] for r in cur.fetchall()}
    missing, extra = sorted(truth - got), sorted(got - truth)
    report = {"layer": url, "table": table, "srid": srid, "server_ids": len(truth), "rows": len(got),
              "missing": missing, "extra": extra, "duplicate_rows_skipped": dupes, "requests": pages + 2,
              "seconds": round(time.time() - t0, 1), "domains": len({f for f, _, _ in dom_rows}),
              "domain_fields_with_labels": differ, "dropped": sorted(drop)}
    with open(f"{table}_report.json", "w") as fh:
        json.dump(report, fh, indent=1)
    print(f"rows {len(got):,} / server {len(truth):,} | missing {len(missing)} | extra {len(extra)} | "
          f"duplicates skipped {dupes} | {report['requests']} requests | {report['seconds']} s")
    print(f"domains: {report['domains']} -> {table}_domains; labels differ in: {', '.join(differ) or 'none'} -> {table}_labeled")
    sys.exit(1 if missing else 0)


if __name__ == "__main__":
    main()
