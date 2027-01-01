import unittest

from mocvd_model import MOCVDParameters, simulate, validate_parameters


class MOCVDModelTests(unittest.TestCase):
    def test_batch_size_changes_batch_die_count_not_per_wafer_yield(self):
        one = simulate(MOCVDParameters(wafer_count=1))
        five = simulate(MOCVDParameters(wafer_count=5))

        self.assertEqual(five["estimated_good_die_per_wafer"], one["estimated_good_die_per_wafer"])
        self.assertEqual(five["estimated_good_die_batch"], 5 * one["estimated_good_die_per_wafer"])

    def test_larger_standard_diameter_provides_more_gross_die_sites(self):
        small = simulate(MOCVDParameters(wafer_diameter_mm=100))
        large = simulate(MOCVDParameters(wafer_diameter_mm=200))

        self.assertGreater(large["gross_die_per_wafer"], small["gross_die_per_wafer"])

    def test_alloy_feed_is_reported_as_normalized_solid_composition(self):
        result = simulate(
            MOCVDParameters(
                material="AlGaN",
                substrate="Si",
                al_feed_percent=25,
            )
        )

        self.assertAlmostEqual(sum(result["composition_percent"].values()), 100.0)
        self.assertGreater(result["composition_percent"]["Al"], 0)

    def test_same_seed_reproduces_wafer_to_wafer_results(self):
        params = MOCVDParameters(wafer_count=6, random_seed=117)

        first = simulate(params)
        second = simulate(params)

        self.assertTrue(
            (first["wafer_mean_thickness_um"] == second["wafer_mean_thickness_um"]).all()
        )

    def test_longer_growth_duration_increases_film_thickness(self):
        short_run = simulate(MOCVDParameters(duration_min=30))
        long_run = simulate(MOCVDParameters(duration_min=60))

        self.assertGreater(
            long_run["batch_mean_thickness_um"],
            short_run["batch_mean_thickness_um"],
        )

    def test_higher_defect_density_reduces_estimated_yield(self):
        clean = simulate(MOCVDParameters(defect_density_cm2=0.1))
        defect_rich = simulate(MOCVDParameters(defect_density_cm2=10))

        self.assertLess(
            defect_rich["estimated_yield_percent"],
            clean["estimated_yield_percent"],
        )

    def test_yield_is_bounded_and_thickness_is_positive(self):
        result = simulate(MOCVDParameters())

        self.assertGreater(result["batch_mean_thickness_um"], 0)
        self.assertGreaterEqual(result["estimated_yield_percent"], 0)
        self.assertLessEqual(result["estimated_yield_percent"], 100)
        self.assertGreater(result["gross_die_per_wafer"], 0)

    def test_invalid_alloy_feed_is_rejected_for_binary_material(self):
        with self.assertRaisesRegex(ValueError, "does not use an Al alloy feed"):
            validate_parameters(MOCVDParameters(material="GaN", al_feed_percent=10))


if __name__ == "__main__":
    unittest.main()
