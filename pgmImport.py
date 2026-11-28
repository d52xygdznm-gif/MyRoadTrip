from contextlib import closing
from dataclasses import dataclass
import json
import math
import sqlite3
from pathlib import Path

import toga
from toga.dialogs import OpenFileDialog
from toga.style import Pack
from toga.style.pack import COLUMN

try:
    from .pgmParam import database_path
except ImportError:
    from pgmParam import database_path


@dataclass
class ImportSummary:
    destinations_added: int = 0
    destinations_updated: int = 0
    details_added: int = 0
    details_updated: int = 0


def load_routes(path: Path) -> list[tuple[int, str]]:
    with closing(sqlite3.connect(path)) as connection:
        rows = connection.execute(
            """
            SELECT RouteID, RouteName
            FROM tblRoute
            ORDER BY RouteID
            """
        ).fetchall()
    return rows


def _optional_text(value: object, field: str) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValueError(f"Das GeoJSON-Feld {field} muss Text oder leer sein.")
    return value


def _identifier(value: object, field: str) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError(f"Das GeoJSON-Feld {field} muss eine ID enthalten.")
    identifier = str(value).strip()
    if not identifier:
        raise ValueError(f"Das GeoJSON-Feld {field} darf nicht leer sein.")
    return identifier


def _sequence(value: object) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError("Sequence muss eine positive ganze Zahl sein.")
    return value


