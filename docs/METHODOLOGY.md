# Methodology, KPI definitions and data dictionary

## Question and design

Where in Oklahoma could produced water that is now injected into disposal wells be treated and sent to frac jobs instead, and how does the distance between the two change the economics? Supply is the 2025 reported volume at each disposal well. Demand is the frac fluid used by horizontal wells completed from 2023 to 2025, averaged per year. Demand is grouped into hubs, each hub is matched to nearby disposal wells, and the savings are tested across 5,000 draws of published cost ranges.

## Steps

| Step | What it does |
|---|---|
| Classify wells | Maps OCC well type codes to the six categories in the Hamm Institute dataset report (high-potential, standard production, injection/disposal, observation, gas storage, water source). OCC has no coal-bed methane code, so a production well whose completion report names a coal formation (Hartshorne, Rowe, Drywood and similar) counts as high-potential. `2RSI` wells inject and produce at once, which matches the report's dual enhanced recovery keyword |
| Supply | 2025 monthly UIC volumes summed per commercial (`2DCm`) and non-commercial (`2DNC`) disposal well, with the permitted injection formation. Enhanced recovery injection is already reuse and is not counted as supply |
| Demand | Frac fluid parsed from the free-text treatment field on 2023 to 2025 horizontal completions ("573,837 BBLS WATER", "25,792,326 GALS FLUID"). 90% parse; the rest use the county median, then the state median |
| Community stress | Each EPA community water system gets the Aqueduct 4.0 baseline score, the 2050 business-as-usual score and the county's drought share at its service area's inner point |
| Hubs | DBSCAN on completion locations (eps 10 km, at least 8 wells). Clusters whose 90th percentile radius is over 12 km are split with k-means into k = ceil((r90 / 12)²) hubs |
| Matching | Transportation linear program (SciPy HiGHS) over every hub and disposal well pair within 30 miles. It maximizes total savings, capped by each well's 2025 volume and each hub's annual demand |
| Viability | The cautious flows are held fixed and all 5,000 cost draws are applied to them, giving median savings, the 10th percentile and the chance of saving money per hub and statewide. A one-at-a-time sensitivity moves each input to its low and high value |
| Seismicity | USGS M2.5+ events within 10 km of each disposal well and 25 km of each hub, 2021 to 2025 |

## Cost model

Savings per barrel reused = disposal fee avoided + fresh water purchase avoided − treatment − transport.

Water already travels from the producing well to the disposal well today, so that leg cancels out. Transport runs from the disposal well to the hub center.

- Pipe: route miles × pipe rate.
- Truck: $0.50 fixed + route miles × truck rate.
- Route miles = 1.3 × straight-line miles.

| Input ($ per barrel) | Low | Mode | High | Source |
|---|---|---|---|---|
| Disposal fee avoided | 0.50 | 0.80 | 1.50 | Collins, Texas Water Intelligence (2016); OWRB (2017), about $1 to $1.50 near Wakita |
| Fresh water purchase avoided | 0.25 | 0.40 | 0.50 | Collins (2016), $0.27 to $0.50 |
| Treatment for frac reuse | 0.29 | 0.57 | 1.50 | Collins (2016), $0.29 and $1.50; OWRB (2017), $0.57 minimal treatment |
| Pipe or layflat, per mile | 0.015 | 0.02 | 0.03 | Collins (2016), $0.02 to $0.03 per barrel per mile |
| Truck, per mile, plus $0.50 fixed | 0.03 | 0.04 | 0.05 | Set so 10 miles costs about $0.90 (Collins) and 50 miles about $2.50 (Wood Mackenzie 2018), inside OWRB's $1 to $3 |

Each input is drawn from a triangular distribution (low, mode, high). Draws are independent.

