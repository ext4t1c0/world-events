# World events

A small file of real events, updated every hour: [`world.json`](world.json).

Address: `https://raw.githubusercontent.com/ext4t1c0/world-events/main/world.json`

It holds facts only (what, where, when, how strong) and a link to each source. No article text or title is copied.

`status` is `confirmed` when an official body reports the event and `reported` when it comes from news sites only. Reported events are coded by machine and **some of them are wrong**: open the link before relying on one.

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