def _coordinate(value: object, field: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Ungültige Koordinate {field}: {value!r}")
    coordinate = float(value)
    if not math.isfinite(coordinate) or not minimum <= coordinate <= maximum:
        raise ValueError(f"Ungültige Koordinate {field}: {value!r}")
    return coordinate


def _feature_values(feature: object) -> tuple[dict[str, object], int | None]:
    if not isinstance(feature, dict):
        raise ValueError("Jedes GeoJSON-Feature muss ein Objekt sein.")
    properties = feature.get("properties")
    if not isinstance(properties, dict):
        raise ValueError("Ein GeoJSON-Feature enthält keine gültigen properties.")

    destination_id = _identifier(
        properties.get("Destination Number", properties.get("DestCodeID")),
        "Destination Number",
    )
    sequence = _sequence(properties.get("Sequence"))

    geometry = feature.get("geometry")
    longitude = latitude = None
    if geometry is not None:
        if not isinstance(geometry, dict) or geometry.get("type") != "Point":
            raise ValueError(f"Destination {destination_id} hat keine Point-Geometrie.")
        coordinates = geometry.get("coordinates")
        if not isinstance(coordinates, list) or len(coordinates) < 2:
            raise ValueError(f"Destination {destination_id} hat ungültige Koordinaten.")
        longitude = _coordinate(coordinates[0], "Longitude", -180, 180)
        latitude = _coordinate(coordinates[1], "Latitude", -90, 90)

    values = {
        "DestCodeID": destination_id,
        "DestName": _optional_text(properties.get("Name"), "Name"),
        "DestTypeID": _optional_text(
            properties.get("Typ", properties.get("DestTypeID", properties.get("DestTypID"))),
            "Typ",
        ),
        "DestDesc": _optional_text(properties.get("Beschreibung"), "Beschreibung"),
        "DestWebpage": _optional_text(properties.get("Webpage"), "Webpage"),
        "DestRegionID": _optional_text(properties.get("Regionkuerzel"), "Regionkuerzel"),
        "DestLatitude": latitude,
        "DestLongitude": longitude,
        "VisitDate": _optional_text(properties.get("Visit"), "Visit"),
    }
    return values, sequence


def _read_features(geojson_path: Path) -> list[tuple[dict[str, object], int | None]]:
    try:
        payload = json.loads(geojson_path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Ungültige GeoJSON-Datei: {exc}") from exc

    if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection":
        raise ValueError("Die GeoJSON-Datei muss eine FeatureCollection enthalten.")
    features = payload.get("features")
    if not isinstance(features, list):
        raise ValueError("Die GeoJSON-FeatureCollection enthält keine Feature-Liste.")

    parsed = [_feature_values(feature) for feature in features]
    ids = [values["DestCodeID"] for values, _sequence_number in parsed]
    if len(ids) != len(set(ids)):
        raise ValueError("Eine Destination darf in der Importdatei nur einmal vorkommen.")
    sequences = [
        sequence_number
        for _values, sequence_number in parsed
        if sequence_number is not None
    ]
    if len(sequences) != len(set(sequences)):
        raise ValueError("Sequence-Werte müssen in der Importdatei eindeutig sein.")
    return parsed


def import_geojson(path: Path, route_id: int, geojson_path: Path) -> ImportSummary:
    features = _read_features(geojson_path)
    summary = ImportSummary()

    with closing(sqlite3.connect(path)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("BEGIN IMMEDIATE")
        try:
            route = connection.execute(
                "SELECT 1 FROM tblRoute WHERE RouteID = ?",
                (route_id,),
            ).fetchone()
            if route is None:
                raise ValueError("Die ausgewählte Route ist nicht mehr vorhanden.")

            next_sequence = connection.execute(
                """
                SELECT COALESCE(MAX(RouteSequence), 0)
                FROM tblRouteDetail
                WHERE RouteID = ?
                """,
                (route_id,),
            ).fetchone()[0]

            for values, requested_sequence in features:
                destination_id = values["DestCodeID"]
                destination_exists = connection.execute(
                    "SELECT 1 FROM tblDestination WHERE DestCodeID = ?",
                    (destination_id,),
                ).fetchone()

                if destination_exists:
                    connection.execute(
                        """
                        UPDATE tblDestination
                        SET DestName = ?, DestTypeID = ?, DestDesc = ?,
                            DestWebpage = ?, DestRegionID = ?, DestLatitude = ?,
                            DestLongitude = ?
                        WHERE DestCodeID = ?
                        """,
                        (
                            values["DestName"],
                            values["DestTypeID"],
                            values["DestDesc"],
                            values["DestWebpage"],
                            values["DestRegionID"],
                            values["DestLatitude"],
                            values["DestLongitude"],
                            destination_id,
                        ),
                    )
                    summary.destinations_updated += 1
                else:
                    connection.execute(
                        """
                        INSERT INTO tblDestination
                            (DestCodeID, DestName, DestTypeID, DestDesc,
                             DestWebpage, DestRegionID, DestLatitude, DestLongitude)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            values["DestCodeID"],
                            values["DestName"],
                            values["DestTypeID"],
                            values["DestDesc"],
                            values["DestWebpage"],
                            values["DestRegionID"],
                            values["DestLatitude"],
                            values["DestLongitude"],
                        ),
                    )
                    summary.destinations_added += 1

                existing_detail = connection.execute(
                    """
                    SELECT RouteSequence
                    FROM tblRouteDetail
                    WHERE RouteID = ? AND DestCodeID = ?
                    """,
                    (route_id, destination_id),
                ).fetchone()

                if requested_sequence is None and existing_detail is not None:
                    target_sequence = existing_detail[0]
                elif requested_sequence is None:
                    next_sequence += 1
                    target_sequence = next_sequence
                else:
                    target_sequence = requested_sequence

                occupied_detail = connection.execute(
                    """
                    SELECT DestCodeID
                    FROM tblRouteDetail
                    WHERE RouteID = ? AND RouteSequence = ?
                    """,
                    (route_id, target_sequence),
                ).fetchone()
                if occupied_detail is not None and occupied_detail[0] != destination_id:
                    raise ValueError(
                        f"RouteSequence {target_sequence} ist in der ausgewählten "
                        "Route bereits einer anderen Destination zugeordnet."
                    )

                if existing_detail is not None:
                    connection.execute(
                        """
                        UPDATE tblRouteDetail
                        SET RouteSequence = ?, VisitDate = ?
                        WHERE RouteID = ? AND DestCodeID = ?
                        """,
                        (
                            target_sequence,
                            values["VisitDate"],
                            route_id,
                            destination_id,
                        ),
                    )
                    summary.details_updated += 1
                else:
                    connection.execute(
                        """
                        INSERT INTO tblRouteDetail
                            (RouteID, RouteSequence, DestCodeID, VisitDate)
                        VALUES (?, ?, ?, ?)
                        """,
                        (route_id, target_sequence, destination_id, values["VisitDate"]),
                    )
                    summary.details_added += 1

            connection.commit()
        except (ValueError, sqlite3.Error):
            connection.rollback()
            raise

    return summary


class ImportForm:
    """Formular fuer den GeoJSON-Import."""

    def __init__(self, app=None):
        self.app = app
        self.path: Path | None = None
        self.route_ids: dict[str, int] = {}
        self.route_selection = toga.Selection(items=[], style=Pack(flex=1))
        self.status = toga.Label("", style=Pack(padding_top=10))

        self.content = toga.Box(style=Pack(direction=COLUMN, padding=20, flex=1))
        self.content.add(
            toga.Label("Route für den Import", style=Pack(padding_bottom=2))
        )
        self.content.add(self.route_selection)
        self.content.add(
            toga.Button(
                "GeoJSON importieren",
                on_press=self.import_file,
                style=Pack(padding_top=8),
            )
        )
        self.content.add(self.status)
        self.load()

    def load(self):
        try:
            self.path = database_path()
            routes = load_routes(self.path)
            self.route_ids = {
                f"{route_id:02d} - {name or ''}": route_id
                for route_id, name in routes
            }
            self.route_selection.items = list(self.route_ids)
            if not routes:
                self.status.text = "Keine Routen vorhanden."
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.status.text = f"Fehler beim Laden: {exc}"

    async def import_file(self, _widget):
        if self.path is None:
            self.status.text = "Import nicht möglich: Datenbankpfad ungültig."
            return
        if self.app is None:
            self.status.text = "Import nicht möglich: Keine App für die Dateiauswahl."
            return

        route_id = self.route_ids.get(self.route_selection.value)
        if route_id is None:
            self.status.text = "Bitte zuerst eine Route auswählen."
            return

        try:
            geojson_path = await self.app.dialog(
                OpenFileDialog(
                    "GeoJSON-Datei für den Import auswählen",
                    initial_directory=Path(__file__).resolve().parent,
                    file_types=["geojson", "json"],
                )
            )
            if geojson_path is None:
                self.status.text = "Import abgebrochen."
                return

            summary = import_geojson(self.path, route_id, Path(geojson_path))
            self.status.text = (
                f"Import abgeschlossen: {summary.destinations_added} Destination(s) "
                f"angelegt, {summary.destinations_updated} aktualisiert; "
                f"{summary.details_added} Routendetail(s) ergänzt, "
                f"{summary.details_updated} aktualisiert."
            )
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.status.text = f"Fehler beim Import: {exc}"


def build(app=None) -> toga.Widget:
    """Einstiegspunkt fuers Hauptmenue (app.py)."""
    return ImportForm(app=app).content


class ImportApp(toga.App):
    """Standalone-Start wie bisher: python pgmImport.py"""

    def startup(self):
        self.main_window = toga.MainWindow(title="GeoJSON-Import")
        self.main_window.content = build(self)
        self.main_window.show()


def main():
    return ImportApp("pgmImport", "org.myroadtrip.pgmimport")


if __name__ == "__main__":
    main().main_loop()
