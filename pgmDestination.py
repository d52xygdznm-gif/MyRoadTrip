from contextlib import closing
import math
import sqlite3
from pathlib import Path
from urllib.parse import urlencode, urlsplit
import webbrowser

import toga
from toga.sources import AccessorColumn, ListSource
from toga.style import Pack
from toga.style.pack import COLUMN, ROW

try:
    from .pgmParam import database_path
except ImportError:
    from pgmParam import database_path


DESTINATION_ACCESSORS = ("RecordID", "DestCodeID", "DestName")
NO_SELECTION = "(keine Angabe)"


def load_destinations(
    path: Path,
    search: str = "",
) -> list[tuple[int, str, str]]:
    search_pattern = f"%{search.strip()}%"
    with closing(sqlite3.connect(path)) as connection:
        rows = connection.execute(
            """
            SELECT rowid AS RecordID,
                   COALESCE(DestCodeID, '(ohne ID)') AS DestCodeID,
                   COALESCE(DestName, '(ohne Namen)') AS DestName
            FROM tblDestination
            WHERE COALESCE(DestName, '') LIKE ? COLLATE NOCASE
            ORDER BY DestName IS NULL, DestName COLLATE NOCASE,
                     DestCodeID COLLATE NOCASE
            """,
            (search_pattern,),
        ).fetchall()
    return rows


def load_destination(
    path: Path,
    record_id: int,
) -> tuple[
    str | None,
    str | None,
    str | None,
    str | None,
    str | None,
]:
    with closing(sqlite3.connect(path)) as connection:
        row = connection.execute(
            """
            SELECT DestName, DestTypeID, DestDesc, DestWebpage, DestRegionID
            FROM tblDestination
            WHERE rowid = ?
            """,
            (record_id,),
        ).fetchone()
    if row is None:
        raise ValueError("Die ausgewählte Destination ist nicht mehr vorhanden.")
    return row


def load_reference_options(path: Path) -> tuple[list[str], list[str]]:
    with closing(sqlite3.connect(path)) as connection:
        types = connection.execute(
            "SELECT DestTypID FROM tblType ORDER BY DestTypID COLLATE NOCASE"
        ).fetchall()
        regions = connection.execute(
            "SELECT DestRegionID FROM tblRegion ORDER BY DestRegionID COLLATE NOCASE"
        ).fetchall()
    return [row[0] for row in types], [row[0] for row in regions]


def _next_destination_code_id(connection: sqlite3.Connection) -> str:
    ids = connection.execute(
        "SELECT DestCodeID FROM tblDestination WHERE DestCodeID IS NOT NULL"
    ).fetchall()
    numeric_ids = [
        int(value)
        for (value,) in ids
        if isinstance(value, str) and value.isascii() and value.isdigit()
    ]
    return str(max(numeric_ids, default=-1) + 1)


