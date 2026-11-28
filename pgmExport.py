from contextlib import closing
import json
import math
import sqlite3
from pathlib import Path

import toga
from toga.dialogs import SelectFolderDialog
from toga.style import Pack
from toga.style.pack import COLUMN

try:
    from .pgmParam import database_path
except ImportError:
    from pgmParam import database_path


def load_routes(path: Path) -> list[tuple[int, str]]:
    with closing(sqlite3.connect(path)) as connection:
        rows = connection.execute(
            """
            SELECT RouteID, RouteName
            FROM tblRoute
            WHERE RouteID BETWEEN 0 AND 99
            ORDER BY RouteID
            """
        ).fetchall()
    return rows


def _validate_route_id(route_id: str) -> int:
    if (
        not isinstance(route_id, str)
        or len(route_id) != 2
        or not route_id.isascii()
        or not route_id.isdigit()
    ):
        raise ValueError("Die RouteID muss aus genau zwei Ziffern bestehen.")
    return int(route_id)


def _coordinate(value: object, field: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Ungültiger Geodatenwert in {field}: {value!r}")
    coordinate = float(value)
    if not math.isfinite(coordinate) or not minimum <= coordinate <= maximum:
        raise ValueError(f"Ungültiger Geodatenwert in {field}: {value!r}")
    return coordinate


def export_route(
    path: Path,
    route_id: str,
    output_dir: Path | None = None,
) -> Path:
    numeric_route_id = _validate_route_id(route_id)
    with closing(sqlite3.connect(path)) as connection:
        route = connection.execute(
            "SELECT RouteID FROM tblRoute WHERE RouteID = ?",
            (numeric_route_id,),
        ).fetchone()
        if route is None:
            raise ValueError(f"Die Route {route_id} ist nicht vorhanden.")

        rows = connection.execute(
            """
            SELECT
                rd.RouteID,
                rd.RouteSequence,
                rd.DestCodeID,
                rd.VisitDate,
                d.DestName,
                d.DestTypeID,
                d.DestDesc,
                d.DestWebpage,
                d.DestRegionID,
                d.DestLatitude,
                d.DestLongitude
            FROM tblRouteDetail AS rd
            LEFT JOIN tblDestination AS d ON d.DestCodeID = rd.DestCodeID
            WHERE rd.RouteID = ?
            ORDER BY rd.RouteSequence
            """,
            (numeric_route_id,),
        ).fetchall()

    features = []
    for row in rows:
        (
            row_route_id,
            sequence,
            destination_id,
            visit_date,
            name,
            destination_type,
            description,
            webpage,
            region_id,
            latitude,
            longitude,
        ) = row

        if latitude is None or longitude is None:
            geometry = None
        else:
            geometry = {
                "type": "Point",
                "coordinates": [
                    _coordinate(longitude, "DestLongitude", -180, 180),
                    _coordinate(latitude, "DestLatitude", -90, 90),
                ],
            }

        features.append(
            {
                "type": "Feature",
                "geometry": geometry,
                "properties": {
                    "RouteID": row_route_id,
                    "Sequence": sequence,
                    "Destination Number": destination_id,
                    "Visit": visit_date,
                    "Name": name,
                    "Typ": destination_type,
                    "Beschreibung": description,
                    "Webpage": webpage,
                    "Regionkuerzel": region_id,
                },
            }
        )

    geojson = {"type": "FeatureCollection", "features": features}
    destination_dir = output_dir or Path(__file__).resolve().parent
    output_path = destination_dir / f"Exp_{route_id}.geojson"
    output_path.write_text(
        json.dumps(geojson, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return output_path


class ExportForm:
    """Formular fuer den Routenexport (ohne eigene App, einbettbar)."""

    def __init__(self, app=None):
        self.app = app
        self.path = None
        self.route_ids: dict[str, str] = {}
        self.route_selection = toga.Selection(items=[], style=Pack(flex=1))
        self.status = toga.Label("", style=Pack(padding_top=10))

        self.content = toga.Box(style=Pack(direction=COLUMN, padding=20, flex=1))
        field = toga.Box(style=Pack(direction=COLUMN, padding_bottom=8))
        field.add(toga.Label("Zu exportierende Route", style=Pack(padding_bottom=2)))
        field.add(self.route_selection)
        self.content.add(field)
        self.content.add(
            toga.Button(
                "GeoJSON exportieren",
                on_press=self.export,
                style=Pack(padding_top=4),
            )
        )
        self.content.add(self.status)

        self.load()

    def load(self):
        try:
            self.path = database_path()
            routes = load_routes(self.path)
            self.route_ids = {
                f"{route_id:02d} - {name}": f"{route_id:02d}"
                for route_id, name in routes
            }
            self.route_selection.items = list(self.route_ids)
            if not routes:
                self.status.text = "Keine exportierbaren Routen vorhanden."
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.status.text = f"Fehler beim Laden: {exc}"

    async def export(self, _widget):
        if self.path is None:
            self.status.text = "Export nicht möglich: Datenbankpfad ungültig."
            return
        if self.app is None:
            self.status.text = "Export nicht möglich: Keine App für die Verzeichniswahl."
            return

        selected_route = self.route_selection.value
        route_id = self.route_ids.get(selected_route)
        if route_id is None:
            self.status.text = "Bitte zuerst eine Route auswählen."
            return

        try:
            destination_dir = await self.app.dialog(
                SelectFolderDialog(
                    "Verzeichnis für die Ablage der Export-Datei",
                    initial_directory=Path(__file__).resolve().parent,
                )
            )
            if destination_dir is None:
                self.status.text = "Export abgebrochen."
                return

            output_path = export_route(
                self.path,
                route_id,
                output_dir=Path(destination_dir),
            )
            self.status.text = f"Export erstellt: {output_path}"
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.status.text = f"Fehler beim Export: {exc}"


def build(app=None) -> toga.Widget:
    """Einstiegspunkt fuers Hauptmenue (app.py)."""
    return ExportForm(app=app).content


class ExportApp(toga.App):
    """Standalone-Start wie bisher: python pgmExport.py"""

    def startup(self):
        self.main_window = toga.MainWindow(title="Routenexport")
        self.main_window.content = build(self)
        self.main_window.show()


def main():
    return ExportApp("pgmExport", "org.myroadtrip.pgmexport")


if __name__ == "__main__":
    main().main_loop()
