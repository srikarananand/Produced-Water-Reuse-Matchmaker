import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import model as m


def test_snapshot_checksums():
    for name, digest in [("occ_uic_volumes_2025.csv", "6397663706788c12f10fa868b024049106453b829ee097d270845ec482d47b45"), ("occ_completions_subset.csv", "aa64e43bc13c88ede629b3e0353a28b20fdd6ed8c6d061cd2b6406ffe3a0d502")]:
        assert hashlib.sha256((ROOT / "data" / name).read_bytes()).hexdigest() == digest


def test_frac_parser_barrels_and_gallons():
    assert m.frac_bbl("FRAC W/ 573,837 BBLS WATER, 9,000,000 LBS SAND") == 573837
    assert abs(m.frac_bbl("25,792,326 GALS FLUID") - 25792326 / 42) < 1e-6
    assert m.frac_bbl("ACIDIZED 500 GALS 15% HCL") is None      # too small to be a frac job
    assert m.frac_bbl(None) is None


def test_category_mapping_and_cbm_flag():
    types = pd.Series(["2DCm", "OIL", "GAS", "WSW", "GSW", "OBS", "XYZ"])
    api = pd.Series(["1", "2", "3", "4", "5", "6", "7"])
    cat = m.classify(types, api, coal_apis={"3"})
    assert list(cat) == ["3 Injection / disposal", "2 Standard production", "1 High-potential production",
                         "6 Water source", "5 Gas storage", "4 Observation / monitoring", "Excluded"]


def test_unit_savings_arithmetic():
    p = m.MODE
    base = p["disposal_fee"] + p["fresh_water"] - p["treatment"]
    assert abs(m.unit_savings(0, p) - base) < 1e-12
    assert abs(m.unit_savings(10, p) - (base - 10 * m.ROAD_FACTOR * p["pipe_per_mile"])) < 1e-12
    assert abs(m.unit_savings(10, p, "truck") - (base - m.TRUCK_FIXED - 10 * m.ROAD_FACTOR * p["truck_per_mile"])) < 1e-12
    assert abs(m.unit_savings(m.break_even_miles(p), p)) < 1e-9


def test_truck_breaks_even_before_pipe():
    assert m.break_even_miles(m.MODE, "truck") < m.break_even_miles(m.MODE, "pipe")


def test_lp_respects_supply_and_demand_caps():
    pairs = pd.DataFrame({"zone_idx": [0, 0, 1, 1], "swd_idx": [0, 1, 0, 1], "miles": [1, 5, 2, 3]})
    demand, supply = np.array([100.0, 80.0]), np.array([120.0, 30.0])
    x = m.solve_flows(pairs, demand, supply, value=[0.5, 0.4, 0.45, 0.42])
    assert np.all(x >= -1e-9)
    assert pairs.assign(x=x).groupby("zone_idx").x.sum().le(demand + 1e-6).all()
    assert pairs.assign(x=x).groupby("swd_idx").x.sum().le(supply + 1e-6).all()
    assert abs(x.sum() - 150) < 1e-6      # all supply is used because every pair saves money


def test_results_are_consistent():
    r = json.loads((ROOT / "outputs/results.json").read_text())
    c = r["cautious_network"]
    assert c["reuse_bbl_yr"] <= r["frac_demand_bbl_yr"] * r["clustered_demand_share"] + 1
    assert c["reuse_bbl_yr"] <= r["disposal_bbl_2025"]
    assert c["savings_p10"] <= c["savings_p50"] <= c["savings_p90"]
    assert r["break_even_truck_mi"] < r["break_even_pipe_mi"]
    assert sum(r["categories"].values()) == r["active_wells"]
