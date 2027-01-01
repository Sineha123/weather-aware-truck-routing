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


class DepartureOptimizerTests(SimpleTestCase):
    def _route(self, wind_by_hour):
        from datetime import timedelta

        from services import optimizer  # noqa: F401  (import check)

        departure = datetime(2026, 12, 30, 8, 0, tzinfo=timezone.utc)
        weather = {
            f"2026-12-30T{hour:02d}:00": {
                "wind_mph": wind, "rain_in_hr": 0.0, "snow_in_hr": 0.0, "temp_f": 40,
            }
            for hour, wind in wind_by_hour.items()
        }
        return departure, {
            "duration_min": 120,
            "checkpoints": [
                {"mile": 0, "segment_mi": 50, "eta": departure, "_weather": weather},
                {
                    "mile": 50, "segment_mi": 0,
                    "eta": departure + timedelta(hours=2), "_weather": weather,
                },
            ],
        }

    def test_later_departure_can_be_best(self):
        from services import optimizer

        # Storm at 08:00-10:00, calm from 11:00: +3h must win over current.
        departure, route = self._route({8: 60, 10: 60, 11: 5, 13: 5, 14: 5, 16: 5})
        windows = optimizer.departure_windows(
            [route], departure, 35000, offsets=(0, 3, 6)
        )
        self.assertEqual([w["offset_hours"] for w in windows], [0, 3, 6])
        best = [w for w in windows if w["is_best"]]
        self.assertEqual(len(best), 1)
        self.assertEqual(best[0]["offset_hours"], 3)
        current = [w for w in windows if w["is_current"]][0]
        self.assertGreater(current["no_travel_mi"], 0)
        self.assertEqual(best[0]["no_travel_mi"], 0)

    def test_missing_forecast_window_is_skipped_not_guessed(self):
        from services import optimizer

        departure, route = self._route({8: 5, 10: 5})
        windows = optimizer.departure_windows(
            [route], departure, 0, offsets=(0, 24)
        )
        self.assertEqual([w["offset_hours"] for w in windows], [0])


class ProviderFallbackTests(SimpleTestCase):
    """Hosted deployments get blocked by some free providers, so the
    geocode/route chains must fall through instead of failing."""

    def test_geocode_falls_back_to_known_city_when_providers_down(self):
        from unittest.mock import patch

        from services import clients

        with patch.object(clients, "_geocode_open_meteo", side_effect=RuntimeError("blocked")), \
                patch.object(clients, "_geocode_nominatim", side_effect=RuntimeError("blocked")):
            result = clients.geocode("Denver, CO")
        self.assertAlmostEqual(result["lat"], 39.7392, places=3)
        self.assertIn("Denver", result["label"])

    def test_geocode_unknown_place_raises_service_error(self):
        from unittest.mock import patch

        from services import clients

        with patch.object(clients, "_geocode_open_meteo", return_value=None), \
                patch.object(clients, "_geocode_nominatim", return_value=None):
            with self.assertRaises(clients.ServiceError):
                clients.geocode("Nowheresville")

    def test_routes_fall_back_to_second_osrm_server(self):
        from unittest.mock import patch

        from services import clients

        route = {"geometry": [[39.7, -105.0], [40.7, -111.9]],
                 "distance_mi": 520.0, "duration_min": 540}
        calls = []

        def fake_osrm(server, origin, destination):
            calls.append(server)
            if len(calls) == 1:
                raise RuntimeError("blocked")
            return [route]

        with patch.object(clients, "_routes_osrm", side_effect=fake_osrm), \
                patch.dict("os.environ", {"ORS_API_KEY": ""}):
            routes = clients.fetch_routes(
                {"lat": 39.7392, "lng": -104.9849},
                {"lat": 40.7608, "lng": -111.8910},
            )
        self.assertEqual(routes, [route])
        self.assertEqual(len(calls), 2)

    def test_weather_falls_back_to_met_norway_when_open_meteo_limited(self):
        from unittest.mock import patch

        from services import clients

        met_payload = {"properties": {"timeseries": [{
            "time": "2027-01-02T11:00:00Z",
            "data": {
                "instant": {"details": {"wind_speed": 10.0, "air_temperature": 0.0}},
                "next_1_hours": {
                    "summary": {"symbol_code": "snow"},
                    "details": {"precipitation_amount": 25.4},
                },
            },
        }]}}
        with patch.object(clients, "_fetch_weather_open_meteo",
                          side_effect=RuntimeError("429 daily limit")), \
                patch.object(clients, "_get_json", return_value=met_payload):
            result = clients.fetch_weather([(39.74, -104.98)])
        reading = result[0]["2027-01-02T11:00"]
        self.assertAlmostEqual(reading["wind_mph"], 22.3694, places=3)
        self.assertAlmostEqual(reading["snow_in_hr"], 1.0, places=3)
        self.assertEqual(reading["rain_in_hr"], 0.0)
        self.assertEqual(reading["temp_f"], 32.0)


class GeocodeCacheFailSafeTests(SimpleTestCase):
    def test_missing_cache_table_still_geocodes(self):
        from unittest.mock import patch

        from django.db import OperationalError

        from trips import views

        expected = {"label": "Denver, CO", "lat": 39.7392, "lng": -104.9849}
        with patch.object(
            views.GeocodeCache.objects, "filter",
            side_effect=OperationalError("no such table: trips_geocodecache"),
        ), patch.object(
            views.GeocodeCache.objects, "update_or_create",
            side_effect=OperationalError("no such table: trips_geocodecache"),
        ), patch.object(views.clients, "geocode", return_value=expected):
            self.assertEqual(views._geocode_cached("Denver, CO"), expected)
