# World events

A small file of real events, updated every hour: [`world.json`](world.json).

Address: `https://raw.githubusercontent.com/ext4t1c0/world-events/main/world.json`

It holds facts only (what, where, when, how strong) and a link to each source. For news sites it also keeps the headline, exactly as GDELT lists it. No article text is copied.

`status` is `confirmed` when an official body reports the event and `reported` when it comes from news sites only. Reported events are coded by machine and **some of them are wrong**: open the link before relying on one.

`week` holds the last seven days, put together from earlier runs: news keep the strongest day of each subject, official events keep their newest figures and highest alert. `days` lists the days it has seen.

## Sources and terms

| Source | Used for | Terms |
|---|---|---|
| [USGS](https://earthquake.usgs.gov/) | earthquakes | public domain |
| [GDACS](https://www.gdacs.org/) | orange and red disaster alerts | see its site |
| [WHO Disease Outbreak News](https://www.who.int/emergencies/disease-outbreak-news) | disease, country, date and link | WHO content is CC BY-NC-SA 3.0 IGO; commercial use needs permission from WHO |
| [GDELT Project](https://www.gdeltproject.org/) | protests, attacks, tension and agreements | free to use with citation and link |
| [Natural Earth](https://www.naturalearthdata.com/) | borders in `world_map.json` | public domain |

## Run

`python collect.py world.json` (Python 3.12, no packages needed). If a source does not answer, its last known events are kept with their old date.

## Market quotations

[`markets.json`](markets.json) is updated four times a day: oil, gas, coal, metals, food, pump prices, wholesale electricity, exchange rates, the ECB deposit rate and inflation.

Address: `https://raw.githubusercontent.com/ext4t1c0/world-events/main/markets.json`

Nothing here is in real time. Each series has its own date, frequency, unit, source and link. Values are rounded, the ECB rate is the one at the end of each month, and only recent points are kept.

| Source | Used for | Terms |
|---|---|---|
| U.S. Energy Information Administration, copies from [github.com/datasets](https://github.com/datasets) | Brent, WTI, US gas | public domain |
| [World Bank, Commodity Price Data](https://www.worldbank.org/en/research/commodity-markets) | European gas, coal, metals, food | CC BY 4.0 in its data catalogue; some series come from other price services |
| [European Commission, Weekly Oil Bulletin](https://energy.ec.europa.eu/data-and-analysis/weekly-oil-bulletin_en) | petrol and diesel | reuse allowed with credit |
| [Statistics Norway](https://www.ssb.no/en/statbank/table/09654), table 09654 | petrol and diesel in Norway | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| [Ember](https://ember-energy.org/data/european-wholesale-electricity-price-data/) | wholesale electricity | CC BY 4.0; original data from ENTSO-E, EMR and SEMOpx |
| [European Central Bank](https://www.ecb.europa.eu/stats/) | exchange rates, deposit rate | free with credit; see its site |
| [OECD](https://data-explorer.oecd.org/) | exchange rates of the Argentine, Chilean and Colombian peso and the Russian ruble, monthly, turned from dollars into euros | CC BY 4.0 |
| [Banco Central de Reserva del Perú](https://estadisticas.bcrp.gob.pe/estadisticas/series/) | exchange rate of the sol, monthly, turned from dollars into euros | [free with the source named](https://estadisticas.bcrp.gob.pe/estadisticas/series/ayuda/condiciones-de-uso) |
| [World Bank, Global Economic Monitor](https://databank.worldbank.org/source/global-economic-monitor-(gem)) | exchange rates of the Uruguayan peso and the Belarusian ruble, monthly, some months late, turned from dollars into euros | CC BY 4.0 |
| [Eurostat](https://ec.europa.eu/eurostat) | inflation; exchange rates of the Serbian dinar, Albanian lek, Macedonian denar, Moldovan leu and Bosnian mark, monthly | reuse allowed with credit |

Run: `python markets.py markets.json`. If a source does not answer, its last series are kept with their old dates.

## Present situation of countries

[`situation.json`](situation.json) is updated twice a day: who leads the government of some countries, elections held or called, the latest official figures of their economy, and ongoing wars.

Address: `https://raw.githubusercontent.com/ext4t1c0/world-events/main/situation.json`

A change of government or an election only counts after it has been in Wikidata for three days. Seats and coalitions have no open source that is always right: they are typed in `situation_manual.json`, with the source and the day.

| Source | Used for | Terms |
|---|---|---|
| [Wikidata](https://www.wikidata.org/) | heads of government, election days | CC0 |
| [Eurostat](https://ec.europa.eu/eurostat) | inflation, unemployment, growth, debt | reuse allowed with credit |
| [OECD](https://data-explorer.oecd.org/) | the same, except debt, for the United Kingdom and the United States | see its site |
| [Uppsala Conflict Data Program](https://ucdp.uu.se/), candidate events | wars with at least 75 deaths in three months | CC BY 4.0 |

Run: `python situation.py situation.json`. If a source does not answer, its last values are kept.
