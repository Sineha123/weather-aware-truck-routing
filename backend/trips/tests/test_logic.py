from datetime import datetime, timezone

from django.test import SimpleTestCase

from services import recommendation, risk, sampling
from services.clients import snowfall_to_inches, weather_at


class WindRiskTests(SimpleTestCase):
    def test_boundaries(self):
        cases = [
            (0, "Low"), (24.9, "Low"), (25, "Moderate"), (34.9, "Moderate"),
            (35, "High"), (44.9, "High"), (45, "Severe"), (54.9, "Severe"),
            (55, "No Travel"), (80, "No Travel"),
        ]
        for wind, expected in cases:
            self.assertEqual(risk.wind_risk(wind), expected, wind)

    def test_load_rules(self):
        self.assertEqual(risk.wind_risk(48, 35000), "No Travel")
        self.assertEqual(risk.wind_risk(48, 30000), "Severe")  # rule is > 30,000
        self.assertEqual(risk.wind_risk(48, 30001), "No Travel")
        self.assertEqual(risk.wind_risk(38, 45000), "Severe")
        self.assertEqual(risk.wind_risk(38, 40000), "High")  # rule is > 40,000
        self.assertEqual(risk.wind_risk(38, 40001), "Severe")
        self.assertEqual(risk.wind_risk(60, 0), "No Travel")


class RainSnowRiskTests(SimpleTestCase):
    def test_rain_boundaries(self):
        cases = [
            (0, "Low"), (0.09, "Low"), (0.10, "Moderate"), (0.24, "Moderate"),
            (0.25, "High"), (0.49, "High"), (0.50, "Severe"), (1.00, "Severe"),
            (1.01, "No Travel"),
        ]
        for rain, expected in cases:
            self.assertEqual(risk.rain_risk(rain), expected, rain)

    def test_snow_boundaries(self):
        cases = [
            (0, "Low"), (0.4, "Low"), (0.5, "Moderate"), (0.9, "Moderate"),
            (1.0, "High"), (1.9, "High"), (2.0, "Severe"), (3.0, "Severe"),
            (3.1, "No Travel"),
        ]
        for snow, expected in cases:
            self.assertEqual(risk.snow_risk(snow), expected, snow)

    def test_worst_of_and_reason(self):
        verdict = risk.classify(10, 0.6, 0, 0)
        self.assertEqual(verdict["risk"], "Severe")
        self.assertIn("Rain", verdict["reason"])
        verdict = risk.classify(48, 0, 0, 35000)
        self.assertEqual(verdict["risk"], "No Travel")
        self.assertIn("35,000 lb", verdict["reason"])


class RecommendationTests(SimpleTestCase):
    def _route(self, no_travel, severe, high, avg, duration):
        return {
            "duration_min": duration,
            "summary": {
                "no_travel_mi": no_travel, "severe_mi": severe,
                "high_mi": high, "avg_risk": avg,
            },
        }

    def test_ranking_order(self):
        fast_but_severe = self._route(0, 50, 0, 2.0, 300)
        slow_but_safe = self._route(0, 0, 100, 2.5, 600)
        ranked = recommendation.rank_routes([fast_but_severe, slow_but_safe])
        self.assertIs(ranked[0], slow_but_safe)

    def test_no_travel_ranks_first(self):
        no_travel = self._route(10, 0, 0, 1.5, 300)
        severe = self._route(0, 200, 0, 3.0, 300)
        ranked = recommendation.rank_routes([no_travel, severe])
        self.assertIs(ranked[0], severe)

    def test_time_is_last_tiebreak(self):
        a = self._route(0, 0, 0, 1.5, 500)
        b = self._route(0, 0, 0, 1.5, 400)
        self.assertIs(recommendation.rank_routes([a, b])[0], b)

    def test_summary_miles_and_average(self):
        checkpoints = [
            {"mile": 0, "segment_mi": 25, "risk": "Low", "score": 1, "reason": "Wind 5 mph"},
            {"mile": 25, "segment_mi": 25, "risk": "Severe", "score": 4, "reason": "Snow 2.5 in/hr"},
            {"mile": 50, "segment_mi": 0, "risk": "High", "score": 3, "reason": "Wind 38 mph"},
        ]
        summary = recommendation.summarize(checkpoints)
        self.assertEqual(summary["severe_mi"], 25)
        self.assertEqual(summary["avg_risk"], 2.5)
        self.assertEqual(summary["worst_checkpoint"]["mile"], 25)


class SamplingTests(SimpleTestCase):
    def test_spacing(self):
        self.assertEqual(sampling.spacing_for(100), 10)
        self.assertEqual(sampling.spacing_for(249), 10)
        self.assertEqual(sampling.spacing_for(250), 25)
        self.assertEqual(sampling.spacing_for(750), 25)
        self.assertEqual(sampling.spacing_for(751), 50)

    def test_checkpoints_endpoints_and_eta(self):
        geometry = [[39.74, -104.99], [40.0, -108.0], [40.76, -111.89]]
        departure = datetime(2026, 12, 30, 8, 0, tzinfo=timezone.utc)
        checkpoints = sampling.build_checkpoints(geometry, 525.0, 512, departure)
        self.assertEqual(checkpoints[0]["mile"], 0)
        self.assertEqual(checkpoints[-1]["mile"], 525.0)
        etas = [cp["eta"] for cp in checkpoints]
        self.assertEqual(etas, sorted(etas))
        self.assertEqual(sum(cp["segment_mi"] for cp in checkpoints), 525.0)


class WeatherHelperTests(SimpleTestCase):
    def test_snowfall_conversion(self):
        self.assertAlmostEqual(snowfall_to_inches(2.54, "cm"), 1.0)
        self.assertEqual(snowfall_to_inches(1.5, "inch"), 1.5)
        self.assertEqual(snowfall_to_inches(None, "cm"), 0.0)

    def test_weather_at_nearest_hour(self):
        by_hour = {"2026-12-30T08:00": {"wind_mph": 10}, "2026-12-30T09:00": {"wind_mph": 20}}
        moment = datetime(2026, 12, 30, 8, 40, tzinfo=timezone.utc)
        self.assertEqual(weather_at(by_hour, moment)["wind_mph"], 20)
        moment = datetime(2026, 12, 30, 8, 10, tzinfo=timezone.utc)
        self.assertEqual(weather_at(by_hour, moment)["wind_mph"], 10)
