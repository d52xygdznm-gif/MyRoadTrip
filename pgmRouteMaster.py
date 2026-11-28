from contextlib import closing
from datetime import datetime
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


ROUTE_ACCESSORS = ("RouteID", "RouteName", "RouteStartDate")


def load_routes(path: Path) -> list[tuple[int, str | None, str | None]]:
    with closing(sqlite3.connect(path)) as connection:
        rows = connection.execute(
            """
            SELECT RouteID, RouteName, RouteStartDate
            FROM tblRoute
            ORDER BY RouteID
            """
        ).fetchall()
    return rows


def save_route(
    path: Path,
    original_id: int | None,
    route_id: str,
    route_name: str,
    start_date: str,
) -> tuple[int, str, str]:
    route_id = route_id.strip()
    route_name = route_name.strip()
    start_date = start_date.strip()

    if (
        not route_id
        or len(route_id) > 2
        or not route_id.isascii()
        or not route_id.isdigit()
    ):
        raise ValueError("Die RouteID muss aus höchstens 2 Ziffern bestehen.")
    if not route_name:
        raise ValueError("Der Routenname darf nicht leer sein.")
    if not start_date:
        raise ValueError("Das Startdatum darf nicht leer sein.")
    try:
        parsed_date = datetime.strptime(start_date, "%d.%m.%Y")
    except ValueError as exc:
        raise ValueError("Das Startdatum muss das Format TT.MM.JJJJ haben.") from exc
    if parsed_date.strftime("%d.%m.%Y") != start_date:
        raise ValueError("Das Startdatum muss das Format TT.MM.JJJJ haben.")

    numeric_route_id = int(route_id)
    with closing(sqlite3.connect(path)) as connection:
        with connection:
            duplicate = connection.execute(
                """
                SELECT 1 FROM tblRoute
                WHERE RouteID = ? AND (? IS NULL OR RouteID != ?)
                """,
                (numeric_route_id, original_id, original_id),
            ).fetchone()
            if duplicate is not None:
                raise ValueError("Diese RouteID ist bereits vergeben.")

            if original_id is None:
                connection.execute(
                    """
                    INSERT INTO tblRoute (RouteID, RouteName, RouteStartDate)
                    VALUES (?, ?, ?)
                    """,
                    (numeric_route_id, route_name, start_date),
                )
            else:
                cursor = connection.execute(
                    """
                    UPDATE tblRoute
                    SET RouteID = ?, RouteName = ?, RouteStartDate = ?
                    WHERE RouteID = ?
                    """,
                    (numeric_route_id, route_name, start_date, original_id),
                )
                if cursor.rowcount == 0:
                    raise ValueError("Die ausgewählte Route ist nicht mehr vorhanden.")

    return numeric_route_id, route_name, start_date


def delete_route(path: Path, route_id: int) -> None:
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            cursor = connection.execute(
                "DELETE FROM tblRoute WHERE RouteID = ?",
                (route_id,),
            )
            if cursor.rowcount == 0:
                raise ValueError("Die ausgewählte Route ist nicht mehr vorhanden.")


