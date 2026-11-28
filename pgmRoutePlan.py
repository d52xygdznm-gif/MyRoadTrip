from collections.abc import Callable
from contextlib import closing
from datetime import datetime
import sqlite3
from pathlib import Path
from typing import NamedTuple
import webbrowser

import toga
from toga.sources import AccessorColumn, ListSource
from toga.style import Pack
from toga.style.pack import COLUMN, ROW

try:
    from .pgmDestination import map_url, webpage_url
    from .pgmParam import database_path
    from .procRouteCalc import calculate_route
except ImportError:
    from pgmDestination import map_url, webpage_url
    from pgmParam import database_path
    from procRouteCalc import calculate_route


NO_RESERVATION = "Keine Angabe"
ROUTE_PLAN_ACCESSORS = (
    "RowType",
    "EntryIndex",
    "Cell1",
    "Cell2",
    "Cell3",
    "Cell4",
    "Cell5",
)


class RoutePlanEntry(NamedTuple):
    route_sequence: int
    destination_code: str
    destination_record_id: int | None
    destination_name: str | None
    visit_date: str | None
    reservation: int | None
    destination_type: str | None
    distance: float | None
    duration: float | None
    travel_days: int | None
    rest_days: int | None
    relax_days: int | None
    description: str | None
    webpage: str | None


def load_route_plan(
    path: Path,
    route_id: int,
) -> tuple[str | None, list[RoutePlanEntry]]:
    with closing(sqlite3.connect(path)) as connection:
        route = connection.execute(
            "SELECT RouteName FROM tblRoute WHERE RouteID = ?",
            (route_id,),
        ).fetchone()
        if route is None:
            raise ValueError("Die ausgewählte Route ist nicht mehr vorhanden.")

        rows = connection.execute(
            """
            SELECT rd.RouteSequence, rd.DestCodeID, d.rowid, d.DestName, rd.VisitDate,
                   rd.Reservation, d.DestTypeID, rd.Distance, rd.Duration,
                   rd.TravelDays, rd.RestDays, rd.RelaxDays, d.DestDesc,
                   d.DestWebpage
            FROM tblRouteDetail AS rd
            LEFT JOIN tblDestination AS d ON d.DestCodeID = rd.DestCodeID
            WHERE rd.RouteID = ?
            ORDER BY rd.RouteSequence
            """,
            (route_id,),
        ).fetchall()
    return route[0], [RoutePlanEntry(*row) for row in rows]


def save_route_plan_entry(
    path: Path,
    route_id: int,
    entry: RoutePlanEntry,
    visit_date: str | None,
    reservation: int | None,
    relax_days: int | None,
    description: str | None,
) -> None:
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("BEGIN IMMEDIATE")
        try:
            row = connection.execute(
                """
                SELECT DestCodeID
                FROM tblRouteDetail
                WHERE RouteID = ? AND RouteSequence = ?
                """,
                (route_id, entry.route_sequence),
            ).fetchone()
            if row is None or row[0] != entry.destination_code:
                raise ValueError("Das ausgewählte Routenziel ist nicht mehr vorhanden.")

            connection.execute(
                """
                UPDATE tblRouteDetail
                SET VisitDate = ?, Reservation = ?, RelaxDays = ?
                WHERE RouteID = ? AND RouteSequence = ?
                """,
                (
                    visit_date,
                    reservation,
                    relax_days,
                    route_id,
                    entry.route_sequence,
                ),
            )
            cursor = connection.execute(
                """
                UPDATE tblDestination
                SET DestDesc = ?
                WHERE DestCodeID = ?
                """,
                (description, entry.destination_code),
            )
            if cursor.rowcount == 0:
                raise ValueError("Das Ziel ist nicht mehr vorhanden.")
            connection.commit()
        except (ValueError, sqlite3.Error):
            connection.rollback()
            raise


def _display(value: object | None) -> str:
    return "" if value is None else str(value)


def _format_distance(distance: float | None) -> str:
    return "" if distance is None else f"{int(distance + 0.5)} km"


def _format_total_distance(entries: list[RoutePlanEntry]) -> str:
    distances = [entry.distance for entry in entries if entry.distance is not None]
    return _format_distance(sum(distances)) if distances else "–"


