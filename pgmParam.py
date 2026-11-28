from contextlib import closing
import math
import sqlite3
from pathlib import Path

import toga
from toga.style import Pack
from toga.style.pack import COLUMN


PARAMETER_FILE = Path(__file__).resolve().with_name("parameter.txt")


def database_path(parameter_file: Path = PARAMETER_FILE) -> Path:
    database_values = []
    try:
        lines = parameter_file.read_text(encoding="utf-8-sig").splitlines()
    except OSError as exc:
        raise OSError(f"Parameterdatei kann nicht gelesen werden: {parameter_file}") from exc

    for line in lines:
        key, separator, value = line.partition("\t")
        if separator and key.strip().casefold() == "database":
            database_values.append(value.strip())

    if len(database_values) != 1 or not database_values[0]:
        raise ValueError(
            "In parameter.txt muss genau ein Datenbankpfad im Format "
            "'database<TAB>Pfad' angegeben sein."
        )

    path = Path(database_values[0]).expanduser()
    if not path.is_absolute():
        path = parameter_file.parent / path
    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Datenbankdatei wurde nicht gefunden: {path}")
    return path


def _ensure_api_key_column(connection: sqlite3.Connection) -> None:
    columns = {
        row[1] for row in connection.execute("PRAGMA table_info(tblParam)")
    }
    if "APIKey" not in columns:
        connection.execute("ALTER TABLE tblParam ADD COLUMN APIKey TEXT")


def load_parameter(
    path: Path,
) -> tuple[int, float | None, float | None, int | None, str | None] | None:
    with closing(sqlite3.connect(path)) as connection:
        with connection:
            _ensure_api_key_column(connection)
        rows = connection.execute(
            """
            SELECT ParamID, MaxDistPerDay, MaxRideTimePerDay,
                   RestDayEveryXDays, APIKey
            FROM tblParam
            """
        ).fetchall()

    if len(rows) > 1:
        raise ValueError("tblParam enthält mehr als einen Parametersatz.")
    if not rows:
        return None

    param_id, max_distance, max_ride_time, rest_day_interval, api_key = rows[0]
    return param_id, max_distance, max_ride_time, rest_day_interval, api_key


def save_parameter(
    path: Path,
    max_distance: float,
    max_ride_time: float,
    rest_day_interval: int,
    api_key: str,
) -> None:
    with closing(sqlite3.connect(path)) as connection:
        with connection:
            _ensure_api_key_column(connection)
            rows = connection.execute("SELECT ParamID FROM tblParam").fetchall()
            if len(rows) > 1:
                raise ValueError("tblParam enthält mehr als einen Parametersatz.")
            if rows:
                connection.execute(
                    """
                    UPDATE tblParam
                    SET MaxDistPerDay = ?, MaxRideTimePerDay = ?,
                        RestDayEveryXDays = ?, APIKey = ?
                    WHERE ParamID = ?
                    """,
                    (max_distance, max_ride_time, rest_day_interval, api_key, rows[0][0]),
                )
            else:
                connection.execute(
                    """
                    INSERT INTO tblParam
                        (ParamID, MaxDistPerDay, MaxRideTimePerDay,
                         RestDayEveryXDays, APIKey)
                    VALUES (1, ?, ?, ?, ?)
                    """,
                    (max_distance, max_ride_time, rest_day_interval, api_key),
                )


class ParamForm:
    """Formular fuer die Stammdaten (ohne eigene App, einbettbar)."""

    def __init__(self):
        self.path = None
        self.max_distance = toga.TextInput(style=Pack(flex=1))
        self.max_ride_time = toga.TextInput(style=Pack(flex=1))
        self.rest_day_interval = toga.TextInput(style=Pack(flex=1))
        self.api_key = toga.TextInput(style=Pack(flex=1))
        self.status = toga.Label("", style=Pack(padding_top=10))

        self.content = toga.Box(style=Pack(direction=COLUMN, padding=20, flex=1))
        self.content.add(self._field("Maximale Strecke pro Tag (km)", self.max_distance))
        self.content.add(self._field("Maximale Fahrzeit pro Tag (Stunden)", self.max_ride_time))
        self.content.add(self._field("Ruhetag alle X Tage", self.rest_day_interval))
        self.content.add(self._field("APIKey", self.api_key))
        self.content.add(
            toga.Button("Speichern", on_press=self.save, style=Pack(padding_top=10))
        )
        self.content.add(self.status)

        self.load()

    @staticmethod
    def _field(label: str, field: toga.TextInput) -> toga.Box:
        # Label ueber dem Feld: passt auch auf schmale Android-Displays
        box = toga.Box(style=Pack(direction=COLUMN, padding_bottom=8))
        box.add(toga.Label(label, style=Pack(padding_bottom=2)))
        box.add(field)
        return box

    @staticmethod
    def _format_number(value: float | None) -> str:
        return "" if value is None else format(value, "g")

    @staticmethod
    def _parse_nonnegative_number(label: str, value: str) -> float:
        try:
            number = float(value.strip())
        except ValueError as exc:
            raise ValueError(f"{label} muss eine Zahl sein.") from exc
        if not math.isfinite(number) or number < 0:
            raise ValueError(f"{label} muss eine endliche, nicht negative Zahl sein.")
        return number

    def load(self):
        try:
            self.path = database_path()
            parameter = load_parameter(self.path)
            if parameter is None:
                self.status.text = (
                    "Noch kein Parametersatz vorhanden. Werte eingeben und speichern."
                )
            else:
                _, max_distance, max_ride_time, rest_day_interval, api_key = parameter
                self.max_distance.value = self._format_number(max_distance)
                self.max_ride_time.value = self._format_number(max_ride_time)
                self.rest_day_interval.value = (
                    "" if rest_day_interval is None else str(rest_day_interval)
                )
                self.api_key.value = "" if api_key is None else api_key
                self.status.text = "Parametersatz geladen."
        except (OSError, ValueError, sqlite3.Error) as exc:
            self.path = None
            self.status.text = f"Fehler beim Laden: {exc}"

    def save(self, widget):
        if self.path is None:
            self.status.text = "Speichern nicht möglich: Datenbankpfad oder Datenbank ungültig."
            return

        try:
            max_distance = self._parse_nonnegative_number(
                "Maximale Strecke pro Tag", self.max_distance.value
            )
            max_ride_time = self._parse_nonnegative_number(
                "Maximale Fahrzeit pro Tag", self.max_ride_time.value
            )
            rest_day_interval = int(self.rest_day_interval.value.strip())
            if rest_day_interval < 1:
                raise ValueError("Ruhetag-Intervall muss mindestens 1 sein.")

            save_parameter(
                self.path,
                max_distance,
                max_ride_time,
                rest_day_interval,
                self.api_key.value,
            )
            self.status.text = "Parametersatz gespeichert."
        except (ValueError, sqlite3.Error, OSError) as exc:
            self.status.text = f"Fehler beim Speichern: {exc}"


def build(app=None) -> toga.Widget:
    """Einstiegspunkt fuers Hauptmenue (app.py)."""
    return ParamForm().content


class ParamApp(toga.App):
    """Standalone-Start wie bisher: python pgmParam.py"""

    def startup(self):
        self.main_window = toga.MainWindow(title="Stammdaten")
        self.main_window.content = build(self)
        self.main_window.show()


def main():
    return ParamApp("pgmParam", "org.myroadtrip.pgmparam")


if __name__ == "__main__":
    main().main_loop()
