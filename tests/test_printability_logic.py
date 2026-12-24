import math
import unittest

import tests.mcp  # noqa: F401  (puts freecad_addon on sys.path)
from printbench_printability_logic import (
    MIN_SAMPLES, build_report, overhang_regions, pick_samples, point_in_facet, sample_budget,
    samples_per_part, thickness, thin_wall)

LIMITS = {"build_volume_mm": [250, 210, 220], "nozzle_mm": 0.4,
          "min_wall_mm": 0.8, "max_overhang_deg": 45}


def part(**kw):
    d = {"name": "Body", "label": "Hook", "size_mm": [40, 20, 60], "watertight": True,
         "samples": 2000, "thin": [], "overhangs": []}
    d.update(kw)
    return d


def checks(**kw):
    return build_report(LIMITS, [part(**kw)])["parts"][0]["checks"]


def tri(a, b, c, normal, area):
    return ((a, b, c), normal, area)


class SamplingTests(unittest.TestCase):
    def test_budget_is_20_s_but_ends_before_a_short_timeout(self):
        self.assertEqual(sample_budget(65), 20)
        self.assertEqual(sample_budget(10), 5)

    def test_budget_after_a_slow_recompute(self):
        self.assertEqual(sample_budget(65, spent=21), 20)
        self.assertEqual(sample_budget(65, spent=45), 10)
        self.assertEqual(sample_budget(65, spent=70), 0)

    def test_many_parts_still_get_enough_samples_to_pass(self):
        self.assertEqual(samples_per_part(1), 2000)
        self.assertEqual(samples_per_part(4), 500)
        for parts in (11, 5000):
            count = samples_per_part(parts)
            self.assertEqual(count, MIN_SAMPLES)
            self.assertEqual(checks(samples=count)["thin_walls"]["status"], "pass")

    def test_count_and_same_result_on_every_run(self):
        areas = [1.0, 5.0, 2.0]
        first = pick_samples(areas, 101)
        self.assertEqual(len(first), 101)
        self.assertEqual(first, pick_samples(areas, 101))

    def test_small_facets_get_samples_too(self):
        picked = [i for i, _, _ in pick_samples([1e6] + [1e-3] * 9, 200)]
        self.assertGreaterEqual(picked.count(0), 100)
        self.assertEqual(set(picked), set(range(10)))

    def test_any_prefix_covers_both_kinds(self):
        # Sampling can stop early, so large and small facets must be mixed.
        picked = [i for i, _, _ in pick_samples([1e6] + [1e-3] * 99, 1000)][:100]
        self.assertGreater(picked.count(0), 20)
        self.assertLess(picked.count(0), 80)

    def test_zero_area_facets_are_never_picked(self):
        self.assertEqual({i for i, _, _ in pick_samples([0.0, 1.0, 0.0], 50)}, {1})
        self.assertEqual(pick_samples([0.0], 50), [])
        self.assertEqual(pick_samples([], 50), [])

    def test_points_are_inside_the_facet(self):
        points = ((0, 0, 0), (1, 0, 0), (0, 1, 0))
        for _, u, v in pick_samples([0.5], 100):
            x, y, z = point_in_facet(points, u, v)
            self.assertTrue(x >= 0 and y >= 0 and x + y <= 1 + 1e-9 and z == 0)


class ThicknessTests(unittest.TestCase):
    P, N = (0, 0, 0), (0, 0, 1)  # the material is below the point

    def test_nearest_surface_inside_the_part(self):
        hits = [((0, 0, 0), (0, 0, 1)), ((0, 0, -5), (0, 0, -1)), ((0, 0, -3), (0, 0, 1)),
                ((0, 0, -2), (0, 0, -1)), ((0, 0, 1), (0, 0, -1))]
        self.assertAlmostEqual(thickness(self.P, self.N, hits), 2)

    def test_no_opposite_surface(self):
        self.assertIsNone(thickness(self.P, self.N, [((0, 0, 0), (0, 0, 1))]))

    def test_surface_must_face_the_opposite_way_within_30_degrees(self):
        self.assertAlmostEqual(
            thickness(self.P, self.N, [((0, 0, -2), (0.4695, 0, -0.8829))]), 2)  # 28 degrees
        self.assertIsNone(
            thickness(self.P, self.N, [((0, 0, -2), (0.7071, 0, -0.7071))]))

    def test_a_wall_behind_a_slanted_surface_does_not_count(self):
        hits = [((0, 0, -1), (0.7071, 0, -0.7071)), ((0, 0, -8), (0, 0, 1)),
                ((0, 0, -9), (0, 0, -1))]
        self.assertIsNone(thickness(self.P, self.N, hits))

    def test_a_ray_through_an_edge_is_one_crossing(self):
        hits = [((0, 0, -2), (0, 0, -1)), ((0, 0, -2), (0.1, 0, -0.995))]
        self.assertAlmostEqual(thickness(self.P, self.N, hits), 2)

    def test_overlapping_solids_are_measured_as_one(self):
        # One solid from 0 to -5, another from -4.7 to -9.7.
        first = [((0, 0, 0), (0, 0, 1)), ((0, 0, -5), (0, 0, -1))]
        second = [((0, 0, -4.7), (0, 0, 1)), ((0, 0, -9.7), (0, 0, -1))]
        self.assertAlmostEqual(thickness(self.P, self.N, first + second), 9.7)
        # The surfaces inside the other solid are not the outside of the part.
        self.assertIsNone(thickness((0, 0, -4.7), self.N, first + second))
        self.assertIsNone(thickness((0, 0, -5), (0, 0, -1), first + second))


