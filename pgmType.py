from contextlib import closing
import sqlite3
from pathlib import Path

import toga
from toga.style import Pack
from toga.style.pack import COLUMN, ROW

try:
    from .pgmParam import database_path
except ImportError:
    from pgmParam import database_path


def load_types(path: Path) -> list[str]:
    with closing(sqlite3.connect(path)) as connection:
        rows = connection.execute(
            "SELECT DestTypID FROM tblType ORDER BY DestTypID COLLATE NOCASE"
        ).fetchall()
    return [row[0] for row in rows]


def save_type(path: Path, original_type: str | None, type_name: str) -> str:
    type_name = type_name.strip()
    if not type_name:
        raise ValueError("Die Typbezeichnung darf nicht leer sein.")

    with closing(sqlite3.connect(path)) as connection:
        with connection:
            if original_type is None:
                connection.execute(
                    "INSERT INTO tblType (DestTypID) VALUES (?)",
                    (type_name,),
                )
            else:
                cursor = connection.execute(
                    "UPDATE tblType SET DestTypID = ? WHERE DestTypID = ?",
                    (type_name, original_type),
                )
                if cursor.rowcount == 0:
                    raise ValueError("Der ausgewählte Typ ist nicht mehr vorhanden.")
    return type_name


def delete_type(path: Path, type_name: str) -> None:
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            cursor = connection.execute(
                "DELETE FROM tblType WHERE DestTypID = ?",
                (type_name,),
            )
            if cursor.rowcount == 0:
                raise ValueError("Der ausgewählte Typ ist nicht mehr vorhanden.")


class TypeForm:
    """Formular fuer die Stellplatz-Typen (ohne eigene App, einbettbar)."""

    def __init__(self):
        self.path = None
        self.selected_type = None

        self.type_selection = toga.Selection(
            items=[],
            on_change=self.select_type,
            style=Pack(flex=1),
        )
        self.type_name = toga.TextInput(
            placeholder="Typbezeichnung eingeben",
            style=Pack(flex=1),
        )
        self.status = toga.Label("", style=Pack(padding_top=10))

        self.content = toga.Box(style=Pack(direction=COLUMN, padding=20, flex=1))
        self.content.add(self._field("Vorhandene Typen", self.type_selection))
        self.content.add(self._field("Typbezeichnung", self.type_name))

        buttons = toga.Box(style=Pack(direction=ROW, padding_top=8))
        buttons.add(toga.Button("Neu", on_press=self.new_type))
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
            self.refresh_types()
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.status.text = f"Fehler beim Laden: {exc}"

    @staticmethod
    def _field(label: str, field: toga.Widget) -> toga.Box:
        # Label ueber dem Feld: passt auch auf schmale Android-Displays
        box = toga.Box(style=Pack(direction=COLUMN, padding_bottom=8))
        box.add(toga.Label(label, style=Pack(padding_bottom=2)))
        box.add(field)
        return box

    def refresh_types(self, selected_type: str | None = None):
        types = load_types(self.path)
        self.type_selection.items = types
        if types:
            selected = selected_type if selected_type in types else types[0]
            self.type_selection.value = selected
            self.select_type(self.type_selection)
        else:
            self.selected_type = None
            self.type_name.value = ""
            self.status.text = "Noch keine Typen vorhanden."

    def select_type(self, widget):
        self.selected_type = widget.value
        self.type_name.value = widget.value
        self.status.text = "Typ ausgewählt. Bezeichnung ändern und speichern."

    def new_type(self, widget):
        self.selected_type = None
        self.type_name.value = ""
        self.status.text = "Neuen Typ eingeben und speichern."

    def save(self, widget):
        if self.path is None:
            self.status.text = "Speichern nicht möglich: Datenbankpfad ungültig."
            return

        try:
            saved_type = save_type(
                self.path,
                self.selected_type,
                self.type_name.value or "",
            )
            self.refresh_types(selected_type=saved_type)
            self.status.text = "Typ gespeichert."
        except (ValueError, sqlite3.Error, OSError) as exc:
            self.status.text = f"Fehler beim Speichern: {exc}"

    def delete(self, widget):
        if self.path is None:
            self.status.text = "Löschen nicht möglich: Datenbankpfad ungültig."
            return
        if self.selected_type is None:
            self.status.text = "Zum Löschen zuerst einen vorhandenen Typ auswählen."
            return

        try:
            delete_type(self.path, self.selected_type)
            self.selected_type = None
            self.refresh_types()
            self.status.text = "Typ gelöscht."
        except (ValueError, sqlite3.Error, OSError) as exc:
            self.status.text = f"Fehler beim Löschen: {exc}"


def build(app=None) -> toga.Widget:
    """Einstiegspunkt fuers Hauptmenue (app.py)."""
    return TypeForm().content


class TypeApp(toga.App):
    """Standalone-Start wie bisher: python pgmType.py"""

    def startup(self):
        self.main_window = toga.MainWindow(title="Typen pflegen")
        self.main_window.content = build(self)
        self.main_window.show()


def main():
    return TypeApp("pgmType", "org.myroadtrip.pgmtype")


if __name__ == "__main__":
    main().main_loop()
