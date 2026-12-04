"""
Real browser benchmark for ArcGIS JS Ep 01: the same 1,117,876 PostGIS building points in
ArcGIS Maps SDK for JavaScript 5.2, two ways, in Chrome (headless, 1920x1080, fresh context each run):

  geojson  GET /api/buildings.geojson (tiny Python API, json_agg in PostGIS) -> GeoJSONLayer
  tiles    Martin (cache OFF: every tile is a PostGIS query) -> VectorTileLayer
  small    first 5,000 rows as GeoJSON (the 'it works on my demo data' case)

Per run: SDK ready, layer view ready, drawn (layerView not updating), JS heap, longest frozen frame,
bytes over the wire. Needs ../app/server.py on :8766 and Martin on :3001.

    python bench.py [runs]      # default 3 -> bench.json
    python bench.py record      # one screen recording per mode -> rec/<mode>.webm + loaded stills
"""
import json
import statistics
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent / "out"
HERE.mkdir(exist_ok=True)
URL = "http://127.0.0.1:8766/?mode="
VIEW = {"width": 1920, "height": 1080}
ARGS = ["--enable-precise-memory-info", "--enable-gpu", "--ignore-gpu-blocklist", "--use-angle=d3d11"]
MODES = ["tiles", "geojson", "small"]


def run(p, mode, record=False):
    b = p.chromium.launch(channel="chrome", headless=True, args=ARGS)
    kw = dict(viewport=VIEW)
    if record:
        (HERE / "rec").mkdir(exist_ok=True)
        kw.update(record_video_dir=str(HERE / "rec" / mode), record_video_size=VIEW)
    ctx = b.new_context(**kw)
    pg = ctx.new_page()
    net = {"bytes": 0, "tiles": 0}

    def on_resp(r):
        try:
            if "127.0.0.1" in r.url:
                sz = r.request.sizes()["responseBodySize"]
                net["bytes"] += sz
                net["tiles"] += "tiles_buildings" in r.url
        except Exception:
            pass

    pg.on("requestfinished", lambda req: on_resp(req.response()) if req.response() else None)
    t0 = time.time()
    pg.goto(URL + mode, wait_until="domcontentloaded")
    pg.wait_for_function("window.__bench && window.__bench.done === true", timeout=240_000, polling=500)
    wall = time.time() - t0
    pg.wait_for_timeout(1500)
    res = pg.evaluate("window.__bench")
    res.update(wall_s=round(wall, 2), wire_bytes=net["bytes"], tile_requests=net["tiles"])
    if record:
        pg.screenshot(path=str(HERE / f"{mode}_loaded.png"))
        # click the map centre: PostGIS ST_DWithin popup
        pg.mouse.click(VIEW["width"] * 0.45, VIEW["height"] * 0.55)
        pg.wait_for_timeout(2500)
        pg.screenshot(path=str(HERE / f"{mode}_popup.png"))
        res["near"] = pg.evaluate("window.__bench.lastNear")
    ctx.close()
    b.close()
    return res


def main():
    arg = sys.argv[1] if len(sys.argv) > 1 else "3"
    out = {}
    with sync_playwright() as p:
        if arg == "record":
            for m in MODES:
                out[m] = run(p, m, record=True)
                print(m, json.dumps(out[m]), flush=True)
            (HERE / "record.json").write_text(json.dumps(out, indent=1))
            return
        runs = int(arg)
        for m in MODES:
            out[m] = []
            for i in range(runs):
                r = run(p, m)
                out[m].append(r)
                print(m, i, json.dumps(r), flush=True)
        summary = {}
        for m, rs in out.items():
            med = lambda f: statistics.median(f(r) for r in rs)
            summary[m] = dict(drawn_s=med(lambda r: r["events"]["drawn"]) / 1000,
                              heap_mb=med(lambda r: r["heapMB"]),
                              max_frame_gap_ms=med(lambda r: r["maxFrameGap"]),
                              wire_mb=round(med(lambda r: r["wire_bytes"]) / 1048576, 2),
                              tile_requests=med(lambda r: r["tile_requests"]))
        print(json.dumps(summary, indent=1))
        (HERE / "bench.json").write_text(json.dumps({"summary": summary, "runs": out,
                                                     "when": time.strftime("%Y-%m-%d %H:%M")}, indent=1))


if __name__ == "__main__":
    main()
