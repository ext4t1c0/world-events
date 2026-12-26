"""Collects real market quotations into one JSON file. Python 3 only, no packages.

Each source has its own terms: see the table of sources in this repository.
A source that fails keeps its last valid series, with the old dates, so readers can see how old they are.
Usage: python markets.py [output file]
"""
import csv, datetime, io, json, pathlib, re, sys, urllib.request, zipfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

HERE = pathlib.Path(__file__).resolve().parent
OUT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent.parent / "data/live/markets.json"
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
KEEP = {"day": 270, "week": 60, "month": 62}
EU = dict(AT="AUT", BE="BEL", BG="BGR", CY="CYP", CZ="CZE", DE="DEU", DK="DNK", EE="EST", ES="ESP", FI="FIN", FR="FRA", GR="GRC", HR="HRV",
          HU="HUN", IE="IRL", IT="ITA", LT="LTU", LU="LUX", LV="LVA", MT="MLT", NL="NLD", PL="POL", PT="PRT", RO="ROU", SE="SWE", SI="SVN", SK="SVK")


def get(url, post=None):
    r = urllib.request.Request(url, post, {"User-Agent": "world-events-collector/1.0", "Content-Type": "application/json"} if post else {"User-Agent": "world-events-collector/1.0"})
    with urllib.request.urlopen(r, timeout=60) as f:
        return f.read()


def series(unit, freq, source, url, points, digits=2):
    points = sorted((d, round(float(v), digits)) for d, v in points)[-KEEP[freq]:]
    assert points and all(v == v for _, v in points), url
    return {"unit": unit, "freq": freq, "source": source, "url": url, "points": [list(p) for p in points]}


def sheet(data, name):
    """Rows of one sheet of an .xlsx file, as {column letters: text}."""
    z = zipfile.ZipFile(io.BytesIO(data))
    shared = ["".join(t.text or "" for t in s.iter(NS + "t")) for s in ET.fromstring(z.read("xl/sharedStrings.xml"))]
    names = [s.get("name") for s in ET.fromstring(z.read("xl/workbook.xml")).find(NS + "sheets")]
    rows = []
    for r in ET.fromstring(z.read("xl/worksheets/sheet%d.xml" % (names.index(name) + 1))).iter(NS + "row"):
        d = {}
        for c in r:
            v = c.find(NS + "v")
            if v is not None and v.text:
                d[re.sub(r"\d", "", c.get("r"))] = shared[int(v.text)] if c.get("t") == "s" else v.text
        rows.append(d)
    return rows


def eia():
    """Daily spot prices of the U.S. Energy Information Administration, from the CSV copies kept by github.com/datasets."""
    out = {}
    for id, path, unit, page in [
        ("brent", "oil-prices/main/data/brent-daily.csv", "usd_bbl", "https://www.eia.gov/dnav/pet/pet_pri_spt_s1_d.htm"),
        ("wti", "oil-prices/main/data/wti-daily.csv", "usd_bbl", "https://www.eia.gov/dnav/pet/pet_pri_spt_s1_d.htm"),
        ("gas_us", "natural-gas/main/data/daily.csv", "usd_mmbtu", "https://www.eia.gov/dnav/ng/ng_pri_fut_s1_d.htm")]:
        rows = list(csv.reader(io.StringIO(get("https://raw.githubusercontent.com/datasets/" + path).decode())))[1:]
        out[id] = series(unit, "day", "U.S. Energy Information Administration", page, [(r[0], r[1]) for r in rows if len(r) > 1 and r[1]])
    return out


def world_bank():
    """Monthly averages of the World Bank Commodity Price Data (the Pink Sheet), CC BY 4.0."""
    page = "https://www.worldbank.org/en/research/commodity-markets"
    rows = sheet(get(re.search(r'https://[^"]*CMO-Historical-Data-Monthly\.xlsx', get(page).decode("utf8", "replace"))[0]), "Monthly Prices")
    head = next(r for r in rows if "Crude oil, Brent" in r.values())
    col = {re.sub(r"[ *]+$", "", v): k for k, v in head.items()}
    out = {}
    for id, name, unit in [("gas_eu", "Natural gas, Europe", "usd_mmbtu"), ("coal", "Coal, Australian", "usd_t"), ("gold", "Gold", "usd_oz"),
                           ("copper", "Copper", "usd_t"), ("aluminium", "Aluminum", "usd_t"), ("iron", "Iron ore, cfr spot", "usd_t"),
                           ("wheat", "Wheat, US HRW", "usd_t"), ("maize", "Maize", "usd_t"), ("rice", "Rice, Thai 5%", "usd_t"),
                           ("soybeans", "Soybeans", "usd_t"), ("sugar", "Sugar, world", "usd_kg"), ("coffee", "Coffee, Arabica", "usd_kg")]:
        points = [(r["A"].replace("M", "-"), r[col[name]]) for r in rows if re.fullmatch(r"\d{4}M\d\d", r.get("A", "")) and re.fullmatch(r"[\d.Ee+-]*\d", r.get(col[name], ""))]
        out[id] = series(unit, "month", "World Bank, Commodity Price Data", page, points)
    return out


