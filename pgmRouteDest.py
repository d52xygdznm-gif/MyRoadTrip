from collections.abc import Callable
from contextlib import closing
import sqlite3
from pathlib import Path

import toga
from toga.sources import AccessorColumn, ListSource
from toga.style import Pack
from toga.style.pack import COLUMN, ROW

try:
    from .pgmParam import database_path
except ImportError:
    from pgmParam import database_path


DESTINATION_ACCESSORS = ("DestCodeID", "DestName", "DestTypeID", "DestRegionID")
DETAIL_METADATA_FIELDS = (
    "VisitDate",
    "RestDays",
    "TravelDays",
    "RelaxDays",
    "Distance",
    "Duration",
    "Reservation",
)


def load_available_destinations(
    path: Path,
    assigned_codes: set[str],
    name_filter: str = "",
    region_filter: str = "",
    country_filter: str = "",
) -> list[tuple[str, str | None, str | None, str | None]]:
    search_patterns = (
        f"%{name_filter.strip()}%",
        f"%{region_filter.strip()}%",
        f"%{country_filter.strip()}%",
    )
    with closing(sqlite3.connect(path)) as connection:
        rows = connection.execute(
            """
            SELECT d.DestCodeID, d.DestName, d.DestTypeID, d.DestRegionID
            FROM tblDestination AS d
            LEFT JOIN tblRegion AS r ON r.DestRegionID = d.DestRegionID
            WHERE COALESCE(d.DestName, '') LIKE ? COLLATE NOCASE
              AND COALESCE(d.DestRegionID, '') LIKE ? COLLATE NOCASE
              AND COALESCE(r.DestCountry, '') LIKE ? COLLATE NOCASE
            ORDER BY d.DestName IS NULL, d.DestName COLLATE NOCASE,
                     d.DestCodeID COLLATE NOCASE
            """,
            search_patterns,
        ).fetchall()
    return [row for row in rows if row[0] not in assigned_codes]


def load_route_destinations(
    path: Path,
    route_id: int,
) -> list[tuple[str, str | None, str | None, str | None]]:
    with closing(sqlite3.connect(path)) as connection:
        route = connection.execute(
            "SELECT 1 FROM tblRoute WHERE RouteID = ?",
            (route_id,),
        ).fetchone()
        if route is None:
            raise ValueError("Die ausgewählte Route ist nicht mehr vorhanden.")

        rows = connection.execute(
            """
            SELECT rd.DestCodeID, d.DestName, d.DestTypeID, d.DestRegionID
            FROM tblRouteDetail AS rd
            LEFT JOIN tblDestination AS d ON d.DestCodeID = rd.DestCodeID
            WHERE rd.RouteID = ?
            ORDER BY rd.RouteSequence
            """,
            (route_id,),
        ).fetchall()
    return rows


