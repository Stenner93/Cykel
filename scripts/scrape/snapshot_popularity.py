#!/usr/bin/env python3
"""
Andre managers: popularitet (hvor stor en andel der har rytteren) fra
Holdet.dk og Sporza Wielermanager, gemt som ét øjebliksbillede pr. dag.
Tendensen (købes / sælges) er forskellen mellem billederne.

  Holdet:  games/<id>/players  → popularity pr. rytter (kræver config holdet.game_id)
  Sporza:  wielermanager.sporza.be/api/<spil>/cyclists → popularity + pris.
           Spillet tages fra config "sporza_slug"; er den tom, findes
           forårsspillet selv på Sporzas forside (det der ikke er Giro/Tour/Vuelta).

Gemmes i data/sources/popularity/<kilde>/<YYYY-MM-DD>.json og samles til
web/data/klassiker_market.json (seneste tal + ændring over 1 og 7 dage).

Brug:
    python scripts/scrape/snapshot_popularity.py
    python scripts/scrape/snapshot_popularity.py --sporza-slug tour-m-26 --out-dir /tmp/x   # test på et andet spil
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))
from klassiker_text import load_riders, norm  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "data/klassiker/config.json"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def get_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", errors="replace")


def holdet(game_id):
    d = get_json(f"https://www.holdet.dk/api/season/games/{game_id}/players")
    persons = d["_embedded"]["persons"]
    out = {}
    for it in d["items"]:
        p = persons.get(str(it["personId"]), {})
        name = f"{p.get('firstName', '')} {p.get('lastName', '')}".strip()
        out[name] = {"pop": round(100 * (it.get("popularity") or 0), 2), "out": bool(it.get("isOut"))}
    return out


def sporza_slug():
    html = get_text("https://wielermanager.sporza.be/")
    slugs = sorted(set(re.findall(r'"/([a-z]+-m-\d{2})"', html)))
    spring = [s for s in slugs if not re.match(r"(giro|tour|vlta|vuelta)-", s)]
    # nyeste sæson først ("vrjr-m-27" før "vrjr-m-26")
    spring.sort(key=lambda s: int(s.rsplit("-", 1)[-1]), reverse=True)
    return spring[0] if spring else None


def sporza(slug):
    d = get_json(f"https://wielermanager.sporza.be/api/{slug}/cyclists")
    out = {}
    for c in d.get("cyclists", []):
        out[c.get("fullName") or f"{c.get('firstName')} {c.get('lastName')}"] = {
            "pop": round(100 * (c.get("popularity") or 0), 2), "price": c.get("price"),
            "out": c.get("participating") is False}
    return out


def nearest_before(snaps, day, days_back, slack):
    """Nyeste billede mellem days_back og days_back+slack dage før — ellers intet."""
    lo, hi = day - dt.timedelta(days=days_back + slack), day - dt.timedelta(days=days_back)
    older = [d for d in snaps if lo <= d <= hi]
    return max(older) if older else None


def build_market(base, riders, sources_meta):
    full_ix, sur_ix = {}, {}
    for r in riders:
        f = norm(r.get("full") or "")
        if f:
            full_ix[f] = r["id"]
            sur_ix.setdefault((f.split()[0][:1], f.split()[-1]), []).append(r["id"])

    def match(name):
        n = norm(name)
        if n in full_ix:
            return full_ix[n]
        t = n.split()
        if len(t) >= 2:
            ids = sur_ix.get((t[0][:1], t[-1]), [])
            if len(ids) == 1:
                return ids[0]
        return None

    market = {"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "sources": {}, "riders": {}}
    for src in ("holdet", "sporza"):
        d = base / src
        files = sorted(d.glob("*.json")) if d.exists() else []
        if not files:
            continue
        snaps = {dt.date.fromisoformat(f.stem): json.loads(f.read_text()) for f in files}
        last = max(snaps)
        cur = snaps[last]
        d1, d7 = nearest_before(snaps, last, 1, 2), nearest_before(snaps, last, 7, 3)
        market["sources"][src] = {"latest": last.isoformat(), "game": cur.get("game"), "days": len(snaps),
                                  "vs1": d1.isoformat() if d1 else None, "vs7": d7.isoformat() if d7 else None,
                                  "matched": 0, "riders": len(cur["riders"])}
        for name, v in cur["riders"].items():
            rid = match(name)
            if not rid:
                continue
            market["sources"][src]["matched"] += 1
            rec = {"pop": v["pop"]}
            if v.get("price") is not None:
                rec["price"] = v["price"]
            if v.get("out"):
                rec["out"] = True
            for key, dd in (("d1", d1), ("d7", d7)):
                if dd and name in snaps[dd]["riders"]:
                    rec[key] = round(v["pop"] - snaps[dd]["riders"][name]["pop"], 2)
            market["riders"].setdefault(rid, {})[src] = rec
    return market


def main():
    cfg = json.loads(CONFIG.read_text())
    ap = argparse.ArgumentParser()
    ap.add_argument("--sporza-slug", default=cfg.get("sporza_slug"))
    ap.add_argument("--holdet-game", type=int, default=cfg["holdet"].get("game_id"))
    ap.add_argument("--out-dir", default=str(ROOT / "data/sources/popularity"))
    ap.add_argument("--market-out", default=str(ROOT / "web/data/klassiker_market.json"))
    args = ap.parse_args()
    base = Path(args.out_dir)
    today = dt.date.today().isoformat()

    if args.holdet_game:
        try:
            rows = holdet(args.holdet_game)
            (base / "holdet").mkdir(parents=True, exist_ok=True)
            (base / "holdet" / f"{today}.json").write_text(json.dumps({"game": args.holdet_game, "riders": rows}, ensure_ascii=False))
            print(f"Holdet spil {args.holdet_game}: {len(rows)} ryttere")
        except Exception as e:
            print(f"Holdet: intet svar ({str(e)[:60]})")
    else:
        print("Holdet: intet spil-id i config endnu — springer over")

    slug = args.sporza_slug
    if not slug:
        try:
            slug = sporza_slug()
        except Exception as e:
            print(f"Sporza: forsiden svarer ikke ({str(e)[:60]})")
    if slug:
        try:
            rows = sporza(slug)
            if rows:
                (base / "sporza").mkdir(parents=True, exist_ok=True)
                (base / "sporza" / f"{today}.json").write_text(json.dumps({"game": slug, "riders": rows}, ensure_ascii=False))
            print(f"Sporza {slug}: {len(rows)} ryttere")
        except Exception as e:
            print(f"Sporza {slug}: fejl ({str(e)[:60]})")
    else:
        print("Sporza: intet forårsspil åbent endnu")

    market = build_market(base, load_riders(), {})
    Path(args.market_out).write_text(json.dumps(market, ensure_ascii=False, separators=(",", ":")))
    for s, m in market["sources"].items():
        print(f"  {s}: {m['matched']}/{m['riders']} koblet, {m['days']} dag(e) data, seneste {m['latest']}")
    print(f"Skrev {args.market_out}")


if __name__ == "__main__":
    main()
