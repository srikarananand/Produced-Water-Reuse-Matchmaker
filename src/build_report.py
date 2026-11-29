"""Render docs/index.html (static report with a cost calculator) from outputs/ and images/."""
import base64
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
r = json.loads((ROOT / "outputs/results.json").read_text())
z = pd.read_csv(ROOT / "outputs/opportunity_zones.csv")
c = r["cautious_network"]
pct = lambda x: f"{x:.0%}"
m = lambda x: f"{x / 1e6:,.0f}"
usd = lambda x: ("-" if x < 0 else "") + f"${abs(x) / 1e6:,.0f}M"

rows = ["<tr><th>Rank</th><th class='l'>Hub</th><th class='l'>County</th><th>Wells</th><th>Reuse M bbl/yr</th>"
        "<th>Avg miles</th><th>Median savings $M/yr</th><th>Chance of saving</th><th>Arbuckle M bbl/yr</th>"
        "<th>Stress index</th><th>Score</th></tr>"]
for t in z.itertuples():
    rows.append(f"<tr><td>{t.rank}</td><td class='l'>{t.zone_id}</td><td class='l'>{t.county}</td><td>{t.wells}</td>"
                f"<td>{t.reuse_bbl_yr / 1e6:.1f}</td><td>{t.avg_miles:.1f}</td><td>{t.savings_p50_yr / 1e6:.1f}</td>"
                f"<td data-v='{t.p_positive}'>{t.p_positive:.0%}</td><td>{t.arbuckle_bbl_yr / 1e6:.1f}</td>"
                f"<td>{t.stress_index:.2f}</td><td>{t.score:.2f}</td></tr>")

tor = r["tornado"]
fill = {
    "disposal_m": m(r["disposal_bbl_2025"]), "arb_pct": pct(r["arbuckle_share"]),
    "median_frac_k": f"{r['median_frac_bbl'] / 1e3:,.0f}", "be_truck": r["break_even_truck_mi"],
    "be_pipe": f"{r['break_even_pipe_mi']:.0f}", "be_pipe_med": f"{r['break_even_pipe_median_mi']:.0f}",
    "hubs": r["hubs"], "cautious_share": pct(c["share_of_hub_demand"]), "cautious_m": m(c["reuse_bbl_yr"]),
    "p50_m": m(c["savings_p50"]), "p10_m": usd(c["savings_p10"]), "p90_m": usd(c["savings_p90"]),
    "p_pos": pct(c["p_positive"]), "n_draws": "5,000",
    "p10_pipe": pct(r["p_save_10mi"]["pipe"]), "p10_truck": pct(r["p_save_10mi"]["truck"]),
    "commercial_m": m(c["commercial_bbl_yr"]), "t_lo": usd(tor["treatment"]["at_low"]),
    "t_hi": usd(tor["treatment"]["at_high"]),
    "pipe_swing": m(abs(tor["pipe_per_mile"]["at_high"] - tor["pipe_per_mile"]["at_low"])),
    "arb_reuse_m": f"{c['arbuckle_bbl_yr'] / 1e6:.1f}", "swd_n": f"{r['disposal_wells']:,}",
    "h_n": f"{r['horizontal_completions']:,}", "demand_m": m(r["frac_demand_bbl_yr"]),
    "demand_share": pct(r["frac_demand_bbl_yr"] / r["disposal_bbl_2025"]), "parsed": pct(r["frac_parsed_share"]),
    "margin": f"{r['margin_before_transport']:.2f}", "q2015": f"{r['quakes_by_year']['2015']:,}",
    "q2025": r["quakes_by_year"]["2025"], "hp_mi": f"{r['high_potential'].get('cbm_median_miles_to_frac', 0):.0f}",
    "pop_hi_m": f"{r['cws_pop_med_high_stress'] / 1e6:.2f}", "pop_m": f"{r['cws_pop'] / 1e6:.2f}",
    "pop_hi_share": pct(r["cws_pop_med_high_stress"] / r["cws_pop"]), "acre_ft": f"{c['fresh_acre_ft_yr']:,.0f}",
    "zone_table": "\n".join(rows), "cbm_n": r["high_potential"].get("cbm_wells", 0),
}
for img in ["opportunity_map", "savings_vs_distance", "sensitivity_tornado", "zone_ranking", "earthquakes_by_year"]:
    fill["img_" + img] = base64.b64encode((ROOT / "images" / f"{img}.png").read_bytes()).decode()

html = (ROOT / "src/report_template.html").read_text()
for k, val in fill.items():
    html = html.replace("{{" + k + "}}", str(val))
assert "{{" not in html, "unfilled placeholder"
(ROOT / "docs").mkdir(exist_ok=True)
(ROOT / "docs/index.html").write_text(html)
print("wrote docs/index.html", len(html))
