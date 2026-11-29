import json
import sys
from pathlib import Path

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.cluster import DBSCAN

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from model import (BBL_PER_ACRE_FT, COAL, COSTS, MI, MODE, SEED, break_even_miles, classify,  # noqa: E402
                   draw_costs, pair_table, scale01, solve_flows, split_hubs, unit_savings)

DATA = ROOT / "data"
OUT = ROOT / "outputs"; OUT.mkdir(exist_ok=True)
IMG = ROOT / "images"; IMG.mkdir(exist_ok=True)
CRS_M = "EPSG:5070"     # USA Contiguous Albers, meters

PIPE_RADIUS_MI = 30     # OWRB 2017: reuse economics depend on supply within 30-35 miles
ZONE_EPS_KM = 10        # DBSCAN neighborhood for demand hubs
ZONE_MIN_WELLS = 8
HUB_RADIUS_KM = 12      # a recycling hub serves wells within about 12 km (90th percentile)
CAUTIOUS_P = 0.80       # cautious network keeps pairs that save money in at least 80% of draws
N_DRAWS = 5000
YEARS_DEMAND = 3        # completions from 2023, 2024 and 2025

plt.rcParams.update({"figure.dpi": 110, "savefig.dpi": 160, "font.size": 10,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": "#e6e6e6", "grid.linewidth": 0.6,
                     "axes.edgecolor": "#888888", "axes.titleweight": "bold"})
C_BLUE, C_ORANGE, C_AQUA, C_GRAY = "#257de0", "#f47230", "#00b894", "#9a9a9a"

# ---- 1. Load the data
wells = pd.read_csv(DATA / "occ_active_wells.csv", dtype={"API": str})
uic = pd.read_csv(DATA / "occ_uic_volumes_2025.csv", dtype={"API": str})
comp = pd.read_csv(DATA / "occ_completions_subset.csv", dtype={"API_Number": str},
                   parse_dates=["completion_date"])
cws = gpd.read_file(DATA / "epa_cws_boundaries_ok.geojson")
aq = gpd.read_file(DATA / "aqueduct40_baseline_ok.geojson")
aq_future = pd.read_csv(DATA / "aqueduct40_future_ok.csv")
usdm = pd.read_csv(DATA / "usdm_county_ok_2021_2025.csv")
quakes = pd.read_csv(DATA / "usgs_earthquakes_ok_2011_2025.csv", parse_dates=["time"])
counties = gpd.read_file(DATA / "census_counties_ok.geojson")

print(f"Active wells: {len(wells):,}")
print(f"UIC wells with a 2025 volume report: {len(uic):,}")
print(f"Community water systems: {len(cws):,} serving {cws.Population_Served_Count.sum():,.0f} people")
print(f"Earthquakes M2.5+ 2011-2025 in the Oklahoma box: {len(quakes):,}")

# ---- 2. Classify wells into the report's six categories
coal_api = set(comp.loc[comp.Formation_Name.str.contains(COAL, na=False), "API_Number"])
wells["WELLTYPE"] = wells.WELLTYPE.str.strip()
wells["category"] = classify(wells.WELLTYPE, wells.API, coal_api)
is_cbm = wells.API.isin(coal_api) & wells.category.eq("1 High-potential production") & wells.WELLTYPE.ne("2RSI")
cat_table = (wells.groupby("category").agg(wells=("API", "count"))
             .assign(share=lambda d: (d.wells / d.wells.sum()).round(3)))
excluded_types = wells.loc[wells.category == "Excluded", "WELLTYPE"].value_counts().to_dict()
cat_table.to_csv(OUT / "well_classification_summary.csv")
print(cat_table)
print("Excluded type codes:", excluded_types)
print(f"Coal-bed methane wells found through completion formations: {is_cbm.sum()}")
fig, ax = plt.subplots(figsize=(7.5, 3.2))
ct = cat_table.drop("Excluded").iloc[::-1]
ax.barh(ct.index, ct.wells, color=C_BLUE, height=0.6)
for y, v in enumerate(ct.wells):
    ax.text(v, y, f"  {v:,}", va="center", fontsize=9)
