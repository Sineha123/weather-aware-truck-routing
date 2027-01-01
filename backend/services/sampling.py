"""Checkpoint placement along a route polyline and ETA interpolation."""

import math
from datetime import timedelta

EARTH_RADIUS_MI = 3958.8


def haversine_mi(a, b):
    lat1, lng1 = map(math.radians, a)
    lat2, lng2 = map(math.radians, b)
    dlat = lat2 - lat1
    dlng = lng2 - lng1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(math.sqrt(h))


def spacing_for(distance_mi):
    """Checkpoint spacing from the brief's 10 / 25 / 50 mile options."""
    if distance_mi < 250:
        return 10
    if distance_mi <= 750:
        return 25
    return 50


def cumulative_distances(geometry):
    """geometry: list of [lat, lng]. Returns cumulative miles per vertex."""
    distances = [0.0]
    for prev, cur in zip(geometry, geometry[1:]):
        distances.append(distances[-1] + haversine_mi(prev, cur))
    return distances


def point_at_mile(geometry, cumulative, mile):
    if mile <= 0:
        return geometry[0]
    if mile >= cumulative[-1]:
        return geometry[-1]
    lo, hi = 0, len(cumulative) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if cumulative[mid] < mile:
            lo = mid + 1
        else:
            hi = mid
    index = lo
    seg_start, seg_end = cumulative[index - 1], cumulative[index]
    fraction = 0.0 if seg_end == seg_start else (mile - seg_start) / (seg_end - seg_start)
    lat = geometry[index - 1][0] + fraction * (geometry[index][0] - geometry[index - 1][0])
    lng = geometry[index - 1][1] + fraction * (geometry[index][1] - geometry[index - 1][1])
    return [lat, lng]


def build_checkpoints(geometry, distance_mi, duration_min, departure_at):
    """Place checkpoints and estimate arrival time at each one.

    ETA assumes the route's average speed (duration spread evenly over
    distance). Segment miles: each checkpoint represents the stretch from
    its mile marker to the next checkpoint (the last one represents the
    final partial stretch back to the previous marker is not double
    counted; instead the destination checkpoint represents 0 extra miles
    and the previous checkpoint's segment covers up to the destination).
    """
    spacing = spacing_for(distance_mi)
    cumulative = cumulative_distances(geometry)
    miles = []
    mile = 0.0
    while mile < distance_mi:
        miles.append(round(mile, 1))
        mile += spacing
    if not miles or miles[-1] != round(distance_mi, 1):
        miles.append(round(distance_mi, 1))

    checkpoints = []
    for index, marker in enumerate(miles):
        lat, lng = point_at_mile(geometry, cumulative, marker)
        fraction = marker / distance_mi if distance_mi else 0
        eta = departure_at + timedelta(minutes=duration_min * fraction)
        if index + 1 < len(miles):
            segment = miles[index + 1] - marker
        else:
            segment = 0.0
        checkpoints.append(
            {
                "mile": marker,
                "lat": round(lat, 5),
                "lng": round(lng, 5),
                "eta": eta,
                "segment_mi": round(segment, 1),
                "spacing_mi": spacing,
            }
        )
    return checkpoints
