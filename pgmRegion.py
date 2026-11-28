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


REGION_ACCESSORS = ("DestRegionID", "DestRegionName", "DestCountry")


def load_regions(path: Path) -> list[tuple[str, str | None, str | None]]:
    with closing(sqlite3.connect(path)) as connection:
        rows = connection.execute(
            """
            SELECT DestRegionID, DestRegionName, DestCountry
            FROM tblRegion
            ORDER BY DestRegionID COLLATE NOCASE
            """
        ).fetchall()
    return rows


def save_region(
    path: Path,
    original_id: str | None,
    region_id: str,
    region_name: str,
    country: str,
) -> tuple[str, str, str]:
    region_id = region_id.strip().upper()
    region_name = region_name.strip()
    country = country.strip()

    if not region_id:
        raise ValueError("Das Regionskürzel darf nicht leer sein.")
    if len(region_id) > 2:
        raise ValueError("Das Regionskürzel darf höchstens 2 Zeichen enthalten.")
    if not region_name:
        raise ValueError("Der Regionsname darf nicht leer sein.")
    if not country:
        raise ValueError("Das Land darf nicht leer sein.")

    with closing(sqlite3.connect(path)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            if original_id is None:
                connection.execute(
                    """
                    INSERT INTO tblRegion
                        (DestRegionID, DestRegionName, DestCountry)
                    VALUES (?, ?, ?)
                    """,
                    (region_id, region_name, country),
                )
            else:
                cursor = connection.execute(
                    """
                    UPDATE tblRegion
                    SET DestRegionID = ?, DestRegionName = ?, DestCountry = ?
                    WHERE DestRegionID = ?
                    """,
                    (region_id, region_name, country, original_id),
                )
                if cursor.rowcount == 0:
                    raise ValueError("Die ausgewählte Region ist nicht mehr vorhanden.")

    return region_id, region_name, country


def delete_region(path: Path, region_id: str) -> None:
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            cursor = connection.execute(
                "DELETE FROM tblRegion WHERE DestRegionID = ?",
                (region_id,),
            )
            if cursor.rowcount == 0:
                raise ValueError("Die ausgewählte Region ist nicht mehr vorhanden.")


class RegionForm:
    """Formular fuer die Regionen (ohne eigene App, einbettbar)."""

    def __init__(self):
        self.path = None
        self.selected_region_id = None

        self.region_id = toga.TextInput(
            placeholder="max. 2 Zeichen",
            style=Pack(width=100),
        )
        self.region_name = toga.TextInput(
            placeholder="Regionsname",
            style=Pack(flex=2),
        )
        self.country = toga.TextInput(
            placeholder="Land",
            style=Pack(flex=2),
        )
        self.status = toga.Label("", style=Pack(padding_top=8))

        self.region_table = toga.Table(
            columns=[
                AccessorColumn("Kürzel", "DestRegionID"),
                AccessorColumn("Region", "DestRegionName"),
                AccessorColumn("Land", "DestCountry"),
            ],
            data=ListSource(accessors=REGION_ACCESSORS, data=[]),
            on_select=self.select_region,
            style=Pack(height=260),
        )

        self.content = toga.Box(style=Pack(direction=COLUMN, padding=16, flex=1))
        self.content.add(toga.Label("Regionen", style=Pack(padding_bottom=4)))
        self.content.add(self.region_table)
        self.content.add(self._editor_row())

        buttons = toga.Box(style=Pack(direction=ROW, padding_top=8))
        buttons.add(toga.Button("Neu", on_press=self.new_region))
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
        self.content.add(buttons)
        self.content.add(self.status)

        try:
            self.path = database_path()
            self.refresh_regions()
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.status.text = f"Fehler beim Laden: {exc}"

    def _editor_row(self) -> toga.Box:
        row = toga.Box(style=Pack(direction=ROW, padding_top=10))
        row.add(self._editor_field("Kürzel", self.region_id, flex=0))
        row.add(self._editor_field("Regionsname", self.region_name, flex=2))
        row.add(self._editor_field("Land", self.country, flex=2))
        return row

    @staticmethod
    def _editor_field(label: str, field: toga.TextInput, flex: int) -> toga.Box:
        column = toga.Box(
            style=Pack(direction=COLUMN, flex=flex, padding_right=8)
        )
        column.add(toga.Label(label, style=Pack(padding_bottom=3)))
        column.add(field)
        return column

    def refresh_regions(self, selected_region_id: str | None = None):
        regions = load_regions(self.path)
        self.region_table.data = ListSource(
            accessors=REGION_ACCESSORS,
            data=regions,
        )

        if selected_region_id is not None:
            for index, region in enumerate(regions):
                if region[0] == selected_region_id:
                    self.selected_region_id = selected_region_id
                    self.region_id.value = region[0]
                    self.region_name.value = region[1]
                    self.country.value = region[2]
                    self.region_table.scroll_to_row(index)
                    return

        self.selected_region_id = None
        self.region_id.value = ""
        self.region_name.value = ""
        self.country.value = ""
        if not regions:
            self.status.text = "Noch keine Regionen vorhanden."

    def select_region(self, widget):
        selected = widget.selection
        if selected is None:
            return

        self.selected_region_id = selected.DestRegionID
        self.region_id.value = selected.DestRegionID
        self.region_name.value = selected.DestRegionName
        self.country.value = selected.DestCountry
        self.status.text = "Region ausgewählt. Änderungen speichern oder löschen."

    def new_region(self, widget):
        self.selected_region_id = None
        self.region_id.value = ""
        self.region_name.value = ""
        self.country.value = ""
        self.status.text = "Neue Region eingeben und speichern."

    def save(self, widget):
        if self.path is None:
            self.status.text = "Speichern nicht möglich: Datenbankpfad ungültig."
            return

        try:
            region = save_region(
                self.path,
                self.selected_region_id,
                self.region_id.value or "",
                self.region_name.value or "",
                self.country.value or "",
            )
            self.refresh_regions(selected_region_id=region[0])
            self.status.text = "Region gespeichert."
        except (ValueError, sqlite3.Error, OSError) as exc:
            self.status.text = f"Fehler beim Speichern: {exc}"

    def delete(self, widget):
        if self.path is None:
            self.status.text = "Löschen nicht möglich: Datenbankpfad ungültig."
            return
        if self.selected_region_id is None:
            self.status.text = "Zum Löschen zuerst eine Region auswählen."
            return

        try:
            delete_region(self.path, self.selected_region_id)
            self.refresh_regions()
            self.status.text = "Region gelöscht."
        except (ValueError, sqlite3.Error, OSError) as exc:
            self.status.text = f"Fehler beim Löschen: {exc}"


def build(app=None) -> toga.Widget:
    """Einstiegspunkt fuers Hauptmenue (app.py)."""
    return RegionForm().content


class RegionApp(toga.App):
    """Standalone-Start wie bisher: python pgmRegion.py"""

    def startup(self):
        self.main_window = toga.MainWindow(title="Regionen pflegen")
        self.main_window.content = build(self)
        self.main_window.show()


def main():
    return RegionApp("pgmRegion", "org.myroadtrip.pgmregion")


if __name__ == "__main__":
    main().main_loop()