ax.set_xscale("log"); ax.set_xlabel("Active wells (log scale)")
ax.set_title("Active Oklahoma wells by report category")
ax.grid(axis="y", visible=False)
fig.tight_layout(); fig.savefig(IMG / "well_categories.png"); plt.close(fig)

# ---- 3. Supply: where produced water is disposed today
uic["is_disposal"] = uic.well_type.isin(["2DCm", "2DNC"])
uic["arbuckle"] = uic.formation.str.contains("ARBUCKLE", na=False)
summary_uic = uic.groupby("well_type").bbl_2025.agg(["count", "sum"]).sort_values("sum", ascending=False)
print(summary_uic.head(6))

swd = uic[uic.is_disposal & (uic.bbl_2025 > 0) & uic.lat.between(33.6, 37.1) & uic.lon.between(-103.1, -94.4)].copy()
swd["bpd"] = swd.bbl_2025 / 365
swd = gpd.GeoDataFrame(swd, geometry=gpd.points_from_xy(swd.lon, swd.lat), crs=4326).to_crs(CRS_M)
disposal_total = swd.bbl_2025.sum()
er_total = uic.loc[uic.well_type.isin(["2RIn", "2RIN", "2RSI"]), "bbl_2025"].sum()
arb_share = swd.loc[swd.arbuckle, "bbl_2025"].sum() / disposal_total
top10_share = swd.bbl_2025.nlargest(int(len(swd) * 0.10)).sum() / disposal_total
print(f"Disposal wells with 2025 volume: {len(swd):,}")
print(f"Disposed in 2025: {disposal_total/1e6:,.0f} million bbl ({disposal_total/365/1e6:.2f} million bbl/day)")
print(f"Enhanced recovery injection in 2025: {er_total/1e6:,.0f} million bbl")
print(f"Share of disposal into the Arbuckle: {arb_share:.0%}")
print(f"Top 10% of disposal wells take {top10_share:.0%} of the volume")

# ---- Earthquakes near disposal
quakes = quakes[quakes.type == "earthquake"]
q_ok = gpd.GeoDataFrame(quakes, geometry=gpd.points_from_xy(quakes.longitude, quakes.latitude), crs=4326)
q_ok = gpd.sjoin(q_ok, counties[["geometry"]], predicate="within").drop(columns="index_right")
per_year = q_ok.groupby(q_ok.time.dt.year).size()
print(per_year.to_string())

q_recent = q_ok[q_ok.time.dt.year >= 2021].to_crs(CRS_M)
buf = swd[["API", "geometry"]].copy(); buf["geometry"] = buf.buffer(10_000)
qn = gpd.sjoin(q_recent[["geometry"]], buf, predicate="within").groupby("API").size()
swd["quakes_10km_2021_25"] = swd.API.map(qn).fillna(0).astype(int)

fig, ax = plt.subplots(figsize=(7.5, 3.0))
ax.bar(per_year.index, per_year.values, color=C_BLUE, width=0.7)
ax.set_title("Earthquakes M2.5+ in Oklahoma by year (USGS)")
ax.set_ylabel("Events"); ax.grid(axis="x", visible=False)
peak = per_year.idxmax()
ax.annotate(f"{per_year.max():,} in {peak}", (peak, per_year.max()), xytext=(8, -4),
            textcoords="offset points", fontsize=9)
fig.tight_layout(); fig.savefig(IMG / "earthquakes_by_year.png"); plt.close(fig)

# ---- 4. Demand: frac fluid on new horizontal wells
h = comp[(comp.Drill_Type == "HORIZONTAL HOLE") & comp.completion_date.dt.year.between(2023, 2025)]
h = (h.groupby("API_Number")
       .agg(lat=("Surf_Lat_Y", "first"), lon=("Surf_Long_X", "first"), county=("County", "first"),
            operator=("Operator_Name", "first"), date=("completion_date", "min"),
            formation=("Formation_Name", "first"), frac_bbl=("frac_fluid_bbl", "max"),
            lateral_ft=("Length", "max"))
       .reset_index())
h = h[h.lat.between(33.5, 37.1) & h.lon.between(-103.1, -94.4)]
h["frac_reported"] = h.frac_bbl.notna()
h["frac_bbl"] = (h.frac_bbl.fillna(h.groupby("county").frac_bbl.transform("median"))
                  .fillna(h.frac_bbl.median()))
