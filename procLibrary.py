"""Gemeinsame Routinen fuer MyRoadTrip."""

from datetime import datetime, timedelta
import json
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def add_days_to_date(date_value: str, days: int) -> str:
    """Fuegt einem Datum im Format TT.MM.JJJJ eine Anzahl Tage hinzu."""
    try:
        parsed_date = datetime.strptime(date_value, "%d.%m.%Y")
    except (TypeError, ValueError) as error:
        raise ValueError("Das Datum muss im Format TT.MM.JJJJ angegeben werden.") from error

    if parsed_date.strftime("%d.%m.%Y") != date_value:
        raise ValueError("Das Datum muss im Format TT.MM.JJJJ angegeben werden.")

    compact_date = parsed_date.strftime("%Y%m%d")
    result_date = datetime.strptime(compact_date, "%Y%m%d") + timedelta(days=days)
    return result_date.strftime("%d.%m.%Y")


def get_route_info(api_key: str, start_lon: object, start_lat: object,
                   end_lon: object, end_lat: object) -> dict[str, object]:
    """Liest Distanz und Dauer fuer eine Strecke von OpenRouteService."""
    query = urlencode({
        "api_key": api_key,
        "start": f"{start_lon},{start_lat}",
        "end": f"{end_lon},{end_lat}",
        "instructions": "false",
        "geometry": "false",
    })
    request = Request(
        f"https://api.heigit.org/openrouteservice/v2/directions/driving-car?{query}",
        headers={"Accept": "application/geo+json"},
    )

    try:
        try:
            with urlopen(request, timeout=10) as response:
                body = response.read().decode("utf-8")
        except HTTPError as error:
            details = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"OpenRouteService HTTP-Fehler ({error.code}): {details}") from error
        except URLError as error:
            raise RuntimeError(f"Netzwerkfehler: {error.reason}") from error
    finally:
        time.sleep(2)

    try:
        payload = json.loads(body)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"Ungueltige JSON-Antwort: {error}") from error

    distance_meters: float | None = None
    duration_seconds: float | None = None
    routes = payload.get("routes", [])
    if routes and "summary" in routes[0]:
        summary = routes[0]["summary"]
        distance_meters = summary.get("distance")
        duration_seconds = summary.get("duration")
    else:
        features = payload.get("features", [])
        if features:
            segments = features[0].get("properties", {}).get("segments", [])
            if segments:
                if any("distance" not in segment or "duration" not in segment for segment in segments):
                    raise RuntimeError(f"Unerwartetes OpenRouteService-Segment: {body}")
                distance_meters = sum(segment["distance"] for segment in segments)
                duration_seconds = sum(segment["duration"] for segment in segments)

    if distance_meters is None or duration_seconds is None:
        raise RuntimeError(f"Unerwartete OpenRouteService-Antwort: {body}")

    duration_minutes = round(duration_seconds / 60)
    return {
        "distance_km": distance_meters / 1000,
        "duration_seconds": duration_seconds,
        "duration_minutes": duration_minutes,
        "duration_text": f"{duration_minutes // 60} Std. {duration_minutes % 60:02d} Min.",
    }