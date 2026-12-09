#!/usr/bin/env python3
"""
Form og niveau: henter resultater og rangliste fra CQ Ranking (cqranking.com).

  - Løbskalenderen måned for måned (RaceCal.asp) → endagsløb og etapeløb (samlet)
    i de stærke klasser (WorldTour, ProSeries, .1 og nationale mesterskaber på linje).
  - Hvert løbs resultatliste (race.asp): placering, rytter, hold og CQ-point.
  - CQ-ranglisten (de første 1000) med sidste uges placering.

Gemmes trinvis i data/sources/cq/<år>.json — løb der allerede er hentet, hentes ikke igen,
undtagen de seneste dages løb (resultater kan blive rettet).

Brug:
    python scripts/scrape/fetch_cq_results.py            # indeværende år
    python scripts/scrape/fetch_cq_results.py --year 2026
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import ssl
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "data/sources/cq"
BASE = "https://cqranking.com/men/asp/gen/"
UA = "Mozilla/5.0 (X11; Linux x86_64) CykelManager/1.0"
REFRESH_DAYS = 10            # løb nyere end dette hentes igen
DELAY = 0.4

# Klasser: 1.WT1–3/2.WT1…, GT1–2 (grand tours), 1.PS/2.PS, 1.1/2.1, WCRR (VM), CC1 (EM), NC1–NC3 (stærke nationer)
KEEP_CLASS = re.compile(r"^(?:[12]\.(?:WT\d?|PS|1|HC)|GT\d|WCRR|CC1|NC[1-3]|OGRR)$")
SKIP_NAME = re.compile(r"I\.?T\.?T|Time Trial|Chrono|U23|Junior|TTT|Team Relay|Mixed", re.I)


def get(url):
    ctx = ssl.create_default_context(cafile="/root/.ccr/ca-bundle.crt") if Path("/root/.ccr/ca-bundle.crt").exists() else None
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30, context=ctx) as r:
                return r.read().decode("latin-1")
        except Exception as e:          # noqa: BLE001
            if i == 2:
                print("  fejl:", url, e)
                return ""
            time.sleep(2 + 3 * i)


def cells(row):
    return [html.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]


def rows(page, needle):
    return [r for r in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S) if needle in r]


def ddmmyyyy(s):
    d, m, y = s.split("/")
    return f"{int(y):04d}-{int(m):02d}-{int(d):02d}"


def calendar(year, month):
    out = []
    for r in rows(get(f"{BASE}RaceCal.asp?year={year}&month={month}"), "race.asp?raceid"):
        c = [x for x in cells(r) if x]
        rid = re.search(r"raceid=(\d+)", r).group(1)
        dates = [x for x in c if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", x)]
        cls = next((x for x in c if re.fullmatch(r"[12]\.[A-Z0-9]+|NC\d|CC\d|GT\d|WC[A-Z]*|OG[A-Z]*", x)), "")
        name = html.unescape(re.search(r"race\.asp\?raceid=\d+[^>]*>([^<]+)<", r).group(1)).strip()
        if not dates:
            continue
        out.append({"id": int(rid), "name": name, "class": cls, "start": ddmmyyyy(dates[0]),
                    "date": ddmmyyyy(dates[-1]), "stage": cls.startswith(("2.", "GT"))})
    return out


def results(race_id):
    res = []
    for r in rows(get(f"{BASE}race.asp?raceid={race_id}"), "rider.asp"):
        c = [x for x in cells(r) if x]
        m = re.search(r"riderid=(\d+)", r)
        pos = re.match(r"(\d+)\.", c[0]) if c else None
        if not (m and pos):
            continue
        pts = int(c[-1]) if c[-1].isdigit() else 0
        res.append([int(pos.group(1)), int(m.group(1)), c[1], c[2] if len(c) > 2 else "", pts])
    return res


def ranking(year, pages=10):
    out = []
    for i in range(pages):
        page = get(f"{BASE}cqRankingRider.asp?year={year}&current=1&start={1 + 100 * i}")
        got = 0
        for r in rows(page, "rider.asp"):
            c = [x for x in cells(r) if x]
            m = re.search(r"riderid=(\d+)", r)
            if not (m and c and re.match(r"\d+\.", c[0])):
                continue
            prev = re.match(r"\((\d+)\)", c[1])
            name_i = 2 if prev else 1
            out.append({"rank": int(c[0].rstrip(".")), "prev": int(prev.group(1)) if prev else None,
                        "cq": int(m.group(1)), "name": c[name_i], "team": c[name_i + 1], "pts": int(c[-1]) if c[-1].isdigit() else 0})
            got += 1
        if got < 100:
            break
        time.sleep(DELAY)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int, default=dt.date.today().year)
    a = ap.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    f = OUT_DIR / f"{a.year}.json"
    store = json.loads(f.read_text()) if f.exists() else {"year": a.year, "races": {}}
    today = dt.date.today()
    last_month = 12 if a.year < today.year else today.month

    cal = []
    for mo in range(1, last_month + 1):
        cal += calendar(a.year, mo)
        time.sleep(DELAY)
    keep = [r for r in cal if KEEP_CLASS.match(r["class"]) and not SKIP_NAME.search(r["name"])
            and r["date"] <= today.isoformat()]
    print(f"{a.year}: {len(cal)} løb i kalenderen, {len(keep)} i de valgte klasser")

    fresh = (today - dt.timedelta(days=REFRESH_DAYS)).isoformat()
    n = 0
    for r in keep:
        k = str(r["id"])
        old = store["races"].get(k)
        if old and old.get("res") and r["date"] < fresh:
            continue
        res = results(r["id"])
        store["races"][k] = {**r, "res": res}
        n += 1
        time.sleep(DELAY)
    print(f"  hentede {n} resultatlister")

    if a.year == today.year:
        store["ranking"] = ranking(a.year)
        store["ranking_date"] = today.isoformat()
        print(f"  rangliste: {len(store['ranking'])} ryttere")
    store["updated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    f.write_text(json.dumps(store, ensure_ascii=False, separators=(",", ":")))
    print("→", f.relative_to(ROOT), f"({f.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
