import os
import shutil
import sys
import time
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

try:
    from webdriver_manager.chrome import ChromeDriverManager
except ImportError:  # pragma: no cover
    ChromeDriverManager = None


UMAP_LOGIN_URL = "https://umap.openstreetmap.de/de/login/"
UMAP_MAP_URL = "https://umap.openstreetmap.de/de/map/myroadtrip0001_156235#6/51.000000/2.000000"
USERNAME = "ragnar76149"
GEOJSON_PATH = (Path(__file__).resolve().parent / "rtm_3.geojson").resolve()


def get_password() -> str:
    env_password = os.getenv("UMAP_PASSWORD")
    if env_password:
        return env_password

    password = input("Bitte uMap-Passwort eingeben: ")
    if not password:
        raise ValueError("Passwort darf nicht leer sein.")
    return password


def find_chrome_binary() -> str | None:
    candidates = [
        os.environ.get("CHROME_BIN"),
        os.environ.get("GOOGLE_CHROME_BIN"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files\Chromium\Application\chrome.exe",
        r"C:\Program Files (x86)\Chromium\Application\chrome.exe",
    ]

    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate

    chrome = shutil.which("chrome") or shutil.which("google-chrome") or shutil.which("chromium")
    if chrome:
        return chrome

    return None


def build_driver():
    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1400,1200")

    chrome_binary = find_chrome_binary()
    if chrome_binary:
        options.binary_location = chrome_binary
    else:
        raise FileNotFoundError(
            "Chrome/Chromium wurde nicht gefunden. Bitte installiere Google Chrome oder Chromium, bevor du den Upload startest."
        )

    if ChromeDriverManager is not None:
        driver_path = ChromeDriverManager().install()
        return webdriver.Chrome(service=Service(driver_path), options=options)

    candidates = []
    project_dir = Path(__file__).resolve().parent
    candidates.extend([
        project_dir / "chromedriver.exe",
        project_dir / "chromedriver",
        project_dir / "drivers" / "chromedriver.exe",
        project_dir / "drivers" / "chromedriver",
    ])
    for p in candidates:
        if p.exists():
            return webdriver.Chrome(service=Service(str(p)), options=options)

    raise FileNotFoundError(
        "ChromeDriver wurde nicht gefunden. Bitte installiere Selenium/ChromeDriver oder lege chromedriver.exe im Projektordner ab."
    )


def wait_for_login(driver, wait: WebDriverWait):
    driver.get(UMAP_LOGIN_URL)
    wait.until(EC.visibility_of_element_located((By.ID, "id_username"))).send_keys(USERNAME)
    driver.find_element(By.ID, "id_password").send_keys(get_password())
    driver.find_element(By.CSS_SELECTOR, "button[type='submit']").click()
    wait.until(EC.url_contains("openstreetmap.de/de/"))


def upload_geojson(driver, wait: WebDriverWait):
    if not GEOJSON_PATH.exists():
        raise FileNotFoundError(f"GeoJSON-Datei nicht gefunden: {GEOJSON_PATH}")

    driver.get(UMAP_MAP_URL)
    time.sleep(2)

    add_button = wait.until(
        EC.element_to_be_clickable((By.CSS_SELECTOR, "button[data-target='#umapAddDataModal']"))
    )
    add_button.click()

    upload_tab = wait.until(
        EC.element_to_be_clickable((By.CSS_SELECTOR, "a[href='#umapUploadFile']"))
    )
    upload_tab.click()

    file_input = wait.until(
        EC.presence_of_element_located((By.CSS_SELECTOR, "input[type='file']"))
    )
    file_input.send_keys(str(GEOJSON_PATH))

    time.sleep(2)

    confirm_button = wait.until(
        EC.element_to_be_clickable((By.CSS_SELECTOR, "button.btn-primary[data-dismiss='modal'], .modal-footer .btn-primary"))
    )
    confirm_button.click()

    time.sleep(4)
    print(f"✅ GeoJSON-Datei erfolgreich hochgeladen: {GEOJSON_PATH.name}")
    print(f"Karte: {UMAP_MAP_URL}")


def main():
    driver = build_driver()
    wait = WebDriverWait(driver, 20)

    try:
        wait_for_login(driver, wait)
        upload_geojson(driver, wait)
    except Exception as exc:
        print(f"❌ Fehler beim Upload: {exc}")
        print("Prüfe: ")
        print("- ob Chrome/Chromium installiert ist")
        print("- ob die Datei rtm_3.geojson im Projektordner liegt")
        print("- ob die uMap-Selektoren auf der aktuellen Seite noch gültig sind")
        raise
    finally:
        driver.quit()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nAbbruch durch Benutzer.")
        sys.exit(0)
