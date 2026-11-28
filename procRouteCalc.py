"""Berechnet die Entfernungen auf einem Road Trip."""

import asyncio
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
from collections.abc import Callable

try:
    from .procLibrary import add_days_to_date, get_route_info
except ImportError:
    from procLibrary import add_days_to_date, get_route_info


SCRIPT_DIR = Path(__file__).resolve().parent
PARAMETER_FILE = SCRIPT_DIR / "parameter.txt"


def read_parameters() -> Path:
    database_name = None
    for line in PARAMETER_FILE.read_text(encoding="utf-8-sig").splitlines():
        parts = line.split(None, 1)
        if len(parts) < 2:
            continue
        key, value = parts[0].lower(), parts[1].strip()
        if key == "database":
            database_name = Path(value)

    if database_name is None:
        raise ValueError(f"Kein Datenbankname in {PARAMETER_FILE} gefunden.")
    database_path = database_name if database_name.is_absolute() else SCRIPT_DIR / database_name
    return database_path


def load_trip_parameters(database_path: Path) -> tuple[float, float, int, str]:
    with closing(sqlite3.connect(database_path)) as connection, connection:
        rows = connection.execute(
            """
            SELECT MaxDistPerDay, RestDayEveryXDays, MaxRideTimePerDay, APIKey
            FROM tblParam
            """
        ).fetchall()

    if len(rows) != 1 or any(value is None for value in rows[0]):
        raise ValueError(
            "Genau ein vollstaendiger Parametersatz muss in tblParam vorhanden sein."
        )
    max_dist_per_day, rest_days_every_x_days, max_ride_time_per_day, api_key = rows[0]
    if max_dist_per_day <= 0 or max_ride_time_per_day <= 0 or rest_days_every_x_days <= 0:
        raise ValueError("MaxDistPerDay, MaxRideTimePerDay und RestDayEveryXDays muessen groesser als 0 sein.")
    if not api_key.strip():
        raise ValueError("Der OpenRouteService-API-Key muss in den Parametern gesetzt sein.")
    return (
        float(max_dist_per_day),
        float(max_ride_time_per_day),
        int(rest_days_every_x_days),
        api_key,
    )


def calculate_travel_days(
    distance: float, duration_seconds: float, max_km_per_day: float, max_hours_per_day: float
) -> int:
    """Berechnet die Reisetage nach Entfernung oder Dauer der Strecke."""
    if distance > max_km_per_day:
        return int(abs(distance / max_km_per_day + 0.5))
    if duration_seconds > max_hours_per_day * 60 * 60:
        return int(abs(duration_seconds / (max_hours_per_day * 60 * 60) + 0.5))
    return 1


def update_total_travel_days(
    total_travel_days: int,
    travel_days: int,
    relax_days: object,
    rest_days_every_x_days: int,
) -> tuple[int, int]:
    """Aktualisiert die kumulierten Reisetage und plant bei Bedarf einen Resttag ein."""
    total_travel_days += travel_days
    rest_days = 0
    if total_travel_days >= rest_days_every_x_days:
        rest_days = int(abs(total_travel_days / rest_days_every_x_days + 0.5))
        total_travel_days = 0

    if relax_days not in (None, "") and float(relax_days) >= 0:
        total_travel_days = 0

    return total_travel_days, rest_days


def set_trip_start_date(connection: sqlite3.Connection, trip_code: int) -> None:
    trip = connection.execute(
        "SELECT RouteStartDate FROM tblRoute WHERE RouteID = ?",
        (trip_code,),
    ).fetchone()
    if trip is None:
        raise ValueError(f"Road Trip {trip_code} wurde nicht gefunden.")

    first_detail = connection.execute(
        """
        SELECT rowid
        FROM tblRouteDetail
        WHERE RouteID = ?
        ORDER BY RouteSequence, rowid
        LIMIT 1
        """,
        (trip_code,),
    ).fetchone()
    if first_detail is not None:
        connection.execute(
            "UPDATE tblRouteDetail SET VisitDate = ? WHERE rowid = ?",
            (trip[0], first_detail[0]),
        )


def calculate_visit_dates(connection: sqlite3.Connection, trip_code: int) -> None:
    rows = [list(row) for row in connection.execute(
        """
        SELECT rowid, VisitDate, RestDays, TravelDays, RelaxDays, Reservation
        FROM tblRouteDetail
        WHERE RouteID = ?
        ORDER BY RouteSequence, rowid
        """,
        (trip_code,),
    ).fetchall()]

    for current_index in range(1, len(rows)):
        current = rows[current_index - 1]
        following = rows[current_index]
        current_date = current[1]
        following_row_id = following[0]
        following_date = following[1]
        following_reserved = following[5]
        has_following_date = following_date not in (None, "", 0)
        if following_reserved and has_following_date:
            continue
        if current_date in (None, "", 0):
            raise ValueError(f"Kein Visitdate fuer das Reiseziel {current[0]} vorhanden.")

       # day_values = current[2:5]
        # day_values = following[2:5]
        # days_to_add = sum(0 if value in (None, "") else int(float(value)) for value in day_values)
        day_rest_days = 0 if following[2] in (None, "") else int(float(following[2]))
        day_travel_days = 0 if following[3] in (None, "") else int(float(following[3]))
        day_relax_days = 0 if current[4] in (None, "") else int(float(current[4]))
        days_to_add = day_rest_days + day_travel_days + day_relax_days
        visit_date = add_days_to_date(str(current_date), days_to_add)

  

        connection.execute(
            """
            UPDATE tblRouteDetail
            SET VisitDate = ?
            WHERE RouteID = ? AND rowid = ?
            """,
            (visit_date, trip_code, following_row_id),
        )
        rows[current_index][1] = visit_date