def save_destination(
    path: Path,
    original_record_id: int | None,
    name: str,
    destination_type: str | None,
    description: str,
    webpage: str,
    region_id: str | None,
) -> tuple[int, str]:
    name = name.strip()
    destination_type = destination_type.strip() if destination_type else None
    description = description.strip() or None
    webpage = webpage.strip() or None
    region_id = region_id.strip() if region_id else None

    if not name:
        raise ValueError("Der Zielname darf nicht leer sein.")

    with closing(sqlite3.connect(path)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("BEGIN IMMEDIATE")
        try:
            if original_record_id is None:
                code_id = _next_destination_code_id(connection)
                cursor = connection.execute(
                    """
                    INSERT INTO tblDestination
                        (DestCodeID, DestName, DestTypeID, DestDesc,
                         DestWebpage, DestRegionID)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        code_id,
                        name,
                        destination_type,
                        description,
                        webpage,
                        region_id,
                    ),
                )
                record_id = cursor.lastrowid
            else:
                row = connection.execute(
                    "SELECT DestCodeID FROM tblDestination WHERE rowid = ?",
                    (original_record_id,),
                ).fetchone()
                if row is None:
                    raise ValueError(
                        "Die ausgewählte Destination ist nicht mehr vorhanden."
                    )

                code_id = row[0] or _next_destination_code_id(connection)
                cursor = connection.execute(
                    """
                    UPDATE tblDestination
                    SET DestCodeID = ?, DestName = ?, DestTypeID = ?, DestDesc = ?,
                        DestWebpage = ?, DestRegionID = ?
                    WHERE rowid = ?
                    """,
                    (
                        code_id,
                        name,
                        destination_type,
                        description,
                        webpage,
                        region_id,
                        original_record_id,
                    ),
                )
                if cursor.rowcount == 0:
                    raise ValueError(
                        "Die ausgewählte Destination ist nicht mehr vorhanden."
                    )
                record_id = original_record_id

            connection.commit()
            return record_id, code_id
        except (ValueError, sqlite3.Error):
            connection.rollback()
            raise


def delete_destination(path: Path, record_id: int) -> None:
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("BEGIN IMMEDIATE")
        try:
            row = connection.execute(
                "SELECT DestCodeID FROM tblDestination WHERE rowid = ?",
                (record_id,),
            ).fetchone()
            if row is None:
                raise ValueError("Die ausgewählte Destination ist nicht mehr vorhanden.")

            code_id = row[0]
            if code_id is not None:
                references = connection.execute(
                    """
                    SELECT DISTINCT RouteID
                    FROM tblRouteDetail
                    WHERE DestCodeID = ?
                    ORDER BY RouteID
                    """,
                    (code_id,),
                ).fetchall()
                if references:
                    route_ids = ", ".join(str(reference[0]) for reference in references)
                    raise ValueError(
                        "Die Destination kann nicht gelöscht werden. "
                        f"Sie wird in folgenden Routen verwendet: {route_ids}."
                    )

            connection.execute(
                "DELETE FROM tblDestination WHERE rowid = ?",
                (record_id,),
            )
            connection.commit()
        except (ValueError, sqlite3.Error):
            connection.rollback()
            raise


def webpage_url(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("Für diese Destination ist keine Webseite eingetragen.")

    url = value if "://" in value else f"https://{value}"
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Die Webseite muss eine gültige HTTP- oder HTTPS-Adresse sein.")
    return url


def map_url(path: Path, record_id: int) -> str:
    with closing(sqlite3.connect(path)) as connection:
        row = connection.execute(
            """
            SELECT DestLatitude, DestLongitude
            FROM tblDestination
            WHERE rowid = ?
            """,
            (record_id,),
        ).fetchone()

    if row is None:
        raise ValueError("Die ausgewählte Destination ist nicht mehr vorhanden.")
    latitude, longitude = row
    if latitude is None or longitude is None:
        raise ValueError("Für diese Destination sind keine Geo-Koordinaten gespeichert.")
    if (
        isinstance(latitude, bool)
        or isinstance(longitude, bool)
        or not isinstance(latitude, (int, float))
        or not isinstance(longitude, (int, float))
        or not math.isfinite(latitude)
        or not math.isfinite(longitude)
        or not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
    ):
        raise ValueError("Die gespeicherten Geo-Koordinaten sind ungültig.")

    query = urlencode({"api": "1", "query": f"{latitude},{longitude}"})
    return f"https://www.google.com/maps/search/?{query}"


class DestinationForm:
    """Formular fuer Destinationen (ohne eigene App, einbettbar)."""

    def __init__(self):
        self.path: Path | None = None
        self.selected_record_id: int | None = None
        self.type_options: list[str] = []
        self.region_options: list[str] = []

        self.search = toga.TextInput(
            placeholder="Nach Zielname suchen",
            on_change=self.search_destinations,
            style=Pack(flex=1),
        )
        self.destination_table = toga.Table(
            columns=[
                AccessorColumn("Ziel Code ID", "DestCodeID"),
                AccessorColumn("Zielname", "DestName"),
            ],
            data=ListSource(accessors=DESTINATION_ACCESSORS, data=[]),
            on_select=self.select_destination,
            style=Pack(height=330),
        )

        self.name = toga.TextInput(placeholder="Zielname")
        self.destination_type = toga.Selection(items=[NO_SELECTION])
        self.description = toga.MultilineTextInput(
            placeholder="Ziel Beschreibung",
            style=Pack(height=100),
        )
        self.webpage = toga.TextInput(
            placeholder="https://...",
            on_confirm=self.open_webpage,
            style=Pack(flex=1),
        )
        self.region_id = toga.Selection(items=[NO_SELECTION])
        self.status = toga.Label("", style=Pack(margin_top=8))

        left_panel = toga.Box(
            style=Pack(direction=COLUMN, width=340, margin_right=12)
        )
        left_panel.add(toga.Label("Destinationen", style=Pack(margin_bottom=4)))
        left_panel.add(self.search)
        left_panel.add(self.destination_table)

        form = toga.Box(style=Pack(direction=COLUMN, margin=12))
        form.add(toga.Label("Destination pflegen", style=Pack(margin_bottom=8)))
        form.add(self._field("DestRegionID", self.region_id))
        form.add(self._field("DestName", self.name))
        form.add(self._field("DestTypeID", self.destination_type))
        form.add(self._field("DestDesc", self.description))

        webpage_row = toga.Box(style=Pack(direction=ROW))
        webpage_row.add(self.webpage)
        webpage_row.add(
            toga.Button(
                "Öffnen",
                on_press=self.open_webpage,
                style=Pack(margin_left=8),
            )
        )
        form.add(self._field("DestWebpage", webpage_row))

        action_buttons = toga.Box(style=Pack(direction=ROW, margin_top=10))
        action_buttons.add(
            toga.Button("Where is?", on_press=self.where_is)
        )
        action_buttons.add(
            toga.Button(
                "NEU",
                on_press=self.new_destination,
                style=Pack(margin_left=8),
            )
        )
        action_buttons.add(
            toga.Button(
                "SPEICHERN",
                on_press=self.save,
                style=Pack(margin_left=8),
            )
        )
        action_buttons.add(
            toga.Button(
                "LÖSCHEN",
                on_press=self.delete,
                style=Pack(margin_left=8),
            )
        )

        right_panel = toga.Box(style=Pack(direction=COLUMN, flex=1))
        right_panel.add(
            toga.ScrollContainer(
                content=form,
                vertical=True,
                horizontal=False,
                style=Pack(flex=1),
            )
        )
        right_panel.add(action_buttons)
        right_panel.add(self.status)

        self.content = toga.Box(style=Pack(direction=ROW, margin=12, flex=1))
        self.content.add(left_panel)
        self.content.add(right_panel)

        try:
            self.path = database_path()
            self.type_options, self.region_options = load_reference_options(self.path)
            self._set_selection_items(self.destination_type, self.type_options)
            self._set_selection_items(self.region_id, self.region_options)
            self.refresh_destinations()
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.status.text = f"Fehler beim Laden: {exc}"

    @staticmethod
    def _field(label: str, widget: toga.Widget) -> toga.Box:
        column = toga.Box(
            style=Pack(direction=COLUMN, margin_bottom=8)
        )
        column.add(toga.Label(label, style=Pack(margin_bottom=3)))
        column.add(widget)
        return column

    @staticmethod
    def _set_selection_items(selection: toga.Selection, options: list[str]) -> None:
        selection.items = [NO_SELECTION, *options]

    def refresh_destinations(self, selected_record_id: int | None = None):
        if self.path is None:
            return
        destinations = load_destinations(self.path, self.search.value or "")
        self.destination_table.data = ListSource(
            accessors=DESTINATION_ACCESSORS,
            data=destinations,
        )
        if selected_record_id is not None:
            for index, destination in enumerate(destinations):
                if destination[0] == selected_record_id:
                    self.destination_table.scroll_to_row(index)
                    break

    def search_destinations(self, _widget):
        try:
            self.refresh_destinations(selected_record_id=self.selected_record_id)
        except (OSError, sqlite3.Error) as exc:
            self.status.text = f"Fehler bei der Suche: {exc}"

    def select_destination(self, widget):
        selected = widget.selection
        if selected is None:
            return
        self._show_destination(selected.RecordID)

    def _show_destination(self, record_id: int):
        if self.path is None:
            return
        try:
            destination = load_destination(self.path, record_id)
        except (ValueError, sqlite3.Error, OSError) as exc:
            self.status.text = f"Fehler beim Laden: {exc}"
            return

        (
            name,
            destination_type,
            description,
            webpage,
            region_id,
        ) = destination
        self.selected_record_id = record_id
        self.name.value = name or ""
        self.destination_type.value = destination_type or NO_SELECTION
        self.description.value = description or ""
        self.webpage.value = webpage or ""
        self.region_id.value = region_id or NO_SELECTION
        self.status.text = "Destination ausgewählt."

    def new_destination(self, _widget):
        self.selected_record_id = None
        self.name.value = ""
        self.destination_type.value = NO_SELECTION
        self.description.value = ""
        self.webpage.value = ""
        self.region_id.value = NO_SELECTION
        self.status.text = "Neue Destination eingeben und speichern."

    def save(self, _widget):
        if self.path is None:
            self.status.text = "Speichern nicht möglich: Datenbankpfad ungültig."
            return
        try:
            record_id, code_id = save_destination(
                self.path,
                self.selected_record_id,
                self.name.value or "",
                self._selected_value(self.destination_type),
                self.description.value or "",
                self.webpage.value or "",
                self._selected_value(self.region_id),
            )
            self.refresh_destinations(selected_record_id=record_id)
            self._show_destination(record_id)
            self.status.text = f"Destination gespeichert (DestCodeID {code_id})."
        except (ValueError, sqlite3.Error, OSError) as exc:
            self.status.text = f"Fehler beim Speichern: {exc}"

    def delete(self, _widget):
        if self.path is None:
            self.status.text = "Löschen nicht möglich: Datenbankpfad ungültig."
            return
        if self.selected_record_id is None:
            self.status.text = "Zum Löschen zuerst eine Destination auswählen."
            return

        try:
            delete_destination(self.path, self.selected_record_id)
            self.selected_record_id = None
            self.new_destination(None)
            self.refresh_destinations()
            self.status.text = "Destination gelöscht."
        except (ValueError, sqlite3.Error, OSError) as exc:
            self.status.text = f"Fehler beim Löschen: {exc}"

    @staticmethod
    def _selected_value(selection: toga.Selection) -> str | None:
        value = selection.value
        return value if isinstance(value, str) and value != NO_SELECTION else None

    def open_webpage(self, _widget):
        try:
            url = webpage_url(self.webpage.value or "")
            if not webbrowser.open(url, new=2):
                raise OSError("Es konnte kein Browser geöffnet werden.")
            self.status.text = "Webseite im Browser geöffnet."
        except (ValueError, OSError, webbrowser.Error) as exc:
            self.status.text = f"Fehler beim Öffnen der Webseite: {exc}"

    def where_is(self, _widget):
        if self.path is None:
            self.status.text = "Karte kann nicht geöffnet werden: Datenbankpfad ungültig."
            return
        if self.selected_record_id is None:
            self.status.text = "Bitte zuerst eine gespeicherte Destination auswählen."
            return

        try:
            url = map_url(self.path, self.selected_record_id)
            if not webbrowser.open(url, new=2):
                raise OSError("Es konnte kein Browser geöffnet werden.")
            self.status.text = "Karte im Browser geöffnet."
        except (ValueError, sqlite3.Error, OSError, webbrowser.Error) as exc:
            self.status.text = f"Fehler beim Öffnen der Karte: {exc}"


def build(app=None) -> toga.Widget:
    return DestinationForm().content


class DestinationApp(toga.App):
    def startup(self):
        self.main_window = toga.MainWindow(title="Destinationen pflegen")
        self.main_window.content = build(self)
        self.main_window.show()


def main():
    return DestinationApp("pgmDestination", "org.myroadtrip.pgmdestination")


if __name__ == "__main__":
    main().main_loop()
