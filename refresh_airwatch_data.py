#!/usr/bin/env python3
"""Refresh the CPCB data embedded in india_airwatch_ai.html and stamp the real refresh time.

Usage (needs your own free data.gov.in API key):
    export DATA_GOV_API_KEY=your_key_here
    python3 refresh_airwatch_data.py india_airwatch_ai.html

What it does
  1. Downloads the latest "Real time Air Quality Index from various locations" records
     from data.gov.in (CPCB) page by page.
  2. Rebuilds the AQ_DATA object in the same shape the app already uses.
  3. Rewrites DATA_REFRESHED to the newest CPCB last_update in the downloaded data (falls
     back to the current India time if the records carry none), so the "Last refreshed"
     badge shows the real age of the readings. It never invents a date.
  4. Keeps a backup copy (<file>.bak) and refuses to write if the download looks incomplete.

Test without the network:  python3 refresh_airwatch_data.py file.html --from-json records.json
Then re-upload the HTML to GitHub and to your Netlify site.
"""
import json, os, re, shutil, sys, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

RESOURCE = "3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"   # CPCB real-time AQ, data.gov.in
API = f"https://api.data.gov.in/resource/{RESOURCE}"
IST = timezone(timedelta(hours=5, minutes=30))
MIN_STATIONS, MIN_STATES = 300, 25                  # safety floor before overwriting


def fetch_all(key, page=1000):
    rows, offset = [], 0
    while True:
        q = urllib.parse.urlencode({"api-key": key, "format": "json", "limit": page, "offset": offset})
        with urllib.request.urlopen(f"{API}?{q}", timeout=60) as r:
            batch = json.load(r).get("records", [])
        rows += batch
        if len(batch) < page:
            return rows
        offset += page


def num(v):
    return None if v in (None, "", "NA", "nan", "NaN") else float(v)


def pick(r, *names):
    for n in names:                                  # the API has used both naming styles
        if n in r:
            return r[n]
    return None


def transform(records):
    stations = {}
    for r in records:
        lat, lon = num(r.get("latitude")), num(r.get("longitude"))
        if lat is None or lon is None or not r.get("station") or not r.get("state"):
            continue
        state = r["state"].strip().replace(" ", "_")
        d = stations.setdefault((state, r["station"]), dict(
            station=r["station"], city=r.get("city", ""), lat=lat, lon=lon, pollutants={}))
        pid = r.get("pollutant_id")
        if pid:
            d["pollutants"][pid] = {"min": num(pick(r, "min_value", "pollutant_min")),
                                    "max": num(pick(r, "max_value", "pollutant_max")),
                                    "avg": num(pick(r, "avg_value", "pollutant_avg"))}
    out = {}
    for (state, _), d in stations.items():
        out.setdefault(state, {}).setdefault(str(round(d["lon"], 4)), []).append(d)
    return out


def data_timestamp(records):
    """Newest CPCB last_update in the records (dd-mm-yyyy HH:MM:SS, India time), as ISO text."""
    best = None
    for r in records:
        try:
            t = datetime.strptime(str(r.get("last_update", "")).strip(), "%d-%m-%Y %H:%M:%S")
        except ValueError:
            continue
        best = t if best is None or t > best else best
    return best.replace(tzinfo=IST).isoformat(timespec="seconds") if best else None


def count(data):
    return sum(len(v) for st in data.values() for v in st.values())


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    path = sys.argv[1]
    if "--from-json" in sys.argv:
        records = json.load(open(sys.argv[sys.argv.index("--from-json") + 1], encoding="utf-8"))
    else:
        key = os.environ.get("DATA_GOV_API_KEY")
        if not key:
            sys.exit("Set DATA_GOV_API_KEY first (free key from data.gov.in).")
        records = fetch_all(key)
    data = transform(records)
    n, s = count(data), len(data)
    print(f"Built {n} stations in {s} states from {len(records)} records")
    if n < MIN_STATIONS or s < MIN_STATES:
        sys.exit(f"Too few stations/states (need {MIN_STATIONS}/{MIN_STATES}); file NOT changed.")
    html = open(path, encoding="utf-8").read()
    marker = "const AQ_DATA = "
    i = html.index(marker) + len(marker)
    _, end = json.JSONDecoder().raw_decode(html[i:])
    stamp = data_timestamp(records) or datetime.now(IST).isoformat(timespec="seconds")
    new = html[:i] + json.dumps(data, separators=(",", ":"), ensure_ascii=False) + html[i + end:]
    new, k = re.subn(r'const DATA_REFRESHED = "[^"]*";', f'const DATA_REFRESHED = "{stamp}";', new)
    if k != 1:
        sys.exit("DATA_REFRESHED line not found; file NOT changed.")
    shutil.copy(path, path + ".bak")
    open(path, "w", encoding="utf-8").write(new)
    print(f"Updated {path}; Last refreshed = {stamp}. Backup: {path}.bak")


if __name__ == "__main__":
    main()