def convex(planes):
    """Return cast() for the convex solid of the (outward normal, offset) planes."""
    units = []
    for normal, offset in planes:
        size = math.hypot(*normal)
        units.append(([c / size for c in normal], offset / size))

    def dot(a, b):
        return sum(x * y for x, y in zip(a, b))

    def cast(point, direction):
        hits = []
        for normal, offset in units:
            speed = dot(normal, direction)
            if abs(speed) < 1e-12:
                continue
            t = (offset - dot(normal, point)) / speed
            hit = [p + t * d for p, d in zip(point, direction)]
            if all(dot(n, hit) <= o + 1e-9 for n, o in units):
                hits.append((hit, normal))
        return hits
    return cast


class ThinWallTests(unittest.TestCase):
    DOWN = (0, 0, -1)

    def wedge(self, degrees, length):
        """A ramp on z = 0 that would end in a sharp edge at x = 0, cut off at x = -length."""
        slope = math.tan(math.radians(degrees))
        return convex([((0, 0, -1), 0), ((slope, 0, 1), 0), ((1, 0, 0), -length),
                       ((-1, 0, 0), 50), ((0, 1, 0), 10), ((0, -1, 0), 10)])

    def test_flat_wall(self):
        wall = convex([((0, 0, 1), 0.5), ((0, 0, -1), 0), ((1, 0, 0), 9), ((-1, 0, 0), 9),
                       ((0, 1, 0), 9), ((0, -1, 0), 9)])
        self.assertAlmostEqual(thin_wall((1, 2, 0), self.DOWN, 0.8, wall), 0.5)
        self.assertIsNone(thin_wall((1, 2, 0), self.DOWN, 0.5, wall))

    def test_the_sharp_edge_of_a_ramp_is_no_thin_wall(self):
        for degrees in (3, 10, 25):
            cast = self.wedge(degrees, 0)
            for height in (0.01, 0.1, 0.3, 0.7):
                x = -height / math.tan(math.radians(degrees))
                self.assertIsNone(thin_wall((x, 1, 0), self.DOWN, 0.8, cast), (degrees, height))

    def test_a_tapered_rib_with_a_blunt_end_is_a_thin_wall(self):
        cut = 0.3 / math.tan(math.radians(4))  # 0.3 mm thick at its end
        found = thin_wall((-cut - 0.5, 1, 0), self.DOWN, 0.8, self.wedge(4, cut))
        self.assertAlmostEqual(found, 0.3 + 0.5 * math.tan(math.radians(4)))

    def test_a_coarse_round_pin_is_a_thin_wall(self):
        # 7 sides, so no two of them are parallel.
        sides = [((math.cos(a), 0, math.sin(a)), 0.15)
                 for a in (math.radians(-90 + i * 360 / 7) for i in range(7))]
        pin = convex(sides + [((0, 1, 0), 9), ((0, -1, 0), 9)])
        self.assertIsNotNone(thin_wall((0.02, 0, -0.15), self.DOWN, 0.8, pin))