def _format_duration(duration_seconds: float | None) -> str:
    if duration_seconds is None:
        return ""
    total_minutes = int(duration_seconds / 60 + 0.5)
    hours, minutes = divmod(total_minutes, 60)
    return f"{hours:02d}:{minutes:02d}"


def _table_rows(entries: list[RoutePlanEntry]) -> list[tuple]:
    rows = []
    for index, entry in enumerate(entries):
        reservation = (
            "Ja" if entry.reservation == 1
            else "Nein" if entry.reservation == 0
            else NO_RESERVATION
        )
        rows.extend(
            [
                (
                    "destination",
                    index,
                    f"Seq: {_display(entry.route_sequence)} - ID {_display(entry.destination_code)}",
                    f"{_display(entry.destination_name)}",
                    f"{_display(entry.visit_date)}",
                    f"Reserviert: {reservation}",
                    f"{_display(entry.destination_type)}",
                ),
                (
                    "detail",
                    index,
                    f"{_format_distance(entry.distance)}",
                    f"Dauer: {_format_duration(entry.duration)}",
                    f"Reisetage: {_display(entry.travel_days)}",
                    f"Ruhetage: {_display(entry.rest_days)}",
                    f"Relax: {_display(entry.relax_days)}",
                ),
                (
                    "detail",
                    index,
                    f"{_display(entry.description)}",
                    f"Web:{_display(entry.webpage)}",
                    "",
                    "",
                    "",
                ),
            ]
        )
        if index < len(entries) - 1:
            rows.append(("separator", None, *(" " * 24 for _ in range(5))))
    return rows


