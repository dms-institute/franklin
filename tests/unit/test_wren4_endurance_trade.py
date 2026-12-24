"""Regression checks for the provisional Wren-4 battery screen."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("wren4_endurance", Path(__file__).parents[2] / "designs/wren4_endurance.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class EnduranceTest(unittest.TestCase):
    def test_historical_anchor_and_rejections(self):
        flight = {"input_sizing":{"mass":{"takeoff_mass_kg":0.421569041162351,"battery_kg":0.1965}},
                  "static_trim":{"hover":{"propulsion_electrical_power_w":77.7923159276121}},
                  "propulsion_model":{"avionics_power_assumption_w":3.5,"published_peak_thrust_gf":323},
                  "requirement":{"minimum_thrust_to_weight":2.5}}
        cost = {"total_parts_usd":166.91,"items":[{"line":9,"ext_usd":35.99}]}
        report=module.screen(flight,cost)
        rows={r["id"]:r for r in report["candidates"]}
        self.assertAlmostEqual(rows["flywoo_p30b_3000"]["endurance_s"],1377.43,places=2)
        self.assertFalse(rows["flywoo_p30b_3000"]["modeled_1500s"])
        self.assertFalse(rows["zohd_3500"]["current_upper_bound_screen"])
        self.assertFalse(rows["flywoo_p30b_6000"]["thrust_screen"])
        self.assertGreater(rows["cnhl_bak_50d_5000"]["endurance_s"],1500)
        self.assertFalse(rows["cnhl_bak_50d_5000"]["thrust_screen"])
        self.assertTrue(all(not r["physical_validation"] for r in rows.values()))
        self.assertTrue(all(r["pack_current_qualification"]=="unverified" for r in rows.values()))
        self.assertEqual(report["actual_flight_requirement_s"],1200)
        self.assertFalse(report["physical_validation"])

if __name__ == "__main__":
    unittest.main()
