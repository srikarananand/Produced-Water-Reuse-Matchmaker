# Where Does Produced Water Reuse Pay?

**A proximity and cost study for Oklahoma produced water.** Built on Oklahoma Corporation Commission well, disposal and completion records, with EPA community water systems, WRI Aqueduct 4.0, the U.S. Drought Monitor and the USGS earthquake catalog.

**Where this started:** during my Research Analyst internship at the Hamm Institute for American Energy at Oklahoma State University (2025), I worked from a report that catalogued the public Oklahoma well and water datasets and grouped wells into six categories. This project takes that dataset list and asks the business question behind it: what does the distance between produced water and frac demand do to the economics of reuse?

**Read the report:** `docs/index.html` (static page with a cost calculator; no server needed).

**One-page business case:** [`docs/business-case.md`](docs/business-case.md): options, recommended plan, risks and next steps.

**Walk through the analysis:** [notebooks/produced_water_reuse_matchmaker.ipynb](notebooks/produced_water_reuse_matchmaker.ipynb) ([Open in Colab](https://colab.research.google.com/github/srikarananand/Produced-Water-Reuse-Matchmaker/blob/main/notebooks/produced_water_reuse_matchmaker.ipynb))

## The answer

Reuse pays by pipe and almost never by truck. Build short pipe networks, under about 8 miles, around the drilling hubs in the STACK and SCOOP, fed by nearby commercial disposal wells. That plan covers 88% of hub frac demand (187 million barrels a year) and saves a median $77M a year, with an 88% chance of saving money. Settle the treatment cost first, because it moves the answer more than anything else.

## The business need

Oklahoma injected 752 million barrels of produced water into disposal wells in 2025. In the same period, each new horizontal well used a median 455,000 barrels of frac fluid, most of it fresh water. A water midstream company, an operator and a state water planner each want part of the same answer:

| Decision | Output |
|---|---|
| How far can water move before reuse stops paying? | Break-even distance for pipe and truck, with the chance of saving money at each distance |
| Which disposal wells should feed which drilling areas? | Linear program matching 2,441 disposal wells to 48 drilling hubs |
| Where should the first network go? | Hub ranking by savings, community water stress and Arbuckle volume diverted |
| How sure are the savings? | Monte Carlo on 5,000 cost draws, plus a sensitivity on each input |

## Key findings

- **Distance decides it.** Reuse saves $0.63 per barrel before transport at mode costs. Pipe breaks even at 24 miles (19 at median costs) and trucking at 2.5 miles. At 10 miles pipe saves money in 76% of cost draws and trucking in 7%. This matches the Oklahoma Produced Water Working Group finding that reuse needs supply within 30 to 35 miles and cannot be done by truck.
- **Supply is not the limit.** Disposal supply is 3.4 times frac demand (223 million barrels a year from 1,522 horizontal wells completed 2023 to 2025). The cautious plan uses only links that save money in at least 80% of draws, about 8 miles or less, and still covers 88% of hub demand.
- **Commercial disposal operators are the natural sellers.** Commercial wells supply 144 of the 187 million barrels in the plan. One operator, S & S Star, supplies 52 million barrels across the STACK hubs.
- **Canadian County ranks first.** Hubs Z01, Z02 and Z05 hold the largest savings. Kingfisher (Z32) and Major (Z35) rank high because they also take 2.3 and 1.6 million barrels a year out of the Arbuckle and are among the more water-stressed hubs.
- **Treatment cost drives the answer.** Moving treatment from $0.29 to $1.50 per barrel swings network savings from $149M to -$77M a year. Pipe cost per mile moves it by only $16M.
- **The seismic case is small today.** Only 7.4 million barrels a year of the plan comes from Arbuckle wells. Earthquakes M2.5+ fell from 2,778 in 2015 to 28 in 2025 after OCC volume limits.
- **The report's high-potential wells are in the wrong place.** The 155 coal-bed methane wells sit in the Arkoma Basin a median 55 miles from new frac demand, past the break-even distance.
- **Communities.** 1.96 of 3.58 million people on community water systems (55%) are in basins Aqueduct 4.0 rates medium-high stress or worse. The plan avoids about 24,000 acre-feet of fresh water a year.

| Rank | Hub | County | Wells 2023-25 | Reuse (M bbl/yr) | Avg miles | Median savings/yr | Chance of saving |
|---|---|---|---|---|---|---|---|
| 1 | Z01 | Canadian | 71 | 12.6 | 2.3 | $5.9M | 91% |
| 2 | Z32 | Kingfisher | 89 | 2.7 | 0.5 | $1.4M | 93% |
| 3 | Z02 | Canadian | 60 | 12.1 | 7.2 | $4.0M | 83% |
| 4 | Z05 | Canadian | 47 | 8.2 | 3.4 | $3.6M | 89% |
| 5 | Z35 | Major | 16 | 2.5 | 4.5 | $1.0M | 87% |
| 6 | Z06 | Grady | 45 | 7.8 | 5.0 | $3.1M | 87% |

![Opportunity map](images/opportunity_map.png)
![Savings vs distance](images/savings_vs_distance.png)

Full tables are in `outputs/`; the method, cost sources and data dictionary are in `docs/METHODOLOGY.md`.

## Limits (read before using)

Costs are published ranges, several from the Permian, not Oklahoma contract rates. Frac fluid is treated as fully replaceable by treated produced water. 2023 to 2025 completions stand in for future drilling. Distances run to the hub center, and timing is annual, so storage for lumpy frac schedules is not costed. Community benefit is fresh water avoided in stressed basins, not traced to a specific water source. Data center locations from the original dataset list are not used because their reliability could not be confirmed. Details in `docs/METHODOLOGY.md`.

## Reproduce

```bash
pip install -r requirements.txt
python src/analysis.py        # classification, hubs, matching, Monte Carlo -> outputs/, images/
python src/build_report.py    # -> docs/index.html
pytest -q                     # checksums, parser, cost arithmetic, LP caps
# optional rebuild of data/ from the raw public downloads (links in the script header):
python src/prep_data.py raw/ data/
```

## Repository layout

```
data/        compact copies of each public source (checksum-tested)
src/         prep_data.py, model.py, analysis.py, build_report.py, report_template.html
notebooks/   step-by-step walkthrough of the same analysis, runs in Colab
outputs/     hub ranking, disposal-to-hub flows, well categories, results.json
images/      charts used in the report and this README
docs/        index.html (report), METHODOLOGY.md (method, KPIs, data dictionary, assumptions)
tests/       unit tests
```

Data: Oklahoma Corporation Commission, U.S. EPA, World Resources Institute (Aqueduct 4.0), U.S. Drought Monitor (National Drought Mitigation Center, USDA, NOAA), U.S. Geological Survey and U.S. Census Bureau. All public.