async def calculate_distances(
    database_path: Path,
    APIKey: str,
    trip_code: int,
    max_dist_per_day: float,
    max_ride_time_per_day: float,
    rest_days_every_x_days: int,
    on_progress: Callable[[str], None] | None = None,
) -> tuple[int, list[str]]:
    """Berechnet jede Strecke zwischen zwei aufeinanderfolgenden Reisezielen."""
    errors: list[str] = []
    updated = 0
    with closing(sqlite3.connect(database_path)) as connection, connection:
        set_trip_start_date(connection, trip_code)
        rows = connection.execute(
            """
                 SELECT detail.DestCodeID, detail.RouteSequence, detail.RelaxDays,
                   start_destination.DestLatitude, start_destination.DestLongitude
            FROM tblRouteDetail AS detail
            LEFT JOIN tblDestination AS start_destination
                ON start_destination.DestCodeID = detail.DestCodeID
            WHERE detail.RouteID = ?
            ORDER BY detail.RouteSequence, detail.rowid
            """,
            (trip_code,),
        ).fetchall()

        total_travel_days = 0
        for current, following in zip(rows, rows[1:]):
            current_code, _, _, start_lat, start_lon = current
            following_code, _, relax_days, end_lat, end_lon = following
            if on_progress is not None:
                on_progress(f"System arbeitet an ID {current_code}.")
            await asyncio.sleep(0)

            if None in (start_lat, start_lon, end_lat, end_lon):
                errors.append(f"Koordinaten fehlen fuer {current_code} oder {following_code}.")
                continue
            try:
                route = await asyncio.to_thread(
                    get_route_info,
                    APIKey,
                    start_lon,
                    start_lat,
                    end_lon,
                    end_lat,
                )
                distance_km = round(float(route["distance_km"]))
                travel_days = calculate_travel_days(
                    distance_km,
                    float(route["duration_seconds"]),
                    max_dist_per_day,
                    max_ride_time_per_day,
                )
                total_travel_days, rest_days = update_total_travel_days(
                    total_travel_days,
                    travel_days,
                    relax_days,
                    rest_days_every_x_days,
                )
                connection.execute(
                    """
                    UPDATE tblRouteDetail
                    SET Distance = ?, Duration = ?, TravelDays = ?, RestDays = ?
                    WHERE RouteID = ? AND DestCodeID  = ?
                    """,
                    (
                        distance_km,
                        route["duration_seconds"],
                        travel_days,
                        rest_days,
                        trip_code,
                        following_code,
                    ),
                )
                updated += 1
            except (RuntimeError, ValueError, sqlite3.Error) as error:
                errors.append(f"Fehler fuer {following_code}: {error}")
        try:
            calculate_visit_dates(connection, trip_code)
        except (ValueError, sqlite3.Error) as error:
            errors.append(f"Fehler bei der Visitdate-Berechnung: {error}")
    return updated, errors


async def calculate_route(
    database_path: Path,
    trip_code: int,
    on_progress: Callable[[str], None] | None = None,
) -> tuple[int, list[str]]:
    """Berechnet die Strecken einer Route anhand der gespeicherten Parameter."""
    (
        max_dist_per_day,
        max_ride_time_per_day,
        rest_days_every_x_days,
        api_key,
    ) = load_trip_parameters(database_path)
    return await calculate_distances(
        database_path,
        api_key,
        trip_code,
        max_dist_per_day,
        max_ride_time_per_day,
        rest_days_every_x_days,
        on_progress,
    )


def main(trip_code: int) -> int:
    database_path = read_parameters()
    updated, errors = asyncio.run(calculate_route(database_path, trip_code))
    print(f"{updated} Strecke(n) aktualisiert.")
    for error in errors:
        print(error, file=sys.stderr)
    return 1 if errors and updated == 0 else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Aufruf: procRouteCalc.py TRIPCODE")
    try:
        raise SystemExit(main(int(sys.argv[1])))
    except (OSError, ValueError, sqlite3.Error, RuntimeError) as error:
        print(f"Routenberechnung fehlgeschlagen: {error}", file=sys.stderr)
        raise SystemExit(1)