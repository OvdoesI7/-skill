import json
import subprocess
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import chart


class ChartTests(unittest.TestCase):
    def test_cross_checked_vectors(self):
        vectors = json.loads((Path(__file__).with_name("test_vectors.json")).read_text(encoding="utf-8"))
        for case in vectors["cases"]:
            with self.subTest(case=case["id"]):
                value = chart.chart(datetime.fromisoformat(case["datetime"]))
                actual = [value[key] for key in ("year", "month", "day", "hour")]
                self.assertEqual(case["pillars"], actual)

    def test_solar_terms_within_fifteen_minutes(self):
        vectors = json.loads((Path(__file__).with_name("test_vectors.json")).read_text(encoding="utf-8"))
        for case in vectors["solar_terms"]:
            with self.subTest(year=case["year"], term=case["name"]):
                expected = datetime.fromisoformat(case["datetime"])
                actual = chart.term_time(case["year"], case["name"])
                self.assertLessEqual(abs(actual - expected), timedelta(minutes=15))

    def test_day_rollover_policy(self):
        self.assertEqual("甲戌", chart.day_ganzhi(datetime(1900, 1, 1, 22), zi_hour=True))
        self.assertEqual("乙亥", chart.day_ganzhi(datetime(1900, 1, 1, 23), zi_hour=True))
        self.assertEqual("甲戌", chart.day_ganzhi(datetime(1900, 1, 1, 23), zi_hour=False))

    def test_lichun_changes_year_and_month(self):
        boundary = chart.term_time(2024, "立春")
        before = chart.chart(boundary - timedelta(seconds=1))
        after = chart.chart(boundary + timedelta(seconds=1))
        self.assertEqual(("癸卯", "乙丑"), (before["year"], before["month"]))
        self.assertEqual(("甲辰", "丙寅"), (after["year"], after["month"]))
        self.assertTrue(after["warnings"])

    def test_true_solar_longitude_difference(self):
        dt = datetime(2024, 6, 1, 12)
        east, east_minutes = chart.true_solar_time(dt, 135)
        central, central_minutes = chart.true_solar_time(dt, 120)
        self.assertAlmostEqual(60, east_minutes - central_minutes, places=6)
        self.assertEqual(timedelta(minutes=60), east - central)

    def test_boundary_policy_uses_civil_terms_and_warns_on_clock_split(self):
        # Kashgar-style longitude: civil birth is after lichun, while the
        # apparent solar clock is earlier. Year/month remain civil-time based.
        civil = chart.term_time(2024, "立春") + timedelta(minutes=30)
        value = chart.chart(civil, longitude=75)
        without_longitude = chart.chart(civil)
        self.assertEqual("civil-time", value["policy"]["year_month_boundary_time_basis"])
        self.assertEqual("true-solar-time", value["policy"]["day_hour_time_basis"])
        self.assertEqual("甲辰", value["year"])
        self.assertEqual("丙寅", value["month"])
        self.assertEqual((without_longitude["year"], without_longitude["month"]),
                         (value["year"], value["month"]))
        self.assertTrue(any("真太阳时校正使出生时刻跨越立春边界" in warning
                            for warning in value["warnings"]))

    def test_dayun_direction_and_pillars(self):
        dt = datetime(1990, 5, 15, 14, 30)
        male = chart.chart(dt, sex="男")["dayun"]
        female = chart.chart(dt, sex="女")["dayun"]
        self.assertEqual("顺", male["direction"])
        self.assertEqual("逆", female["direction"])
        self.assertEqual("壬午", male["pillars"][0])
        self.assertEqual("庚辰", female["pillars"][0])
        self.assertEqual({"years": 7, "months": 2, "days": 21, "hours": 8},
                         {key: male["start_age"][key] for key in ("years", "months", "days", "hours")})

    def test_ten_gods_are_complete_for_every_day_stem(self):
        expected = {"比肩", "劫财", "食神", "伤官", "偏财", "正财", "七杀", "正官", "偏印", "正印"}
        for day_stem in chart.GAN:
            with self.subTest(day_stem=day_stem):
                self.assertEqual(expected, {chart.ten_god(day_stem, other) for other in chart.GAN})

    def test_derived_chart_data(self):
        value = chart.chart(datetime(1990, 5, 15, 14, 30))
        self.assertEqual("劫财", value["details"]["month"]["stem_ten_god"])
        self.assertEqual("伤官", value["details"]["hour"]["stem_ten_god"])
        self.assertEqual("白蜡金", value["details"]["day"]["nayin"])
        self.assertEqual("申酉", value["xunkong"])
        for branch in chart.ZHI:
            self.assertTrue(chart.HIDDEN_STEMS[branch])

    def test_cli_json(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "chart.py"),
             "1990-05-15T14:30:00", "--longitude", "116.4", "--sex", "男"],
            check=True, capture_output=True, text=True)
        value = json.loads(proc.stdout)
        self.assertEqual("庚午", value["year"])
        self.assertEqual("顺", value["dayun"]["direction"])
        self.assertIsNotNone(value["true_solar_time"])

    def test_release_audit(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "audit_release.py")],
            check=True, capture_output=True, text=True)
        self.assertIn("Release audit passed", proc.stdout)

    def test_invalid_parameters(self):
        with self.assertRaises(ValueError):
            chart.chart(datetime(2000, 1, 1), offset=15)
        with self.assertRaises(ValueError):
            chart.true_solar_time(datetime(2000, 1, 1), 181)
        with self.assertRaises(ValueError):
            chart.chart(datetime.fromisoformat("2000-01-01T12:00:00+08:00"))

    def test_cli_rejects_date_without_birth_time(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "chart.py"), "1990-05-15"],
            capture_output=True, text=True)
        self.assertNotEqual(0, proc.returncode)
        self.assertIn("date-only input", proc.stderr)


if __name__ == "__main__":
    unittest.main()
