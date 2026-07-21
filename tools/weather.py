"""Weather tool - uses Open-Meteo (free, no API key required)."""
import requests

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

WEATHER_CODES = {
    0: "clear sky", 1: "mostly clear", 2: "partly cloudy", 3: "overcast",
    45: "fog", 48: "depositing rime fog",
    51: "light drizzle", 53: "drizzle", 55: "dense drizzle",
    61: "slight rain", 63: "rain", 65: "heavy rain",
    71: "slight snow", 73: "snow", 75: "heavy snow",
    80: "rain showers", 81: "rain showers", 82: "violent rain showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with heavy hail",
}


def get_weather(location: str) -> dict:
    """Get current weather + today's forecast for a location name (city, or 'city, country')."""
    geo = requests.get(GEOCODE_URL, params={"name": location, "count": 1}, timeout=10).json()
    results = geo.get("results")
    if not results:
        return {"error": f"Could not find a location matching '{location}'."}

    place = results[0]
    lat, lon = place["latitude"], place["longitude"]

    forecast = requests.get(
        FORECAST_URL,
        params={
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "temperature_unit": "fahrenheit",
            "wind_speed_unit": "mph",
            "timezone": "auto",
        },
        timeout=10,
    ).json()

    current = forecast.get("current", {})
    daily = forecast.get("daily", {})
    code = current.get("weather_code")

    return {
        "location": f"{place['name']}, {place.get('admin1', '')} {place.get('country', '')}".strip(),
        "condition": WEATHER_CODES.get(code, "unknown"),
        "temperature_f": current.get("temperature_2m"),
        "feels_like_f": current.get("apparent_temperature"),
        "wind_mph": current.get("wind_speed_10m"),
        "today_high_f": daily.get("temperature_2m_max", [None])[0],
        "today_low_f": daily.get("temperature_2m_min", [None])[0],
        "precipitation_chance_pct": daily.get("precipitation_probability_max", [None])[0],
    }
