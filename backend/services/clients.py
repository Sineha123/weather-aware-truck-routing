"""External API clients: geocoding, routing and weather.

Every external call has a fallback chain, because free public services
rate-limit or block datacenter IPs (which is where hosted deployments
run) even when the same call works from a home connection:

- Geocoding: OpenRouteService when ORS_API_KEY is set, then Open-Meteo
  geocoding (free, no key), then Nominatim (OpenStreetMap), then a small
  built-in list of common US freight cities so the demo route always
  resolves.
- Routing: OpenRouteService driving-hgv (truck profile) when a key is
  set, then two independent public OSRM servers (project-osrm.org and
  the FOSSGIS routing.openstreetmap.de instance), each retried once.
- Weather: Open-Meteo hourly forecast (free, no key), retried once.
  Wind is requested in mph and precipitation in inches, matching the
  brief's units. Snowfall units are read from the response and converted
  from cm to inches if the API returns cm.
"""

import logging
import os
import time
from datetime import timezone

import requests

logger = logging.getLogger(__name__)

USER_AGENT = "weather-aware-truck-routing/1.1 (assessment project; https://github.com/Sineha123/weather-aware-truck-routing)"
# (connect, read) seconds: fail fast on a blocked host so the next
# fallback in the chain still has time to answer.
TIMEOUT = (5, 25)

OSRM_SERVERS = (
    "https://router.project-osrm.org/route/v1/driving",
    "https://routing.openstreetmap.de/routed-car/route/v1/driving",
)

# Last-resort coordinates for common US freight cities. Used only when
# every geocoding service is unreachable; values are city centres.
KNOWN_CITIES = {
    "denver": ("Denver, Colorado, United States", 39.7392, -104.9849),
    "salt lake city": ("Salt Lake City, Utah, United States", 40.7608, -111.8910),
    "phoenix": ("Phoenix, Arizona, United States", 33.4484, -112.0740),
    "las vegas": ("Las Vegas, Nevada, United States", 36.1699, -115.1398),
    "los angeles": ("Los Angeles, California, United States", 34.0522, -118.2437),
    "san francisco": ("San Francisco, California, United States", 37.7749, -122.4194),
    "san diego": ("San Diego, California, United States", 32.7157, -117.1611),
    "seattle": ("Seattle, Washington, United States", 47.6062, -122.3321),
    "portland": ("Portland, Oregon, United States", 45.5152, -122.6784),
    "boise": ("Boise, Idaho, United States", 43.6150, -116.2023),
    "reno": ("Reno, Nevada, United States", 39.5296, -119.8138),
    "albuquerque": ("Albuquerque, New Mexico, United States", 35.0844, -106.6504),
    "el paso": ("El Paso, Texas, United States", 31.7619, -106.4850),
    "dallas": ("Dallas, Texas, United States", 32.7767, -96.7970),
    "houston": ("Houston, Texas, United States", 29.7604, -95.3698),
    "austin": ("Austin, Texas, United States", 30.2672, -97.7431),
    "san antonio": ("San Antonio, Texas, United States", 29.4241, -98.4936),
    "oklahoma city": ("Oklahoma City, Oklahoma, United States", 35.4676, -97.5164),
    "kansas city": ("Kansas City, Missouri, United States", 39.0997, -94.5786),
    "st louis": ("St. Louis, Missouri, United States", 38.6270, -90.1994),
    "saint louis": ("St. Louis, Missouri, United States", 38.6270, -90.1994),
    "chicago": ("Chicago, Illinois, United States", 41.8781, -87.6298),
    "indianapolis": ("Indianapolis, Indiana, United States", 39.7684, -86.1581),
    "columbus": ("Columbus, Ohio, United States", 39.9612, -82.9988),
    "cleveland": ("Cleveland, Ohio, United States", 41.4993, -81.6944),
    "detroit": ("Detroit, Michigan, United States", 42.3314, -83.0458),
    "minneapolis": ("Minneapolis, Minnesota, United States", 44.9778, -93.2650),
    "milwaukee": ("Milwaukee, Wisconsin, United States", 43.0389, -87.9065),
    "nashville": ("Nashville, Tennessee, United States", 36.1627, -86.7816),
    "memphis": ("Memphis, Tennessee, United States", 35.1495, -90.0490),
    "atlanta": ("Atlanta, Georgia, United States", 33.7490, -84.3880),
    "charlotte": ("Charlotte, North Carolina, United States", 35.2271, -80.8431),
    "raleigh": ("Raleigh, North Carolina, United States", 35.7796, -78.6382),
    "jacksonville": ("Jacksonville, Florida, United States", 30.3322, -81.6557),
    "orlando": ("Orlando, Florida, United States", 28.5383, -81.3792),
    "miami": ("Miami, Florida, United States", 25.7617, -80.1918),
    "new orleans": ("New Orleans, Louisiana, United States", 29.9511, -90.0715),
    "birmingham": ("Birmingham, Alabama, United States", 33.5207, -86.8025),
    "louisville": ("Louisville, Kentucky, United States", 38.2527, -85.7585),
    "pittsburgh": ("Pittsburgh, Pennsylvania, United States", 40.4406, -79.9959),
    "philadelphia": ("Philadelphia, Pennsylvania, United States", 39.9526, -75.1652),
    "new york": ("New York, New York, United States", 40.7128, -74.0060),
    "boston": ("Boston, Massachusetts, United States", 42.3601, -71.0589),
    "baltimore": ("Baltimore, Maryland, United States", 39.2904, -76.6122),
    "richmond": ("Richmond, Virginia, United States", 37.5407, -77.4360),
    "omaha": ("Omaha, Nebraska, United States", 41.2565, -95.9345),
    "wichita": ("Wichita, Kansas, United States", 37.6872, -97.3301),
    "tulsa": ("Tulsa, Oklahoma, United States", 36.1540, -95.9928),
    "little rock": ("Little Rock, Arkansas, United States", 34.7465, -92.2896),
    "cheyenne": ("Cheyenne, Wyoming, United States", 41.1400, -104.8202),
    "billings": ("Billings, Montana, United States", 45.7833, -108.5007),
    "fargo": ("Fargo, North Dakota, United States", 46.8772, -96.7898),
    "sioux falls": ("Sioux Falls, South Dakota, United States", 43.5446, -96.7311),
    "des moines": ("Des Moines, Iowa, United States", 41.5868, -93.6250),
}


