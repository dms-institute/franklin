"""Wren-4 civilian camera aircraft: provisional battery trade study.

Run against the immutable PhysIDE v0.1 reports; never overwrite them.
No CAD, motor bench, or physical validation is claimed.
"""
import argparse
import hashlib
import json
from pathlib import Path

# Manufacturer/retailer declarations retrieved 2026-12-13.
# Use 3.6 V/cell for a comparable conservative nameplate estimate.
# Current ratings are upper screening bounds, not pack qualification.
PACKS = [
    dict(id="flywoo_p30b_3000", ah=3.0, mass_g=196.5, price_usd=39.99,
         plug="XT30", current_a=35, current_basis="vendor peak, not continuous",
         dimensions_mm=[67,38,38], source="https://flywoo.net/products/flywoo-explorer-molicell-p30b-18650-4s1p-3000mah-lionpack-battery"),
    dict(id="zohd_3500", ah=3.5, mass_g=210, price_usd=None, plug="XT60",
         current_a=10, current_basis="vendor continuous", dimensions_mm=[72,38,38],
         source="https://www.getfpv.com/planes/power-packages/zohd-lionpack-18650-4s1p-3500mah-14-8v-li-ion-battery.html"),
    dict(id="auline_a45_4000", ah=4.0, mass_g=274, price_usd=None, plug="XT30",
         current_a=45, current_basis="vendor family designation; pack continuous unverified",
         dimensions_mm=[75,42,42], source="https://fpvracing.ch/en/4s/3876-auline-4000mah-4s-a45-xt30.html"),
    dict(id="auline_s70_4500", ah=4.5, mass_g=286, price_usd=58.0, plug="XT30",
         current_a=70, current_basis="vendor pack claim; connector limits separately",
         dimensions_mm=[75,42,42], source="https://www.au-line.com/products/21700-s70-4500mah-4s1p-14-8v-70a-xt60"),
    dict(id="flywoo_bak_p45d_4500", ah=4.5, mass_g=294, price_usd=39.99,
         plug="XT60", current_a=60, current_basis="vendor discharge claim; duration unspecified",
         dimensions_mm=None, source="https://flywoo.net/products/flywoo-explorer-molicell-p45b-21700-4s1p-4500mah-lionpack-battery"),
    dict(id="cnhl_bak_50d_5000", ah=5.0, mass_g=292.5, price_usd=69.99,
         plug="XT60", current_a=25, current_basis="cell-level limit without temperature cutoff; pack unverified",
         dimensions_mm=[73.5,43,43], source="https://chinahobbyline.com/collections/rc-boat-battery/products/cnhl-5000mah-14-4v-4s-21700-li-ion-battery-xt60"),
    dict(id="zohd_5000", ah=5.0, mass_g=305, price_usd=None, plug="XT60",
         current_a=10, current_basis="vendor continuous", dimensions_mm=[75,43,43],
         source="https://www.getfpv.com/zohd-lionpack-max-21700-4s1p-5000mah-14-8v-li-ion-battery.html"),
    dict(id="lumenier_nav_5000", ah=5.0, mass_g=340, price_usd=79.99, plug="XT60",
         current_a=20, current_basis="cell-level without temperature cutoff", dimensions_mm=[85,45,45],
         source="https://www.lumenier.com/products/lumenier-nav-5000mah-4s-21700-lithium-ion-battery-xt60"),
    dict(id="flywoo_p30b_6000", ah=6.0, mass_g=392.5, price_usd=69.99, plug="XT60",
         current_a=35, current_basis="vendor discharge claim; duration unspecified",
         dimensions_mm=None, source="https://flywoo.net/products/flywoo-explorer-molicell-p30b-18650-4s2p-6000mah-lionpack-battery"),
]
TARGET_S = 1200
DESIGN_TARGET_S = 1500

