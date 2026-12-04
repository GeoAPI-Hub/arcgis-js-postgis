"""
Load Overture Maps buildings for any bounding box into PostGIS, as points (one per building).

Reads only the parts of Overture's GeoParquet on S3 that touch your box (DuckDB + httpfs), takes each
building's centroid, and COPYs it into a PostGIS table `buildings (id, overture_id, building_subtype, geom)`.

    pip install duckdb psycopg2-binary
    python load_overture.py --bbox 80.10 12.85 80.35 13.25          # greater Chennai (~1.1M buildings, ~10 min)
    python load_overture.py --bbox 80.225 13.03 80.245 13.05        # a small test box (seconds)

Connection: PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD (defaults: localhost 5432 arcgis_postgis postgres postgres).
The database must exist and have PostGIS:  CREATE DATABASE arcgis_postgis;  then in it:  CREATE EXTENSION postgis;
"""
import argparse
import io
import os
import time

import duckdb
import psycopg2

ap = argparse.ArgumentParser()
ap.add_argument("--bbox", nargs=4, type=float, required=True, metavar=("XMIN", "YMIN", "XMAX", "YMAX"))
ap.add_argument("--release", default="", help="Overture release, e.g. 2026-11-18.0 (default: newest on S3)")
ap.add_argument("--table", default="buildings")
a = ap.parse_args()
x0, y0, x1, y1 = a.bbox

c = duckdb.connect()
c.sql("INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial; SET s3_region = 'us-west-2'")
rel = a.release
if not rel:   # Overture keeps only the latest releases on S3: list them, take the newest
    paths = c.sql("SELECT file FROM glob('s3://overturemaps-us-west-2/release/*/theme=buildings/type=building/*') "
                  "LIMIT 2000").fetchall()
    rel = sorted({p[0].split("/release/")[1].split("/")[0] for p in paths})[-1]
print("Overture release", rel, flush=True)

t = time.perf_counter()
rows = c.sql(f"""
    SELECT id, coalesce(subtype, 'unknown') AS subtype,
           ST_X(ST_Centroid(geometry)) AS x, ST_Y(ST_Centroid(geometry)) AS y
    FROM read_parquet('s3://overturemaps-us-west-2/release/{rel}/theme=buildings/type=building/*')
    WHERE bbox.xmin BETWEEN {x0} AND {x1} AND bbox.ymin BETWEEN {y0} AND {y1}""").fetchall()
print(f"{len(rows):,} buildings read from S3 in {time.perf_counter() - t:.1f} s", flush=True)

E = os.environ.get
con = psycopg2.connect(host=E("PGHOST", "localhost"), port=int(E("PGPORT", "5432")), dbname=E("PGDATABASE", "arcgis_postgis"),
                       user=E("PGUSER", "postgres"), password=E("PGPASSWORD", "postgres"))
tb = a.table
with con, con.cursor() as cur:
    cur.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    cur.execute(f"DROP TABLE IF EXISTS {tb}")
    cur.execute(f"""CREATE TABLE {tb} (id bigserial PRIMARY KEY, overture_id text, building_subtype text,
                                       geom geometry(Point, 4326))""")
    buf = io.StringIO()
    for oid, sub, x, y in rows:
        buf.write(f"{oid}\t{sub}\tSRID=4326;POINT({x} {y})\n")
    buf.seek(0)
    t = time.perf_counter()
    cur.copy_expert(f"COPY {tb} (overture_id, building_subtype, geom) FROM STDIN", buf)
    cur.execute(f"CREATE INDEX {tb}_gix ON {tb} USING gist (geom)")
    cur.execute(f"CREATE INDEX {tb}_geog_gix ON {tb} USING gist ((geom::geography))")   # for ST_DWithin popups
    cur.execute(f"ANALYZE {tb}")
    print(f"loaded into PostGIS table {tb} + indexes in {time.perf_counter() - t:.1f} s", flush=True)
con.close()
