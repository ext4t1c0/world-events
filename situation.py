"""Collects the present situation of the playable countries, for games that start today.

    python situation.py situation.json

Sources:
  Wikidata  who leads each government, elections held or called (CC0)
  Eurostat  prices, jobs, growth and debt of EU countries (reuse allowed with credit)
  OECD      the same for the United Kingdom and the United States (CC BY 4.0, except debt)
  BCRP      prices and growth of Peru, which has no figures in the OECD (free to use with credit)
  BNS       prices and jobs of Moldova, from its statistics office (CC BY 4.0)
  UCDP      wars between or against governments, deaths of the last three months (CC BY 4.0)

Seats and coalitions have no open source that is always right, so they are typed in situation_manual.json. When an
election or a change of government is found and those are missing, the file says so and the game shows it.
Anyone can edit Wikidata: a change only counts after it has been there for WAIT days.
"""
import csv, datetime as dt, functools, io, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from collect import HERE, NAMES, NOW, WORLD, get

WAIT = 3
TODAY = NOW.strftime("%Y-%m-%d")
MIN_DEATHS = 75   # in three months; fewer deaths are left to the daily news
MAP = json.load(open(os.path.join(HERE, "situation_map.json"), encoding="utf-8"))["countries"]
MANUAL = json.load(open(os.path.join(HERE, "situation_manual.json"), encoding="utf-8"))


def sparql(query):
    url = "https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(query)
    rows = json.loads(get(url))["results"]["bindings"]
    return [{k: v["value"].replace("http://www.wikidata.org/entity/", "") for k, v in r.items()} for r in rows]


def heads():
    """Country: {person: {"since": day, "parties": {...}}} for the heads of government in office.
    When an old one was left without an end date, the preferred one counts if it is also the newest.
    `head_of_state` in the map is for a president who governs next to a prime minister, as in South Korea.
    A head without a starting day, as in Albania, counts only when there is no other.
    `code` is for a country with another code in Wikidata, as Kosovo.
    `office` is for San Marino, which has no head of government: whoever holds that office counts, there the secretary for foreign affairs."""
    out, codes = defaultdict(dict), {c.get("code", i): i for i, c in MAP.items()}
    for r in sparql("""SELECT ?iso ?h ?start ?party ?rank WHERE { { VALUES (?iso ?in ?is) { %s } ?c wdt:P298 ?iso; ?in ?s. ?s ?is ?h }
        UNION { VALUES (?iso ?office) { %s } ?h p:P39 ?s. ?s ps:P39 ?office } ?s wikibase:rank ?rank. OPTIONAL { ?s pq:P580 ?start } FILTER NOT EXISTS { ?s pq:P582 ?e }
        OPTIONAL { ?h p:P102 ?m. ?m ps:P102 ?party. FILTER NOT EXISTS { ?m pq:P582 ?x } } }""" % (" ".join('("%s" p:%s ps:%s)' % (c.get("code", i), *["P35" if c.get("head_of_state") else "P6"] * 2) for i, c in MAP.items() if "office" not in c),
        " ".join('("%s" wd:%s)' % (i, c["office"]) for i, c in MAP.items() if "office" in c))):
        p = out[codes[r["iso"]]].setdefault(r["h"], {"since": r.get("start", "")[:10], "parties": set(), "best": r["rank"].endswith("PreferredRank")})
        p["parties"].add(r.get("party", ""))
    for iso, people in out.items():
        people = out[iso] = {w: h for w, h in people.items() if h["since"]} or people
        best = [w for w, h in people.items() if h["best"] and h["since"] == max(o["since"] for o in people.values())]
        if len(best) == 1:
            out[iso] = {best[0]: people[best[0]]}
    return out


def elections():
    """Country: days of parliamentary elections, only when Wikidata knows the exact day."""
    kinds = {c["election_type"]: iso for iso, c in MAP.items() if c["election_type"]}
    out = defaultdict(set)
    for r in sparql("""SELECT ?t ?d WHERE { VALUES ?t { %s } ?e wdt:P31 ?t; p:P585/psv:P585 ?v.
        ?v wikibase:timeValue ?d; wikibase:timePrecision 11. FILTER(?d > "2024-06-01T00:00:00Z"^^xsd:dateTime) }""" % " ".join("wd:" + k for k in kinds)):
        out[kinds[r["t"]]].add(r["d"][:10])
    return out