h = gpd.GeoDataFrame(h, geometry=gpd.points_from_xy(h.lon, h.lat), crs=4326).to_crs(CRS_M)
demand_yr = h.frac_bbl.sum() / YEARS_DEMAND
print(f"Horizontal completions 2023-2025: {len(h):,} ({h.frac_reported.mean():.0%} with a parsed frac volume)")
print(f"Median frac fluid per well: {h.loc[h.frac_reported, 'frac_bbl'].median():,.0f} bbl")
print(f"Frac demand: {demand_yr/1e6:,.0f} million bbl per year, or {demand_yr/disposal_total:.0%} of 2025 disposal")

# ---- 5. Community water stress
aq = aq.merge(aq_future[["pfaf_id", "bau50_ws_x_s", "bau50_ws_x_l"]], on="pfaf_id", how="left")
usdm["severe"] = usdm.D2 >= 50
drought = usdm.groupby("FIPS").severe.mean().rename("drought_share").reset_index()
drought["GEOID"] = drought.FIPS.astype(str)

cws = cws.to_crs(4326)
pts = cws.copy(); pts["geometry"] = cws.representative_point()
pts = gpd.sjoin(pts, aq[["bws_score", "bws_label", "bau50_ws_x_s", "geometry"]], predicate="within", how="left")
pts = pts[~pts.index.duplicated()].drop(columns="index_right")
pts = gpd.sjoin(pts, counties[["GEOID", "NAME", "geometry"]], predicate="within", how="left")
pts = pts[~pts.index.duplicated()].drop(columns="index_right").merge(drought[["GEOID", "drought_share"]], on="GEOID", how="left")
pts["bws_score"] = pts.bws_score.clip(lower=0)
pts["bau50_ws_x_s"] = pts.bau50_ws_x_s.clip(lower=0)
pts["stress_index"] = pts[["bws_score", "bau50_ws_x_s"]].div(5).assign(d=pts.drought_share).mean(axis=1)
pts = gpd.GeoDataFrame(pts, geometry="geometry", crs=4326).to_crs(CRS_M)

pop = pts.Population_Served_Count
hi_stress = pts.bws_score >= 2   # medium-high (20-40%) or worse
print(f"People served by systems in medium-high or worse baseline stress: {pop[hi_stress].sum():,.0f} of {pop.sum():,.0f} ({pop[hi_stress].sum()/pop.sum():.0%})")
print(pts.groupby("bws_label").Population_Served_Count.agg(["count", "sum"]))

# ---- 6. Opportunity zones: clustering frac demand
xy = np.c_[h.geometry.x, h.geometry.y]
h["zone"] = DBSCAN(eps=ZONE_EPS_KM * 1000, min_samples=ZONE_MIN_WELLS).fit_predict(xy)

h["zone"] = split_hubs(xy, h.zone.values, HUB_RADIUS_KM)
clustered = h[h.zone >= 0]
zones = (clustered.groupby("zone")
         .agg(wells=("API_Number", "count"), demand_bbl_yr=("frac_bbl", lambda s: s.sum() / YEARS_DEMAND),
              x=("geometry", lambda g: g.x.mean()), y=("geometry", lambda g: g.y.mean()),
              county=("county", lambda s: s.mode().iat[0]), top_operator=("operator", lambda s: s.mode().iat[0]))
         .reset_index())
zones = gpd.GeoDataFrame(zones, geometry=gpd.points_from_xy(zones.x, zones.y), crs=CRS_M)
zones["county"] = zones.county.str.replace(r"^\d+-", "", regex=True).str.title()
zones = zones.sort_values("demand_bbl_yr", ascending=False).reset_index(drop=True)
zones["zone_id"] = [f"Z{i+1:02d}" for i in range(len(zones))]
h["zone_id"] = h.zone.map(dict(zip(zones.zone, zones.zone_id)))
print(f"Zones: {len(zones)}; clustered wells: {len(clustered):,} of {len(h):,} ({len(clustered)/len(h):.0%}); "
      f"clustered demand {zones.demand_bbl_yr.sum()/demand_yr:.0%} of total")
print(zones[["zone_id", "county", "wells", "demand_bbl_yr", "top_operator"]].head(10).to_string())