class ServiceError(Exception):
    pass


def _ors_key():
    return os.environ.get("ORS_API_KEY", "").strip()


def _get_json(url, params=None, headers=None, attempts=2):
    """GET JSON with one retry on network errors and 429/5xx."""
    last_error = None
    for attempt in range(attempts):
        try:
            response = requests.get(
                url,
                params=params,
                headers={"User-Agent": USER_AGENT, **(headers or {})},
                timeout=TIMEOUT,
            )
            if response.status_code in (429, 500, 502, 503, 504) and attempt + 1 < attempts:
                time.sleep(1.5)
                continue
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            last_error = exc
            logger.warning("GET %s failed (attempt %s): %s", url, attempt + 1, exc)
            if attempt + 1 < attempts:
                time.sleep(1.5)
    raise last_error


def _known_city(place):
    key = place.strip().lower().split(",")[0].strip().replace(".", "")
    hit = KNOWN_CITIES.get(key)
    if not hit:
        return None
    label, lat, lng = hit
    return {"label": label, "lat": lat, "lng": lng}


def _geocode_ors(place, key):
    data = _get_json(
        "https://api.openrouteservice.org/geocode/search",
        params={"api_key": key, "text": place, "size": 1},
    )
    features = data.get("features", [])
    if not features:
        return None
    lng, lat = features[0]["geometry"]["coordinates"]
    return {"label": features[0]["properties"].get("label", place), "lat": lat, "lng": lng}


def _geocode_open_meteo(place):
    # Open-Meteo search matches a plain city name, so drop any ", ST" part.
    name = place.split(",")[0].strip()
    data = _get_json(
        "https://geocoding-api.open-meteo.com/v1/search",
        params={"name": name, "count": 5, "language": "en", "format": "json"},
    )
    results = data.get("results") or []
    if not results:
        return None
    # Prefer a US result when the user gave a state or no country.
    first = next((r for r in results if r.get("country_code") == "US"), results[0])
    label_parts = [first.get("name", place), first.get("admin1"), first.get("country")]
    return {
        "label": ", ".join(p for p in label_parts if p),
        "lat": float(first["latitude"]),
        "lng": float(first["longitude"]),
    }


def _geocode_nominatim(place):
    results = _get_json(
        "https://nominatim.openstreetmap.org/search",
        params={"q": place, "format": "jsonv2", "limit": 1},
    )
    if not results:
        return None
    first = results[0]
    return {
        "label": first.get("display_name", place),
        "lat": float(first["lat"]),
        "lng": float(first["lon"]),
    }


