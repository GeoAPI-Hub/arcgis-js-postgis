"""
ArcGIS JS · Ep 01 - "ArcGIS JS on Your PostGIS Data (No ArcGIS Server)"
A tiny open-source backend over PostGIS (table `buildings`, loaded by load_overture.py).

  /api/buildings.geojson            every building, one FeatureCollection (the naive way)
  /api/buildings.geojson?limit=N    first N rows (for the 'it works on small data' demo)
  /api/near?lon=..&lat=..&r=500     PostGIS ST_DWithin count + subtype breakdown (popup query)

Vector tiles come from Martin (127.0.0.1:3001/tiles_buildings/{z}/{x}/{y}), not from this server.
Every request is logged to server_log.jsonl next to this file (db ms, raw bytes, gzip bytes).
Connection: PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD (defaults: localhost 5432 arcgis_postgis postgres postgres).

    python server.py        # http://127.0.0.1:8766/?mode=geojson | tiles | small
"""
import gzip
import json
import os
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import psycopg2.pool

HERE = Path(__file__).resolve().parent
LOG = HERE / "server_log.jsonl"
LOCK = threading.Lock()
E = os.environ.get
POOL = psycopg2.pool.ThreadedConnectionPool(1, 8, host=E("PGHOST", "localhost"), port=int(E("PGPORT", "5432")),
                                            dbname=E("PGDATABASE", "arcgis_postgis"), user=E("PGUSER", "postgres"),
                                            password=E("PGPASSWORD", "postgres"))

SQL_GEOJSON = """
SELECT json_build_object(
  'type', 'FeatureCollection',
  'features', coalesce(json_agg(ST_AsGeoJSON(t.*)::json), '[]'::json))::text
FROM (SELECT id, building_subtype AS subtype, geom FROM buildings ORDER BY id LIMIT %s) t;"""

SQL_NEAR = """
WITH p AS (SELECT ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography AS g)
SELECT json_build_object(
  'total', count(*),
  'by_subtype', (SELECT json_object_agg(s, c) FROM (
       SELECT building_subtype s, count(*) c FROM buildings, p
       WHERE ST_DWithin(geom::geography, p.g, %s) GROUP BY 1 ORDER BY 2 DESC LIMIT 6) x))::text
FROM buildings, p WHERE ST_DWithin(geom::geography, p.g, %s);"""


def query(sql, args=()):
    con = POOL.getconn()
    try:
        with con.cursor() as cur:
            cur.execute("SET max_parallel_workers_per_gather = 0")
            t0 = time.perf_counter()
            cur.execute(sql, args)
            row = cur.fetchone()[0]
            ms = (time.perf_counter() - t0) * 1000
        con.rollback()
        return row, ms
    finally:
        POOL.putconn(con)


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(HERE), **k)

    def log_message(self, *a):
        pass

    def send_body(self, body, ctype, ms, kind):
        raw = len(body)
        gz = gzip.compress(body, 6)
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(gz)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Server-Timing", f"db;dur={ms:.1f}")
        self.send_header("Timing-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(gz)
        with LOCK, LOG.open("a") as f:
            f.write(json.dumps({"t": time.time(), "kind": kind, "path": self.path, "db_ms": round(ms, 2),
                                "raw_bytes": raw, "gzip_bytes": len(gz)}) + "\n")

    def do_GET(self):
        u = urlparse(self.path)
        qs = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/api/buildings.geojson":
            limit = int(qs.get("limit", 10_000_000))
            fc, ms = query(SQL_GEOJSON, (limit,))
            return self.send_body(fc.encode(), "application/geo+json", ms, f"geojson limit={limit}")
        if u.path == "/api/near":
            lon, lat, r = float(qs["lon"]), float(qs["lat"]), float(qs.get("r", 500))
            res, ms = query(SQL_NEAR, (lon, lat, r, r))
            res = json.loads(res)
            res["db_ms"] = round(ms, 2)
            return self.send_body(json.dumps(res).encode(), "application/json", ms, "near")
        return super().do_GET()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print("http://127.0.0.1:8766/?mode=geojson | tiles | small", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8766), H).serve_forever()