class RouteMasterForm:
    """Formular fuer die Routen (ohne eigene App, einbettbar)."""

    def __init__(self, app=None):
        self.app = app
        self.path = None
        self.selected_route_id = None

        self.route_id = toga.TextInput(
            placeholder="0-99",
            style=Pack(width=80),
        )
        self.route_name = toga.TextInput(
            placeholder="Routenname",
            style=Pack(flex=2),
        )
        self.start_date = toga.TextInput(
            placeholder="TT.MM.JJJJ",
            style=Pack(flex=1),
        )
        self.status = toga.Label("", style=Pack(padding_top=8))

        self.route_table = toga.Table(
            columns=[
                AccessorColumn("RouteID", "RouteID"),
                AccessorColumn("Routenname", "RouteName"),
                AccessorColumn("Startdatum", "RouteStartDate"),
            ],
            data=ListSource(accessors=ROUTE_ACCESSORS, data=[]),
            on_select=self.select_route,
            style=Pack(height=280),
        )

        self.content = toga.Box(style=Pack(direction=COLUMN, padding=16, flex=1))
        self.content.add(toga.Label("Routen", style=Pack(padding_bottom=4)))
        self.content.add(self.route_table)
        self.content.add(self._editor_row())

        buttons = toga.Box(style=Pack(direction=ROW, padding_top=8))
        buttons.add(toga.Button("Neu", on_press=self.new_route))
        buttons.add(
            toga.Button(
                "Speichern",
                on_press=self.save,
                style=Pack(padding_left=8),
            )
        )
        buttons.add(
            toga.Button(
                "Löschen",
                on_press=self.delete,
                style=Pack(padding_left=8),
            )
        )
        self.assign_destinations_button = toga.Button(
            "Ziele zuordnen",
            on_press=self.assign_destinations,
            style=Pack(padding_left=8),
        )
        buttons.add(self.assign_destinations_button)
        self.plan_trip_button = toga.Button(
            "Reise planen",
            on_press=self.plan_trip,
            style=Pack(padding_left=8),
        )
        buttons.add(self.plan_trip_button)
        self._update_route_action_buttons()
        self.content.add(buttons)
        self.content.add(self.status)

        try:
            self.path = database_path()
            self.refresh_routes()
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.status.text = f"Fehler beim Laden: {exc}"

    def _editor_row(self) -> toga.Box:
        row = toga.Box(style=Pack(direction=ROW, padding_top=10))
        row.add(self._editor_field("RouteID", self.route_id, flex=0))
        row.add(self._editor_field("Routenname", self.route_name, flex=2))
        row.add(self._editor_field("Startdatum", self.start_date, flex=1))
        return row

    @staticmethod
    def _editor_field(
        label: str,
        field: toga.TextInput,
        flex: int,
    ) -> toga.Box:
        column = toga.Box(
            style=Pack(direction=COLUMN, flex=flex, padding_right=8)
        )
        column.add(toga.Label(label, style=Pack(padding_bottom=3)))
        column.add(field)
        return column

    def refresh_routes(self, selected_route_id: int | None = None):
        routes = load_routes(self.path)
        self.route_table.data = ListSource(
            accessors=ROUTE_ACCESSORS,
            data=routes,
        )

        if selected_route_id is not None:
            for index, route in enumerate(routes):
                if route[0] == selected_route_id:
                    self.selected_route_id = selected_route_id
                    self.route_id.value = str(route[0])
                    self.route_name.value = route[1] or ""
                    self.start_date.value = route[2] or ""
                    self._update_route_action_buttons()
                    self.route_table.scroll_to_row(index)
                    return

        self.selected_route_id = None
        self.route_id.value = ""
        self.route_name.value = ""
        self.start_date.value = ""
        self._update_route_action_buttons()
        if not routes:
            self.status.text = "Noch keine Routen vorhanden."

    def select_route(self, widget):
        selected = widget.selection
        if selected is None:
            self.selected_route_id = None
            self._update_route_action_buttons()
            return

        self.selected_route_id = selected.RouteID
        self.route_id.value = str(selected.RouteID)
        self.route_name.value = selected.RouteName or ""
        self.start_date.value = selected.RouteStartDate or ""
        self._update_route_action_buttons()
        self.status.text = "Route ausgewählt. Änderungen speichern oder löschen."

    def new_route(self, _widget):
        self.selected_route_id = None
        self.route_id.value = ""
        self.route_name.value = ""
        self.start_date.value = ""
        self._update_route_action_buttons()
        self.status.text = "Neue Route eingeben und speichern."

    def save(self, _widget):
        if self.path is None:
            self.status.text = "Speichern nicht möglich: Datenbankpfad ungültig."
            return

        try:
            route = save_route(
                self.path,
                self.selected_route_id,
                self.route_id.value or "",
                self.route_name.value or "",
                self.start_date.value or "",
            )
            self.refresh_routes(selected_route_id=route[0])
            self.status.text = "Route gespeichert."
        except (ValueError, sqlite3.Error, OSError) as exc:
            self.status.text = f"Fehler beim Speichern: {exc}"

    def delete(self, _widget):
        if self.path is None:
            self.status.text = "Löschen nicht möglich: Datenbankpfad ungültig."
            return
        if self.selected_route_id is None:
            self.status.text = "Zum Löschen zuerst eine Route auswählen."
            return

        try:
            delete_route(self.path, self.selected_route_id)
            self.refresh_routes()
            self.status.text = "Route gelöscht."
        except (ValueError, sqlite3.Error, OSError) as exc:
            self.status.text = f"Fehler beim Löschen: {exc}"

    def _open_program(self, label: str, filename: str, **build_args):
        if self.selected_route_id is None:
            self.status.text = "Bitte zuerst eine Route auswählen."
            return
        start_program = getattr(self.app, "_start", None)
        if not callable(start_program):
            self.status.text = "Programmstart ist nur über das Hauptmenü verfügbar."
            return
        start_program(label, filename, **build_args)

    def _update_route_action_buttons(self):
        enabled = self.selected_route_id is not None
        self.assign_destinations_button.enabled = enabled
        self.plan_trip_button.enabled = enabled

    def assign_destinations(self, _widget):
        self._open_program(
            "Ziele zuordnen",
            "pgmRouteDest.py",
            route_id=self.selected_route_id,
            on_return=self._return_to_master,
        )

    def plan_trip(self, _widget):
        self._open_program(
            "Reise planen",
            "pgmRoutePlan.py",
            route_id=self.selected_route_id,
            on_return=self._return_to_master,
        )

    def _return_to_master(self):
        if self.app is not None and hasattr(self.app, "main_window"):
            self.app.main_window.content = self.content


def build(app=None) -> toga.Widget:
    """Einstiegspunkt fuers Hauptmenue (app.py)."""
    return RouteMasterForm(app).content


class RouteMasterApp(toga.App):
    """Standalone-Start wie bisher: python pgmRouteMaster.py"""

    def startup(self):
        self.main_window = toga.MainWindow(title="Routen pflegen")
        self.main_window.content = build(self)
        self.main_window.show()


def main():
    return RouteMasterApp("pgmRouteMaster", "org.myroadtrip.pgmroute")


if __name__ == "__main__":
    main().main_loop()
