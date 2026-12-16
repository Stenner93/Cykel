#!/usr/bin/env python3
"""
Fælles tekstgenkendelse til 'Hvem kører': ryttere, løb (på dansk, hollandsk,
engelsk, fransk og italiensk), nægtelser, sikkerhed og rolle.

Bevidst enkle regler frem for en sprogmodel: hver påstand gemmes med citatet
den bygger på, så du altid selv kan se hvorfor en rytter står som han gør.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def norm(s):
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).replace("ł", "l").replace("ø", "o").replace("æ", "ae").replace("å", "a")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s.lower()).split())


# ── Løb ──────────────────────────────────────────────────────────────────
# Længste alias først, så "dwars door vlaanderen" fanges før "vlaanderen".
RACE_ALIASES = {
    "omloop-het-nieuwsblad": ["omloop het nieuwsblad", "omloop nieuwsblad", "omloop"],
    "strade-bianche": ["strade bianche"],
    "milano-sanremo": ["milano sanremo", "milaan sanremo", "milaan san remo", "milan sanremo", "milan san remo", "sanremo", "san remo", "la primavera"],
    "classic-brugge-de-panne": ["classic brugge de panne", "brugge de panne", "bruges la panne", "brugge la panne", "de panne"],
    "e3-harelbeke": ["e3 saxo classic", "e3 saxo bank classic", "e3 harelbeke", "e3 classic", "e3"],
    "gent-wevelgem": ["gent wevelgem", "gand wevelgem", "ghent wevelgem", "wevelgem"],
    "dwars-door-vlaanderen": ["dwars door vlaanderen", "a travers la flandre", "across flanders"],
    "ronde-van-vlaanderen": ["de ronde van vlaanderen", "ronde van vlaanderen", "tour of flanders", "tour des flandres", "giro delle fiandre",
                             "flandern rundt", "flanderen rundt", "flandern", "rvv"],
    "paris-roubaix": ["paris roubaix", "parijs roubaix", "parigi roubaix", "helvede i nord", "helvedet i nord", "roubaix"],
    "amstel-gold-race": ["amstel gold race", "amstel"],
    "la-fleche-wallonne": ["la fleche wallonne", "fleche wallonne", "waalse pijl", "freccia vallone", "fleche"],
    "liege-bastogne-liege": ["liege bastogne liege", "luik bastenaken luik", "liegi bastogne liegi", "la doyenne", "liege", "luik", "lbl"],
    "eschborn-frankfurt": ["eschborn frankfurt", "rund um den finanzplatz", "eschborn"],
}
# Grupper: "brostensklassikerne" o.l. peger på flere løb på én gang (svagere end et navngivet løb)
GROUP_ALIASES = {
    "brosten": (["brostensklassikerne", "brostensklassikere", "brostenslobene", "kasseiklassiekers", "kasseienklassiekers",
                 "kasseiwerk", "cobbled classics", "cobbles", "classiche del nord", "vlaamse klassiekers", "flandernklassikerne"],
                ["omloop-het-nieuwsblad", "e3-harelbeke", "gent-wevelgem", "dwars-door-vlaanderen", "ronde-van-vlaanderen", "paris-roubaix"]),
    "ardenner": (["ardennerklassikerne", "ardenner klassikerne", "ardennerne", "ardennenklassiekers", "ardennen", "ardennes", "ardennes classics", "heuvelklassiekers", "hilly classics", "classiche delle ardenne"],
                 ["amstel-gold-race", "la-fleche-wallonne", "liege-bastogne-liege"]),
}

NEG = ["ikke", "uden", "dropper", "springer over", "skipper", "niet", "geen", "zonder", "slaat over", "laat schieten",
       "not", "skip", "skips", "skipping", "without", "miss", "misses", "won t", "will not", "rules out", "non", "senza", "pas",
       "pa naer", "undtagen", "bortset fra", "except", "apart from", "behalve", "tranne",
       "saltare", "saltera", "salta", "rinuncia", "rinunciare", "niente",
       "absence", "absent", "afwezigheid", "fravaer", "ville have kort", "ville have korsel", "would have raced", "would otherwise", "zou hebben gereden", "anders zou rijden", "avoid", "avoids", "avoiding", "vermijdt", "vermijden", "undga", "undgar", "evitare", "evitera", "dan in de", "than in the", "end i de"]
# Nej der står EFTER løbet: "Parijs-Roubaix zal Evenepoel sowieso niet rijden", "Roubaix skipper han"
NEG_AFTER = ["niet rijden", "niet rijdt", "niet aan de start", "niet op het programma", "laat hij schieten", "laat hij links liggen",
             "slaat hij over", "skipper han", "dropper han", "springer han over", "korer han ikke", "kommer han ikke",
             "staat niet", "is not on", "won t ride", "will not ride", "will skip", "is off the table", "er ikke pa programmet"]
FUTURE_PAST_NOISE = ["sidste ar", "i fjor", "vorig jaar", "last year", "lo scorso anno"]

# Sikkerhed: 3 bekræftet, 2 plan/udtalt, 1 forventet/rygte
CERT = [
    (3, ["officielt", "officieel", "officially", "bekraeftet", "bekraefter", "bevestigd", "bevestigt", "confirmed", "confirms", "udtaget", "geselecteerd",
         "selectie", "selection", "line up", "lineup", "startliste", "startlijst", "start list", "ufficiale"]),
    (1, ["haber", "haaber", "hoopt", "hopes", "hoping", "ved ikke om", "weet niet", "not sure", "overvejer", "overweegt", "considering",
         "forventes", "forventet", "rygter", "rygte", "maske", "muligvis", "kan ende", "zou", "verwacht", "waarschijnlijk",
         "mogelijk", "gerucht", "expected", "likely", "could", "might", "rumour", "rumor", "probabile", "potrebbe",
         "ikke helt lukket", "ikke udelukket", "ikke udelukke", "not ruled out", "sluit niet uit", "op een kier", "wellicht", "eventueel",
         "lijkt", "het lijkt logisch", "logisch", "logical", "logisk", "laat in het midden", "in het midden of", "ligt nog open", "hangt af", "potential", "potentially", "possible", "possibly"]),
    (2, ["program", "programma", "programme", "schedule", "satser", "satsning", "mal", "malet", "doel", "doelen", "target",
         "targets", "plan", "planen", "planning", "kalender", "calendario", "obiettivo", "giver mig i kast", "rijdt", "kører", "korer"]),
]
CERT_LABEL = {3: "Bekræftet", 2: "Plan / udtalt", 1: "Forventet / rygte"}

ROLES = [
    ("Kaptajn", ["kaptajn", "kaptajnen", "kopman", "kopmannen", "leider", "leider", "leader", "captain", "beschermde", "frontfigur",
                 "holdets nummer et", "capitano", "chef de file", "lead rider", "kopmannen"]),
    ("Hjælperytter", ["hjaelperytter", "hjaelper", "knecht", "knechten", "domestique", "helper", "super domestique", "superknecht",
                      "luitenant", "lieutenant", "gregario", "i tjeneste for", "ten dienste van", "in service of"]),
    ("Fri rolle / joker", ["fri rolle", "vrije rol", "free role", "joker", "outsider", "tweede kopman", "co leader", "co kaptajn", "plan b"]),
    ("Sprinter", ["spurter", "spurtkaptajn", "sprintkopman"]),
]


def _rx(words):
    return re.compile(r"\b(" + "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)) + r")\b")


RACE_RX = [(slug, _rx(al)) for slug, al in RACE_ALIASES.items()]
GROUP_RX = [(g, _rx(al), races) for g, (al, races) in GROUP_ALIASES.items()]
NEG_RX = _rx(NEG)
NEG_AFTER_RX = _rx(NEG_AFTER)
CERT_RX = [(lvl, _rx(w)) for lvl, w in CERT]
ROLE_RX = [(r, _rx(w)) for r, w in ROLES]
CYCLING_RX = _rx(["cykel", "cykling", "cykelrytter", "wieler", "wielrennen", "wielrenner", "koers", "renner", "renners",
                  "cycling", "cyclist", "peloton", "ciclismo", "klassiker", "klassieker", "klassiekers", "classic", "classics"])


def find_races(nt):
    """-> [(slug, start, end)] i en normaliseret tekst. Længste match vinder; et ord bruges kun én gang."""
    taken, out = [], []
    cands = []
    for slug, rx in RACE_RX:
        for m in rx.finditer(nt):
            cands.append((m.end() - m.start(), m.start(), m.end(), slug))
    for _, a, b, slug in sorted(cands, reverse=True):
        if any(a < y and b > x for x, y in taken):
            continue
        # "de ronde van Frankrijk/Romandië …" er ikke Flandern
        if nt[a:b] == "de ronde" and nt[b:b + 5].strip().startswith("van"):
            continue
        taken.append((a, b))
        out.append((slug, a, b))
    return sorted(out, key=lambda t: t[1])


def find_groups(nt):
    return [(g, m.start(), races) for g, rx, races in GROUP_RX for m in rx.finditer(nt)]


UNSURE_RX = re.compile(r"\b(ved ikke om|ved ikke endnu om|weet niet of|weet nog niet of|not sure|don t know|do not know|unsure|niet zeker)\b")


def negated(nt, pos, window=6, end=None):
    before = " ".join(nt[:pos].split()[-window:])
    if UNSURE_RX.search(before):          # "jeg ved ikke, om …" er tvivl, ikke et nej
        return False
    if NEG_RX.search(before):
        return True
    # "Det eneste, jeg ikke har fået lov at køre, er Strade Bianche" — nej'et står længere fremme
    if re.search(r"\b(ikke (?:har )?faet lov|niet mag|niet mogen|not allowed|not permitted)\b", " ".join(nt[:pos].split()[-12:])):
        return True
    if end is not None:                   # nej lige efter løbsnavnet (før næste løb/komma i sætningen)
        after = nt[end:].split()[:6]
        if NEG_AFTER_RX.search(" ".join(after)):
            return True
        # "alle monumenten op (Parijs-)Roubaix na" = undtagen Roubaix
        if before.split()[-1:] == ["op"] and after[:1] == ["na"]:
            return True
    return False


def certainty(nt):
    for lvl, rx in CERT_RX:
        if rx.search(nt):
            return lvl
    return 2


def role(nt):
    for name, rx in ROLE_RX:
        if rx.search(nt):
            return name
    return None


# ── Ryttere ──────────────────────────────────────────────────────────────
COMMON = {"de", "van", "den", "der", "le", "la", "costa", "martin", "moreno", "lopez", "garcia", "rodriguez", "sanchez",
          "vine", "storm", "bennett", "price", "may", "power", "king", "wood", "hill", "rose", "page", "pages", "case",
          "berg", "bos", "van dijke", "pedersen", "andersen", "hansen", "larsen", "nielsen", "jensen", "johansen"}


# Efternavne der også er almindelige ord på et af sprogene — kun fuldt navn tæller for dem
WORDS = {"champion", "august", "quick", "brand", "power", "young", "strong", "gall", "bauer", "kraft", "stark", "schmid",
         "wright", "turner", "walker", "mason", "fisher", "hayter", "barre", "cort", "page", "lund", "berg", "groen",
         "kamp", "laporte", "garcia", "martinez", "lopez", "rodriguez", "fernandez", "gonzalez", "gomez", "romeo",
         "pellizzari", "milan", "bais", "ganna", "nobel", "frank", "hirt", "ewan", "dewulf", "aerts", "segaert"}


class RiderIndex:
    """Finder ryttere i tekst: fuldt navn altid; efternavn alene kun når det er entydigt og ikke et almindeligt ord."""

    def __init__(self, riders):
        self.riders = {r["id"]: r for r in riders}
        full, sur_count, self.sur = {}, {}, {}
        for r in riders:
            f = norm(r.get("full") or "")
            if f and len(f.split()) >= 2:
                full[f] = r["id"]
                s = " ".join(f.split()[1:])
                sur_count[s] = sur_count.get(s, 0) + 1
                self.sur.setdefault(s, r["id"])
        self.full = full
        team_words = {w for r in riders for w in norm(r.get("team") or "").split()}
        self.unique_sur = {s: rid for s, rid in self.sur.items()
                           if sur_count[s] == 1 and s not in COMMON and s not in WORDS and len(s) >= 5
                           and s not in team_words and self.riders[rid].get("cat")}
        self.full_rx = _rx(list(full)) if full else None
        self.sur_rx = _rx(list(self.unique_sur)) if self.unique_sur else None
        self.sur_any_rx = _rx(list(self.sur)) if self.sur else None

    def surname_capitalized(self, rid, original):
        """Står efternavnet som et selvstændigt ord med stort forbogstav i originalteksten
        (ikke 'champion', 'Quick-Step' eller 'Pogacar-duel')?"""
        last = (norm(self.riders[rid].get("full", "")).split() or [""])[-1]
        for m in re.finditer(r"[A-Za-zÀ-ÿĀ-ž'’]+", original):
            w = m.group(0)
            if norm(w) == last and w[:1].isupper() and original[m.end():m.end() + 1] != "-" and original[m.start() - 1:m.start()] != "-":
                return True
        return False

    def find(self, nt, article_ids=()):
        """-> [(rider_id, start)]. Efternavn alene tæller også, hvis artiklen allerede har nævnt rytterens fulde navn."""
        hits = []
        if self.full_rx:
            hits += [(self.full[m.group(1)], m.start()) for m in self.full_rx.finditer(nt)]
        if self.sur_any_rx:
            for m in self.sur_any_rx.finditer(nt):
                s = m.group(1)
                rid = self.unique_sur.get(s)
                if rid is None:
                    rid = next((a for a in article_ids if " ".join(norm(self.riders[a].get("full", "")).split()[1:]) == s), None)
                if rid and not any(abs(p - m.start()) < 40 and h == rid for h, p in hits):
                    hits.append((rid, m.start()))
        return hits


def load_riders():
    return json.loads((ROOT / "web/data/klassiker_riders.json").read_text())["riders"]


def sentences(text):
    parts = re.split(r"(?<=[.!?])\s+(?=[A-ZÆØÅÀ-Þ\-–\"“'])", text)
    return [p.strip() for p in parts if p.strip()]