def geocode(place):
    """Return {label, lat, lng} or raise ServiceError.

    Tries each provider in turn; a provider being down or blocking this
    host falls through to the next instead of failing the whole trip.
    """
    providers = []
    key = _ors_key()
    if key:
        providers.append(lambda: _geocode_ors(place, key))
    providers.extend(
        [
            lambda: _geocode_open_meteo(place),
            lambda: _geocode_nominatim(place),
            lambda: _known_city(place),
        ]
    )
    for provider in providers:
        try:
            result = provider()
        except Exception as exc:  # network, HTTP, malformed payload
            logger.warning("Geocoder failed for %r: %s", place, exc)
            continue
        if result:
            return result
    raise ServiceError(
        f"Could not find '{place}'. Check the spelling or add a state, e.g. 'Denver, CO'."
    )


def _decode_polyline(encoded, precision=5):
    """Decode an encoded polyline (ORS uses precision 5 by default)."""
    factor = 10 ** precision
    index = 0
    lat = lng = 0
    points = []
    while index < len(encoded):
        for is_lng in (False, True):
            shift = 0
            result = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            delta = ~(result >> 1) if result & 1 else result >> 1
            if is_lng:
                lng += delta
            else:
                lat += delta
        points.append([lat / factor, lng / factor])
    return points


def _routes_ors(origin, destination, key):
    response = requests.post(
        "https://api.openrouteservice.org/v2/directions/driving-hgv",
        json={
            "coordinates": [
                [origin["lng"], origin["lat"]],
                [destination["lng"], destination["lat"]],
            ],
            "alternative_routes": {"target_count": 3, "share_factor": 0.6},
        },
        headers={"Authorization": key, "User-Agent": USER_AGENT},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    routes = []
    for route in response.json().get("routes", []):
        summary = route["summary"]
        routes.append(
            {
                "geometry": _decode_polyline(route["geometry"]),
                "distance_mi": round(summary["distance"] / 1609.344, 1),
                "duration_min": round(summary["duration"] / 60),
            }
        )
    return routes


def _routes_osrm(server, origin, destination):
    coords = (
        f"{origin['lng']},{origin['lat']};"
        f"{destination['lng']},{destination['lat']}"
    )
    data = _get_json(
        f"{server}/{coords}",
        params={"alternatives": 3, "overview": "full", "geometries": "geojson"},
    )
    if data.get("code") != "Ok" or not data.get("routes"):
        return []
    routes = []
    for route in data["routes"][:3]:
        geometry = [[lat, lng] for lng, lat in route["geometry"]["coordinates"]]
        routes.append(
            {
                "geometry": geometry,
                "distance_mi": round(route["distance"] / 1609.344, 1),
                "duration_min": round(route["duration"] / 60),
            }
        )
    return routes


def fetch_routes(origin, destination):
    """Return up to 3 routes: [{geometry [[lat,lng]...], distance_mi, duration_min}].

    Falls through ORS (when keyed) and both public OSRM servers, so one
    provider blocking this host does not fail the trip.
    """
    attempts = []
    key = _ors_key()
    if key:
        attempts.append(("openrouteservice", lambda: _routes_ors(origin, destination, key)))
    for server in OSRM_SERVERS:
        attempts.append((server, lambda s=server: _routes_osrm(s, origin, destination)))

    last_error = None
    for name, attempt in attempts:
        try:
            routes = attempt()
        except Exception as exc:
            last_error = exc
            logger.warning("Routing via %s failed: %s", name, exc)
            continue
        if routes:
            return routes
        logger.warning("Routing via %s returned no routes", name)
    if last_error is not None:
        raise last_error
    raise ServiceError("No driving route found between those places.")


def snowfall_to_inches(value, unit):
    if value is None:
        return 0.0
    if unit and "cm" in unit:
        return value / 2.54
    return value


def fetch_weather(points, forecast_days=7):
    """Hourly weather for a list of (lat, lng) points.

    Returns a list (one entry per point) of dicts keyed by ISO hour string
    in UTC: {"2026-12-30T08:00": {wind_mph, rain_in_hr, snow_in_hr, temp_f}}.
    """
    if not points:
        return []
    try:
        return _fetch_weather_open_meteo(points, forecast_days)
    except Exception as exc:
        logger.warning("Open-Meteo weather failed (%s); trying MET Norway", exc)
        return _fetch_weather_met(points)


def _fetch_weather_open_meteo(points, forecast_days=7):
    results = []
    chunk_size = 50
    for start in range(0, len(points), chunk_size):
        chunk = points[start:start + chunk_size]
        payload = _get_json(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": ",".join(str(p[0]) for p in chunk),
                "longitude": ",".join(str(p[1]) for p in chunk),
                "hourly": "wind_speed_10m,rain,snowfall,temperature_2m",
                "wind_speed_unit": "mph",
                "precipitation_unit": "inch",
                "temperature_unit": "fahrenheit",
                "timezone": "UTC",
                "forecast_days": forecast_days,
            },
        )
        locations = payload if isinstance(payload, list) else [payload]
        for location in locations:
            hourly = location.get("hourly", {})
            units = location.get("hourly_units", {})
            snow_unit = units.get("snowfall", "inch")
            by_hour = {}
            times = hourly.get("time", [])
            for i, stamp in enumerate(times):
                by_hour[stamp] = {
                    "wind_mph": (hourly.get("wind_speed_10m") or [None] * len(times))[i] or 0.0,
                    "rain_in_hr": (hourly.get("rain") or [None] * len(times))[i] or 0.0,
                    "snow_in_hr": snowfall_to_inches(
                        (hourly.get("snowfall") or [None] * len(times))[i], snow_unit
                    ),
                    "temp_f": (hourly.get("temperature_2m") or [None] * len(times))[i],
                }
            results.append(by_hour)
    return results


