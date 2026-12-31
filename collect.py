"""Collects real events and writes one small JSON file for the game.

    python collect.py world.json

Only facts are kept (what, where, when, how strong) with a link to the source and, for news sites, the headline
exactly as GDELT lists it. No article text is copied. Sources:
  USGS   earthquakes, public domain
  GDACS  disaster alerts (orange and red only)
  WHO    disease outbreak notices: disease, country and link
  GDELT  coded news events of the last 24 hours, counted by the number of different news sites

`status` is "confirmed" when an official body reports the event, and "reported" when it comes from news sites only.
"""
import csv, datetime as dt, html, io, json, math, os, re, sys, time, urllib.request, zipfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
UTC = dt.timezone.utc
NOW = dt.datetime.now(UTC)
MIN_SITES = 6          # a news event needs this many different sites
MIN_SITES_PAIR = 4      # and this many when it is about relations between two countries
MAX_NEWS = 30
MAX_LISTS = 20          # lists of articles read in one run to find headlines, about 5 MB each
MAP = next(p for p in (os.path.join(HERE, "world_map.json"), os.path.join(HERE, "../../data/world_map.json")) if os.path.exists(p))
WORLD = json.load(open(MAP, encoding="utf-8"))
FIPS = json.load(open(os.path.join(HERE, "fips.json")))
NAMES = {v["names"]["en"].lower(): k for k, v in WORLD.items()}
NAMES.update({"united states of america": "USA", "democratic republic of the congo": "COD", "syrian arab republic": "SYR",
    "russian federation": "RUS", "republic of korea": "KOR", "iran (islamic republic of)": "IRN", "united kingdom of great britain and northern ireland": "GBR",
    "viet nam": "VNM", "china": "CHN", "united republic of tanzania": "TZA", "bolivia (plurinational state of)": "BOL", "venezuela (bolivarian republic of)": "VEN",
    "türkiye": "TUR", "kingdom of saudi arabia": "SAU", "congo": "COG", "côte d'ivoire": "CIV", "lao people's democratic republic": "LAO"})


def get(url, limit=30_000_000, tries=2):
    for n in range(tries):
        try:
            r = urllib.request.Request(url, headers={"User-Agent": "world-events-collector/1.0"})
            with urllib.request.urlopen(r, timeout=25) as f:
                data = f.read(limit + 1)
            if len(data) > limit:
                raise ValueError("answer too large")
            return data
        except Exception:
            if n == tries - 1:
                raise
            time.sleep(1)


def day(t):
    return t.astimezone(UTC).strftime("%Y-%m-%d")


def miller(lon, lat):
    lat = max(-85.0, min(85.0, lat))
    return lon * 100, -math.degrees(1.25 * math.log(math.tan(math.pi / 4 + 0.4 * math.radians(lat)))) * 100


def country_at(lon, lat):
    x, y = miller(lon, lat)
    for iso, c in WORLD.items():
        for p in c["polys"]:
            inside, j = False, len(p) - 2
            for i in range(0, len(p), 2):
                if (p[i + 1] > y) != (p[j + 1] > y) and x < (p[j] - p[i]) * (y - p[i + 1]) / (p[j + 1] - p[i + 1]) + p[i]:
                    inside = not inside
                j = i
            if inside:
                return iso
    return ""