Sources:
- [Oklahoma Produced Water Working Group report (OWRB, 2017)](https://oklahoma.gov/content/dam/ok/en/owrb/documents/water-planning/ocwp/oklahoma-produced-water-working-group-report.pdf)
- [Collins, A Simple Model for Pricing and Trading Produced Water in the Permian Basin (2016)](https://texaswaterintelligence.com/2016/08/17/a-simple-model-for-pricing-and-trading-produced-water-in-the-permian-basin/)
- [Wood Mackenzie, Permian produced water (2018)](https://www.woodmac.com/press-releases/permian-produced-water/)

## Two networks

The linear program is solved on two sets of hub and disposal well pairs.

- **Mode network:** every pair that saves money at mode costs.
- **Cautious network:** only pairs that save money in at least 80% of draws (about 8 miles or less).

The cautious network is the one reported as the plan.

## KPI definitions

- **Break-even distance:** the straight-line miles where savings per barrel reach zero, at mode costs and at the median draw.
- **Reuse (bbl/yr):** the barrels a year sent from disposal wells to hubs by the linear program.
- **Share of hub demand:** reuse ÷ annual frac demand of the clustered wells.
- **Median savings, 10th percentile:** annual network or hub savings across the 5,000 draws. The 10th percentile is a bad-cost year.
- **Chance of saving:** share of draws where annual savings are above zero.
- **Stress index:** for each community water system, the average of three values scaled 0 to 1. Then a population-weighted average over the systems within 25 km of a hub.
  - Aqueduct 4.0 baseline water stress score ÷ 5.
  - Aqueduct 4.0 2050 business-as-usual score ÷ 5.
  - Share of weeks from 2021 to 2025 when at least half the county was in severe drought (D2) or worse.
- **Arbuckle diverted:** reuse that comes from disposal wells permitted into the Arbuckle.
- **Opportunity score:** 0.50 × median savings scaled 0 to 1 + 0.25 × stress index + 0.25 × Arbuckle diverted scaled 0 to 1. The weights are a judgment call. `outputs/opportunity_zones.csv` keeps each part so a reader can reweight.
- **Fresh water avoided:** reuse ÷ 7,758.4 barrels per acre-foot.

## Data dictionary

| File | Source | Key columns |
|---|---|---|
| `occ_active_wells.csv` | [OCC RBDMS wells](https://oklahoma.gov/occ/divisions/oil-gas/oil-gas-data.html) | `API`, `WELLTYPE`, `SH_LAT`, `SH_LON`, operator, county |
| `occ_uic_volumes_2025.csv` | OCC 2025 UIC injection volumes, one row per well | `API`, `operator`, `well_type`, `lat`, `lon`, `formation`, `bbl_2025` |
| `occ_completions_subset.csv` | OCC completions: coal formation completions, plus 2023 to 2025 horizontal completions | `API_Number`, `Formation_Name`, `completion_date`, `Drill_Type`, `frac_fluid_bbl` (parsed) |
| `epa_cws_boundaries_ok.geojson` | [EPA Community Water System service areas](https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/Water_System_Boundaries/FeatureServer/0) | `PWS_Name`, `Population_Served_Count` |
| `aqueduct40_baseline_ok.geojson` | [WRI Aqueduct 4.0 via Esri Living Atlas](https://services.arcgis.com/P3ePLMYs2RVChkJx/arcgis/rest/services/aqueduct_water_risk/FeatureServer) | `pfaf_id`, `bws_score`, `bws_label` |
| `aqueduct40_future_ok.csv` | WRI Aqueduct 4.0 future scenarios | `pfaf_id`, `bau50_ws_x_s` |
| `usdm_county_ok_2021_2025.csv` | [U.S. Drought Monitor](https://droughtmonitor.unl.edu/DmData/DataDownload.aspx) county statistics, weekly, percent area | `FIPS`, `D0` to `D4` |
| `usgs_earthquakes_ok_2011_2025.csv` | [USGS FDSN event service](https://earthquake.usgs.gov/fdsnws/event/1/), M2.5+ | `time`, `latitude`, `longitude`, `mag` |
| `census_counties_ok.geojson` | [Census TIGERweb](https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer) | `GEOID`, `NAME` |

`src/prep_data.py` builds these from the raw downloads.

## Outputs

| File | Contents |
|---|---|
| `outputs/opportunity_zones.csv` | One row per hub: demand, reuse, distance, savings distribution, stress, Arbuckle volume, score |
| `outputs/supply_demand_pairs.csv` | Every disposal well to hub flow in the cautious network |
| `outputs/well_classification_summary.csv` | Active wells by report category |
| `outputs/results.json` | Headline numbers used by the report and tests |
| `outputs/summary.txt` | The same headline numbers as text |

## Assumptions and limits

1. Costs come from published ranges, several from the Permian. Oklahoma contract rates would replace them.
2. Frac fluid is treated as fully replaceable by treated produced water. High-salinity Mississippian water (over 200,000 mg/L TDS in Alfalfa, Grant and Woods per OWRB) needs compatible chemistry.
3. 2023 to 2025 completions stand in for near-term demand. Drilling moves with prices.
4. Distances run to the hub center. Pipe inside a hub to each pad is a cost fresh water would also carry.
5. Timing is annual. Frac jobs are lumpy and need storage, which adds cost.
6. Cost draws are independent. In practice a high disposal fee and a high treatment cost may move together.
7. Community benefit is fresh water avoided in stressed basins. The model does not trace which aquifer or reservoir each frac job would have drawn from.

## Verification

`pytest` checks the data checksums, the frac volume parser, the category mapping, the savings arithmetic and break-even distance, the linear program's supply and demand caps, and that the headline results are internally consistent.