def screen(flight, cost):
    sizing = flight["input_sizing"]
    mass = sizing["mass"]
    base = mass["takeoff_mass_kg"] * 1000
    dry = base - mass["battery_kg"] * 1000
    p = flight["static_trim"]["hover"]["propulsion_electrical_power_w"]
    avionics = flight["propulsion_model"]["avionics_power_assumption_w"]
    peak_g = 4 * flight["propulsion_model"]["published_peak_thrust_gf"]
    min_twr = flight["requirement"]["minimum_thrust_to_weight"]
    nonpack_cost = cost["total_parts_usd"] - next(x["ext_usd"] for x in cost["items"] if x["line"] == 9)
    reserve = 0.2
    derate = 0.9
    rows = []
    for pack in PACKS:
        # Allowance for heavier replacement connector/retention, NOT a CAD measurement.
        change_g, change_usd = (0, 0) if pack["id"] == PACKS[0]["id"] else (5, 3)
        m = dry + pack["mass_g"] + change_g
        prop_w = p * (m / base) ** 1.5
        hover_w = prop_w + avionics
        usable_wh = pack["ah"] * 14.4 * (1-reserve) * derate
        seconds = 3600 * usable_wh / hover_w
        adverse_s = 3600 * pack["ah"] * 14.4 * (1-reserve) * 0.8 / (1.2 * hover_w)
        twr = peak_g / m
        current_2x = (prop_w * 2 ** 1.5 + avionics) / 13.2
        pack_limit = min(pack["current_a"], 30 if pack["plug"] == "XT30" else 60)
        cost_usd = None if pack["price_usd"] is None else round(nonpack_cost + pack["price_usd"] + change_usd, 2)
        rows.append({**pack, "installation_allowance_g": change_g, "installation_allowance_usd": change_usd,
            "takeoff_mass_g": round(m, 3), "hover_w": round(hover_w, 3),
            "usable_wh": round(usable_wh, 3), "endurance_s": round(seconds, 2),
            "adverse_endurance_s": round(adverse_s, 2), "peak_thrust_to_weight": round(twr, 4),
            "minimum_thrust_to_weight": min_twr, "estimated_2x_current_at_13_2v_a": round(current_2x, 3),
            "modeled_1200s": seconds >= TARGET_S, "modeled_1500s": seconds >= DESIGN_TARGET_S,
            "adverse_1200s": adverse_s >= TARGET_S, "thrust_screen": twr >= min_twr,
            "current_upper_bound_screen": current_2x <= pack_limit,
            "historical_other_parts_plus_pack_usd": cost_usd,
            "budget_screen": None if cost_usd is None else cost_usd <= 200,
            "fit_status": "historical CAD envelope only" if pack["id"] == PACKS[0]["id"] else "unverified",
            "pack_current_qualification": "unverified",
            "physical_validation": False})
    return {"schema":"franklin.wren4.endurance_trade.v1", "physical_validation":False,
            "actual_flight_requirement_s":TARGET_S, "modeled_design_target_s":[1500,1800],
            "baseline_takeoff_mass_g":base,"dry_mass_g":dry,"reserve_fraction":reserve,
            "energy_derate":derate,"nameplate_voltage_v":14.4,"adverse_energy_derate":0.8,
            "adverse_power_multiplier":1.2, "baseline_cost_snapshot_date":"2026-12-09",
            "vendor_snapshot_date":"2026-12-13", "historical_other_parts_usd":round(nonpack_cost,2),
            "scope":"Mass-scaled static hover projection only; unchanged motors, rotors and trim distribution assumed. No sag, thermal, CG, CAD or controller verification. Historic 120s simulation failed.",
            "candidates":rows}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="PhysIDE historical package directory")
    parser.add_argument("output", type=Path, help="New, empty analysis directory")
    args = parser.parse_args()
    flight_path = args.baseline / "evidence/reports/flight-screen.json"
    cost_path = args.baseline / "evidence/reports/bom_cost_breakdown.json"
    raw_flight, raw_cost = flight_path.read_bytes(), cost_path.read_bytes()
    report = screen(json.loads(raw_flight), json.loads(raw_cost))
    report["baseline_sha256"] = {"flight-screen.json": hashlib.sha256(raw_flight).hexdigest(),
                                  "bom_cost_breakdown.json": hashlib.sha256(raw_cost).hexdigest()}
    req = {"physical_validation":False, "requirements":[
        {"id":"REQ-ENDURANCE-001","minimum_actual_seconds":TARGET_S,"status":"missing",
         "reason":"Requires repeatable physical flight with operating camera and safe landing reserve."},
        {"id":"REQ-CAMERA-001","status":"missing","reason":"Camera included in historical BOM; operation unverified."}],
        "prototype_status":"engineering review only; not approved for flight or fabrication",
        "open_checks":["CAD fit and CG", "frame stiffness and fatigue", "pack and connector current/thermal validation",
                       "measured propulsion efficiency", "controller stability", "physical flight"]}
    args.output.mkdir(parents=True, exist_ok=True)
    if any(args.output.iterdir()):
        raise SystemExit("Output directory must be empty; historical evidence is immutable.")
    for name, data in (("flight-screen.json", report), ("requirements-report.json", req)):
        (args.output / name).write_text(json.dumps(data, indent=2, sort_keys=True)+"\n")
    hashes = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(args.output.iterdir())}
    (args.output / "SHA256SUMS").write_text("".join(f"{v}  {k}\n" for k,v in hashes.items()))

if __name__ == "__main__":
    main()