def save_route_destinations(
    path: Path,
    route_id: int,
    destination_codes: list[str],
) -> None:
    if len(destination_codes) != len(set(destination_codes)):
        raise ValueError("Eine Destination darf einer Route nur einmal zugeordnet sein.")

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

            existing_rows = connection.execute(
                """
                SELECT DestCodeID, VisitDate, RestDays, TravelDays, RelaxDays,
                       Distance, Duration, Reservation
                FROM tblRouteDetail
                WHERE RouteID = ?
                """,
                (route_id,),
            ).fetchall()
            metadata_by_code = {
                row[0]: tuple(row[1:])
                for row in existing_rows
            }

            connection.execute(
                "DELETE FROM tblRouteDetail WHERE RouteID = ?",
                (route_id,),
            )
            connection.executemany(
                """
                INSERT INTO tblRouteDetail
                    (RouteID, RouteSequence, DestCodeID, VisitDate, RestDays,
                     TravelDays, RelaxDays, Distance, Duration, Reservation)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        route_id,
                        sequence,
                        code,
                        *metadata_by_code.get(code, (None,) * len(DETAIL_METADATA_FIELDS)),
                    )
                    for sequence, code in enumerate(destination_codes, start=1)
                ],
            )
            connection.commit()
        except (ValueError, sqlite3.Error):
            connection.rollback()
            raise


class RouteDestForm:
    def __init__(
        self,
        app,
        route_id: int | None,
        on_return: Callable[[], None] | None,
    ):
        self.app = app
        self.route_id = route_id
        self.on_return = on_return
        self.path: Path | None = None
        self.route_destinations: list[
            tuple[str, str | None, str | None, str | None]
        ] = []
        self.available_destinations: list[
            tuple[str, str | None, str | None, str | None]
        ] = []
        self.selected_destination_code: str | None = None
        self.selected_route_detail_index: int | None = None

        self.name_filter = toga.TextInput(
            placeholder="DestName",
            on_change=self.filter_destinations,
            style=Pack(flex=1),
        )
        self.region_filter = toga.TextInput(
            placeholder="DestRegionID",
            on_change=self.filter_destinations,
            style=Pack(flex=1),
        )
        self.country_filter = toga.TextInput(
            placeholder="DestCountry",
            on_change=self.filter_destinations,
            style=Pack(flex=1),
        )

        filter_row = toga.Box(style=Pack(direction=ROW, margin_bottom=8))
        filter_row.add(self._filter_field("Name", self.name_filter))
        filter_row.add(self._filter_field("Region", self.region_filter))
        filter_row.add(self._filter_field("Land", self.country_filter))

        self.available_table = toga.Table(
            columns=[
                AccessorColumn("DestName", "DestName"),
                AccessorColumn("DestTypeID", "DestTypeID"),
                AccessorColumn("DestRegionID", "DestRegionID"),
            ],
            data=ListSource(accessors=DESTINATION_ACCESSORS, data=[]),
            on_select=self.select_available_destination,
            style=Pack(flex=1),
        )
        self.route_table = toga.Table(
            columns=[
                AccessorColumn("DestName", "DestName"),
                AccessorColumn("DestTypeID", "DestTypeID"),
                AccessorColumn("DestRegionID", "DestRegionID"),
            ],
            data=ListSource(accessors=DESTINATION_ACCESSORS, data=[]),
            on_select=self.select_route_destination,
            style=Pack(flex=1),
        )

        left_panel = toga.Box(style=Pack(direction=COLUMN, flex=1, margin_right=8))
        left_panel.add(toga.Label("Verfügbare Destinationen"))
        left_panel.add(self.available_table)

        self.add_button = toga.Button(
            "Add",
            on_press=self.add_destination,
            style=Pack(margin_bottom=8),
        )
        self.remove_button = toga.Button(
            "Remove",
            on_press=self.remove_destination,
            style=Pack(margin_bottom=8),
        )
        self.move_up_button = toga.Button(
            "Move Up",
            on_press=self.move_up,
            style=Pack(margin_bottom=8),
        )
        self.move_down_button = toga.Button(
            "Move Down",
            on_press=self.move_down,
            style=Pack(margin_bottom=8),
        )
        middle_panel = toga.Box(
            style=Pack(direction=COLUMN, width=120, margin=8)
        )
        middle_panel.add(self.add_button)
        middle_panel.add(self.remove_button)
        middle_panel.add(self.move_up_button)
        middle_panel.add(self.move_down_button)

        right_panel = toga.Box(style=Pack(direction=COLUMN, flex=1, margin_left=8))
        right_panel.add(toga.Label("Routendetails"))
        right_panel.add(self.route_table)

        destination_panels = toga.Box(
            style=Pack(direction=ROW, flex=1, margin_top=4, margin_bottom=8)
        )
        destination_panels.add(left_panel)
        destination_panels.add(middle_panel)
        destination_panels.add(right_panel)

        self.status = toga.Label("", style=Pack(margin_top=6, flex=1))
        self.save_button = toga.Button(
            "Speichern",
            on_press=self.save,
            style=Pack(margin_right=8),
        )
        cancel_button = toga.Button("Zurück", on_press=self.cancel)
        action_row = toga.Box(style=Pack(direction=ROW, margin_top=8))
        action_row.add(self.save_button)
        action_row.add(cancel_button)

        self.content = toga.Box(style=Pack(direction=COLUMN, margin=12, flex=1))
        self.content.add(filter_row)
        self.content.add(destination_panels)
        self.content.add(action_row)
        self.content.add(self.status)
        self._update_buttons()

        if route_id is None:
            self.status.text = "Keine Route ausgewählt."
            return

        try:
            self.path = database_path()
            self.route_destinations = load_route_destinations(self.path, route_id)
            self.refresh_route_destinations()
            self.refresh_available_destinations()
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.status.text = f"Fehler beim Laden der Routenziele: {exc}"

    @staticmethod
    def _filter_field(label: str, field: toga.TextInput) -> toga.Box:
        column = toga.Box(style=Pack(direction=COLUMN, flex=1, margin_right=8))
        column.add(toga.Label(label, style=Pack(margin_bottom=3)))
        column.add(field)
        return column

    def refresh_available_destinations(self):
        if self.path is None:
            return
        assigned_codes = {destination[0] for destination in self.route_destinations}
        self.available_destinations = load_available_destinations(
            self.path,
            assigned_codes,
            self.name_filter.value or "",
            self.region_filter.value or "",
            self.country_filter.value or "",
        )
        self.available_table.data = ListSource(
            accessors=DESTINATION_ACCESSORS,
            data=self.available_destinations,
        )
        self.selected_destination_code = None
        self._update_buttons()

    def refresh_route_destinations(self):
        # Force virtual tables to redraw when reordering keeps the row count unchanged.
        self.route_table.data = ListSource(
            accessors=DESTINATION_ACCESSORS,
            data=[],
        )
        self.route_table.data = ListSource(
            accessors=DESTINATION_ACCESSORS,
            data=self.route_destinations,
        )
        self.selected_route_detail_index = None
        self._update_buttons()

    def filter_destinations(self, _widget):
        try:
            self.refresh_available_destinations()
        except (OSError, sqlite3.Error) as exc:
            self.status.text = f"Fehler beim Filtern der Destinationen: {exc}"

    def select_available_destination(self, widget):
        selected = widget.selection
        self.selected_destination_code = (
            selected.DestCodeID if selected is not None else None
        )
        self._update_buttons()

    def select_route_destination(self, widget):
        selected = widget.selection
        self.selected_route_detail_index = (
            widget.data.index(selected) if selected is not None else None
        )
        self._update_buttons()

    def add_destination(self, _widget):
        code = self.selected_destination_code
        if code is None:
            return
        destination = next(
            (
                destination
                for destination in self.available_destinations
                if destination[0] == code
            ),
            None,
        )
        if destination is None:
            return

        self.route_destinations.append(destination)
        self.refresh_route_destinations()
        self.refresh_available_destinations()
        self.status.text = f"Destination {destination[1] or code} hinzugefügt."

    def remove_destination(self, _widget):
        index = self.selected_route_detail_index
        if index is None or not 0 <= index < len(self.route_destinations):
            return
        removed = self.route_destinations.pop(index)
        self.refresh_route_destinations()
        self.refresh_available_destinations()
        self.status.text = f"Destination {removed[1] or removed[0]} entfernt."

    def move_up(self, _widget):
        self._move_route_destination(-1)

    def move_down(self, _widget):
        self._move_route_destination(1)

    def _move_route_destination(self, offset: int):
        index = self.selected_route_detail_index
        if index is None:
            return
        target = index + offset
        if not 0 <= target < len(self.route_destinations):
            return
        destination = self.route_destinations.pop(index)
        self.route_destinations.insert(target, destination)
        self.refresh_route_destinations()

    def save(self, _widget):
        if self.path is None or self.route_id is None:
            self.status.text = "Speichern nicht möglich: Route oder Datenbank fehlt."
            return
        try:
            save_route_destinations(
                self.path,
                self.route_id,
                [destination[0] for destination in self.route_destinations],
            )
        except (ValueError, sqlite3.Error, OSError) as exc:
            self.status.text = f"Fehler beim Speichern der Routenziele: {exc}"
            return
        self._return_to_master()

    def cancel(self, _widget):
        self._return_to_master()

    def _return_to_master(self):
        if self.on_return is None:
            self.status.text = "Rückkehr zur Routenübersicht nicht verfügbar."
            return
        self.on_return()

    def _update_buttons(self):
        self.add_button.enabled = self.selected_destination_code is not None
        index = self.selected_route_detail_index
        has_selection = index is not None and 0 <= index < len(self.route_destinations)
        self.remove_button.enabled = has_selection
        self.move_up_button.enabled = has_selection and index > 0
        self.move_down_button.enabled = (
            has_selection and index < len(self.route_destinations) - 1
        )
        self.save_button.enabled = self.path is not None and self.route_id is not None


def build(
    app=None,
    route_id: int | None = None,
    on_return: Callable[[], None] | None = None,
) -> toga.Widget:
    return RouteDestForm(app, route_id, on_return).content
