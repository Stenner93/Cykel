#!/usr/bin/env python3
"""
Form og niveau → web/data/klassiker_form.json

Kobler CQ Ranking-resultaterne (data/sources/cq/<år>.json) til spillets ryttere
(web/data/klassiker_riders.json) og skriver for hver rytter:
  - sæsonens resultater: [løb-index, placering, CQ-point]
  - CQ-rangliste nu og ugen før
Formtal, bevægelse og top-5 regnes i browseren, så man kan vælge en anden dato.

Brug:
    python scripts/build/build_klassiker_form.py [--year 2026]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/analysis"))
from klassiker_text import norm  # noqa: E402

RIDERS = ROOT / "web/data/klassiker_riders.json"
OUT = ROOT / "web/data/klassiker_form.json"


def split_cq(name):
    """'VAN DER POEL Mathieu' → ('mathieu', 'van der poel')."""
    toks = name.split()
    sur = [t for t in toks if t.upper() == t and any(c.isalpha() for c in t)]
    first = [t for t in toks if t not in sur]
    return norm(" ".join(first)), norm(" ".join(sur))


class Matcher:
    def __init__(self, riders):
        self.full, self.loose = {}, {}
        for r in riders:
            f = norm(r.get("full") or "")
            if not f:
                continue
            self.full[f] = r["id"]
            toks = f.split()
            self.loose.setdefault((toks[0], toks[-1]), []).append(r["id"])
            self.loose.setdefault((toks[0][:1], toks[-1]), []).append(r["id"])

    def __call__(self, cq_name):
        first, sur = split_cq(cq_name)
        if not sur:
            return None
        for k in (f"{first} {sur}", f"{sur} {first}"):
            if k in self.full:
                return self.full[k], 3
        f1 = (first.split() or [""])[0]
        for last in reversed(sur.split()):                 # 'DEL TORO ROMERO Isaac' → romero, toro …
            for key, strength in (((f1, last), 2), ((f1[:1], last), 1)):
                ids = set(self.loose.get(key, []))
                if len(ids) == 1:
                    return ids.pop(), strength
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int, default=None)
    a = ap.parse_args()
    files = sorted((ROOT / "data/sources/cq").glob("*.json"))
    if a.year:
        files = [f for f in files if f.stem == str(a.year)]
    if not files:
        print("ingen CQ-data — kør scripts/scrape/fetch_cq_results.py")
        return
    # Nyeste år med mindst 20 løb (i januar vises den forrige sæson, indtil den nye er i gang)
    srcs = [json.loads(f.read_text()) for f in files]
    src = next((x for x in reversed(srcs) if len(x["races"]) >= 20), srcs[-1])
    riders = json.loads(RIDERS.read_text())["riders"]
    match = Matcher(riders)

    races = sorted(src["races"].values(), key=lambda r: (r["date"], r["id"]))
    # 1) CQ-rytter → spillets rytter; får to CQ-ryttere samme match, vinder det mest præcise navn,
    #    ved lighed den med flest CQ-point
    names, cq_pts = {}, {}
    for r in races:
        for pos, cq, name, team, pts in r["res"]:
            names[cq] = name
            cq_pts[cq] = cq_pts.get(cq, 0) + pts
    for x in src.get("ranking", []):
        names[x["cq"]] = x["name"]
    best = {}
    for cq, name in names.items():
        m = match(name)
        if m:
            rid, strength = m
            key = (strength, cq_pts.get(cq, 0))
            if rid not in best or key > best[rid][1]:
                best[rid] = (cq, key)
    cq_ids = {cq: rid for rid, (cq, _) in best.items()}

    out_races, per = [], {}
    for i, r in enumerate(races):
        out_races.append({"n": r["name"].replace("\x92", "'"), "c": r["class"], "d": r["date"], "s": r["start"],
                          "st": 1 if r["stage"] else 0, "f": len(r["res"])})
        for pos, cq, name, team, pts in r["res"]:
            if cq in cq_ids:
                per.setdefault(cq_ids[cq], []).append([i, pos, pts])

    # 2) Ranglisten: placering nu, placering sidste sæson (tallet i parentes) og point
    rank = {cq_ids[x["cq"]]: [x["rank"], x["prev"], x["pts"]] for x in src.get("ranking", []) if x["cq"] in cq_ids}

    cat_ids = {r["id"] for r in riders if r.get("cat")}
    found = {rid for rid in per} | set(rank)
    miss = sorted(r.get("full") or r["name"] for r in riders if r.get("cat") and r["id"] not in found)
    OUT.write_text(json.dumps({
        "updated": src.get("updated"), "year": src["year"], "ranking_date": src.get("ranking_date"),
        "source": "CQ Ranking (cqranking.com)", "races": out_races,
        "riders": {rid: {"res": per.get(rid, []), "rank": rank.get(rid), "cq": best[rid][0]}
                   for rid in sorted(found)},
    }, ensure_ascii=False, separators=(",", ":")))
    print(f"{len(out_races)} løb · {len(found)} ryttere koblet ({len(found & cat_ids)}/{len(cat_ids)} med kategori)"
          f" → {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB)")
    if miss:
        print("  uden CQ-data:", ", ".join(miss[:40]), "…" if len(miss) > 40 else "")


if __name__ == "__main__":
    main()
