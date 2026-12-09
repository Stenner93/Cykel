#!/usr/bin/env python3
"""
Henter cykelnyheder til 'Hvem kører' fra kilderne i data/klassiker/news_sources.json:
RSS/Atom-feeds (Feltet, Wielerflits, Sporza, Nieuwsblad, HLN, Cyclingnews …),
sitemaps (CyclingUpToDate) og Bluesky-konti (medier, journalister, hold, ryttere).

Kun artikler der nævner en rytter fra spillet OG et af løbene (eller en
løbsgruppe som "brostensklassikerne") gemmes, og kun de afsnit der handler om
det — til data/sources/news/items.json. Artikler der allerede er hentet,
hentes ikke igen, så kørslen er billig nok til at gå med i den daglige kørsel.

Brug:
    python scripts/scrape/fetch_news.py
    python scripts/scrape/fetch_news.py --max-new 80 --days 30
"""
from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import html
import json
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))
from klassiker_text import (CYCLING_RX, RiderIndex, find_groups, find_races, load_riders, norm)  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ROOT / "data/klassiker/news_sources.json"
OUT = ROOT / "data/sources/news/items.json"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"


def get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "da,nl;q=0.8,en;q=0.7"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode(r.headers.get_content_charset() or "utf-8", errors="replace")


def strip(s):
    return html.unescape(re.sub(r"<[^>]+>", " ", s or "")).strip()


def parse_date(s):
    if not s:
        return None
    try:
        return email.utils.parsedate_to_datetime(s).astimezone(dt.timezone.utc)
    except Exception:
        pass
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(dt.timezone.utc)
    except Exception:
        return None


def feed_items(xml):
    """RSS 2.0 og Atom -> [{title, url, date, summary}]. Tolerant regex-læsning,
    så navnerum (dc:, content:, media:) og små XML-fejl ikke vælter en hel feed."""
    def tag(block, *names):
        for n in names:
            m = re.search(r"<" + n + r"(?:\s[^>]*)?>(.*?)</" + n + r">", block, re.S)
            if m:
                v = m.group(1).strip()
                v = re.sub(r"^<!\[CDATA\[(.*)\]\]>$", r"\1", v, flags=re.S)
                return v
        return None
    out = []
    for block in re.findall(r"<(?:item|entry)(?:\s[^>]*)?>(.*?)</(?:item|entry)>", xml, re.S):
        url = tag(block, "link")
        if not url or url.startswith("<"):
            m = re.search(r'<link[^>]*href="([^"]+)"', block)
            url = m.group(1) if m else None
        out.append({"title": strip(tag(block, "title") or ""), "url": (url or "").strip(),
                    "date": parse_date(tag(block, "pubDate", "published", "updated", "dc:date")),
                    "summary": strip(tag(block, "description", "summary", "content:encoded", "content") or "")})
    return out


def sitemap_items(xml, path_filter=None):
    out = []
    for loc, mod in re.findall(r"<loc>(.*?)</loc>\s*(?:<lastmod>(.*?)</lastmod>)?", xml, re.S):
        loc = loc.strip()
        if loc.endswith(".xml"):
            continue
        if path_filter and path_filter not in loc:
            continue
        out.append({"title": loc.rstrip("/").split("/")[-1].replace("-", " "), "url": loc, "date": parse_date(mod), "summary": ""})
    return out


def sitemap_children(xml):
    return [u.strip() for u in re.findall(r"<loc>(.*?\.xml)</loc>", xml)]


def bluesky_items(handle):
    u = ("https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed?filter=posts_no_replies&limit=60&actor=" + handle)
    d = json.loads(get(u))
    out = []
    for f in d.get("feed", []):
        p = f.get("post", {})
        rec = p.get("record", {})
        uri = p.get("uri", "")
        rkey = uri.rsplit("/", 1)[-1]
        ext = (p.get("embed") or {}).get("external") or {}
        text = rec.get("text", "")
        if ext:
            text += " — " + (ext.get("title") or "") + ". " + (ext.get("description") or "")
        out.append({"title": text[:140], "url": f"https://bsky.app/profile/{handle}/post/{rkey}",
                    "date": parse_date(rec.get("createdAt")), "summary": text, "post": True,
                    "link": ext.get("uri")})
    return out


