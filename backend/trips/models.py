from django.db import models


class Trip(models.Model):
    origin_label = models.CharField(max_length=300)
    origin_lat = models.FloatField()
    origin_lng = models.FloatField()
    destination_label = models.CharField(max_length=300)
    destination_lat = models.FloatField()
    destination_lng = models.FloatField()
    departure_at = models.DateTimeField()
    load_lb = models.FloatField()
    recommended_route_id = models.IntegerField(null=True, blank=True)
    warnings = models.JSONField(default=list)
    heatmap = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class RouteOption(models.Model):
    trip = models.ForeignKey(Trip, related_name="routes", on_delete=models.CASCADE)
    label = models.CharField(max_length=20)
    distance_mi = models.FloatField()
    duration_min = models.IntegerField()
    arrival_at = models.DateTimeField()
    geometry = models.JSONField()
    summary = models.JSONField(default=dict)


class Checkpoint(models.Model):
    route = models.ForeignKey(RouteOption, related_name="checkpoints", on_delete=models.CASCADE)
    mile = models.FloatField()
    lat = models.FloatField()
    lng = models.FloatField()
    eta = models.DateTimeField()
    segment_mi = models.FloatField()
    wind_mph = models.FloatField(null=True, blank=True)
    rain_in_hr = models.FloatField(null=True, blank=True)
    snow_in_hr = models.FloatField(null=True, blank=True)
    temp_f = models.FloatField(null=True, blank=True)
    risk = models.CharField(max_length=20)
    score = models.IntegerField(null=True, blank=True)
    reason = models.CharField(max_length=200)


class GeocodeCache(models.Model):
    query = models.CharField(max_length=300, unique=True)
    label = models.CharField(max_length=300)
    lat = models.FloatField()
    lng = models.FloatField()
    created_at = models.DateTimeField(auto_now_add=True)