def km(a, b):
    la, lb = math.radians(a["lat"]), math.radians(b["lat"])
    h = math.sin((lb - la) / 2) ** 2 + math.cos(la) * math.cos(lb) * math.sin(math.radians(b["lon"] - a["lon"]) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def usgs():
    out = []
    d = json.loads(get("https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/significant_month.geojson"))
    for f in d["features"]:
        p, (lon, lat) = f["properties"], f["geometry"]["coordinates"][:2]
        t = dt.datetime.fromtimestamp(p["time"] / 1000, UTC)
        if (NOW - t).days > 14:
            continue
        level = {"red": 3, "orange": 2}.get(p.get("alert"), 1)
        out.append({"id": "usgs-" + f["id"], "kind": "quake", "level": level, "day": day(t), "iso": country_at(lon, lat), "lat": round(lat, 2), "lon": round(lon, 2),
            "value": round(p["mag"], 1), "status": "confirmed", "sources": [{"name": "USGS", "url": p["url"]}], "_t": p["time"] / 1000})
    return out


GDACS_KIND = {"EQ": "quake", "TC": "storm", "FL": "flood", "VO": "volcano", "WF": "fire", "DR": "drought"}


def gdacs():
    out = []
    g, geo = "{http://www.gdacs.org}", "{http://www.w3.org/2003/01/geo/wgs84_pos#}"
    for it in ET.fromstring(get("https://www.gdacs.org/xml/rss.xml")).iter("item"):
        v = lambda tag: (it.findtext(g + tag) or "").strip()
        level = {"Orange": 2, "Red": 3}.get(v("alertlevel"), 1)
        kind = GDACS_KIND.get(v("eventtype"))
        if level < 2 or not kind:
            continue
        t = dt.datetime.strptime(v("fromdate"), "%a, %d %b %Y %H:%M:%S GMT").replace(tzinfo=UTC)
        lat, lon = float(it.findtext(f".//{geo}lat")), float(it.findtext(f".//{geo}long"))
        iso = v("iso3") if v("iso3") in WORLD else country_at(lon, lat)
        sev = it.find(g + "severity")
        out.append({"id": "gdacs-" + v("eventtype") + v("eventid"), "kind": kind, "level": level, "day": day(t), "iso": iso, "lat": round(lat, 2), "lon": round(lon, 2),
            "value": round(float(sev.get("value")), 1) if kind == "quake" and sev is not None else 0, "status": "confirmed",
            "sources": [{"name": "GDACS", "url": it.findtext("link").replace("http://", "https://")}], "_t": t.timestamp()})
    return out


def who():
    out = []
    url = "https://www.who.int/api/news/diseaseoutbreaknews?$orderby=PublicationDate%20desc&$top=20&$select=Title,PublicationDate,UrlName"
    for x in json.loads(get(url))["value"]:
        t = dt.datetime.fromisoformat(x["PublicationDate"].replace("Z", "+00:00")[:19] + "+00:00")
        m = re.match(r"(.+?)\s*[-–]\s*([^-–]+)$", x["Title"].strip())
        if (NOW - t).days > 45 or not m:
            continue
        places = [NAMES.get(p.strip().lower().removeprefix("the ")) for p in re.split(r",| and ", m[2])]
        for iso in dict.fromkeys(p for p in places if p):
            lx, ly = WORLD[iso]["label"]
            out.append({"id": "who-%s-%s" % (x["UrlName"], iso), "kind": "disease", "level": 2, "day": day(t), "iso": iso, "lat": None, "lon": None, "name": m[1].strip()[:80],
                "value": 0, "status": "confirmed", "sources": [{"name": "WHO", "url": "https://www.who.int/emergencies/disease-outbreak-news/item/" + x["UrlName"]}]})
    seen, keep = set(), []
    for e in out:   # the newest notice for each disease and country
        if (e["name"], e["iso"]) not in seen:
            seen.add((e["name"], e["iso"])); keep.append(e)
    return keep


# GDELT codes articles by machine and makes mistakes, so an article only counts when its address also names the subject.
WORDS = {
    "protest": r"protest|demonstrat|rally|rallies|march|riot|unrest|strike-action|general-strike|walkout|manifesta|huelga|greve|sciopero|streik",
    "conflict": r"attack|airstrike|air-strike|strikes|drone|missile|shell|bomb|clash|troops|military|army|offensive|ceasefire|war-|-war|fighters|rebels|ataque|guerra|guerre|krieg|angriff",
    "tension": r"sanction|threat|expel|tension|warn|embargo|tariff|retaliat|condemn|dispute|ultimatum|summon|sancion|sanzion|sanktion",
    "agreement": r"deal|agree|accord|treaty|pact|signs|signed|cooperation|partnership|memorandum|acuerdo|acordo|abkommen",
}


OPINION = r"opinion|editorial|commentary|column|op-ed|letters-to|analysis|/blog"   # these are what somebody thinks, not a report
# Sites that belong to a government, of any country, or to a campaign. They count as sites, but another article stands for the event when there is one.
OWNED = ("presstv.", ".rt.com", "sputnik", "tass.", "xinhuanet.", "news.cn", "cgtn.", "globaltimes.", "chinadaily.", "aa.com.tr", "trtworld.", "irna.", "mehrnews.",
    "tasnimnews.", "sana.sy", "kcna.", "voanews.", "rferl.", "antiwar.")


def clean_title(text, site):
    """The headline as published, without the name of the site at its end. "" when it was cut short."""
    t = re.sub(r"\s+", " ", html.unescape(text)).strip()
    letters = lambda x: re.sub(r"[^a-z0-9]", "", x.lower())
    home = letters(site.rsplit(".", 1)[0])
    while True:
        m = re.match(r"(.{12,}\S)\s+(\||[-–—])\s+([^|]{2,60})$", t)
        if not m or not (m[2] == "|" or letters(m[3]) and (letters(m[3]) in letters(site) or home in letters(m[3]))):
            break
        t = m[1]
    m = re.match(r"([^|]{2,40}?)\s+\|\s+(.{12,})$", t)   # some sites put their name first
    if m and letters(m[1]) in letters(site):
        t = m[2]
    return "" if len(t) < 12 or len(t) > 180 or t.endswith(("...", "…")) else t


def add_titles(events, lists, old):
    """Headlines come from GDELT's list of articles of the same quarter of an hour. Those already known are not asked for again."""
    known = {e["sources"][0]["url"]: e["title"] for e in old.get("events", []) + old.get("week", {}).get("events", []) if e.get("title")}
    want = defaultdict(dict)
    for e in events:
        url = e["sources"][0]["url"]
        if url in known:
            e["title"] = known[url]
        elif url in lists:
            want[lists[url]][url] = e
    for stamp in sorted(want, key=lambda s: -max(e["value"] for e in want[s].values()))[:MAX_LISTS]:
        try:
            z = zipfile.ZipFile(io.BytesIO(get("http://data.gdeltproject.org/gdeltv2/%s.gkg.csv.zip" % stamp, 40_000_000)))
            i = z.infolist()[0]
            if i.file_size > 300_000_000:
                continue
            for line in io.TextIOWrapper(z.open(i), "utf-8", "replace"):
                r = line.split("\t", 5)
                m = len(r) > 5 and r[4] in want[stamp] and re.search(r"<PAGE_TITLE>(.*?)</PAGE_TITLE>", r[5])
                if m:
                    e = want[stamp][r[4]]
                    t = clean_title(m[1], e["sources"][0]["name"])
                    if t:
                        e["title"] = t
        except Exception as err:  # the event stays, without its headline
            print(f"headlines of {stamp} failed: {err}", file=sys.stderr)


def news_kind(code, root, a, b):
    """Our category for a GDELT (CAMEO) event code. Relations need two different countries."""
    between = a and b and a != b
    if root == "14": return "protest"
    if root in ("19", "20") or code.startswith("183"): return "conflict"
    if between and (root in ("13", "16") or code.startswith("172") or code.startswith("163")): return "tension"
    if between and (code.startswith("057") or root == "06"): return "agreement"
    return ""


def gdelt(old):
    last = get("http://data.gdeltproject.org/gdeltv2/lastupdate.txt").decode()
    stamp = dt.datetime.strptime(re.search(r"(\d{14})\.export", last)[1], "%Y%m%d%H%M%S")
    urls = ["http://data.gdeltproject.org/gdeltv2/%s.export.CSV.zip" % (stamp - dt.timedelta(minutes=15 * i)).strftime("%Y%m%d%H%M%S") for i in range(96)]

    def load(u):
        try:
            z = zipfile.ZipFile(io.BytesIO(get(u, 5_000_000)))
            i = z.infolist()[0]
            return z.read(i).decode("utf-8", "replace") if i.file_size < 40_000_000 else ""
        except Exception:
            return ""
    with ThreadPoolExecutor(8) as ex:
        files = list(ex.map(load, urls))
    if sum(bool(f) for f in files) < 48:
        raise RuntimeError("too few GDELT files")
    recent = (stamp - dt.timedelta(days=2)).strftime("%Y%m%d")
    sites, links, total = defaultdict(set), defaultdict(lambda: defaultdict(int)), defaultdict(set)
    world_kind, world_all, lists = defaultdict(set), set(), {}
    for u, f in zip(urls, files):
        stamp15 = re.search(r"(\d{14})\.export", u)[1]
        for r in csv.reader(io.StringIO(f), delimiter="\t", quoting=csv.QUOTE_NONE):
            if len(r) < 61 or r[25] != "1" or r[1] < recent:
                continue
            iso = FIPS.get(r[53])
            site = urlparse(r[60]).netloc.removeprefix("www.")
            if not iso or not site or not r[60].startswith("http"):
                continue
            total[iso].add(r[60]); world_all.add(r[60])
            a, b = r[7], r[17]
            kind = news_kind(r[26], r[28], a, b)
            if not kind or not re.search(WORDS[kind], urlparse(r[60]).path.lower()):
                continue
            world_kind[kind].add(r[60])
            other = ""
            if kind in ("tension", "agreement"):
                pair = sorted((a, b))
                if pair[0] not in WORLD or pair[1] not in WORLD or iso not in pair:
                    continue
                iso, other = pair
            key = (kind, iso, other)
            lists[r[60]] = stamp15   # the files go back in time, so the first list with the article stays last
            sites[key].add(site); links[key][r[60]] += 1000 + int(r[33] or 0)  # articles with several matching events first
    out = []
    for key, s in sites.items():
        kind, iso, other = key
        if len(s) < (MIN_SITES_PAIR if other else MIN_SITES):
            continue
        # How unusual this is for the country, so that large countries do not fill the list every day.
        lift = 9.0 if other else (len(links[key]) / max(len(total[iso]), 1)) / (len(world_kind[kind]) / max(len(world_all), 1))
        if lift < 1.2:
            continue
        reports = [u for u in links[key] if not re.search(OPINION, urlparse(u).path.lower())]
        if not reports:
            continue
        free = [u for u in reports if not any(o in "." + urlparse(u).netloc.lower() for o in OWNED)]
        top = max(free or reports, key=links[key].get)
        out.append({"id": "gdelt-%s-%s%s-%s" % (kind, iso, other, stamp.strftime("%Y%m%d")), "kind": kind, "level": 3 if len(s) >= 60 else (2 if len(s) >= 20 else 1),
            "day": day(stamp.replace(tzinfo=UTC)), "iso": iso, "other": other, "lat": None, "lon": None, "value": len(s), "status": "reported",
            "sources": [{"name": urlparse(top).netloc.removeprefix("www."), "url": top}, {"name": "GDELT", "url": "https://www.gdeltproject.org/"}]})
    out = sorted(out, key=lambda e: -e["value"])[:MAX_NEWS]
    add_titles(out, lists, old)
    return out


def merge(events):
    """The same earthquake in two official sources becomes one event with both links."""
    out = []
    for e in events:
        same = next((o for o in out if e["kind"] == o["kind"] == "quake" and abs(o["_t"] - e["_t"]) < 7200 and km(o, e) < 200), None)
        if same:
            same["sources"] += e["sources"]; same["level"] = max(same["level"], e["level"]); same["iso"] = same["iso"] or e["iso"]
        else:
            out.append(e)
    for e in out:
        e.pop("_t", None)
    return sorted(out, key=lambda e: (e["day"], e["level"]), reverse=True)


def week(old, events):
    """The last seven days, because each run only sees the present. News keep the strongest day of each subject. Official
    events keep their newest figures and their highest alert, also when an earthquake is first in GDACS and later in USGS."""
    first = day(NOW - dt.timedelta(days=6))
    links = lambda e: {s["url"] for s in e["sources"]}
    best = {}
    for e in old.get("week", {}).get("events", []) + events:
        if not first <= e["day"] <= day(NOW):
            continue
        if e["id"].startswith("gdelt-"):
            key = (e["kind"], e["iso"], e.get("other", ""))
            if key not in best or (e["level"], e["value"], e["day"]) >= (best[key]["level"], best[key]["value"], best[key]["day"]):
                best[key] = e
            continue
        for k in [k for k, b in best.items() if k == e["id"] or (e["kind"] == b["kind"] == "quake" and links(e) & links(b))]:
            b = best.pop(k)
            e = e | {"level": max(e["level"], b["level"]), "sources": e["sources"] + [s for s in b["sources"] if s["url"] not in links(e)]}
        best[e["id"]] = e
    kept = sorted(best.values(), key=lambda e: (e["level"], e["value"]), reverse=True)[:150]
    days = sorted({d for d in old.get("week", {}).get("days", []) if first <= d} | {day(NOW)})
    return {"days": days, "events": kept}


def main(path):
    old = {}
    if os.path.exists(path):
        old = json.load(open(path, encoding="utf-8"))
    events, state = [], {}
    for name, fn in (("USGS", usgs), ("GDACS", gdacs), ("WHO", who), ("GDELT", lambda: gdelt(old))):
        try:
            got = fn()
            state[name] = NOW.strftime("%Y-%m-%dT%H:%MZ")
        except Exception as err:  # keep what we knew, with its old date
            print(f"{name} failed: {err}", file=sys.stderr)
            tag = name.lower() + "-"
            got = [e | {"_t": 0} for e in old.get("events", []) if e["id"].startswith(tag)]
            state[name] = old.get("sources", {}).get(name, "")
        print(f"{name}: {len(got)}")
        events += got
    if not any(v.startswith(NOW.strftime("%Y-%m-%dT%H")) for v in state.values()):
        sys.exit("no source answered; the file was left as it was")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    events = merge(events)
    with open(path + ".new", "w", encoding="utf-8", newline="\n") as f:
        json.dump({"version": 1, "updated": NOW.strftime("%Y-%m-%dT%H:%MZ"), "sources": state, "events": events, "week": week(old, events)}, f, ensure_ascii=False, indent=1)
    os.replace(path + ".new", path)


if __name__ == "__main__":
    main(sys.argv[1])
