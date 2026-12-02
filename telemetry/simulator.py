"""SIMULATED drone telemetry. No real drone hardware is connected.

Every record carries ``source="simulated"`` and explicit ``location_source`` provenance
so it is never confused with real hardware data or verified real-world locations.
"""
from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta

VALID_STATUSES = {"Docked", "Flying", "Hovering", "Moving", "Returning", "Landing", "Offline"}
LOCATION_SOURCES = {
    "telemetry_provided",
    "configured_zone",
    "simulated",
    "inferred",
    "unknown",
}

# Default configurable zone coordinates (name -> (lat, lon)).
# These are simulated/configured site coordinates, not automatically verified real-world GPS.
DEFAULT_ZONES: dict[str, tuple[float, float]] = {
    "Main Gate": (17.3850, 78.4860),
    "Parking Area": (17.3856, 78.4868),
    "Building Entrance": (17.3853, 78.4863),
    "Restricted Zone": (17.3860, 78.4857),
    "Perimeter Fence": (17.3862, 78.4854),
    "Loading Area": (17.3848, 78.4870),
    "Storage Yard": (17.3846, 78.4872),
}


class TelemetryValidationError(ValueError):
    pass


@dataclass(frozen=True)
class TelemetryRecord:
    timestamp: datetime
    latitude: float
    longitude: float
    altitude: float
    location: str
    drone_status: str
    speed: float | None = None
    heading: float | None = None
    source: str = "simulated"
    battery_pct: float | None = None
    location_source: str = "simulated"

    def __post_init__(self) -> None:
        if not isinstance(self.timestamp, datetime):
            raise TelemetryValidationError("timestamp must be a datetime")
        if not -90 <= self.latitude <= 90:
            raise TelemetryValidationError(f"latitude out of range: {self.latitude}")
        if not -180 <= self.longitude <= 180:
            raise TelemetryValidationError(f"longitude out of range: {self.longitude}")
        if self.altitude < 0:
            raise TelemetryValidationError(f"altitude must be >= 0: {self.altitude}")
        if not self.location or not self.location.strip():
            raise TelemetryValidationError("location must be non-empty")
        if self.drone_status not in VALID_STATUSES:
            raise TelemetryValidationError(f"invalid drone_status: {self.drone_status}")
        if self.speed is not None and self.speed < 0:
            raise TelemetryValidationError("speed must be >= 0")
        if self.heading is not None and not 0 <= self.heading < 360:
            raise TelemetryValidationError("heading must be in [0, 360)")
        if self.battery_pct is not None and not 0 <= self.battery_pct <= 100:
            raise TelemetryValidationError("battery_pct must be in [0, 100]")
        if self.location_source not in LOCATION_SOURCES:
            raise TelemetryValidationError(f"invalid location_source: {self.location_source}")

    def to_dict(self) -> dict:
        d = asdict(self)
        d["timestamp"] = self.timestamp.isoformat()
        return d


def _bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    dlat, dlon = lat2 - lat1, lon2 - lon1
    if abs(dlat) < 1e-12 and abs(dlon) < 1e-12:
        return 0.0
    ang = math.degrees(math.atan2(dlon, dlat)) % 360.0
    return round(ang, 1)


def generate_telemetry(
    start: datetime,
    duration_seconds: int,
    interval_seconds: float = 1.0,
    seed: int | None = None,
    zones: dict[str, tuple[float, float]] | None = None,
    dwell_seconds: int = 30,
    location_source: str = "simulated",
) -> list[TelemetryRecord]:
    """Generate a coherent simulated patrol over ``zones``. Deterministic when ``seed`` is given."""
    if duration_seconds <= 0 or interval_seconds <= 0:
        raise TelemetryValidationError("duration and interval must be > 0")
    if location_source not in LOCATION_SOURCES:
        raise TelemetryValidationError(f"invalid location_source: {location_source}")
    zones = zones or DEFAULT_ZONES
    if not zones:
        raise TelemetryValidationError("at least one zone is required")
    rng = random.Random(seed)
    names = list(zones)
    records: list[TelemetryRecord] = []
    steps = int(duration_seconds / interval_seconds)
    transit_seconds = min(6, max(2, dwell_seconds // 5)) if len(names) > 1 else 0

    cur_lat, cur_lon = zones[names[0]]
    cur_alt = 24.5 + rng.uniform(-0.5, 0.5)
    cur_heading = round(rng.uniform(0, 359.9), 1)
    battery = 96.0 - rng.uniform(0.0, 4.0)

    for i in range(steps + 1):
        t = i * interval_seconds
        zone_idx = int(t // dwell_seconds) % len(names)
        in_zone_t = t % dwell_seconds
        name = names[zone_idx]
        target_lat, target_lon = zones[name]

        # Smooth transition between zones at the start of a new zone segment
        if len(names) > 1 and zone_idx > 0 and in_zone_t < transit_seconds:
            status = "Moving"
            frac = (in_zone_t + interval_seconds) / max(transit_seconds, 1)
            frac = min(1.0, max(0.15, frac))
            next_lat = cur_lat + (target_lat - cur_lat) * frac
            next_lon = cur_lon + (target_lon - cur_lon) * frac
            cur_heading = _bearing_deg(cur_lat, cur_lon, target_lat, target_lon)
            speed = round(3.2 + rng.uniform(-0.4, 0.6), 2)
            cur_lat, cur_lon = next_lat, next_lon
        elif len(names) > 1 and i >= max(1, steps - 2) and steps >= 10:
            status = "Returning" if i < steps else "Landing"
            cur_lat += (target_lat - cur_lat) * 0.25 + rng.uniform(-0.000004, 0.000004)
            cur_lon += (target_lon - cur_lon) * 0.25 + rng.uniform(-0.000004, 0.000004)
            speed = round(1.8 if status == "Returning" else 0.4, 2)
            cur_heading = (cur_heading + rng.uniform(-4.0, 4.0)) % 360.0
        else:
            status = "Hovering"
            # Gentle coherent hover drift around the zone anchor
            cur_lat += (target_lat - cur_lat) * 0.3 + rng.uniform(-0.000005, 0.000005)
            cur_lon += (target_lon - cur_lon) * 0.3 + rng.uniform(-0.000005, 0.000005)
            speed = round(max(0.0, 0.25 + rng.uniform(-0.15, 0.25)), 2)
            cur_heading = (cur_heading + rng.uniform(-5.0, 5.0)) % 360.0

        alt_target = 18.0 if status == "Landing" else 25.0
        cur_alt = max(1.0, cur_alt + (alt_target - cur_alt) * 0.2 + rng.uniform(-0.2, 0.2))
        battery = max(5.0, battery - 0.04 * interval_seconds)

        records.append(TelemetryRecord(
            timestamp=start + timedelta(seconds=t),
            latitude=round(cur_lat, 6),
            longitude=round(cur_lon, 6),
            altitude=round(cur_alt, 1),
            location=name,
            drone_status=status,
            speed=speed,
            heading=round(cur_heading, 1),
            source="simulated",
            battery_pct=round(battery, 1),
            location_source=location_source,
        ))
    return records


def associate(
    timestamp: datetime,
    records: list[TelemetryRecord],
    tolerance_seconds: float = 2.0,
) -> TelemetryRecord | None:
    """Return the record nearest in time within tolerance, else None (missing telemetry)."""
    if not records:
        return None
    best = min(records, key=lambda r: abs((r.timestamp - timestamp).total_seconds()))
    if abs((best.timestamp - timestamp).total_seconds()) > tolerance_seconds:
        return None
    return best