# ---- 7. What distance does to the economics
rng = np.random.default_rng(SEED)
P = draw_costs(N_DRAWS, rng)
base = MODE["disposal_fee"] + MODE["fresh_water"] - MODE["treatment"]
be_pipe = break_even_miles(MODE, "pipe")
be_truck = break_even_miles(MODE, "truck")
print(f"Margin before transport at mode costs: ${base:.2f}/bbl")
print(f"Break-even straight-line distance: pipe {be_pipe:.1f} mi, truck {be_truck:.1f} mi")

miles = np.linspace(0, 40, 161)
band = {}
for mode in ["pipe", "truck"]:
    s = np.array([unit_savings(m, P, mode) for m in miles])
    band[mode] = np.percentile(s, [10, 50, 90], axis=1)
    band[mode + "_p"] = (s > 0).mean(axis=1)
cautious_mi = miles[band["pipe_p"] >= CAUTIOUS_P].max()
print(f"Pipe saves money in at least {CAUTIOUS_P:.0%} of draws out to {cautious_mi:.1f} mi")
be_pipe_median = miles[band["pipe"][1] > 0].max()
print(f"Median-cost pipe break-even: {be_pipe_median:.1f} mi")
for m in [5, 10, 20, 30]:
    i = np.searchsorted(miles, m)
    print(f"{m:>2} mi: P(savings > 0) pipe {band['pipe_p'][i]:.0%}, truck {band['truck_p'][i]:.0%}")

fig, ax = plt.subplots(figsize=(7.5, 3.8))
for mode, col, lab in [("pipe", C_BLUE, "Pipe or layflat"), ("truck", C_ORANGE, "Truck")]:
    lo, md, hi_ = band[mode]
    ax.fill_between(miles, lo, hi_, color=col, alpha=0.15, linewidth=0)
    ax.plot(miles, md, color=col, linewidth=2, label=lab)
ax.axhline(0, color="#555555", linewidth=1)
ax.axvline(cautious_mi, color="#555555", linewidth=0.8, linestyle=":")
ax.text(cautious_mi + 0.5, ax.get_ylim()[1] * 0.85, f"{CAUTIOUS_P:.0%} chance of\nsaving money", fontsize=8.5, va="top")
ax.set_xlabel("Straight-line miles from disposal hub to frac site")
ax.set_ylabel("Net savings, $ per barrel reused")
ax.set_title("Reuse savings fall with distance (median, 10th to 90th percentile)")
ax.legend(frameon=False, loc="upper right")
fig.tight_layout(); fig.savefig(IMG / "savings_vs_distance.png"); plt.close(fig)

# ---- 8. Matching supply to zones
cand = pair_table(zones.geometry.x.values, zones.geometry.y.values,
                  swd.geometry.x.values, swd.geometry.y.values, PIPE_RADIUS_MI)
cand["save_mode"] = unit_savings(cand.miles.values, MODE)
sims = unit_savings(cand.miles.values[:, None], {k: v[None, :] for k, v in P.items()})
cand["save_mean"] = sims.mean(axis=1)
cand["p_positive"] = (sims > 0).mean(axis=1)

networks = {}
for name, mask, val in [("mode", cand.save_mode > 0, "save_mode"),
                        ("cautious", cand.p_positive >= CAUTIOUS_P, "save_mean")]:
    pr = cand[mask].reset_index(drop=True)
    pr["flow_bbl_yr"] = solve_flows(pr, zones.demand_bbl_yr.values, swd.bbl_2025.values, pr[val].values)
    f = pr[pr.flow_bbl_yr > 1].copy()
    f["zone_id"] = zones.zone_id.values[f.zone_idx]
    f["swd_api"] = swd.API.values[f.swd_idx]
    f["swd_operator"] = swd.operator.values[f.swd_idx]
    f["swd_type"] = swd.well_type.values[f.swd_idx]
    f["arbuckle"] = swd.arbuckle.values[f.swd_idx]
    f["quakes_10km"] = swd.quakes_10km_2021_25.values[f.swd_idx]
    f["savings_yr"] = f.flow_bbl_yr * f[val]
    networks[name] = f
    print(f"{name:>8}: {mask.sum():,} candidate pairs, {len(f):,} used, reuse {f.flow_bbl_yr.sum()/1e6:,.0f} million bbl/yr "
          f"({f.flow_bbl_yr.sum()/zones.demand_bbl_yr.sum():.0%} of zone demand, {f.flow_bbl_yr.sum()/disposal_total:.0%} of disposal), "
          f"savings ${f.savings_yr.sum()/1e6:,.0f}M/yr")

