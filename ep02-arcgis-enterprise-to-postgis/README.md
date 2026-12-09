# Episode 2: Move your ArcGIS Enterprise data to PostGIS

Code for **ArcGIS JS + PostGIS, Episode 2** on the TechStack Spatial YouTube channel.

Many teams run ArcGIS Enterprise on their own servers and want to try open source without switching anything off. This folder copies a layer out of ArcGIS Enterprise into PostGIS, **proves every feature arrived**, checks the data, and serves it again with the Episode 1 stack (Martin + ArcGIS JS 5.2).

```
 TODAY           ArcGIS Enterprise  (feature service, REST)
                    |  pull_feature_service.py: page by ID range, check every object ID
                    v
 Open source     PostgreSQL + PostGIS   (typed table + domains table + labeled view)
                    |  sql/tile_function.sql
                    v
 Open source     Martin vector tiles   ->   ArcGIS Maps SDK for JS 5.2  (app/index.html)
```

Copy first, run both, then decide. Nothing on the ArcGIS side changes.

## What we found (DC street trees, measured 2026-12-09)

Source: the District of Columbia's ArcGIS Enterprise 11.5, layer `DDOT/UFATrees2/FeatureServer/0`: 224,476 trees, 51 fields, 21 coded-value domains, 2,000 rows per request, EPSG 26985. Open data, CC BY 4.0.

| | One `ogr2ogr` command (bare query URL) | `pull_feature_service.py` |
|---|---|---|
| Time | 5 min 53 s | 8 min 49 s (115 requests) |
| Rows | 224,476 | 224,476 |
| Distinct object IDs | **224,474** | 224,476 |
| Missing / duplicated | trees 804 and 926 missing, 2193 and 2194 twice | 0 / 0 |

Why the count lied: GDAL asks for page 1 with the bare URL and for later pages with `resultOffset`. The server sorted those two requests differently, so the end of page 1 and the start of page 2 overlapped by two trees, and two others fell in the gap. Reproduced with single requests:

- bare URL: 2,000 rows, ends at OBJECTID 2194, has 2193 and 2194, not 804 or 926
- same URL + `resultOffset=0`: 2,000 rows, ends at 2192, has 804 and 926

Other traps:
- `resultOffset` in your own URL: GDAL copies 2,000 rows and stops, no error.
- **Fix for the one-liner:** add `orderByFields=OBJECTID` to the query URL.
- An HTTP 503 mid-copy stops `ogr2ogr` with an error, but the rows already committed stay: we were left with 99,999 of 224,476. Check the exit code, then check the IDs.

## Run it

Needs PostgreSQL + PostGIS, Python 3.10+ and `pip install psycopg2-binary`. Martin for the map.

```bash
git clone https://github.com/GeoAPI-Hub/arcgis-js-postgis
cd arcgis-js-postgis/ep02-arcgis-enterprise-to-postgis

psql -U postgres -c "CREATE DATABASE arcgis_migration"
psql -U postgres -d arcgis_migration -c "CREATE EXTENSION postgis"

# 1. copy a layer (any public FeatureServer/N or MapServer/N URL works)
python pull_feature_service.py \
  https://maps2.dcgis.dc.gov/dcgis/rest/services/DDOT/UFATrees2/FeatureServer/0 trees \
  --drop CREATED_USER,LAST_EDITED_USER,EDITEDBY,PLANTED_BY
# -> trees, trees_domains, trees_labeled (view), trees_report.json; exit code 1 if any ID is missing

# 2. check the data (domains, dates, empty text vs NULL, two copies by GlobalID, SRID)
psql -U postgres -d arcgis_migration -f sql/checks.sql

# 3. serve it (edit the connection string in martin/config.yaml first)
psql -U postgres -d arcgis_migration -f sql/tile_function.sql
martin --config martin/config.yaml                     # http://127.0.0.1:3001
cd app && python -m http.server 8767                  # http://127.0.0.1:8767
```

Database settings come from `PGHOST PGPORT PGDATABASE PGUSER PGPASSWORD` (default `localhost 5432 arcgis_migration postgres postgres`).

The second copy used in `checks.sql` is DC's open-data version of the same trees:
`python pull_feature_service.py https://maps2.dcgis.dc.gov/dcgis/rest/services/DCGIS_DATA/Urban_Tree_Canopy/FeatureServer/23 trees_published`

The one-liner, with the fix:

```bash
ogr2ogr -f PostgreSQL PG:"dbname=arcgis_migration" \
  "https://maps2.dcgis.dc.gov/dcgis/rest/services/DDOT/UFATrees2/FeatureServer/0/query?where=1%3D1&outFields=*&orderByFields=OBJECTID&f=json" \
  -nln trees_ogr
```

Then still count distinct object IDs against the server's `returnIdsOnly` list.

## Files

| File | What it does |
|---|---|
| `pull_feature_service.py` | Any feature service layer to PostGIS: ID answer key, keyset paging, retries, typed columns (dates to `timestamptz`, GlobalID to `uuid`), coded-value domains table + labeled view, GiST index, report |
| `sql/checks.sql` | Checks after the move: rows and keys, domains whose code differs from the label, suspicious dates, `''` vs NULL, two copies compared by GlobalID, SRID / invalid geometry / extent |
| `sql/tile_function.sql` | `tiles_trees(z,x,y)`: counts per cell below z15, one point per tree (condition, species) from z15 |
| `martin/config.yaml` | Publishes only that function as `/tiles_trees/{z}/{x}/{y}` |
| `app/index.html` | ArcGIS Maps SDK 5.2 map of the trees, coloured by condition |
| `sql/from_enterprise_geodatabase_CONCEPT.sql` | **Not tested** (no Enterprise licence here): reading the enterprise geodatabase in PostgreSQL directly (PG_GEOMETRY vs ST_GEOMETRY, versioned views, domains in `gdb_items`) |

## Notes

- Public layers only: the script has no token handling.
- Be kind to the server: one full pull, then work from PostGIS.
- Drop fields that hold staff names (`--drop`). The DC layer has four.
- Domain labels: in this layer 19 of 21 domains store the label as the code; `canopy_keeper` and `longitudinal` store 1/2 for Yes/No. Use the `_labeled` view for reading.
- Odd values are copied as they are: planting dates run from the year 1170 to 3024. A migration moves them; `checks.sql` finds them.

Data: District of Columbia, Urban Forestry street trees (DDOT), CC BY 4.0. ArcGIS is a trademark of Esri; this project is not affiliated with Esri.
