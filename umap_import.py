import requests
import json

# UMap-Instanz-URL und API-Endpunkt
umap_url = "https://umap.openstreetmap.fr"  # Ersetze durch deine UMap-Instanz-URL
map_id = "145073"  # ID deiner Karte
api_token = "x546aG14ECPQ_3AKuskcH9JhJS9xPEORJm3hJxpGKEs"  # API-Token für den Zugriff

# GeoJSON-Daten, die hochgeladen werden sollen
geojson_data = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "properties": {"name": "Beispielpunkt"},
            "geometry": {
                "type": "Point",
                "coordinates": [13.404954, 52.520008]  # Berlin
            }
        }
    ]
}

# Upload der Daten
upload_url = f"{umap_url}/api/maps/{map_id}/features"
headers = {
    "Content-Type": "application/json",
    "Authorization": f"Token {api_token}"
}

response = requests.post(upload_url, headers=headers, data=json.dumps(geojson_data))

if response.status_code == 201:
    print("Daten erfolgreich hochgeladen!")
else:
    print(f"Fehler beim Hochladen: {response.status_code} - {response.text}")