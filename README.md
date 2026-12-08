# ArcGIS JS + PostGIS

Code for the **ArcGIS JS + PostGIS** series on the TechStack Spatial YouTube channel: real ArcGIS Maps SDK for JavaScript (5.x, components) web maps on top of your own PostGIS data. No ArcGIS Server, no Enterprise licence.

```
 Browser        FRONT END (swappable)   ArcGIS Maps SDK for JS 5.x   (or MapLibre GL JS, OpenLayers ...)
                   |  standard formats only: MVT vector tiles, GeoJSON, JSON
                   v
 Open source    Martin tile server  +  small Python API
                   |
                   v
 Open source    PostgreSQL + PostGIS
```

The whole back end is open source. ArcGIS JS is only the front end, and because it talks only standard formats, you can swap it for another library without touching the server.

## Episodes

| # | Folder | What it covers |
|---|---|---|
| 1 | [`ep01-arcgis-js-on-postgis`](https://github.com/GeoAPI-Hub/arcgis-js-postgis/tree/main/ep01-arcgis-js-on-postgis) | 1.1M PostGIS buildings in ArcGIS JS 5.2: GeoJSONLayer vs Martin vector tiles (24 s vs 2 s), ST_DWithin popups, the same back end in MapLibre and OpenLayers, 3 traps |

Each episode folder is self-contained, with its own README and run steps.

## Licence
MIT for the code in this repo. The ArcGIS Maps SDK for JavaScript is Esri's product, loaded from Esri's CDN. Data and basemap terms are listed in each episode's README.
