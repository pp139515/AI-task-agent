"""Weather tool - uses Open-Meteo (free, no API key required)."""
import requests

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

WEATHER_CODES = {
    0: "clear sky", 1: "mostly clear", 2: "partly cloudy", 3: "overcast",
    45: "fog", 48: "depositing rime fog",
    51: "light drizzle", 53: "drizzle", 55: "dense drizzle",
    56: "light freezing drizzle", 57: "dense freezing drizzle",
    61: "slight rain", 63: "rain", 65: "heavy rain",
    66: "light freezing rain", 67: "heavy freezing rain",
    71: "slight snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "rain showers", 81: "rain showers", 82: "violent rain showers",
    85: "slight snow showers", 86: "heavy snow showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with heavy hail",
}

US_STATES = {
    "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR", "California": "CA",
    "Colorado": "CO", "Connecticut": "CT", "Delaware": "DE", "Florida": "FL", "Georgia": "GA",
    "Hawaii": "HI", "Idaho": "ID", "Illinois": "IL", "Indiana": "IN", "Iowa": "IA", "Kansas": "KS",
    "Kentucky": "KY", "Louisiana": "LA", "Maine": "ME", "Maryland": "MD", "Massachusetts": "MA",
    "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS", "Missouri": "MO", "Montana": "MT",
    "Nebraska": "NE", "Nevada": "NV", "New Hampshire": "NH", "New Jersey": "NJ", "New Mexico": "NM",
    "New York": "NY", "North Carolina": "NC", "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK",
    "Oregon": "OR", "Pennsylvania": "PA", "Rhode Island": "RI", "South Carolina": "SC",
    "South Dakota": "SD", "Tennessee": "TN", "Texas": "TX", "Utah": "UT", "Vermont": "VT",
    "Virginia": "VA", "Washington": "WA", "West Virginia": "WV", "Wisconsin": "WI", "Wyoming": "WY",
    "District of Columbia": "DC",
}
COUNTRY_NICKNAMES = {"US": "USA", "GB": "UK"}


def _get(url: str, params: dict) -> dict:
    resp = requests.get(url, params=params, timeout=10)
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if not resp.ok or data.get("error"):
        raise RuntimeError(f"Weather service error: {data.get('reason') or f'HTTP {resp.status_code}'}")
    return data


def _describe(place: dict) -> str:
    return ", ".join(p for p in (place["name"], place.get("admin1"), place.get("country")) if p)


def _regions(place: dict) -> set[str]:
    """Every name a place's state or country goes by, e.g. California, CA, United States, US and USA."""
    country_code = place.get("country_code")
    names = [place.get("admin1"), place.get("admin2"), place.get("country"), country_code]
    names.append(COUNTRY_NICKNAMES.get(country_code))
    if country_code == "US":
        names.append(US_STATES.get(place.get("admin1")))
    return {name.casefold() for name in names if name}


def _find_place(location: str) -> dict:
    """Finds e.g. 'Long Beach, California' or 'Long Beach, CA'. The service only searches by
    the place's own name, so anything after the first comma is matched against the results."""
    name, *qualifiers = [part.strip() for part in location.split(",") if part.strip()] or [""]
    places = _get(GEOCODE_URL, {"name": name, "count": 100}).get("results") or []
    if not places:
        raise ValueError(f"Could not find a location matching '{location}'.")

    for place in places:
        if all(q.casefold() in _regions(place) for q in qualifiers):
            return place

    options = "; ".join(dict.fromkeys(_describe(p) for p in places[:5]))
    raise ValueError(f"No exact match for '{location}'. Use full state and country names. Closest matches: {options}.")


def get_weather(location: str) -> dict:
    """Get current weather + a 7-day forecast for a location name (city, or 'city, state or country')."""
    place = _find_place(location)
    forecast = _get(FORECAST_URL, {
        "latitude": place["latitude"],
        "longitude": place["longitude"],
        "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "forecast_days": 7,
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "timezone": "auto",
    })
    current, daily = forecast["current"], forecast["daily"]

    return {
        "location": _describe(place),
        "condition": WEATHER_CODES.get(current["weather_code"], "unknown"),
        "temperature_f": current["temperature_2m"],
        "feels_like_f": current["apparent_temperature"],
        "wind_mph": current["wind_speed_10m"],
        "daily": [
            {
                "date": date,
                "condition": WEATHER_CODES.get(code, "unknown"),
                "high_f": high,
                "low_f": low,
                "precipitation_chance_pct": precipitation,
            }
            for date, code, high, low, precipitation in zip(
                daily["time"],
                daily["weather_code"],
                daily["temperature_2m_max"],
                daily["temperature_2m_min"],
                daily["precipitation_probability_max"],
            )
        ],
    }