flows = networks["cautious"]
g = flows.groupby("zone_id")
zones["reuse_bbl_yr"] = zones.zone_id.map(g.flow_bbl_yr.sum()).fillna(0)
zones["share_met"] = zones.reuse_bbl_yr / zones.demand_bbl_yr
zones["reuse_mode_bbl_yr"] = zones.zone_id.map(networks["mode"].groupby("zone_id").flow_bbl_yr.sum()).fillna(0)
zones["avg_miles"] = zones.zone_id.map(g.apply(lambda d: np.average(d.miles, weights=d.flow_bbl_yr), include_groups=False))
zones["n_swd"] = zones.zone_id.map(g.size()).fillna(0).astype(int)
zones["arbuckle_bbl_yr"] = zones.zone_id.map(flows[flows.arbuckle].groupby("zone_id").flow_bbl_yr.sum()).fillna(0)
zones["fresh_acre_ft_yr"] = zones.reuse_bbl_yr / BBL_PER_ACRE_FT

# ---- Communities near each zone
zb = zones[["zone_id", "geometry"]].copy(); zb["geometry"] = zb.buffer(25_000)
near = gpd.sjoin(pts[["PWS_Name", "Population_Served_Count", "stress_index", "bws_score", "geometry"]], zb, predicate="within")
cstats = near.groupby("zone_id").apply(lambda d: pd.Series({
    "cws_n": len(d), "cws_pop": d.Population_Served_Count.sum(),
    "stress_index": np.average(d.stress_index.fillna(0), weights=d.Population_Served_Count.clip(lower=1)),
    "pop_med_high_stress": d.loc[d.bws_score >= 2, "Population_Served_Count"].sum()}), include_groups=False)
zones = zones.merge(cstats, left_on="zone_id", right_index=True, how="left")
zq = gpd.sjoin(q_recent[["geometry"]], zb, predicate="within").groupby("zone_id").size()
zones["quakes_25km_2021_25"] = zones.zone_id.map(zq).fillna(0).astype(int)

# ---- 9. Monte Carlo viability by zone
s = unit_savings(flows.miles.values[:, None], {k: v[None, :] for k, v in P.items()})
z_annual = pd.DataFrame(s * flows.flow_bbl_yr.values[:, None]).groupby(flows.zone_id.values).sum()
zones["savings_p50_yr"] = zones.zone_id.map(z_annual.median(axis=1)).fillna(0)
zones["savings_p10_yr"] = zones.zone_id.map(z_annual.quantile(0.10, axis=1)).fillna(0)
zones["p_positive"] = zones.zone_id.map((z_annual > 0).mean(axis=1)).fillna(0)
state = z_annual.sum(axis=0)
print(f"Cautious network, statewide: median ${np.median(state)/1e6:,.0f}M/yr, "
      f"10th pct ${np.percentile(state,10)/1e6:,.0f}M, 90th pct ${np.percentile(state,90)/1e6:,.0f}M, P(>0) {np.mean(state>0):.0%}")

def state_savings(p):
    ss = unit_savings(flows.miles.values, p)
    return float((ss * flows.flow_bbl_yr.values).sum())
base_val = state_savings(MODE)
tornado = []
for k, (lo, mo, hi_) in COSTS.items():
    if k == "truck_per_mile":
        continue
    tornado.append((k, state_savings({**MODE, k: lo}), state_savings({**MODE, k: hi_})))
tornado = pd.DataFrame(tornado, columns=["input", "at_low", "at_high"])
tornado["swing"] = (tornado.at_high - tornado.at_low).abs()
tornado = tornado.sort_values("swing")
print(tornado.assign(at_low=lambda d: (d.at_low/1e6).round(1), at_high=lambda d: (d.at_high/1e6).round(1),
                     swing=lambda d: (d.swing/1e6).round(1)))

