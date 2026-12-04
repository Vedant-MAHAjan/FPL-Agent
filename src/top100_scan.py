"""One-off analysis: scan the live top-100 overall managers and compute
gameweek-by-gameweek behavioural patterns (chips, captaincy, transfers, bench,
rank volatility, template overlap, luck proxies).

Data is the keyless official FPL API only. Past seasons are NOT retrievable
(standings reset each year; the per-entry `past` array is a season-total summary
with no gameweek/pick detail), so this covers the current season's finished GWs.

Raw responses are cached to disk so re-runs don't re-hit the API.
"""

import json
import os
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

import requests

BASE = "https://fantasy.premierleague.com/api"
HEADERS = {"User-Agent": "Mozilla/5.0"}
OVERALL_LEAGUE = 314
CACHE_DIR = os.environ.get("SCAN_CACHE", "/tmp/fpl_top100_cache")
os.makedirs(CACHE_DIR, exist_ok=True)


def _cached_get(url: str, key: str, max_age=6 * 3600):
    path = os.path.join(CACHE_DIR, key + ".json")
    if os.path.exists(path) and (time.time() - os.path.getmtime(path)) < max_age:
        with open(path) as f:
            return json.load(f)
    for attempt in range(4):
        try:
            r = requests.get(url, headers=HEADERS, timeout=25)
            if r.status_code == 200:
                data = r.json()
                with open(path, "w") as f:
                    json.dump(data, f)
                return data
            if r.status_code in (429, 503):
                time.sleep(2 * (attempt + 1))
                continue
            r.raise_for_status()
        except requests.RequestException:
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"failed: {url}")


def bootstrap():
    return _cached_get(f"{BASE}/bootstrap-static/", "bootstrap")


def top_n_entries(n=100):
    ids = []
    page = 1
    while len(ids) < n:
        d = _cached_get(
            f"{BASE}/leagues-classic/{OVERALL_LEAGUE}/standings/?page_standings={page}",
            f"standings_p{page}",
        )
        rows = d["standings"]["results"]
        if not rows:
            break
        ids.extend(rows)
        if not d["standings"]["has_next"]:
            break
        page += 1
    return ids[:n]


def entry_history(eid):
    return _cached_get(f"{BASE}/entry/{eid}/history/", f"hist_{eid}")


def entry_picks(eid, gw):
    return _cached_get(f"{BASE}/entry/{eid}/event/{gw}/picks/", f"picks_{eid}_{gw}")


def event_live(gw):
    return _cached_get(f"{BASE}/event/{gw}/live/", f"live_{gw}")


def collect(n=100):
    bs = bootstrap()
    finished_gws = [e["id"] for e in bs["events"] if e["finished"]]
    entries = top_n_entries(n)
    eids = [e["entry"] for e in entries]

    # Prefetch histories + picks concurrently (gently).
    def fetch_hist(eid):
        return eid, entry_history(eid)

    def fetch_pick(args):
        eid, gw = args
        try:
            return (eid, gw), entry_picks(eid, gw)
        except Exception:
            return (eid, gw), None

    with ThreadPoolExecutor(max_workers=8) as ex:
        hist = dict(ex.map(fetch_hist, eids))
        pick_jobs = [(eid, gw) for eid in eids for gw in finished_gws]
        picks = dict(ex.map(fetch_pick, pick_jobs))

    live = {gw: event_live(gw) for gw in finished_gws}
    return {
        "bs": bs,
        "finished_gws": finished_gws,
        "entries": entries,
        "hist": hist,
        "picks": picks,
        "live": live,
    }


if __name__ == "__main__":
    data = collect(100)
    out = os.path.join(CACHE_DIR, "collected_meta.json")
    with open(out, "w") as f:
        json.dump(
            {
                "finished_gws": data["finished_gws"],
                "n_entries": len(data["entries"]),
                "n_pick_sets": sum(1 for v in data["picks"].values() if v),
            },
            f,
            indent=2,
        )
    print(json.dumps(json.load(open(out)), indent=2))