def politics(old):
    lead, votes = heads(), elections()
    seen, out = {}, {}

    def steady(iso, what):  # True once the same change has been there for WAIT days
        key = iso + " " + what
        seen[key] = old.get("watch", {}).get(key, TODAY)
        return (dt.date.fromisoformat(TODAY) - dt.date.fromisoformat(seen[key])).days >= WAIT

    for iso, c in MAP.items():
        r = {"last_election": c["last_election"]}
        now = lead.get(iso, {})
        if len(now) == 1:
            r["checked"] = TODAY
            (who, h), = now.items()
            if who != c["head"] and not h["since"]:   # somebody new, but since when?
                r["checked"] = old.get("countries", {}).get(iso, {}).get("checked", "")
            elif who != c["head"] and steady(iso, "head " + who):
                ids = {c["parties"][p] for p in h["parties"] if p in c["parties"]}
                r["government"] = {"pm": ids.pop() if len(ids) == 1 else "", "day": h["since"]}
        else:  # nobody, or two people: not safe to say
            r["checked"] = old.get("countries", {}).get(iso, {}).get("checked", "")
        guess = c.get("estimate", False)   # the country file only has a likely date for the next election
        weekday = dt.date.fromisoformat(c["next_election"]).weekday()
        days = votes.get(iso, set())
        after = lambda d: (dt.date.fromisoformat(d) + dt.timedelta(days=1)).isoformat()
        for d in sorted(d for d in days if after(d) not in days):   # Czechia votes on two days: the last one counts
            if c["last_election"] < d <= TODAY and steady(iso, "vote " + d):
                r["held"] = d
            elif guess and d > TODAY:   # another weekday means that Wikidata is guessing too
                if dt.date.fromisoformat(d).weekday() == weekday and steady(iso, "date " + d):
                    r.setdefault("scheduled", d)
            elif TODAY < d < c["next_election"] and steady(iso, "vote " + d):
                r.setdefault("called", d)
        if guess and "scheduled" not in r:
            r["estimate"] = True
        out[iso] = r
    return out, seen


EUROSTAT = {"inflation": "prc_hicp_minr?coicop18=TOTAL&unit=RCH_A", "unemployment": "une_rt_m?s_adj=SA&age=TOTAL&unit=PC_ACT&sex=T",
    "growth": "namq_10_gdp?unit=CLV_PCH_SM&s_adj=SCA&na_item=B1GQ", "debt": "gov_10q_ggdebt?sector=S13&unit=PC_GDP&na_item=GD"}
LIMITS = {"inflation": (-5, 60), "unemployment": (0, 40), "growth": (-25, 25), "debt": (0, 300)}


def eurostat(what):
    geo = {c["economy"][9:]: iso for iso, c in MAP.items() if c["economy"].startswith("eurostat:")}
    d = json.loads(get("https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/%s&lastTimePeriod=5&%s" % (EUROSTAT[what], "&".join("geo=" + g for g in geo))))
    if [n for n in d["size"][:-2] if n != 1] or d["id"][-2:] != ["geo", "time"]:
        raise ValueError("unexpected Eurostat table for " + what)
    times = d["dimension"]["time"]["category"]["index"]
    out = {}
    for g, i in d["dimension"]["geo"]["category"]["index"].items():
        for t, j in sorted(times.items()):
            v = d["value"].get(str(i * len(times) + j))
            if v is not None:
                out[geo[g]] = [v, t, "Eurostat"]
    return {what: out}


def month(period):
    """The last month of a period, to compare a quarter with a month: 2026-Q3 is 2026-09."""
    return "%s-%02d" % (period[:4], int(period[6:]) * 3) if "Q" in period else period