labels = {"disposal_fee": "Disposal fee avoided ($0.50-1.50)", "fresh_water": "Fresh water avoided ($0.25-0.50)",
          "treatment": "Treatment cost ($0.29-1.50)", "pipe_per_mile": "Pipe cost per mile ($0.015-0.03)"}
fig, ax = plt.subplots(figsize=(7.5, 3.0))
for i, r in enumerate(tornado.itertuples()):
    lo, hi_ = sorted([r.at_low, r.at_high])
    ax.barh(i, (hi_ - lo) / 1e6, left=lo / 1e6, color=C_BLUE, height=0.55)
ax.axvline(base_val / 1e6, color="#555555", linewidth=1)
ax.axvline(0, color="#191919", linewidth=0.8, linestyle=":")
ax.set_yticks(range(len(tornado))); ax.set_yticklabels([labels[k] for k in tornado.input])
ax.set_xlabel("Cautious network savings, $ million per year")
ax.set_title("Which cost input moves the answer most"); ax.margins(x=0.06)
ax.grid(axis="y", visible=False)
fig.tight_layout(); fig.savefig(IMG / "sensitivity_tornado.png"); plt.close(fig)

# ---- 10. Rank the zones
zones["score"] = (0.50 * scale01(zones.savings_p50_yr) + 0.25 * zones.stress_index.fillna(0)
                  + 0.25 * scale01(zones.arbuckle_bbl_yr)).round(3)
rank = zones.sort_values("score", ascending=False).reset_index(drop=True)
rank.index += 1
cols = ["zone_id", "county", "wells", "demand_bbl_yr", "reuse_bbl_yr", "share_met", "reuse_mode_bbl_yr", "avg_miles",
        "n_swd", "savings_p50_yr", "savings_p10_yr", "p_positive", "stress_index", "cws_pop", "pop_med_high_stress",
        "arbuckle_bbl_yr", "quakes_25km_2021_25", "fresh_acre_ft_yr", "top_operator", "score"]
rank[cols].to_csv(OUT / "opportunity_zones.csv", index_label="rank")
top_pairs = (flows.merge(zones[["zone_id", "county"]], on="zone_id")
             .sort_values("savings_yr", ascending=False)
             [["zone_id", "county", "swd_api", "swd_operator", "swd_type", "miles", "flow_bbl_yr", "save_mean",
               "p_positive", "savings_yr", "arbuckle", "quakes_10km"]])
top_pairs.to_csv(OUT / "supply_demand_pairs.csv", index=False)
fig, ax = plt.subplots(figsize=(7.5, 4.2))
top = rank.head(10).iloc[::-1]
y = np.arange(len(top))
ax.barh(y, top.savings_p50_yr / 1e6, color=C_BLUE, height=0.6, label="Median savings")
ax.scatter(top.savings_p10_yr / 1e6, y, color="#191919", s=18, zorder=3, label="Bad-cost case (10th pct)")
ax.axvline(0, color="#555555", linewidth=0.8)
ax.set_yticks(y); ax.set_yticklabels([f"{r.zone_id} {r.county} ({r.wells} wells)" for r in top.itertuples()])
ax.set_xlabel("Annual savings from reuse, $ million (cautious network)")
ax.set_title("Top 10 zones by opportunity score")
ax.legend(frameon=False, loc="lower right"); ax.grid(axis="y", visible=False)
fig.tight_layout(); fig.savefig(IMG / "zone_ranking.png"); plt.close(fig)

# ---- Map: supply, demand zones and water stress
ok = counties.to_crs(CRS_M)
ok["geometry"] = ok.geometry.make_valid().buffer(0)
aq_m = aq.to_crs(CRS_M); aq_m["geometry"] = aq_m.geometry.make_valid().buffer(0)
aq_ok = gpd.clip(aq_m, ok.geometry.union_all())
fig, ax = plt.subplots(figsize=(10, 5.6))
stress_cmap = plt.matplotlib.colors.ListedColormap(["#f3f3f3", "#dbe9f7", "#a9cbee", "#5d9be0", "#1f5fae"])
aq_ok.assign(c=aq_ok.bws_score.clip(lower=0)).plot(column="c", ax=ax, cmap=stress_cmap, vmin=0, vmax=5,
                                                     linewidth=0, legend=True,
                                                     legend_kwds={"label": "Aqueduct baseline water stress score", "shrink": 0.6})
