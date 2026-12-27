# umap_export.py
#
# RR, Copilot - 15.09.2026 17:45 Version 1
# MyRoadTrip 2
#
# erstellt geojson-Dateien für die Routenplanung anhand der RTMCode aus der Datenbank db_mrt21.db
# Dateinamen: rtm_<RTMCode>.geojson
#


import json
import sqlite3
import sys
from pathlib import Path

DB_PATH = Path(__file__).with_name("db_mrt21.db")


def export_geojson_for_rtm(rtm_code: int, output_path: str | Path) -> int:
    output_path = Path(output_path)

    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT
                RTDCode,
                RTDName,
                RTDLatitude AS latitude,
                RTDLongitude AS longitude,
                RTDRemark,
                RTDeSequence,
                RTDeVisitDate,
                RTDeRestDays,
                RTDeTravelDays,
                RTDeRelaxDays,
                RTDeDistance,
                RTDeRestDate
            FROM tbl_RTDetail
            WHERE RTMCode = ?
              AND RTDLatitude IS NOT NULL
              AND RTDLongitude IS NOT NULL
              AND TRIM(RTDLatitude) != ''
              AND TRIM(RTDLongitude) != ''
            ORDER BY RTDeSequence
            """,
            (rtm_code,),
        ).fetchall()

    features = []
    for row in rows:
        try:
            latitude = float(row["latitude"])
            longitude = float(row["longitude"])
        except (TypeError, ValueError):
            continue

        properties = {
            "RTDCode": row["RTDCode"],
            "RTDName": row["RTDName"],
            "RTDeSequence": row["RTDeSequence"],
            "RTDeVisitDate": row["RTDeVisitDate"],
            "RTDeRestDays": row["RTDeRestDays"],
            "RTDeTravelDays": row["RTDeTravelDays"],
            "RTDeRelaxDays": row["RTDeRelaxDays"],
            "RTDeDistance": row["RTDeDistance"],
            "RTDRemark": row["RTDRemark"],
            "RTDeRestDate": row["RTDeRestDate"],
        }

        features.append(
            {
                "type": "Feature",
                "properties": properties,
                "geometry": {
                    "type": "Point",
                    "coordinates": [longitude, latitude],
                },
            }
        )

    geojson = {
        "type": "FeatureCollection",
        "features": features,
    }

    with output_path.open("w", encoding="utf-8") as file:
        json.dump(geojson, file, ensure_ascii=False, indent=2)

    return len(features)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(f"Verwendung: {Path(sys.argv[0]).name} <RTMCode> [ausgabe.geojson]")
        raise SystemExit(1)

    try:
        rtm_code = int(sys.argv[1])
    except ValueError:
        print("RTMCode muss eine ganze Zahl sein.")
        raise SystemExit(1)

    output_file = sys.argv[2] if len(sys.argv) > 2 else f"rtm_{rtm_code}.geojson"
    count = export_geojson_for_rtm(rtm_code, output_file)
    print(f"GeoJSON exportiert für RTMCode={rtm_code}: {count} Features")
