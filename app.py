"""Routenplanung - Hauptmenue (Toga / BeeWare, Android-tauglich).

Oberste Menue-Ebene: Planung, Interface, System.
Jeder Eintrag laedt ein pgm*.py und zeigt dessen Inhalt im Hauptfenster.

Vertrag fuer die pgm*.py-Programme:
    def build(app, **kwargs) -> toga.Widget
Die Funktion liefert das Haupt-Widget des Programms (statt eine eigene
toga.App zu starten). Unter Android gibt es nur ein Fenster, daher wird
der Inhalt des Hauptfensters ausgetauscht.
"""
import importlib.util
import os
from pathlib import Path
import sys
import traceback

import toga
from toga import Command, Group
from toga.style import Pack

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Im Briefcase-Paket (Linux/Android) ist dieser Code Teil des Pakets mrt23;
# die pgm*-Module werden dann ueber Paket-Imports geladen statt ueber Dateipfade.
PACKAGE = __package__ or None

# Nur im losen Datei-Modus: damit "from pgmParam import database_path" funktioniert
if not PACKAGE and BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

# Menue-Struktur: (Bezeichnung oberste Ebene, [(Eintrag, Programmdatei), ...])
MENU = [
    ("Planung", [
        ("Ziele", "pgmDestination.py"),
        ("Regionen", "pgmRegion.py"),
        ("Route", "pgmRouteMaster.py"),
    ]),
    ("Interface", [
        ("Export", "pgmExport.py"),
        ("Import", "pgmImport.py"),
    ]),
    ("System", [
        ("Parameter", "pgmParam.py"),
        ("Stellplatz-Typ", "pgmType.py"),
        ("Datenbank anlegen", "pgmDBCreate.py"),
    ]),
]


def program_path(filename):
    return os.path.join(BASE_DIR, filename)


def module_available(filename):
    name = os.path.splitext(filename)[0]
    if PACKAGE:
        try:
            return importlib.util.find_spec(f".{name}", PACKAGE) is not None
        except (ImportError, ValueError):
            return False
    return os.path.isfile(program_path(filename))


def load_module(filename):
    name = os.path.splitext(filename)[0]
    if PACKAGE:
        return importlib.import_module(f".{name}", PACKAGE)
    spec = importlib.util.spec_from_file_location(name, program_path(filename))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class RoutenApp(toga.App):
    def startup(self):
        self.main_window = toga.MainWindow(title=self.formal_name)
        self.show_home()
        self._build_menu()
        self.main_window.show()

    # ---- Inhalt des Hauptfensters -------------------------------------
    def show_home(self, message="Bitte Menue waehlen."):
        if message == "Bitte Menue waehlen.":
            image_path = Path(BASE_DIR) / "pic_Menu_background23_11261535.png"
            self.main_window.content = toga.ImageView(
                image=toga.Image(image_path.read_bytes()),
                style=Pack(flex=1),
            )
        else:
            self.main_window.content = toga.Box(
                children=[toga.Label(message)],
            )

    def _start(self, label, filename, **build_args):
        try:
            module = load_module(filename)
            build = getattr(module, "build", None)
            if not callable(build):
                raise AttributeError(
                    f"{filename} hat keine Funktion build(app) - "
                    "siehe Hinweis am Anfang von app.py"
                )
            self.main_window.content = build(self, **build_args)
        except Exception:
            self.show_home(f"Fehler in {filename}:\n{traceback.format_exc()}")

    # ---- Menue -----------------------------------------------------------
    def _build_menu(self):
        commands = []
        for order, (title, items) in enumerate(MENU, start=1):
            group = Group(title, order=order)
            for pos, (label, filename) in enumerate(items, start=1):
                available = module_available(filename)
                commands.append(
                    Command(
                        self._make_handler(label, filename),
                        text=label if available else f"{label} (nicht verfuegbar)",
                        group=group,
                        order=pos,
                        enabled=available,
                    )
                )
        self.commands.add(*commands)

    def _make_handler(self, label, filename):
        def handler(command, **kwargs):
            self._start(label, filename)
        return handler


def main():
    return RoutenApp("MyRoadTrip23", "de.rekerhaus.mrt23")


if __name__ == "__main__":
    main().main_loop()