def oecd(what):
    places = "+".join(c["economy"][5:] for c in MAP.values() if c["economy"].startswith("oecd:"))
    kei = "OECD.SDD.STES,DSD_KEI@DF_KEI,4.0/%s.M+Q."   # New Zealand has quarters only
    if what == "growth":
        tables = [("OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA_EXPENDITURE_GROWTH_OECD,/Q..%s...B1GQ......GY.", {})]
    elif what == "unemployment":
        tables = [(kei + "UNEMP....", {"UNIT_MEASURE": "PT_LF"})]
    else:   # countries with the new classification of prices, such as Japan and Chile, stopped in the first table
        tables = [(kei + "CP.GR...", {"TRANSFORMATION": "GY"}), ("OECD.SDD.TPS,DSD_PRICES_COICOP2018@DF_PRICES_C2018_ALL,/%s.M.N.CPI.PA._T.N.GY", {})]
    out = {}
    for path, want in tables:
        text = get("https://sdmx.oecd.org/public/rest/data/" + path % places + "?lastNObservations=2&format=csvfile").decode("utf-8-sig")
        for r in csv.DictReader(io.StringIO(text)):
            if all(r[k] == v for k, v in want.items()) and r["OBS_VALUE"]:
                t, had = r["TIME_PERIOD"], out.get(r["REF_AREA"], [0, "0000-00"])[1]
                if (month(t), "Q" not in t) > (month(had), "Q" not in had):
                    out[r["REF_AREA"]] = [round(float(r["OBS_VALUE"]), 1), t, "OECD"]
    return {what: out}