class RoutePlanForm:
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
        self.route_entries: list[RoutePlanEntry] = []
        self.selected_entry: RoutePlanEntry | None = None

        self.route_title = toga.Label("Routenplan", style=Pack(margin_bottom=6))
        self.route_table = toga.Table(
            columns=[
                AccessorColumn("", "Cell1"),
                AccessorColumn("", "Cell2"),
                AccessorColumn("", "Cell3"),
                AccessorColumn("", "Cell4"),
                AccessorColumn("", "Cell5"),
            ],
            data=ListSource(accessors=ROUTE_PLAN_ACCESSORS, data=[]),
            on_select=self.select_entry,
            show_headings=False,
            style=Pack(flex=1),
        )

        self.visit_date = toga.TextInput(placeholder="TT.MM.JJJJ", style=Pack(flex=1))
        self.reservation = toga.Selection(
            items=[NO_RESERVATION, "Nein", "Ja"],
            style=Pack(flex=1),
        )
        self.relax_days = toga.TextInput(placeholder="Tage", style=Pack(flex=1))
        self.description = toga.MultilineTextInput(
            placeholder="Remark",
            style=Pack(height=70),
        )
        self.status = toga.Label("", style=Pack(margin_top=6))

        self.save_button = toga.Button(
            "Speichern",
            on_press=self.save,
            style=Pack(margin_right=8),
        )
        self.open_button = toga.Button(
            "Webseite",
            on_press=self.open_webpage,
            style=Pack(margin_right=8),
        )
        self.map_button = toga.Button(
            "Wo ist?",
            on_press=self.where_is,
            style=Pack(margin_right=8),
        )
        self.back_button = toga.Button("Zurück", on_press=self.return_to_master)
        self.total_distance = toga.Label(
            "Gesamtdistanz: –",
            style=Pack(margin_left=8, margin_right=8),
        )
        self.calculate_button = toga.Button(
            "Kalkulation",
            on_press=self.calculate,
        )
        self._update_buttons()

        editor = toga.Box(style=Pack(direction=COLUMN, margin_top=8))
        editor.add(toga.Label("Ausgewähltes Ziel bearbeiten"))

        fields_row = toga.Box(style=Pack(direction=ROW, margin_top=4))
        fields_row.add(self._field("Besuch", self.visit_date))
        fields_row.add(self._field("Res", self.reservation))
        fields_row.add(self._field("Relax", self.relax_days))
        editor.add(fields_row)
        editor.add(self._field("Remark", self.description))

        buttons = toga.Box(style=Pack(direction=ROW, margin_top=4))
        buttons.add(self.save_button)
        buttons.add(self.open_button)
        buttons.add(self.map_button)
        buttons.add(self.back_button)
        buttons.add(self.total_distance)
        buttons.add(self.calculate_button)
        editor.add(buttons)
        editor.add(self.status)

        self.content = toga.Box(style=Pack(direction=COLUMN, margin=12, flex=1))
        self.content.add(self.route_title)
        self.content.add(self.route_table)
        self.content.add(editor)

        if route_id is None:
            self.status.text = "Keine Route ausgewählt."
            return

        try:
            self.path = database_path()
            route_name, self.route_entries = load_route_plan(self.path, route_id)
            self.route_title.text = f"Routenplan: {route_name or route_id}"
            self.refresh_table()
            self._update_buttons()
            if not self.route_entries:
                self.status.text = "Diese Route enthält noch keine Ziele."
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.status.text = f"Fehler beim Laden des Routenplans: {exc}"

    @staticmethod
    def _field(label: str, widget: toga.Widget) -> toga.Box:
        column = toga.Box(
            style=Pack(direction=COLUMN, flex=1, margin_right=8)
        )
        column.add(toga.Label(label, style=Pack(margin_bottom=3)))
        column.add(widget)
        return column

    def refresh_table(self):
        data = _table_rows(self.route_entries)
        self.total_distance.text = (
            f"Gesamtdistanz: {_format_total_distance(self.route_entries)}"
        )
        self.route_table.data = ListSource(accessors=ROUTE_PLAN_ACCESSORS, data=[])
        self.route_table.data = ListSource(
            accessors=ROUTE_PLAN_ACCESSORS,
            data=data,
        )

    def select_entry(self, widget):
        selected = widget.selection
        if selected is None or selected.RowType != "destination":
            self.selected_entry = None
            self._clear_editor()
            self.status.text = "Zum Bearbeiten bitte die obere Zeile eines Ziels auswählen."
            self._update_buttons()
            return

        index = selected.EntryIndex
        if not isinstance(index, int) or not 0 <= index < len(self.route_entries):
            self.selected_entry = None
            self._clear_editor()
            self.status.text = "Das ausgewählte Ziel ist nicht mehr verfügbar."
            self._update_buttons()
            return

        self.selected_entry = self.route_entries[index]
        self.visit_date.value = self.selected_entry.visit_date or ""
        if self.selected_entry.reservation == 1:
            self.reservation.value = "Ja"
        elif self.selected_entry.reservation == 0:
            self.reservation.value = "Nein"
        else:
            self.reservation.value = NO_RESERVATION
        self.relax_days.value = _display(self.selected_entry.relax_days)
        self.description.value = self.selected_entry.description or ""
        self.status.text = (
            f"Ziel {self.selected_entry.route_sequence} ausgewählt."
        )
        self._update_buttons()

    def _clear_editor(self):
        self.visit_date.value = ""
        self.reservation.value = NO_RESERVATION
        self.relax_days.value = ""
        self.description.value = ""

    def _update_buttons(self):
        enabled = self.path is not None and self.selected_entry is not None
        self.save_button.enabled = enabled
        self.open_button.enabled = enabled
        self.map_button.enabled = enabled
        self.calculate_button.enabled = (
            self.path is not None and self.route_id is not None
        )

    async def calculate(self, _widget):
        if self.path is None or self.route_id is None:
            self.status.text = "Kalkulation nicht möglich: Route oder Datenbank fehlt."
            return

        self.calculate_button.enabled = False
        try:
            updated, errors = await calculate_route(
                self.path,
                self.route_id,
                on_progress=lambda message: setattr(self.status, "text", message),
            )
            route_name, self.route_entries = load_route_plan(self.path, self.route_id)
            self.route_title.text = f"Routenplan: {route_name or self.route_id}"
            self.refresh_table()
            self.selected_entry = None
            self._clear_editor()
            if errors:
                self.status.text = (
                    f"Kalkulation mit Fehlern: {updated} Strecke(n) aktualisiert. "
                    + " ".join(errors)
                )
            else:
                self.status.text = (
                    f"Kalkulation abgeschlossen: {updated} Strecke(n) aktualisiert."
                )
        except (OSError, ValueError, sqlite3.Error, RuntimeError) as exc:
            self.status.text = f"Fehler bei der Kalkulation: {exc}"
        finally:
            self._update_buttons()

    def save(self, _widget):
        if self.path is None or self.route_id is None:
            self.status.text = "Speichern nicht möglich: Route oder Datenbank fehlt."
            return
        if self.selected_entry is None:
            self.status.text = "Zum Speichern zuerst die obere Zeile eines Ziels auswählen."
            return

        visit_value = (self.visit_date.value or "").strip()
        if visit_value:
            try:
                parsed_date = datetime.strptime(visit_value, "%d.%m.%Y")
            except ValueError:
                self.status.text = "Besuch muss das Format TT.MM.JJJJ haben."
                return
            if parsed_date.strftime("%d.%m.%Y") != visit_value:
                self.status.text = "Besuch muss das Format TT.MM.JJJJ haben."
                return

        relax_value = (self.relax_days.value or "").strip()
        if relax_value and (not relax_value.isascii() or not relax_value.isdigit()):
            self.status.text = "Relax muss eine nichtnegative ganze Zahl sein."
            return

        reservation_value = self.reservation.value
        reservation = (
            1 if reservation_value == "Ja"
            else 0 if reservation_value == "Nein"
            else None
        )
        relax_days = int(relax_value) if relax_value else None

        try:
            save_route_plan_entry(
                self.path,
                self.route_id,
                self.selected_entry,
                visit_value or None,
                reservation,
                relax_days,
                (self.description.value or "").strip() or None,
            )
            selected_sequence = self.selected_entry.route_sequence
            route_name, self.route_entries = load_route_plan(self.path, self.route_id)
            self.route_title.text = f"Routenplan: {route_name or self.route_id}"
            self.refresh_table()
            for entry in self.route_entries:
                if entry.route_sequence == selected_sequence:
                    self.selected_entry = entry
                    self.visit_date.value = entry.visit_date or ""
                    self.reservation.value = (
                        "Ja" if entry.reservation == 1
                        else "Nein" if entry.reservation == 0
                        else NO_RESERVATION
                    )
                    self.relax_days.value = _display(entry.relax_days)
                    self.description.value = entry.description or ""
                    break
            self.status.text = "Routenziel gespeichert."
        except (ValueError, sqlite3.Error, OSError) as exc:
            self.status.text = f"Fehler beim Speichern: {exc}"

    def open_webpage(self, _widget):
        if self.selected_entry is None:
            self.status.text = "Zum Öffnen zuerst die obere Zeile eines Ziels auswählen."
            return
        try:
            url = webpage_url(self.selected_entry.webpage or "")
            if not webbrowser.open(url, new=2):
                raise OSError("Es konnte kein Browser geöffnet werden.")
            self.status.text = "Webseite im Browser geöffnet."
        except (ValueError, OSError, webbrowser.Error) as exc:
            self.status.text = f"Fehler beim Öffnen der Webseite: {exc}"

    def where_is(self, _widget):
        if self.path is None:
            self.status.text = "Karte kann nicht geöffnet werden: Datenbankpfad ungültig."
            return
        if self.selected_entry is None:
            self.status.text = "Zum Anzeigen der Karte zuerst ein Ziel auswählen."
            return
        if self.selected_entry.destination_record_id is None:
            self.status.text = "Das ausgewählte Ziel ist nicht mehr vorhanden."
            return

        try:
            url = map_url(self.path, self.selected_entry.destination_record_id)
            if not webbrowser.open(url, new=2):
                raise OSError("Es konnte kein Browser geöffnet werden.")
            self.status.text = "Karte im Browser geöffnet."
        except (ValueError, sqlite3.Error, OSError, webbrowser.Error) as exc:
            self.status.text = f"Fehler beim Öffnen der Karte: {exc}"

    def return_to_master(self, _widget):
        if self.on_return is None:
            self.status.text = "Rückkehr zur Routenübersicht nicht verfügbar."
            return
        self.on_return()


def build(
    app=None,
    route_id: int | None = None,
    on_return: Callable[[], None] | None = None,
) -> toga.Widget:
    return RoutePlanForm(app, route_id, on_return).content