def article_text(url):
    """-> (afsnit, dato) fra artikelsiden. <p>-afsnit + datePublished fra ld+json."""
    x = get(url)
    date = None
    for m in re.finditer(r'"datePublished"\s*:\s*"([^"]+)"', x):
        date = parse_date(m.group(1))
        if date:
            break
    paras = [strip(p) for p in re.findall(r"<p[^>]*>(.*?)</p>", x, re.S)]
    # Rigtige afsnit er korte; meget lange "afsnit" er indlejrede blokke (menuer, scripts, links)
    paras = [" ".join(p.split()) for p in paras if 40 < len(p) < 1500]
    return paras, date


def relevant(text, rx_idx):
    nt = norm(text)
    return bool(find_races(nt) or find_groups(nt)) and bool(rx_idx.find(nt))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-new", type=int, default=60, help="højst så mange nye artikler pr. kørsel")
    ap.add_argument("--days", type=int, default=None)
    ap.add_argument("--delay", type=float, default=0.4)
    ap.add_argument("--per-source", type=int, default=25, help="højst så mange nye pr. kilde pr. kørsel")
    args = ap.parse_args()

    cfg = json.loads(SOURCES.read_text())
    days = args.days or cfg.get("days_back", 21)
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
    idx = RiderIndex(load_riders())

    store = json.loads(OUT.read_text()) if OUT.exists() else {"items": {}}
    items = store["items"]
    new = checked = 0
    report = []
    for src in cfg["sources"]:
        try:
            if src["type"] == "rss":
                cands = feed_items(get(src["url"]))
            elif src["type"] == "sitemap":
                xml = get(src["url"])
                kids = sitemap_children(xml)
                cands = []
                for k in (kids[:3] if kids else []):          # nyeste delkort
                    cands += sitemap_items(get(k), src.get("path_filter"))
                if not kids:
                    cands = sitemap_items(xml, src.get("path_filter"))
            elif src["type"] == "bluesky":
                cands = bluesky_items(src["handle"])
            else:
                continue
        except Exception as e:
            report.append(f"  ! {src['name']}: {str(e)[:70]}")
            continue
        n_src = 0
        cands.sort(key=lambda c: c["date"] or dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc), reverse=True)
        for c in cands:
            if n_src >= args.per_source:
                break
            if not c["url"] or c["url"] in items:
                continue
            if c["date"] and c["date"] < since:
                continue
            head = c["title"] + " " + c["summary"]
            nt = norm(head)
            # Forfilter på overskrift/resumé: cykling, et løb eller en kendt rytter
            if not (CYCLING_RX.search(nt) or find_races(nt) or idx.find(nt)) and src["type"] != "sitemap":
                continue
            if src["type"] == "sitemap" and not (idx.find(nt) or find_races(nt) or CYCLING_RX.search(nt)):
                continue
            if new >= args.max_new:
                break
            checked += 1
            paras, date = ([c["summary"]], c["date"]) if c.get("post") else ([], None)
            if not c.get("post"):
                try:
                    paras, date = article_text(c["url"])
                    time.sleep(args.delay)
                except Exception:
                    paras = [c["summary"]] if c["summary"] else []
                if not paras and c["summary"]:
                    paras = [c["summary"]]
            if date and date < since:                     # artiklens egen dato er for gammel
                items[c["url"]] = {"skip": True, "source": src["name"]}
                continue
            full = c["title"] + ". " + " ".join(paras)
            if not relevant(full, idx):
                items[c["url"]] = {"skip": True, "source": src["name"]}      # husk, så den ikke hentes igen
                continue
            # Behold kun de afsnit der nævner en rytter, et løb, eller er citater
            keep = [p for p in paras if find_races(norm(p)) or find_groups(norm(p)) or idx.find(norm(p))
                    or p.lstrip().startswith(("-", "–", "—", "“", "\""))][:14]
            d = date or c["date"]
            items[c["url"]] = {"source": src["name"], "lang": src.get("lang"), "title": c["title"],
                               "published": d.strftime("%Y-%m-%dT%H:%MZ") if d else None,
                               "fetched": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
                               "paras": keep, "post": bool(c.get("post")), "link": c.get("link")}
            new += 1
            n_src += 1
        report.append(f"  {src['name']:30} {len(cands):>4} i feed, {n_src:>3} nye relevante")

    # Ryd gamle "skip"-markeringer, så filen ikke vokser for evigt
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "items": items},
                              ensure_ascii=False, indent=0))
    print("\n".join(report))
    print(f"{new} nye relevante artikler/opslag ({checked} undersøgt) → {OUT.relative_to(ROOT)} "
          f"({sum(1 for v in items.values() if not v.get('skip'))} relevante i alt)")


if __name__ == "__main__":
    main()
