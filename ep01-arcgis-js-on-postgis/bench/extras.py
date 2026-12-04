"""
Extra real measurements for ArcGIS JS Ep 01 (needs server.py :8766 + Martin :3001 with cache ON, freshly started):

  warm    tiles mode 4x in fresh browsers: run 1 = cold Martin cache, runs 2-4 = warm
  traps   basemap style id without API key, wrong source-layer, 4.x AMD code on the 5.2 CDN
          -> console messages + screenshots trap_*.png
  near    /api/near (ST_DWithin 500 m on geography) at 9 Chennai points, 3x each -> db ms

    python extras.py warm|traps|near      -> extras_<name>.json
"""
import gzip
import json
import statistics
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

from bench import ARGS, HERE, VIEW, run

BASE = "http://127.0.0.1:8766/"


def warm():
    out = []
    with sync_playwright() as p:
        for i in range(4):
            r = run(p, "tiles")
            out.append(r)
            print(i, r["events"], r["heapMB"], flush=True)
    return {"cold_drawn_s": out[0]["events"]["drawn"] / 1000,
            "warm_drawn_s_median": statistics.median(r["events"]["drawn"] for r in out[1:]) / 1000,
            "runs": out}


def page_log(p, url, shot, wait_ms=12000):
    b = p.chromium.launch(channel="chrome", headless=True, args=ARGS)
    pg = b.new_context(viewport=VIEW).new_page()
    logs = []
    pg.on("console", lambda m: logs.append(f"{m.type}: {m.text}"))
    pg.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
    pg.goto(url)
    pg.wait_for_timeout(wait_ms)
    extra = pg.evaluate("[window.__bench || null, window.__log || null]")
    pg.screenshot(path=str(HERE / shot))
    b.close()
    return {"url": url, "console": logs[:40], "bench": extra[0], "log": extra[1]}


def traps():
    with sync_playwright() as p:
        return {
            "basemap_style_no_key": page_log(p, BASE + "?mode=small&basemap=dark-gray-vector", "trap_basemap.png"),
            "wrong_source_layer": page_log(p, BASE + "?mode=tiles&srclayer=building", "trap_srclayer.png"),
            "old_amd_code": page_log(p, BASE + "old.html", "trap_old.png", 15000),
        }


def near():
    pts = [(80.2707, 13.0827), (80.2340, 13.0418), (80.2100, 13.0500), (80.2500, 13.0000), (80.1800, 13.1200),
           (80.2900, 13.1400), (80.2200, 12.9500), (80.1500, 13.0300), (80.2600, 13.0600)]
    rows = []
    for lon, lat in pts:
        for k in range(3):
            t = time.perf_counter()
            r = json.loads(gzip.decompress(urllib.request.urlopen(f"{BASE}api/near?lon={lon}&lat={lat}&r=500").read()))
            rows.append({"lon": lon, "lat": lat, "rep": k, "total": r["total"], "db_ms": r["db_ms"],
                         "http_ms": round((time.perf_counter() - t) * 1000, 1)})
    warm_ = [r["db_ms"] for r in rows if r["rep"] > 0]
    return {"db_ms_median_warm": statistics.median(warm_), "db_ms_max_warm": max(warm_),
            "first_ms": [r["db_ms"] for r in rows if r["rep"] == 0], "rows": rows}


if __name__ == "__main__":
    name = sys.argv[1]
    res = {"warm": warm, "traps": traps, "near": near}[name]()
    (HERE / f"extras_{name}.json").write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != "runs" and k != "rows"}, indent=1)[:6000])