ok.boundary.plot(ax=ax, color="white", linewidth=0.5)
swd.plot(ax=ax, markersize=(swd.bpd / 150).clip(1, 90), color=C_ORANGE, alpha=0.55, linewidth=0)
h[h.zone < 0].plot(ax=ax, markersize=2, color="#555555", alpha=0.5)
h[h.zone >= 0].plot(ax=ax, markersize=4, color="#191919")
offsets = [(55, 30), (55, 10), (-75, 25), (-75, -5), (55, -15), (-75, -35)]
for (dx, dy), r in zip(offsets, rank.head(6).itertuples()):
    ax.annotate(f"#{r.Index} {r.zone_id}", (r.x, r.y), xytext=(dx, dy), textcoords="offset points", fontsize=9,
                weight="bold", arrowprops=dict(arrowstyle="-", color="#191919", lw=0.7),
                bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="#bbbbbb", lw=0.5))
ax.set_axis_off()
ax.set_title("Where disposal supply (orange, sized by 2025 volume) meets frac demand (black)\nTop 6 zones labeled; shading is Aqueduct 4.0 baseline water stress", loc="left")
fig.tight_layout(); fig.savefig(IMG / "opportunity_map.png"); plt.close(fig)

# ---- 11. High-potential source wells
hp = wells[wells.category == "1 High-potential production"].dropna(subset=["SH_LAT"])
hp = gpd.GeoDataFrame(hp, geometry=gpd.points_from_xy(hp.SH_LON, hp.SH_LAT), crs=4326).to_crs(CRS_M)
if len(hp):
    hz = np.c_[h.geometry.x, h.geometry.y]
    d_hp = np.array([np.min(np.hypot(hz[:, 0] - p.x, hz[:, 1] - p.y)) for p in hp.geometry]) / MI
    d_swd = np.array([np.min(np.hypot(swd.geometry.x - p.x, swd.geometry.y - p.y)) for p in hp.geometry]) / MI
    hp["miles_to_frac"] = d_hp; hp["miles_to_swd"] = d_swd
    print(hp.groupby("WELLTYPE").agg(wells=("API", "count"), med_mi_frac=("miles_to_frac", "median"),
                                     med_mi_swd=("miles_to_swd", "median")).round(1))
    print(f"High-potential wells within {be_pipe:.0f} mi of a 2023-2025 horizontal well: {(d_hp <= be_pipe).mean():.0%}")

# ---- 12. Summary
r1 = rank.iloc[0]
lines = [
    f"Active wells classified: {len(wells):,}",
    f"Disposal wells with 2025 volume: {len(swd):,}; disposed {disposal_total/1e6:,.0f} million bbl; Arbuckle share {arb_share:.0%}",
    f"Horizontal completions 2023-2025: {len(h):,}; median frac fluid {h.loc[h.frac_reported,'frac_bbl'].median():,.0f} bbl; demand {demand_yr/1e6:,.0f} million bbl/yr",
    f"Demand zones: {len(zones)}; clustered share of demand {zones.demand_bbl_yr.sum()/demand_yr:.0%}",
    f"Mode network reuse: {networks['mode'].flow_bbl_yr.sum()/1e6:,.0f} million bbl/yr, savings ${networks['mode'].savings_yr.sum()/1e6:,.0f}M/yr at mode costs",
    f"Cautious network reuse: {flows.flow_bbl_yr.sum()/1e6:,.0f} million bbl/yr ({flows.flow_bbl_yr.sum()/zones.demand_bbl_yr.sum():.0%} of zone demand, {flows.flow_bbl_yr.sum()/disposal_total:.0%} of disposal); pairs within {cautious_mi:.1f} mi",
    f"Fresh water avoided: {flows.flow_bbl_yr.sum()/BBL_PER_ACRE_FT:,.0f} acre-feet/yr",
    f"Break-even distance at mode costs: pipe {be_pipe:.1f} mi, truck {be_truck:.1f} mi",
    f"Cautious network savings: median ${np.median(state)/1e6:,.0f}M/yr (10th-90th pct ${np.percentile(state,10)/1e6:,.0f}M to ${np.percentile(state,90)/1e6:,.0f}M); P(>0) {np.mean(state>0):.0%}",
    f"Top zone: {r1.zone_id} ({r1.county}), {r1.wells} wells, reuse {r1.reuse_bbl_yr/1e6:.1f} million bbl/yr, median savings ${r1.savings_p50_yr/1e6:.1f}M/yr",
    f"People served by systems in medium-high or worse baseline stress: {pop[hi_stress].sum():,.0f} of {pop.sum():,.0f}",
]
(OUT / "summary.txt").write_text("\n".join(lines) + "\n")
print("\n".join(lines))
# ---- Machine-readable results for the report and tests
hp_summary = {}
if len(hp):
    cbm_mi = hp.loc[hp.WELLTYPE.ne("2RSI"), "miles_to_frac"]
    hp_summary = {"wells": int(len(hp)), "cbm_wells": int(len(cbm_mi)),
                  "cbm_median_miles_to_frac": round(float(cbm_mi.median()), 1),
                  "share_within_pipe_break_even": round(float((d_hp <= be_pipe).mean()), 3)}
