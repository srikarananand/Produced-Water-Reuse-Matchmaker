"""Build the compact input files in data/ from the raw public downloads.

Raw sources (all public, official). Save them in RAW_DIR with the pw_ names used below:
  OCC RBDMS wells        https://oklahoma.gov/content/dam/ok/en/occ/documents/og/ogdatafiles/rbdms-wells.csv
  OCC UIC volumes 2025   https://oklahoma.gov/content/dam/ok/en/occ/documents/og/ogdatafiles/2025-uic-injection-volumes.xlsx
  OCC completions        https://oklahoma.gov/content/dam/ok/en/occ/documents/og/ogdatafiles/completions-wells-formations-base.xlsx
  EPA CWS boundaries     https://services.arcgis.com/cJ9YHowT8TU7DUyn/arcgis/rest/services/Water_System_Boundaries/FeatureServer/0
  WRI Aqueduct 4.0       https://services.arcgis.com/P3ePLMYs2RVChkJx/arcgis/rest/services/aqueduct_water_risk/FeatureServer
  US Drought Monitor     https://usdmdataservices.unl.edu/api/CountyStatistics/GetDroughtSeverityStatisticsByAreaPercent
  USGS earthquakes       https://earthquake.usgs.gov/fdsnws/event/1/query
  Census counties        https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/1

Usage: python src/prep_data.py RAW_DIR data
"""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model import COAL, frac_bbl  # noqa: E402

RAW, OUT = Path(sys.argv[1]), Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)

# 1. Active wells (status AC), slim columns
w = pd.read_csv(RAW / "pw_occ_active_wells.csv", dtype={"API": str})
w = w[(w.SH_LAT.between(33.5, 37.1)) & (w.SH_LON.between(-103.1, -94.4))]
w.to_csv(OUT / "occ_active_wells.csv", index=False)
print("wells", len(w))

# 2. 2025 UIC injection volumes, one row per well
v = pd.read_excel(RAW / "pw_occ_uic_volumes_2025.xlsx").drop_duplicates()
months = [c for c in v.columns if c.endswith(" Vol")]
v[months] = v[months].apply(pd.to_numeric, errors="coerce").fillna(0)
v["bbl_2025"] = v[months].sum(axis=1)
v["API"] = v.API.astype("Int64").astype(str)
agg = (v.groupby("API")
         .agg(operator=("OperatorName", "last"), well_type=("WellType", "last"),
              lat=("LAT", "first"), lon=("LON", "first"), county=("County", "first"),
              formation=("PermitFormationName", "first"), fluid=("FluidType", "first"),
              inj_top_ft=("InjTopDepth", "first"), bbl_2025=("bbl_2025", "sum"))
         .reset_index())
agg.to_csv(OUT / "occ_uic_volumes_2025.csv", index=False)
print("uic wells", len(agg))

# 3. Completions: coal-bed (CBM) formations and 2023-2025 horizontal completions with frac fluid
# The completions workbook is about 75 MB and slow to read, so cache it as parquet after the first run
cache = RAW / "completions.parquet"
if cache.exists():
    c = pd.read_parquet(cache)
else:
    c = pd.read_excel(RAW / "pw_occ_completions.xlsx")
    c.astype({col: str for col in c.columns[c.dtypes == object]}).to_parquet(cache)
c["completion_date"] = pd.to_datetime(c.Well_Completion, errors="coerce")
coal = c.Formation_Name.str.contains(COAL, na=False)
recent_h = c.completion_date.dt.year.between(2023, 2025) & (c.Drill_Type == "HORIZONTAL HOLE")
c = c[coal | recent_h].copy()

c["frac_fluid_bbl"] = c.Frac_Completion.map(frac_bbl)
keep = ["API_Number", "Operator_Name", "Well_Type", "Surf_Lat_Y", "Surf_Long_X", "County",
        "Drill_Type", "Formation_Name", "completion_date", "Length", "frac_fluid_bbl",
        "Oil_BBL_Per_Day", "Gas_MCF_Per_Day", "Water_BBL_Per_Day"]
c = (c[keep].sort_values("frac_fluid_bbl", ascending=False)
       .groupby(["API_Number", "Formation_Name"], as_index=False).first())
c.to_csv(OUT / "occ_completions_subset.csv", index=False)
print("completions rows", len(c), "with frac volume", c.frac_fluid_bbl.notna().sum())

# 4. Aqueduct future scenarios: flatten esri json to csv
fj = json.load(open(RAW / "pw_aqueduct40_future_ok.json"))
pd.DataFrame([f["attributes"] for f in fj["features"]]).to_csv(OUT / "aqueduct40_future_ok.csv", index=False)

# 5. Copy the small geographic and time-series files as they are
for src, dst in [("pw_epa_cws_boundaries_ok.geojson", "epa_cws_boundaries_ok.geojson"),
                 ("pw_aqueduct40_baseline_ok.geojson", "aqueduct40_baseline_ok.geojson"),
                 ("pw_census_counties_ok.geojson", "census_counties_ok.geojson"),
                 ("pw_usdm_county_ok_2021_2025.csv", "usdm_county_ok_2021_2025.csv"),
                 ("pw_usgs_earthquakes_ok_2011_2025.csv", "usgs_earthquakes_ok_2011_2025.csv")]:
    (OUT / dst).write_bytes((RAW / src).read_bytes())
print("done")