class OverhangTests(unittest.TestCase):
    DOWN = (0, 0, -1)

    def test_flat_ledge(self):
        a = tri((0, 0, 5), (4, 0, 5), (0, 4, 5), self.DOWN, 8)
        b = tri((4, 0, 5), (4, 4, 5), (0, 4, 5), self.DOWN, 8)
        regions = overhang_regions([a, b], 0)
        self.assertEqual(len(regions), 1)
        self.assertAlmostEqual(regions[0]["area_mm2"], 16)
        self.assertEqual(regions[0]["at_mm"][2], 5)

    def test_separate_regions_largest_first(self):
        a = tri((0, 0, 5), (2, 0, 5), (0, 2, 5), self.DOWN, 2)
        b = tri((20, 0, 9), (24, 0, 9), (20, 4, 9), self.DOWN, 8)
        self.assertEqual([r["area_mm2"] for r in overhang_regions([a, b], 0)], [8, 2])

    def test_facets_on_the_bed_do_not_count(self):
        a = tri((0, 0, 3), (4, 0, 3), (0, 4, 3), self.DOWN, 8)
        self.assertEqual(overhang_regions([a], 3), [])

    def test_45_degrees_passes_and_47_does_not(self):
        points = ((0, 0, 5), (4, 0, 9), (0, 4, 5))
        self.assertEqual(overhang_regions([(points, (0.7071, 0, -0.7072), 8)], 0), [])
        self.assertEqual(len(overhang_regions([(points, (0.682, 0, -0.7314), 8)], 0)), 1)

    def test_below_1_mm2_is_left_out(self):
        a = tri((0, 0, 5), (1, 0, 5), (0, 1, 5), self.DOWN, 0.5)
        self.assertEqual(overhang_regions([a], 0), [])


class ReportTests(unittest.TestCase):
    def test_good_part_passes(self):
        report = build_report(LIMITS, [part()])
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["limits"], LIMITS)
        self.assertEqual({c["status"] for c in report["parts"][0]["checks"].values()}, {"pass"})
        self.assertEqual(set(report["parts"][0]["checks"]), {
            "build_volume", "watertight", "thin_walls", "tiny_features", "overhangs"})

    def test_build_volume(self):
        for size, status in (([250, 210, 220], "pass"), ([210, 250, 220], "pass"),
                             ([251, 10, 10], "fail"), ([10, 10, 221], "fail"),
                             ([250.0000001, 210, 220], "pass")):
            self.assertEqual(checks(size_mm=size)["build_volume"]["status"], status, size)

    def test_open_mesh_fails_and_thickness_is_not_judged(self):
        c = checks(watertight=False, samples=0)
        self.assertEqual(c["watertight"]["status"], "fail")
        for name in ("thin_walls", "tiny_features"):
            self.assertEqual(c[name]["status"], "warn")
            self.assertIn("not watertight", c[name]["reason"])

    def test_thin_wall_warns_and_tiny_feature_fails(self):
        c = checks(thin=[(0.6, (1, 2, 3)), (0.2, (50, 2, 3))])
        self.assertEqual((c["thin_walls"]["status"], c["thin_walls"]["count"],
                          c["thin_walls"]["min_mm"]), ("warn", 1, 0.6))
        self.assertEqual((c["tiny_features"]["status"], c["tiny_features"]["count"],
                          c["tiny_features"]["min_mm"]), ("fail", 1, 0.2))
        self.assertEqual(c["thin_walls"]["where"],
                         [{"at_mm": [1, 2, 3], "thickness_mm": 0.6}])

    def test_limits_have_a_tolerance(self):
        c = checks(thin=[(0.79, (0, 0, 0))])
        self.assertEqual(c["thin_walls"]["status"], "pass")
        c = checks(thin=[(0.39, (0, 0, 0))])
        self.assertEqual((c["thin_walls"]["status"], c["tiny_features"]["status"]),
                         ("warn", "pass"))

    def test_where_lists_at_most_5_different_places_worst_first(self):
        near = [(0.5 + i / 1000, (i / 100, 0, 0)) for i in range(50)]
        far = [(0.6 + i / 100, (100 * (i + 1), 0, 0)) for i in range(9)]
        where = checks(thin=far + near)["thin_walls"]["where"]
        self.assertEqual(len(where), 5)
        self.assertEqual(where[0]["thickness_mm"], 0.5)
        self.assertEqual([w["at_mm"][0] for w in where], [0, 100, 200, 300, 400])

    def test_too_few_samples_warn(self):
        self.assertEqual(checks(samples=200)["thin_walls"]["status"], "pass")
        c = checks(samples=199)
        for name in ("thin_walls", "tiny_features"):
            self.assertEqual(c[name]["status"], "warn")
            self.assertIn("199", c[name]["reason"])

    def test_too_few_samples_do_not_hide_a_failure(self):
        c = checks(samples=10, thin=[(0.1, (0, 0, 0))])
        self.assertEqual(c["tiny_features"]["status"], "fail")

    def test_overhangs_warn(self):
        regions = [{"at_mm": [i, 0, 0], "area_mm2": 10.0 - i} for i in range(7)]
        c = checks(overhangs=regions)["overhangs"]
        self.assertEqual((c["status"], c["area_mm2"], len(c["where"])), ("warn", 49.0, 5))

    def test_status_is_the_worst(self):
        report = build_report(LIMITS, [part(), part(size_mm=[999, 1, 1])])
        self.assertEqual([p["status"] for p in report["parts"]], ["pass", "fail"])
        self.assertEqual(report["status"], "fail")


if __name__ == "__main__":
    unittest.main()
