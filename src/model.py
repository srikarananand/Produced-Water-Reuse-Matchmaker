"""Core rules and calculations, kept separate so they can be tested on their own."""
import re

import numpy as np
import pandas as pd
from scipy.optimize import linprog
from sklearn.cluster import KMeans

MI = 1609.344            # meters per mile
SEED = 42

# Cost assumptions in $ per barrel (low, mode, high). Sources are in docs/METHODOLOGY.md.
COSTS = {
    "disposal_fee":   (0.50, 0.80, 1.50),   # SWD injection fee avoided by reuse
    "fresh_water":    (0.25, 0.40, 0.50),   # fresh water purchase avoided by reuse
    "treatment":      (0.29, 0.57, 1.50),   # clean-brine treatment for frac reuse
    "pipe_per_mile":  (0.015, 0.02, 0.03),  # pipe or layflat, $/bbl per mile
    "truck_per_mile": (0.03, 0.04, 0.05),   # trucking, $/bbl per mile
}
MODE = {k: v[1] for k, v in COSTS.items()}
TRUCK_FIXED = 0.50       # load, unload and wait time per trucked barrel
ROAD_FACTOR = 1.3        # route miles per straight-line mile
BBL_PER_ACRE_FT = 7758.4

# OCC well type code -> the six categories in the Hamm Institute dataset report
CATEGORY = {
    "2RSI": "1 High-potential production",
    "OIL": "2 Standard production", "Oil": "2 Standard production", "GAS": "2 Standard production",
    "OG": "2 Standard production",
    "2DNC": "3 Injection / disposal", "2DCm": "3 Injection / disposal", "2D": "3 Injection / disposal",
    "SWD": "3 Injection / disposal", "2RIn": "3 Injection / disposal", "2RIN": "3 Injection / disposal",
    "2R": "3 Injection / disposal", "INJ": "3 Injection / disposal", "WIW": "3 Injection / disposal",
    "IEPA": "3 Injection / disposal", "2EPA": "3 Injection / disposal",
    "OBS": "4 Observation / monitoring", "SW": "4 Observation / monitoring",
    "GSW": "5 Gas storage", "LPSW": "5 Gas storage",
    "WSW": "6 Water source",
}
COAL = r"COAL|HARTSHORNE"


def classify(welltype, api, coal_apis):
    """Map OCC type codes to report categories. Production wells completed in a coal formation are coal-bed methane."""
    cat = welltype.str.strip().map(CATEGORY).fillna("Excluded")
    cbm = api.isin(coal_apis) & cat.eq("2 Standard production")
    return cat.mask(cbm, "1 High-potential production")


_NUM = r"(\d{1,3}(?:,\d{3})+|\d{4,})"
_FRAC = re.compile(_NUM + r"\s*(?:TOTAL\s+)?(?:[A-Z]+\s+){0,2}?(BBLS?|BARRELS|GALS?|GALLONS)\b")


def frac_bbl(text):
    """Largest fluid volume in the free-text frac treatment field, in barrels. None if nothing plausible."""
    if not isinstance(text, str):
        return None
    vals = []
    for m in _FRAC.finditer(text.upper()):
        x = float(m.group(1).replace(",", ""))
        vals.append(x / 42 if m.group(2).startswith("GAL") else x)
    vals = [x for x in vals if 10_000 <= x <= 3_000_000]
    return max(vals) if vals else None


def unit_savings(miles, p, mode="pipe"):
    """Net $ saved per barrel reused instead of disposed, for a straight-line distance in miles."""
    route = np.asarray(miles) * ROAD_FACTOR
    move = route * p["pipe_per_mile"] if mode == "pipe" else TRUCK_FIXED + route * p["truck_per_mile"]
    return p["disposal_fee"] + p["fresh_water"] - p["treatment"] - move


def break_even_miles(p, mode="pipe"):
    base = p["disposal_fee"] + p["fresh_water"] - p["treatment"]
    if mode == "pipe":
        return base / (ROAD_FACTOR * p["pipe_per_mile"])
    return max(0.0, (base - TRUCK_FIXED) / (ROAD_FACTOR * p["truck_per_mile"]))


def draw_costs(n, rng):
    return {k: rng.triangular(lo, mo, hi, n) for k, (lo, mo, hi) in COSTS.items()}


def split_hubs(xy, labels, hub_radius_km, seed=SEED):
    """Split DBSCAN clusters whose 90th percentile radius is wider than one hub can serve."""
    labels, nxt = labels.copy(), labels.max() + 1
    for z in np.unique(labels[labels >= 0]):
        m = labels == z
        pts = xy[m]
        r90 = np.percentile(np.hypot(*(pts - pts.mean(axis=0)).T), 90) / 1000
        if r90 > hub_radius_km:
            k = int(np.ceil((r90 / hub_radius_km) ** 2))
            sub = KMeans(n_clusters=k, n_init=10, random_state=seed).fit_predict(pts)
            labels[np.where(m)[0]] = np.where(sub == 0, z, nxt + sub - 1)
            nxt += k - 1
    return labels


def pair_table(zx, zy, sx, sy, radius_mi):
    """Every hub and disposal well pair within radius_mi (coordinates in meters)."""
    d = np.hypot(zx[:, None] - sx[None, :], zy[:, None] - sy[None, :]) / MI
    zi, si = np.nonzero(d <= radius_mi)
    return pd.DataFrame({"zone_idx": zi, "swd_idx": si, "miles": d[zi, si]})


def solve_flows(pairs, demand, supply, value):
    """Transportation LP: maximize total savings, capped by each hub's demand and each well's volume."""
    n = len(pairs)
    A, b = [], []
    for col, cap in [("zone_idx", demand), ("swd_idx", supply)]:
        idx = pairs[col].values
        for k in np.unique(idx):
            row = np.zeros(n)
            row[idx == k] = 1
            A.append(row)
            b.append(cap[k])
    res = linprog(-np.asarray(value), A_ub=np.array(A), b_ub=np.array(b), bounds=(0, None), method="highs")
    return res.x


def scale01(x):
    x = x.clip(lower=0)
    return x / x.max() if x.max() > 0 else x