results = {
    "active_wells": int(len(wells)),
    "categories": cat_table.wells.to_dict(),
    "cbm_wells": int(is_cbm.sum()),
    "disposal_wells": int(len(swd)),
    "disposal_bbl_2025": float(disposal_total),
    "arbuckle_share": round(float(arb_share), 4),
    "horizontal_completions": int(len(h)),
    "frac_parsed_share": round(float(h.frac_reported.mean()), 3),
    "median_frac_bbl": float(h.loc[h.frac_reported, "frac_bbl"].median()),
    "frac_demand_bbl_yr": float(demand_yr),
    "hubs": int(len(zones)),
    "clustered_demand_share": round(float(zones.demand_bbl_yr.sum() / demand_yr), 3),
    "margin_before_transport": round(float(base), 3),
    "break_even_pipe_mi": round(float(be_pipe), 1),
    "break_even_pipe_median_mi": round(float(be_pipe_median), 1),
    "break_even_truck_mi": round(float(be_truck), 1),
    "cautious_max_mi": round(float(cautious_mi), 1),
    "p_save_10mi": {m: round(float(band[m + "_p"][np.searchsorted(miles, 10)]), 3) for m in ["pipe", "truck"]},
    "mode_network": {"reuse_bbl_yr": float(networks["mode"].flow_bbl_yr.sum()),
                     "savings_yr": float(networks["mode"].savings_yr.sum())},
    "cautious_network": {"pairs": int(len(flows)), "reuse_bbl_yr": float(flows.flow_bbl_yr.sum()),
                         "avg_miles": round(float(np.average(flows.miles, weights=flows.flow_bbl_yr)), 2),
                         "share_of_hub_demand": round(float(flows.flow_bbl_yr.sum() / zones.demand_bbl_yr.sum()), 3),
                         "commercial_bbl_yr": float(flows.loc[flows.swd_type == "2DCm", "flow_bbl_yr"].sum()),
                         "arbuckle_bbl_yr": float(flows.loc[flows.arbuckle, "flow_bbl_yr"].sum()),
                         "fresh_acre_ft_yr": float(flows.flow_bbl_yr.sum() / BBL_PER_ACRE_FT),
                         "savings_p10": float(np.percentile(state, 10)), "savings_p50": float(np.median(state)),
                         "savings_p90": float(np.percentile(state, 90)), "p_positive": round(float(np.mean(state > 0)), 3)},
    "top_operator": {"name": flows.groupby("swd_operator").flow_bbl_yr.sum().idxmax(),
                     "bbl_yr": float(flows.groupby("swd_operator").flow_bbl_yr.sum().max())},
    "tornado": tornado.set_index("input")[["at_low", "at_high"]].round(0).to_dict("index"),
    "quakes_by_year": {int(k): int(v) for k, v in per_year.items()},
    "cws_pop": float(pop.sum()), "cws_pop_med_high_stress": float(pop[hi_stress].sum()),
    "high_potential": hp_summary,
}
(OUT / "results.json").write_text(json.dumps(results, indent=2))
print("wrote outputs/results.json")