def bcrp(what):
    """The central bank of Peru. Its periods are "Nov.2026" or "Q3.26"."""
    if not any(c["economy"] == "bcrp" for c in MAP.values()):
        return {}
    code, span = {"inflation": ("PN01273PM", "%d-1/%d-12"), "growth": ("PN02507AQ", "%d-1/%d-4")}[what]
    d = json.loads(get("https://estadisticas.bcrp.gob.pe/estadisticas/series/api/%s/json/%s/ing" % (code, span % (NOW.year - 1, NOW.year))))
    out = {}
    for p in d["periods"]:   # from old to new; a value that is missing is "n.d."
        a, year = p["name"].split(".")
        when = "20%s-%s" % (year, a) if a[0] == "Q" else "%s-%02d" % (year, "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split().index(a) + 1)
        if re.fullmatch(r"-?\d+(\.\d+)?", p["values"][0]):
            out = {iso: [round(float(p["values"][0]), 1), when, "BCRP"] for iso, c in MAP.items() if c["economy"] == "bcrp"}
    return {what: out}


def bns(what):
    """The statistics office of Moldova: tables with years and then months or quarters, asked for with a POST."""
    if not any(c["economy"] == "bns" for c in MAP.values()):
        return {}
    table, pick, part = {"inflation": ("40 Statistica economica/05 PRE/PRE010/serii lunare/PRE012600.px", {"Grupe de marfuri si servicii": "0"}, "Luni"),
        "unemployment": ("30 Statistica sociala/03 FM/03 MUN/MUN010/serii trimestriale/MUN110200.px", {"Rate": "8", "Sexe": "0", "Medii": "0"}, "Trimestre")}[what]
    ask = [{"code": k, "selection": {"filter": "item", "values": [v]}} for k, v in pick.items()] + [{"code": "Ani", "selection": {"filter": "top", "values": ["2"]}},
        {"code": part, "selection": {"filter": "all", "values": ["*"]}}]
    r = urllib.request.Request("https://statbank.statistica.md/PxWeb/api/v1/en/" + urllib.parse.quote(table), json.dumps({"query": ask, "response": {"format": "json-stat2"}}).encode(),
        {"User-Agent": "world-events-collector/1.0", "Content-Type": "application/json"})
    for wait in (15, 30, 0):   # it often answers 429, too many requests
        try:
            with urllib.request.urlopen(r, timeout=25) as f:
                d = json.loads(f.read(1_000_000))
            break
        except urllib.error.HTTPError as err:
            if err.code != 429 or not wait:
                raise
            time.sleep(wait)
    if d["id"][-2:] != ["Ani", part] or [n for n in d["size"][:-2] if n != 1]:
        raise ValueError("unexpected table of Moldova for " + what)
    parts = list(d["dimension"][d["id"][-1]]["category"]["index"])
    out = {}
    for i, year in enumerate(d["dimension"]["Ani"]["category"]["index"]):
        for j, p in enumerate(parts):
            v = d["value"][i * len(parts) + j]
            if v is not None and p != "0":   # quarter 0 is the average of the year
                when = "%s-%s" % (year, p) if what == "inflation" else "%s-Q%s" % (year, p)
                out = {iso: [round(v - 100 if what == "inflation" else v, 1), when, "BNS"] for iso, c in MAP.items() if c["economy"] == "bns"}
    return {what: out}


def economy():
    jobs = [(eurostat, k) for k in EUROSTAT] + [(oecd, k) for k in ("inflation", "unemployment", "growth")] + [(bcrp, k) for k in ("inflation", "growth")] + [(bns, k) for k in ("inflation", "unemployment")]

    def run(job):
        try:
            return job[0](job[1])
        except Exception as err:
            print("%s %s failed: %s" % (job[0].__name__, job[1], err), file=sys.stderr)
            return {}
    out = defaultdict(dict)
    with ThreadPoolExecutor(3) as ex:
        for part in ex.map(run, jobs):
            for what, rows in part.items():
                for iso, v in rows.items():
                    if LIMITS[what][0] <= v[0] <= LIMITS[what][1]:
                        out[iso][what] = v
    if not out:
        raise RuntimeError("no figures")
    return out


COUNTRY = {"Russia (Soviet Union)": "RUS", "Myanmar (Burma)": "MMR", "DR Congo (Zaire)": "COD", "Yemen (North Yemen)": "YEM", "Bosnia-Herzegovina": "BIH",
    "Cambodia (Kampuchea)": "KHM", "Ivory Coast": "CIV", "Kingdom of eSwatini (Swaziland)": "SWZ", "Macedonia, FYR": "MKD", "Madagascar (Malagasy)": "MDG",
    "Serbia (Yugoslavia)": "SRB", "Vietnam (North Vietnam)": "VNM", "Zimbabwe (Rhodesia)": "ZWE", "United States of America": "USA", "Turkey": "TUR"}


def iso_of(name):
    name = name.removeprefix("Government of ").strip()
    return COUNTRY.get(name) or NAMES.get(name.lower()) or NAMES.get(re.sub(r"\s*\(.*\)", "", name).lower(), "")


@functools.cache
def load(name):
    return get("https://ucdp.uu.se/downloads/candidateged/" + name, 80_000_000).decode("utf-8", "replace")


# Names shown in the game for the sides that UCDP writes with initials. Any other keeps the name UCDP gives it.
SIDES = {
    "Forces of the Presidential Leadership Council": "Ansar Allah",  # UCDP calls "Government of Yemen" whoever holds the capital; the game follows the government recognised by the UN
    "TTP": "Tehrik-i-Taliban Pakistan", "BRAS": "Baloch Raji Aajoi Sangar", "IMP": "Ittihad-ul-Mujahideen Pakistan", "IS": "@pc_is", "SFA": "Sudan Founding Alliance (RSF)",
    "EPFAS": "Ethiopian Peoples' Forces Alliance for Survival", "OLA": "Oromo Liberation Army", "TPLF": "Tigray People's Liberation Front",
    "SCEF": "Steering Council for the Emergence of a Federal Democratic Union", "ULA": "United League of Arakan", "PIJ": "Palestinian Islamic Jihad",
    "FRN": "Front for the Refoundation of the Nation", "AFC": "Alliance Fleuve Congo", "CRP": "Convention pour la Révolution Populaire",
    "JNIM": "Jama'at Nusrat al-Islam wal-Muslimin", "FLA": "Front de libération de l'Azawad", "AFF": "Afghanistan Freedom Front", "NRF": "National Resistance Front",
}
# First day of each war between two states, start_date2 of the UCDP/PRIO Armed Conflict Dataset 26.1. Not used for groups: there it is the day an episode or an alliance began.
STARTED = {("RUS", "UKR"): "2022-02-24"}
# Agreements to stop fighting that were signed before the game and still stand on paper, by hand: day, the group it was signed with, page that says so.
PACTS = {"ISR": ["2025-10-09", "Hamas", "https://www.un.org/unispal/document/report-gaza-strip-rapid-damage-20apr26/"]}


def states(side, lost):
    """The countries whose governments are on a side, or None when it is a group."""
    if not side.startswith("Government of "):
        return None
    out = []
    for name in side.split(", Government of "):
        iso = iso_of(name)
        if iso: out.append(iso)
        else: lost.add(name)
    return out


def wars():
    page = get("https://ucdp.uu.se/downloads/index.html").decode("utf-8", "replace")
    # Single months are called v26_0_11; January to September of 2026 together is v26_01_26_09.
    files = [(int(y) * 12 + int(m), int(y) * 12 + int(m), n) for n, y, m in re.findall(r"(GEDEvent_v(\d+)_0_(\d+)\.csv)", page)]
    files += [(int(y) * 12 + 1, int(z) * 12 + int(m), n) for n, y, z, m in re.findall(r"(GEDEvent_v(\d+)_01_(\d+)_(\d+)\.csv)", page)]
    if not files:
        raise RuntimeError("UCDP files not found")
    last = max(f[1] for f in files)
    month = lambda n: "20%02d-%02d" % ((n - 1) // 12, (n - 1) % 12 + 1)
    dead, foes, lost = defaultdict(int), defaultdict(lambda: defaultdict(int)), set()
    for n in range(last - 2, last + 1):
        use = min((f for f in files if f[0] <= n <= f[1]), key=lambda f: f[1] - f[0])[2]
        for r in csv.DictReader(io.StringIO(load(use))):
            # 1: at least one side is a government. XXX: UCDP does not yet know who fought, or whether it belongs here.
            if r["type_of_violence"] != "1" or r["date_end"][:7] != month(n) or "XXX" in r["side_a"] + r["side_b"]:
                continue
            n_dead = int(float(r["best"] or 0))
            a, b = states(r["side_a"], lost), states(r["side_b"], lost)
            # A war belongs to whoever fights it, not to the country where the shots fell.
            for x in a:
                if b is None:
                    dead[x, ""] += n_dead
                    foes[x][r["side_b"]] += n_dead
                for y in b or []:
                    dead[(y, x) if (y, x) in dead else (x, y)] += n_dead
    if lost:
        print("UCDP countries without a code: %s" % ", ".join(sorted(lost)), file=sys.stderr)
    out = []
    for (i, o), n in dead.items():
        if n < MIN_DEATHS:
            continue
        w = {"iso": i, "other": o, "deaths": n, "level": 3 if n >= 1000 else 2, "from": month(last - 2), "to": month(last), "sides": []}
        if not o:
            named = sorted(foes[i].items(), key=lambda f: -f[1])
            w["sides"] = [SIDES.get(f, f) for f, d in named if d * 10 >= n][:3]
            if i in PACTS:
                w["pact"] = PACTS[i]
        elif (i, o) in STARTED or (o, i) in STARTED:
            w["start"] = STARTED.get((i, o)) or STARTED[o, i]
        out.append(w)
    return sorted(out, key=lambda w: -w["deaths"])


def main(path):
    old = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    state = dict(old.get("sources", {}))
    stamp = NOW.strftime("%Y-%m-%dT%H:%MZ")

    def attempt(name, fn, before):
        try:
            got = fn()
            state[name] = stamp
            return got
        except Exception as err:   # keep what we knew, with its old date
            print("%s failed: %s" % (name, err), file=sys.stderr)
            return before
    before = old.get("countries", {})
    known, watch = attempt("Wikidata", lambda: politics(old), ({i: {k: v for k, v in before.get(i, {"last_election": c["last_election"], "checked": ""}).items() if k not in ("economy", "manual")} for i, c in MAP.items()}, old.get("watch", {})))
    figures = attempt("Eurostat, OECD", economy, {})
    fights = attempt("UCDP", wars, old.get("wars", []))
    if stamp not in state.values():
        sys.exit("no source answered; the file was left as it was")
    for iso, c in known.items():
        has = MAP[iso].get("file_has", {}) if iso in MAP else {}   # the country file already has a newer month or quarter
        kept = before.get(iso, {}).get("economy", {}) if MAP.get(iso, {}).get("economy") else {}   # no source any more: its old figures go too
        c["economy"] = {k: v for k, v in (kept | figures.get(iso, {})).items() if month(v[1]) > month(has.get(k, ""))}
    for iso, m in MANUAL.items():
        if not iso.startswith("_"):
            known.setdefault(iso, {})["manual"] = m
    with open(path + ".new", "w", encoding="utf-8", newline="\n") as f:
        json.dump({"version": 1, "updated": stamp, "sources": state, "countries": known, "wars": fights, "watch": watch}, f, ensure_ascii=False, indent=1)
    os.replace(path + ".new", path)
    print("%d countries, %d wars" % (len(known), len(fights)))


if __name__ == "__main__":
    main(sys.argv[1])
