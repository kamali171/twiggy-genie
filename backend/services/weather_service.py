"""Live weather lookup service powered by Open-Meteo (free, no API key required).

Uses a short in-memory TTL cache and never fabricates weather conditions or hardcodes food lists:
returns attribute-level scoring guidance based purely on temperature and weather conditions.
"""

from __future__ import annotations

import time
from typing import Any

import httpx

from backend.services.safety import CITY_COORDS

_CACHE: dict[tuple[float, float], tuple[float, dict[str, Any]]] = {}
_CACHE_TTL_SECONDS = 900  # 15 minutes

_WMO_CODES: dict[int, tuple[str, str]] = {
    0: ("clear", "Clear sky"),
    1: ("clear", "Mainly clear"),
    2: ("cloudy", "Partly cloudy"),
    3: ("cloudy", "Overcast"),
    45: ("fog", "Foggy"),
    48: ("fog", "Rime fog"),
    51: ("rain", "Light drizzle"),
    53: ("rain", "Moderate drizzle"),
    55: ("rain", "Dense drizzle"),
    56: ("rain", "Light freezing drizzle"),
    57: ("rain", "Freezing drizzle"),
    61: ("rain", "Slight rain"),
    63: ("rain", "Moderate rain"),
    65: ("rain", "Heavy rain"),
    66: ("rain", "Light freezing rain"),
    67: ("rain", "Heavy freezing rain"),
    71: ("cold", "Light snow"),
    73: ("cold", "Moderate snow"),
    75: ("cold", "Heavy snow"),
    80: ("rain", "Slight rain showers"),
    81: ("rain", "Moderate rain showers"),
    82: ("rain", "Heavy rain showers"),
    95: ("thunderstorm", "Thunderstorm"),
    96: ("thunderstorm", "Thunderstorm with slight hail"),
    99: ("thunderstorm", "Thunderstorm with heavy hail"),
}


def get_weather_for_location(
    city: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Fetch current real weather via Open-Meteo; return `available=False` if unreachable."""
    resolved_city = city or "Bengaluru"
    if (lat is None or lng is None) and resolved_city in CITY_COORDS:
        lat, lng = CITY_COORDS[resolved_city]
    if lat is None or lng is None:
        return {"available": False, "city": resolved_city, "reason": "coordinates_missing"}

    cache_key = (round(float(lat), 2), round(float(lng), 2))
    now = time.time()
    cached = _CACHE.get(cache_key)
    if cached and (now - cached[0]) < _CACHE_TTL_SECONDS:
        data = dict(cached[1])
        data["city"] = resolved_city
        data["cached"] = True
        return data

    try:
        resp = httpx.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": round(float(lat), 4),
                "longitude": round(float(lng), 4),
                "current": "temperature_2m,relative_humidity_2m,precipitation,weather_code,wind_speed_10m",
                "timezone": "auto",
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        current = (resp.json() or {}).get("current") or {}
        if "temperature_2m" not in current:
            return {"available": False, "city": resolved_city, "reason": "incomplete_response"}

        code = int(current.get("weather_code", -1))
        temp_c = float(current["temperature_2m"])
        precip = float(current.get("precipitation") or 0.0)
        humidity = current.get("relative_humidity_2m")
        wind = current.get("wind_speed_10m")
        category, label = _WMO_CODES.get(code, ("pleasant", "Mild weather"))

        if precip > 0.2 and category not in ("rain", "thunderstorm"):
            category = "rain"
        elif category in ("clear", "cloudy"):
            if temp_c >= 31:
                category = "hot"
            elif temp_c <= 20:
                category = "cool"
            else:
                category = "pleasant"

        result = {
            "available": True,
            "provider": "open-meteo",
            "city": resolved_city,
            "latitude": round(float(lat), 4),
            "longitude": round(float(lng), 4),
            "temperature_c": round(temp_c, 1),
            "humidity_pct": humidity,
            "precipitation_mm": round(precip, 2),
            "wind_kmh": wind,
            "weather_code": code,
            "condition": label,
            "category": category,
            "cached": False,
        }
        _CACHE[cache_key] = (now, result)
        return result
    except Exception as exc:
        return {
            "available": False,
            "provider": "open-meteo",
            "city": resolved_city,
            "reason": str(exc)[:180],
        }


def recommend_food_profile_for_weather(category: str) -> dict[str, Any]:
    """Return attribute-only scoring guidance for a weather category (no hardcoded dishes)."""
    if category in ("rain", "thunderstorm"):
        return {
            "min_spice": 2,
            "note": "Warm, flavorful dishes with a gentle spice kick suit rainy weather well.",
        }
    if category == "hot":
        return {
            "max_spice": 2,
            "note": "Lighter, milder dishes feel more refreshing in warm weather.",
        }
    if category in ("cool", "cold", "fog"):
        return {
            "min_spice": 2,
            "note": "Hearty, warmly spiced meals help keep things cozy in cool weather.",
        }
    return {
        "note": "Balanced menu picks that match the current weather conditions.",
    }
