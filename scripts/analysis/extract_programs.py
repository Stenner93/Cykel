#!/usr/bin/env python3
"""
'Hvem kører': gør de hentede nyheder (data/sources/news/items.json) til
påstande om rytternes program — rytter, løb (kører / kører ikke), sikkerhed,
forventet rolle, kilde, dato og det citat påstanden bygger på.

Regler (bevidst enkle og gennemskuelige):
  - En sætning der nævner et løb (eller en gruppe som "brostensklassikerne")
    knyttes til rytteren i sætningen; nævnes ingen, til artiklens hovedperson
    (rytteren i overskriften eller den der nævnes oftest).
  - Kun FREMTID tæller: sætningen skal pege fremad ("næste år", "2027",
    "volgend jaar", "skal", "plans" …), eller artiklen handle om næste sæson,
    og den må ikke handle om fortiden ("vandt", "sidste år", "in 2026" …).
  - "ikke", "niet", "zonder", "skips" … lige før løbet = kører IKKE.
  - Sikkerhed: Bekræftet (officielt/udtaget/startliste), Plan/udtalt (program,
    mål, rytterens egne ord) eller Forventet/rygte (forventes, zou, likely …).
  - Rolle: kaptajn, hjælperytter, fri rolle/joker eller sprinter, hvis teksten siger det.

Påstande du selv har tjekket eller rettet, lægges i
data/klassiker/programs_manual_<sæson>.json og vises som "Tjekket".

Output: web/data/klassiker_news.json

Brug:
    python scripts/analysis/extract_programs.py
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from klassiker_text import (CERT_LABEL, RiderIndex, _rx, certainty, find_groups, find_races, load_riders,  # noqa: E402
                            negated, norm, role, sentences)

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "data/klassiker/config.json"
ITEMS = ROOT / "data/sources/news/items.json"
OUT = ROOT / "web/data/klassiker_news.json"

FUTURE = _rx(["naeste ar", "naeste sason", "naeste forar", "2027", "volgend jaar", "volgend seizoen", "komend voorjaar",
              "next year", "next season", "next spring", "skal", "vil", "kommer til at", "wil", "zal", "will",
              "plans", "planning", "plant", "program", "programma", "programme", "schedule", "doel", "doelen", "mal", "malet",
              "target", "targets", "satser", "satsning", "giver mig i kast", "bevestigt", "bekraefter", "confirms",
              "rijdt", "kører", "korer", "aims", "sigter", "focus", "fokus", "deelname", "deltager", "deltage", "bliver",
              "stiller op", "aan de start", "will ride", "set to ride", "returns to", "vender tilbage", "keert terug"])
PAST = _rx(["vandt", "seneste", "de seneste", "tidligere", "former", "voormalig", "oud winnaar", "ex", "defending", "forsvarende", "kørte", "korte", "sidste ar", "sidste sason", "sidste forar", "i ar", "har vaeret vant til",
            "de seneste ar", "tidligere ar", "hidtil", "won", "reed", "rode", "finished", "vorig jaar", "vorige seizoen",
            "dit jaar", "this year", "last year", "last season", "in 2026", "i 2026", "2025", "2024", "won in", "wint"])
# Eksplicit fremtid: kun disse kan opveje et fortidsord i samme sætning
FUTURE_STRONG = _rx(["2027", "naeste ar", "naeste sason", "naeste forar", "volgend jaar", "volgend seizoen", "komend voorjaar",
                     "next year", "next season", "next spring", "il prossimo anno"])
QUOTE_START = ("-", "–", "—", "“", "\"", "'")
FIRST_PERSON = _rx(["jeg", "mig", "ik", "mijn", "my", "we", "vi"])
# "X håber, at Y stiller op i …" er X's ønske, ikke Y's plan. Løb i en at-sætning efter et
# meningsverbum tæller kun, når sætningens subjekt er rytteren selv ("han", "jeg" …).
OPINION = re.compile(r"\b(haber|habede|tror|mener|forventer|onsker|drommer om|hopes?|hoping|hoped|expects?|thinks?|believes?|"
                     r"wants?|would like|hoopt|hoopte|denkt|verwacht|gelooft|wil graag)\b(?:\s+\w+){0,4}?\s+(at|dat|that|om at)\s+(\w+)")
SELF = {"han", "hun", "jeg", "vi", "he", "she", "i", "we", "hij", "zij", "ze", "ik", "wij", "we"}
JUNK = re.compile(r"SPONSORED_|▼|\"@type\"|Newsletter|Sign up|Subscribe|Advertisement|Lees ook|Læs også|Read more|"
                  r"^(Previous|Next) article|News By .{3,60} Published|Overzicht Voetbal|In dit artikel|In this article|I denne artikel|^\d{1,2} [A-ZÆØÅ'\"“‘]", re.I)
# "Gent-Wevelgem-vinderen Girmay", "former Flanders champion": løbet er en titel, ikke en melding
TITLE_AFTER = re.compile(r"^\s*(winner|winnaar|winnares|vinder|vinderen|champion|kampioen|winning|sejrherre)\b")
TITLE_BEFORE = re.compile(r"\b(former|ex|oud|tidligere|forhenvaerende|defending|reigning|regerende)\s*$")


def initial_ids(text, riders):
    """'Mads P.' → rytteren med fornavnet Mads og et efternavn på P (kun hvis entydigt blandt spillets ryttere)."""
    out = []
    for first, ini in re.findall(r"\b([A-ZÆØÅ][a-zæøåéè]+) ([A-ZÆØÅ])\.", text or ""):
        m = [r["id"] for r in riders if r.get("cat") and (r.get("full") or "").split()[:1] == [first]
             and norm(" ".join((r.get("full") or "").split()[1:]))[:1] == norm(ini)]
        if len(m) == 1:
            out.append(m[0])
    return out


def main():
    cfg = json.loads(CONFIG.read_text())
    season = cfg["season"]
    slugs = [r["slug"] for r in cfg["races"]]
    riders = load_riders()
    idx = RiderIndex(riders)
    byid = {r["id"]: r for r in riders}
    store = json.loads(ITEMS.read_text()) if ITEMS.exists() else {"items": {}}

    seen_titles = set()
    claims = []
    all_titles = {norm(it.get("title"))[:70] for it in store["items"].values() if len(norm(it.get("title"))) > 30}
    for url, it in sorted(store["items"].items(), key=lambda kv: kv[1].get("published") or "", reverse=True):
        if it.get("skip"):
            continue
        tkey = norm(it.get("title"))[:80]
        if tkey in seen_titles:                     # samme artikel i to feeds (Wielerflits NL/BE)
            continue
        seen_titles.add(tkey)
        title = it.get("title") or ""
        # Lister med links til andre artikler ("'Titel' - 'Titel' - …") er ikke artiklens tekst
        social = str(it.get("source", "")).startswith("Bluesky")
        paras = [p for i, p in enumerate(it.get("paras") or []) if not JUNK.search(p)
                 # en kort linje uden punktum er en overskrift/teaser til en anden artikel, ikke artiklens tekst
                 # (første linje er artiklens egen underrubrik og bliver)
                 and (social or i == 0 or len(p) > 170 or re.search(r"[.!?:\"”»]\s*$", p)) and not re.match(r"^(Racing|News|Tech|Fitness|Opinion) [A-Z‘']", p)
                 and len(re.findall(r"['’]\s+[-–]\s+", p)) < 2
                 and not any(t in norm(p) for t in all_titles if t != tkey[:70])]   # overskrift på en anden artikel
        full_nt = norm(title + " " + " ".join(paras))
        orig = title + " " + " ".join(paras)
        ok_hit = lambda rid, nt_, o: norm(byid[rid].get("full") or "") in nt_ or idx.surname_capitalized(rid, o)
        counts = Counter(rid for rid, _ in idx.find(full_nt) if ok_hit(rid, full_nt, orig))
        counts.update(initial_ids(orig, riders))
        title_ids = [rid for rid, _ in idx.find(norm(title)) if ok_hit(rid, norm(title), title)] + initial_ids(title, riders)
        subject = title_ids[0] if len(set(title_ids)) == 1 else (counts.most_common(1)[0][0]
                                                                  if counts and counts.most_common(1)[0][1] >= 2 else None)
        art_future = bool(FUTURE.search(norm(title))) or any(FUTURE.search(norm(p)) and not PAST.search(norm(p)) for p in paras[:2])

        per = {}
        for unit in [title] + paras:
            prev_ok = False
            for sent in sentences(unit):
                # "(???)" / "(hangt af van het weer)" efter et løb = usikkert; resten af parenteserne er bisætninger om andre
                sent = re.sub(r"\s*\((?:\?+|[^)]*(?:hangt af|depends|afhaenger|afhænger)[^)]*)\)", " onzekerx", sent)
                sent = re.sub(r"\s*\([^)]{3,160}\)", "", sent)     # parenteser er bisætninger om andre ("verslagen door Pogacar")
                nt = norm(sent)
                races = find_races(nt)
                groups = find_groups(nt)
                fut = bool(FUTURE.search(nt))
                past = bool(PAST.search(nt))
                strong = bool(FUTURE_STRONG.search(nt))
                ok = strong or (fut and not past) or (len(sent) < 45 and prev_ok and not past)
                prev_ok = ok
                if not races and not groups:
                    continue
                if not ok:
                    continue
                hits = [(rid, pos) for rid, pos in idx.find(nt, tuple(counts))
                        if norm(byid[rid].get("full") or "") in nt or idx.surname_capitalized(rid, sent)]
                ids = list(dict.fromkeys(rid for rid, _ in hits))
                quoted = sent.lstrip().startswith(QUOTE_START) or bool(FIRST_PERSON.search(nt))
                if not ids:
                    if subject is None:
                        continue
                    hits = [(subject, 0)]
                    ids = [subject]
                if len(ids) > 3:                    # lister over mange ryttere: for usikkert at fordele
                    continue
                cert = certainty(nt)
                if quoted and cert < 2 and not re.search(r"haber|hoopt|hopes|ved ikke|weet niet|not sure", nt):
                    cert = 2
                if sent.rstrip().endswith("?"):        # spørgsmål er ikke en melding
                    cert = 1
                rl = role(nt)

                def owner(pos):                     # nærmeste rytter foran løbet, ellers den første efter
                    before = [h for h in hits if h[1] <= pos]
                    return (max(before, key=lambda h: h[1]) if before else min(hits, key=lambda h: h[1]))[0]
                op = [(m.start(), m.group(3)) for m in OPINION.finditer(nt)]

                def hearsay(a, rid):                # løbet står i en "X håber, at …"-sætning om en anden
                    for pos, subj in op:
                        if pos < a and subj not in SELF:
                            speaker = [h for h, p_ in hits if p_ < pos]
                            if not speaker or speaker[-1] != rid or subj not in norm(byid[rid].get("full") or "").split():
                                return True
                    return False
                touched = set()
                many = len(ids) > 1
                # Nej pr. løb. En opremsning arver nej'et fra det sidste løb i listen:
                # "Strade Bianche, In Flanders Fields en Parijs-Roubaix zal hij niet rijden"
                rs = sorted(races, key=lambda x: x[1])
                neg = {r_[1]: negated(nt, r_[1], end=r_[2]) for r_ in rs}
                for k in range(len(rs) - 2, -1, -1):
                    gap = nt[rs[k][2]:rs[k + 1][1]]
                    if neg[rs[k + 1][1]] and re.fullmatch(r"\s*(?:(?:en|og|and|e|et|y|in flanders fields|kuurne brussel kuurne)\s*)*", gap):
                        neg[rs[k][1]] = True
                # Sikkerhed pr. led: "Zeker is dat … Omloop, maar daar komen wellicht …" — "wellicht" gælder kun sidste led
                cuts = [0] + [m.start() for m in re.finditer(r"\b(maar|but|men|ma|mens|while|terwijl)\b", nt)] + [len(nt)]

                def clause_cert(a):
                    for x, y in zip(cuts, cuts[1:]):
                        if x <= a < y:
                            cc = certainty(nt[x:y])
                            if quoted and cc < 2 and not re.search(r"haber|hoopt|hopes|ved ikke|weet niet|not sure", nt[x:y]):
                                cc = 2
                            return 1 if sent.rstrip().endswith("?") else cc
                    return cert
                for slug, a, e in races:
                    if TITLE_AFTER.search(nt[e:e + 20]) or TITLE_BEFORE.search(nt[max(0, a - 25):a]):
                        continue
                    rid = owner(a)
                    if hearsay(a, rid):
                        continue
                    c = per.setdefault(rid, {"yes": Counter(), "no": Counter(), "groups": set(), "cert": 0, "role": None, "quotes": []})
                    (c["no"] if neg[a] else c["yes"])[slug] += 1
                    # står løbet før alle de nævnte ryttere i en sætning med flere ryttere, er ejerskabet et gæt
                    # citat ("…", siger X) hvor løbet står før rytteren: det er en anden, der taler om ham
                    first_after = not any(p_ <= a for _, p_ in hits)
                    rcert = 1 if (first_after and (many or sent.lstrip().startswith(QUOTE_START))) else clause_cert(a)
                    if nt[e:e + 12].strip().startswith("onzekerx"):
                        rcert = 1
                    c.setdefault("rc", {})[slug] = max(c.get("rc", {}).get(slug, 0), rcert)
                    touched.add(rid)
                for g, a, _ in groups:
                    rid = owner(a)
                    if hearsay(a, rid):
                        continue
                    c = per.setdefault(rid, {"yes": Counter(), "no": Counter(), "groups": set(), "cert": 0, "role": None, "quotes": []})
                    if not negated(nt, a):
                        c["groups"].add(g)
                    touched.add(rid)
                for rid in touched:
                    c = per[rid]
                    c["cert"] = max(c["cert"], cert)
                    c["role"] = c["role"] or rl
                    if len(c["quotes"]) < 3 and sent[:280] not in c["quotes"]:
                        c["quotes"].append(sent[:280])

        for rid, c in per.items():
            # Et udtrykkeligt nej er mere præcist end et ja i samme artikel ("alle monumenter på nær Roubaix")
            no = {k for k, v in c["no"].items() if v >= c["yes"].get(k, 0)}
            yes = {k for k in c["yes"] if k not in no}
            c["yes"], c["no"] = yes, no
            if not (c["yes"] or c["no"] or c["groups"]):
                continue
            if c.get("rc") and not c["groups"]:          # meldingens sikkerhed = det stærkeste løb i den
                c["cert"] = max(v for k, v in c["rc"].items() if k in c["yes"] or k in c["no"]) if (c["yes"] or c["no"]) else c["cert"]
            r = byid.get(rid, {})
            claims.append({
                "rider": rid, "name": r.get("name"), "full": r.get("full"), "cat": r.get("cat"),
                "yes": [s for s in slugs if s in c["yes"]], "no": [s for s in slugs if s in c["no"]],
                "groups": sorted(c["groups"]), "certainty": c["cert"], "certainty_label": CERT_LABEL[c["cert"]],
                "race_cert": {k: v for k, v in c.get("rc", {}).items() if v != c["cert"]},
                "role": c["role"], "source": it["source"], "url": url, "title": title,
                "published": it.get("published"), "quotes": c["quotes"], "checked": False,
            })

    # Manuelt tjekkede påstande (vises øverst og vinder over automatikken)
    man_f = ROOT / f"data/klassiker/programs_manual_{season}.json"
    manual = json.loads(man_f.read_text()).get("claims", []) if man_f.exists() else []
    for m in manual:
        r = byid.get(m["rider"], {})
        claims.append({**{"name": r.get("name"), "full": r.get("full"), "cat": r.get("cat"), "groups": [], "no": [],
                          "role": None, "quotes": [], "certainty": 2}, **m, "checked": True,
                       "certainty_label": CERT_LABEL[m.get("certainty", 2)]})

    OUT.write_text(json.dumps({
        "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "news_updated": store.get("updated"),
        "season": season, "races": slugs,
        "groups": {"brosten": "Brostensklassikerne", "ardenner": "Ardennerne"},
        "sources": sorted({c["source"] for c in claims}),
        "claims": claims,
    }, ensure_ascii=False, separators=(",", ":")))
    n_r = len({c["rider"] for c in claims})
    print(f"{len(claims)} påstande om {n_r} ryttere ({len(manual)} tjekkede) → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