def _weather_met_point(lat, lng):
    """Hourly weather for one point from MET Norway (api.met.no).

    Fallback for when Open-Meteo is rate-limited (its free tier counts
    per IP, and hosted deployments share IPs). Wind comes in m/s,
    precipitation in mm for the next hour, temperature in Celsius.
    The symbol code says whether precipitation is rain or snow.
    """
    payload = _get_json(
        "https://api.met.no/weatherapi/locationforecast/2.0/compact",
        params={"lat": round(lat, 4), "lon": round(lng, 4)},
        attempts=1,
    )
    by_hour = {}
    for entry in payload.get("properties", {}).get("timeseries", []):
        stamp = entry.get("time", "")[:13] + ":00"  # 2027-01-02T11:00
        data = entry.get("data", {})
        instant = data.get("instant", {}).get("details", {})
        next_hour = data.get("next_1_hours") or data.get("next_6_hours") or {}
        precip_mm = next_hour.get("details", {}).get("precipitation_amount") or 0.0
        if data.get("next_1_hours") is None and precip_mm:
            precip_mm = precip_mm / 6  # 6-hour total -> per hour
        symbol = next_hour.get("summary", {}).get("symbol_code", "")
        precip_in = precip_mm / 25.4
        is_snow = "snow" in symbol or "sleet" in symbol
        temp_c = instant.get("air_temperature")
        by_hour[stamp] = {
            "wind_mph": (instant.get("wind_speed") or 0.0) * 2.23694,
            "rain_in_hr": 0.0 if is_snow else precip_in,
            "snow_in_hr": precip_in if is_snow else 0.0,
            "temp_f": None if temp_c is None else temp_c * 9 / 5 + 32,
        }
    return by_hour


def _fetch_weather_met(points):
    """MET Norway for many points, deduped to a ~11 km grid.

    Nearby checkpoints share one request, so a 45-checkpoint trip is
    roughly 30 requests instead of 45, fetched in parallel.
    """
    from concurrent.futures import ThreadPoolExecutor

    unique = {}
    for lat, lng in points:
        unique.setdefault((round(lat, 1), round(lng, 1)), (lat, lng))
    fetched = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {
            pool.submit(_weather_met_point, lat, lng): key
            for key, (lat, lng) in unique.items()
        }
        for future, key in futures.items():
            try:
                fetched[key] = future.result()
            except Exception as exc:
                logger.warning("MET Norway failed for %s: %s", key, exc)
                fetched[key] = {}
    if not any(fetched.values()):
        raise ServiceError("Weather services are unavailable right now.")
    return [fetched[(round(lat, 1), round(lng, 1))] for lat, lng in points]


def weather_at(by_hour, moment):
    """Pick the forecast hour nearest to moment (aware datetime, UTC)."""
    if not by_hour:
        return None
    target = moment.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    if moment.minute >= 30:
        from datetime import timedelta

        target += timedelta(hours=1)
    return by_hour.get(target.strftime("%Y-%m-%dT%H:%M"))