def oil_bulletin():
    """Weekly pump prices by country, European Commission, CC BY 4.0. `untaxed` is the latest price before taxes."""
    page = "https://energy.ec.europa.eu/data-and-analysis/weekly-oil-bulletin_en"
    link = re.search(r'/document/download/[^"]*Prices_History[^"]*\.xlsx', get(page).decode("utf8", "replace"))[0]
    data = get("https://energy.ec.europa.eu" + link.replace("&amp;", "&"))
    out = {"petrol": {}, "diesel": {}}
    for title, tag in [("Prices with taxes", "with"), ("Prices wo taxes", "wo")]:
        rows = sheet(data, title)
        col = {v: k for k, v in rows[0].items()}
        rows = [r for r in rows if re.fullmatch(r"\d{5}", r.get("A", ""))]
        for id, fuel in [("petrol", "euro95"), ("diesel", "diesel")]:
            for iso2, iso in EU.items():
                c = col["%s_price_%s_tax_%s" % (iso2, tag, fuel)]
                p = [(str(datetime.date(1899, 12, 30) + datetime.timedelta(int(r["A"]))), float(r[c]) / 1000) for r in rows if r.get(c)]
                if tag == "with":
                    out[id][iso] = series("eur_l", "week", "European Commission, Weekly Oil Bulletin", page, p, 3)
                else:
                    out[id][iso]["untaxed"] = round(max(p)[1], 3)
    return out


def norway():
    """Monthly pump prices in Norway, in kroner, Statistics Norway table 09654, CC BY 4.0."""
    ask = {"query": [{"code": "Tid", "selection": {"filter": "top", "values": [str(KEEP["month"])]}}], "response": {"format": "json-stat2"}}
    d = json.loads(get("https://data.ssb.no/api/v0/en/table/09654", json.dumps(ask).encode()))
    months = [m.replace("M", "-") for m in d["dimension"]["Tid"]["category"]["index"]]
    out = {}
    for code, i in d["dimension"]["PetroleumProd"]["category"]["index"].items():
        p = [(m, d["value"][i * len(months) + j]) for j, m in enumerate(months) if d["value"][i * len(months) + j] is not None]
        out[{"031": "petrol", "035": "diesel"}[code]] = {"NOR": series("nok_l", "month", "Statistics Norway", "https://www.ssb.no/en/statbank/table/09654", p)}
    return out


def ember():
    """Monthly average wholesale electricity prices, Ember, CC BY 4.0."""
    text = get("https://storage.googleapis.com/emb-prod-bkt-publicdata/public-downloads/price/outputs/european_wholesale_electricity_price_data_monthly.csv").decode("utf-8-sig")
    by = {}
    for r in csv.DictReader(io.StringIO(text)):
        if r["Price (EUR/MWhe)"]:
            by.setdefault(r["ISO3 Code"], []).append((r["Date"][:7], r["Price (EUR/MWhe)"]))
    return {"power": {iso: series("eur_mwh", "month", "Ember", "https://ember-energy.org/data/european-wholesale-electricity-price-data/", p) for iso, p in by.items()}}


def ecb():
    """Daily euro reference rates and the deposit facility rate, European Central Bank."""
    out, by = {}, {}
    root = ET.fromstring(get("https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.xml"))
    for day in root.iter("{http://www.ecb.int/vocabulary/2002-08-01/eurofxref}Cube"):
        if day.get("time"):
            for c in day:
                by.setdefault(c.get("currency"), []).append((day.get("time"), c.get("rate")))
    for cur in ["USD", "GBP", "CHF", "JPY", "CNY", "BRL", "PLN", "TRY", "SEK", "NOK", "DKK", "CZK", "HUF", "CAD", "AUD", "INR", "ISK", "NZD", "KRW", "MXN", "ILS"]:
        out["eur_" + cur.lower()] = series("per_eur", "day", "European Central Bank", "https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html", by[cur], 4)
    rows = csv.DictReader(io.StringIO(get("https://data-api.ecb.europa.eu/service/data/FM/D.U2.EUR.4F.KR.DFR.LEV?lastNObservations=1500&format=csvdata").decode()))
    last = {r["TIME_PERIOD"][:7]: r["OBS_VALUE"] for r in rows}  # the rate at the end of each month
    out["rate_ecb"] = series("pct", "month", "European Central Bank", "https://www.ecb.europa.eu/stats/policy_and_exchange_rates/key_ecb_interest_rates/html/index.en.html", last.items())
    return out


def for_one_dollar(*countries):
    """Monthly averages for one US dollar, OECD, CC BY 4.0: {country: {month: units}}. EA20 is the euro."""
    by = {}
    for r in csv.DictReader(io.StringIO(get("https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES@DF_FINMARK,4.0/%s.M.CC......?startPeriod=%d&format=csvfile" % ("+".join(("EA20",) + countries), datetime.date.today().year - 6)).decode("utf-8-sig"))):
        by.setdefault(r["REF_AREA"], {})[r["TIME_PERIOD"]] = float(r["OBS_VALUE"])
    return by


