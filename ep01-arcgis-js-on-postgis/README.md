# Episode 1: ArcGIS JS on PostGIS (no ArcGIS Server)

Code for **ArcGIS JS + PostGIS, Episode 1** on the TechStack Spatial YouTube channel.

Put a million PostGIS features on an ArcGIS Maps SDK for JavaScript **5.2** map with a fully **open-source back end**. Then swap the front end for MapLibre or OpenLayers without touching the server.

```
 Browser        FRONT END (swappable)   ArcGIS Maps SDK for JS 5.2  (app/index.html)
                                         or MapLibre GL JS            (app/maplibre.html)
                                         or OpenLayers                (app/openlayers.html)
                   |  standard formats only: MVT vector tiles, GeoJSON, JSON
                   v
 Open source    Martin tile server  +  small Python API (app/server.py)
                   |
                   v
 Open source    PostgreSQL + PostGIS   (sql/tile_function.sql, load_overture.py)
```

No API key, no sign-in, no ArcGIS Server or Enterprise.

## What we measured (greater Chennai, 1,117,876 Overture buildings, Chrome, laptop)

| | GeoJSON layer (whole table) | Vector tiles (Martin) |
|---|---|---|
| On the wire | 13.8 MB gzip (161.9 MB raw) | 0.12 MB (15 tiles) |
| Map drawn | 23.9 s (median of 3) | 2.0 s warm cache / 7.2 s every tile live from PostGIS |
| Browser JS heap | 650 MB (median) | 60 MB |

On 5,000 rows, GeoJSON is fine (2.3 s, 66 MB). Clicking the map runs `ST_DWithin` in PostGIS: about 5 ms.

## Run it

Needs PostgreSQL + PostGIS, Python 3.10+, and [Martin](https://martin.maplibre.org) (one binary).

```bash
git clone https://github.com/GeoAPI-Hub/arcgis-js-postgis
cd arcgis-js-postgis/ep01-arcgis-js-on-postgis

pip install duckdb psycopg2-binary
psql -U postgres -c "CREATE DATABASE arcgis_postgis"
psql -U postgres -d arcgis_postgis -c "CREATE EXTENSION postgis"

# 1. data: Overture buildings for any box (xmin ymin xmax ymax), as points
python load_overture.py --bbox 80.225 13.03 80.245 13.05      # small test box, a few minutes
python load_overture.py --bbox 80.10 12.85 80.35 13.25        # greater Chennai, ~1.1M buildings

# 2. the tile function
psql -U postgres -d arcgis_postgis -f sql/tile_function.sql

# 3. tiles (edit the connection string in martin/config.yaml first)
martin --config martin/config.yaml                            # http://127.0.0.1:3001

# 4. API + pages
cd app && python server.py                                    # http://127.0.0.1:8766
```

Database settings come from `PGHOST PGPORT PGDATABASE PGUSER PGPASSWORD` (default `localhost 5432 arcgis_postgis postgres postgres`).

Open:
- `http://127.0.0.1:8766/?mode=tiles`: ArcGIS JS + Martin vector tiles (the right way)
- `http://127.0.0.1:8766/?mode=geojson`: ArcGIS JS + the whole table as GeoJSON (the obvious way)
- `http://127.0.0.1:8766/?mode=small`: first 5,000 rows as GeoJSON
- `http://127.0.0.1:8766/maplibre.html`: the same back end with MapLibre GL JS
- `http://127.0.0.1:8766/openlayers.html`: the same back end with OpenLayers 10
- `http://127.0.0.1:8766/old.html`: trap demo: 4.x-style AMD code on the 5.2 CDN (white page)

Options: `&center=lon,lat&zoom=16` moves the map to your own box. `&srclayer=building` reproduces the silent wrong `source-layer` trap. `&nohud` hides the stats box.

## Files

| File | What it does |
|---|---|
| `load_overture.py` | Reads Overture buildings for a box from S3 with DuckDB and COPYs centroids into PostGIS |
| `sql/tile_function.sql` | `tiles_buildings(z,x,y)`: `ST_TileEnvelope` + `ST_AsMVTGeom` + `ST_AsMVT`; counts per cell below z15 |
| `martin/config.yaml` | Publishes only that function as `/tiles_buildings/{z}/{x}/{y}` |
| `app/server.py` | ~110-line Python API: `/api/buildings.geojson`, `/api/near` (ST_DWithin 500 m) |
| `app/index.html` | ArcGIS Maps SDK 5.2: `<arcgis-map>` component, GeoJSONLayer or VectorTileLayer, popup |
| `app/maplibre.html` | Same tiles and API with MapLibre GL JS |
| `app/openlayers.html` | Same tiles and API with OpenLayers 10 |
| `bench/bench.py`, `bench/extras.py` | Playwright + Chrome measurements (needs `pip install playwright`) |

## Three traps from the video
1. **Old tutorials:** 5.x loads as an ES module (`<script type="module" src="https://js.arcgis.com/5.2/">`). AMD `require()` code gives `require is not defined`. Widgets are deprecated since 5.0 and removed in 6.0 (planned Q1 2027), so use components.
2. **`source-layer` must match the layer name inside `ST_AsMVT`** (`buildings`). If it's wrong, the map loads with no error and draws nothing.
3. **Low-zoom tiles are the expensive ones.** The busiest z10 tile holds ~740k points (~2 s in PostGIS); street-level tiles take ~20 ms. Keep Martin's cache on.

## Notes
- Building data: [Overture Maps Foundation](https://overturemaps.org), buildings theme (ODbL; check the release's attribution).
- Basemap: Esri World Dark Gray Canvas tile service, used with attribution. Check Esri's terms for your deployment.
- ArcGIS Maps SDK for JavaScript is Esri's product, loaded from Esri's CDN. This repo's MIT licence covers only the code here.
