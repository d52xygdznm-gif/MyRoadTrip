from contextlib import closing
import os
from pathlib import Path
import sqlite3

import toga
from toga.style import Pack
from toga.style.pack import COLUMN


PARAMETER_FILE = Path(__file__).resolve().with_name("parameter.txt")

SCHEMA = """
CREATE TABLE tblDestination (
    DestCodeID TEXT PRIMARY KEY,
    DestName TEXT,
    DestTypeID TEXT,
    DestDesc TEXT,
    DestWebpage TEXT,
    DestRegionID TEXT,
    DestLatitude REAL,
    DestLongitude REAL,
    FOREIGN KEY (DestTypeID) REFERENCES tblType (DestTypID),
    FOREIGN KEY (DestRegionID) REFERENCES tblRegion (DestRegionID)
);

CREATE TABLE tblParam (
    ParamID INTEGER PRIMARY KEY,
    MaxDistPerDay REAL,
    MaxRideTimePerDay REAL,
    RestDayEveryXDays INTEGER,
    APIKey TEXT
);

CREATE TABLE tblRegion (
    DestRegionID TEXT PRIMARY KEY,
    DestRegionName TEXT,
    DestCountry TEXT
);

CREATE TABLE tblRoute (
    RouteID INTEGER PRIMARY KEY,
    RouteName TEXT,
    RouteStartDate TEXT
);

CREATE TABLE tblRouteDetail (
    RouteID INTEGER NOT NULL,
    RouteSequence INTEGER NOT NULL,
    DestCodeID TEXT NOT NULL,
    VisitDate TEXT,
    RestDays INTEGER,
    TravelDays INTEGER,
    RelaxDays INTEGER,
    Distance REAL,
    Duration REAL,
    Reservation INTEGER CHECK (Reservation IN (0, 1)),
    PRIMARY KEY (RouteID, RouteSequence),
    FOREIGN KEY (RouteID) REFERENCES tblRoute (RouteID) ON DELETE CASCADE,
    FOREIGN KEY (DestCodeID) REFERENCES tblDestination (DestCodeID)
);

CREATE TABLE tblType (
    DestTypID TEXT PRIMARY KEY
);
"""


def database_path(parameter_file: Path = PARAMETER_FILE) -> Path:
    try:
        lines = parameter_file.read_text(encoding="utf-8-sig").splitlines()
    except OSError as exc:
        raise OSError(f"Parameterdatei kann nicht gelesen werden: {parameter_file}") from exc

    database_values = []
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
    return path.resolve()


def create_database(path: Path) -> bool:
    path = path.expanduser().resolve()
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o666)
    except FileExistsError:
        if path.is_file():
            return False
        raise FileExistsError(f"Der Datenbankpfad ist keine Datei: {path}")

    os.close(descriptor)
    try:
        with closing(sqlite3.connect(path)) as connection:
            connection.executescript(SCHEMA)
    except (OSError, sqlite3.Error):
        if path.exists():
            path.unlink()
        raise
    return True


def main() -> int:
    try:
        path = database_path()
        created = create_database(path)
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f"Fehler beim Erstellen der Datenbank: {exc}")
        return 1

    if created:
        print(f"Leere Datenbank angelegt: {path}")
    else:
        print(f"Datenbank existiert bereits, unverändert: {path}")
    return 0


def build(app=None) -> toga.Widget:
    """Einstiegspunkt fuers Hauptmenue (app.py).

    Zeigt einen Button; die Ausgaben von main() erscheinen als Statustext.
    """
    status = toga.Label("", style=Pack(padding_top=10))

    def create(widget):
        try:
            path = database_path()
            created = create_database(path)
        except (OSError, ValueError, sqlite3.Error) as exc:
            status.text = f"Fehler beim Erstellen der Datenbank: {exc}"
            return

        if created:
            status.text = f"Leere Datenbank angelegt: {path}"
        else:
            status.text = f"Datenbank existiert bereits, unverändert: {path}"

    content = toga.Box(style=Pack(direction=COLUMN, padding=20, flex=1))
    content.add(
        toga.Label(
            "Legt eine leere Datenbank an. Eine vorhandene Datenbank bleibt unverändert."
        )
    )
    content.add(
        toga.Button("Datenbank anlegen", on_press=create, style=Pack(padding_top=10))
    )
    content.add(status)
    return content


if __name__ == "__main__":
    raise SystemExit(main())