def for_one_euro(source, url, rows, euro):
    return series("per_eur", "month", source, url, [(m, v / euro[m]) for m, v in rows if m in euro])


def oecd():
    """Exchange rates the ECB does not publish."""
    by = for_one_dollar("ARG", "CHL", "COL", "RUS")
    return {"eur_" + cur: for_one_euro("OECD", "https://data-explorer.oecd.org/", by[iso].items(), by["EA20"]) for iso, cur in {"ARG": "ars", "CHL": "clp", "COL": "cop", "RUS": "rub"}.items()}


def peru():
    """Banco Central de Reserva del Perú, average between banks. Its terms allow reproduction with the source named."""
    y = datetime.date.today().year
    d = json.loads(get("https://estadisticas.bcrp.gob.pe/estadisticas/series/api/PN01207PM/json/%d-1/%d-12" % (y - 6, y)))
    names = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
    rows = [(p["name"], p["values"][0]) for p in d["periods"]]
    rows = [("%s-%02d" % (n[-4:], names.index(n[:3].replace("Set", "Sep")) + 1), float(v)) for n, v in rows if v not in ("n.d.", "")]
    return {"eur_pen": for_one_euro("Banco Central de Reserva del Perú", "https://estadisticas.bcrp.gob.pe/estadisticas/series/mensuales/resultados/PN01207PM/html", rows, for_one_dollar()["EA20"])}


def world_bank_money():
    """Exchange rates of Uruguay and Belarus. World Bank, Global Economic Monitor, CC BY 4.0. They come out some months late."""
    y = datetime.date.today().year
    out, euro = {}, for_one_dollar()["EA20"]
    for iso, cur in {"URY": "uyu", "BLR": "byn"}.items():
        d = json.loads(get("https://api.worldbank.org/v2/country/%s/indicator/DPANUSLCU?source=15&format=json&per_page=400&date=%dM01:%dM12" % (iso, y - 6, y)))[1]
        rows = [(r["date"].replace("M", "-"), r["value"]) for r in d if r["value"]]
        out["eur_" + cur] = for_one_euro("World Bank", "https://databank.worldbank.org/source/global-economic-monitor-(gem)", rows, euro)
    return out


def eurostat_money():
    """Monthly average exchange rates of countries near the EU that the ECB does not publish, Eurostat."""
    money = ["RSD", "ALL", "MKD", "MDL", "BAM"]
    d = json.loads(get("https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/ert_bil_eur_m?format=JSON&statinfo=AVG&unit=NAC&lastTimePeriod=62&" + "&".join("currency=" + c for c in money)))
    cur, time = (list(d["dimension"][k]["category"]["index"]) for k in ("currency", "time"))
    return {"eur_" + c.lower(): series("per_eur", "month", "Eurostat", "https://ec.europa.eu/eurostat/databrowser/view/ert_bil_eur_m/default/table",
                                       [(t, d["value"][str(i * len(time) + j)]) for j, t in enumerate(time) if str(i * len(time) + j) in d["value"]]) for i, c in enumerate(cur)}


def eurostat():
    """Yearly inflation in the euro area and in each country, Eurostat."""
    d = json.loads(get("https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hicp_minr?format=JSON&unit=RCH_A&coicop18=TOTAL&lastTimePeriod=37"))
    geo, time = (list(d["dimension"][k]["category"]["index"]) for k in ("geo", "time"))
    code = dict(EU, EL="GRC", EA="EUR")
    out = {}
    for i, g in enumerate(geo):
        p = [(t, d["value"][str(i * len(time) + j)]) for j, t in enumerate(time) if str(i * len(time) + j) in d["value"]]
        if g in code and p:
            out[code[g]] = series("pct", "month", "Eurostat", "https://ec.europa.eu/eurostat/databrowser/view/prc_hicp_minr/default/table", p, 1)
    return {"inflation": out}


def main():
    old = json.loads(OUT.read_text("utf8")) if OUT.exists() else {}
    data, failed = dict(old.get("series", {})), []
    jobs = [eia, world_bank, oil_bulletin, norway, ember, ecb, oecd, peru, world_bank_money, eurostat, eurostat_money]
    with ThreadPoolExecutor() as pool:
        for job, future in [(j, pool.submit(j)) for j in jobs]:
            try:
                for id, s in future.result().items():  # pump prices come from more than one source
                    data[id] = s if "points" in s else {**data.get(id, {}), **s}
            except Exception as e:  # one broken source must not stop the others
                failed.append(job.__name__)
                print("FAILED", job.__name__, repr(e), file=sys.stderr)
    if len(failed) == len(jobs):
        sys.exit("no source answered")
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if data != old.get("series"):
        OUT.write_text(json.dumps({"version": 1, "updated": now, "series": data}, ensure_ascii=False, separators=(",", ":")), "utf8")
    print(len(data), "series", OUT.stat().st_size // 1024, "kB, failed:", failed or "none")


if __name__ == "__main__":
    main()
