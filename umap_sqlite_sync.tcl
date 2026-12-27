#!/usr/bin/env tclsh
package require sqlite3
package require http
package require tls
package require json
package require json::write

http::register https 443 ::tls::socket

# =============================================================================
# KONFIGURATION - Passe diese Werte an!
# =============================================================================

# SQLite-Datenbank
set db_file "geodata.db"

# uMap API (Ersetze mit deinen Werten)
set umap_url "https://umap.openstreetmap.fr/de/map/myroadtrip0001_1458073"
set umap_api_url "https://umap.openstreetmap.fr/api/myroadtrip0001_1458073"
set umap_data_url "https://umap.openstreetmap.fr/map/1458073/download/?include_data=1"
set umap_datalayer_update_url "https://umap.openstreetmap.fr/de/map/1458073/datalayer/update"
set umap_datalayer_id "b3094dcb-1ca7-4739-9332-2a163e8c8a79"
set umap_auth_token "x546aG14ECPQ_3AKuskcH9JhJS9xPEORJm3hJxpGKEs"  ;# Bearer Token für API-Zugriff
set umap_session_cookie "mxA9v0wyjBftMNYrTcDrCj2nouzrUxhq"  ;# Optional: sessionid=...; csrftoken=...
set umap_csrf_token "mxA9v0wyjBftMNYrTcDrCj2nouzrUxhq"       ;# Optional: Wert des csrftoken-Cookies

# =============================================================================
# DATENBANK STRUKTUR
# =============================================================================

proc init_database {} {
    global db_file

    sqlite3 db $db_file

    # Tabelle für Geo-Daten erstellen (falls nicht vorhanden)
    db eval {
        CREATE TABLE IF NOT EXISTS locations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            latitude REAL,
            longitude REAL,
            description TEXT,
            umap_id INTEGER,
            last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(name)
        )
    }

    return db
}

# =============================================================================
# UMAP API FUNKTIONEN
# =============================================================================

proc umap_get_headers {} {
    global umap_auth_token umap_session_cookie umap_csrf_token
    set headers [list \
        "Authorization" "Bearer $umap_auth_token" \
        "Accept" "application/json"
    ]

    if {$umap_session_cookie ne ""} {
        lappend headers "Cookie" $umap_session_cookie
    }
    if {$umap_csrf_token ne ""} {
        lappend headers "X-CSRFToken" $umap_csrf_token
    }
    return $headers
}

proc umap_get_map_data {} {
    global umap_data_url

    set headers [umap_get_headers]
    set response [::http::geturl $umap_data_url -headers $headers]

    set status [::http::ncode $response]
    if {[::http::status $response] != "ok" || $status < 200 || $status >= 300} {
        set error_message [::http::error $response]
        ::http::cleanup $response
        if {$status == 401 || $status == 403} {
            error "Kein Zugriff auf die uMap-Karte (HTTP $status). Die Karte muss öffentlich bzw. per Link erreichbar sein oder es muss eine gültige uMap-Session verwendet werden."
        }
        error "Fehler beim Abrufen der uMap-Daten (HTTP $status): $error_message"
    }

    set data [::http::data $response]
    set content_type ""
    foreach {header value} [::http::meta $response] {
        if {[string equal -nocase $header "Content-Type"]} {
            set content_type $value
            break
        }
    }
    ::http::cleanup $response

    if {![string match "application/json*" $content_type]} {
        error "uMap lieferte kein JSON (Content-Type: $content_type)"
    }

    if {[catch {set map_data [::json::json2dict $data]} parse_error]} {
        error "Ungültige JSON-Antwort von uMap: $parse_error"
    }

    set features {}
    if {[dict exists $map_data features]} {
        set features [dict get $map_data features]
    } elseif {[dict exists $map_data layers]} {
        foreach layer [dict get $map_data layers] {
            if {[dict exists $layer features]} {
                foreach feature [dict get $layer features] {
                    lappend features $feature
                }
            }
        }
    }

    return [dict create features $features layers [expr {[dict exists $map_data layers] ? [dict get $map_data layers] : {}}]]
}

proc umap_update_datalayer {layer_id layer} {
    global umap_datalayer_update_url

    set boundary "---------------------------[clock clicks]"
    set geojson [::json::write string $layer]
    set body "--$boundary\r\n"
    append body "Content-Disposition: form-data; name=\"geojson\"; filename=\"layer.geojson\"\r\n"
    append body "Content-Type: application/geo+json\r\n\r\n"
    append body $geojson
    append body "\r\n--$boundary--\r\n"

    set headers [umap_get_headers]
    lappend headers "X-Datalayer-Reference" ""
    set response [::http::geturl "${umap_datalayer_update_url}/$layer_id/" \
        -headers $headers \
        -method POST \
        -query $body \
        -type "multipart/form-data; boundary=$boundary"]

    set status [::http::ncode $response]
    if {$status < 200 || $status >= 300} {
        set error_message [::http::error $response]
        ::http::cleanup $response
        if {$status == 401 || $status == 403} {
            error "uMap verweigert das Ändern des Datenlayers (HTTP $status). Bitte umap_session_cookie und umap_csrf_token aus der eingeloggten uMap-Sitzung konfigurieren."
        }
        error "Fehler beim Aktualisieren des uMap-Datenlayers (HTTP $status): $error_message"
    }

    ::http::cleanup $response
}

proc delete_location {db location_name} {
    global umap_datalayer_id

    set umap_data [umap_get_map_data]
    set deleted_feature_id ""
    set updated_layer ""
    set layer_id ""

    foreach layer [dict get $umap_data layers] {
        if {![dict exists $layer features]} {
            continue
        }

        set current_layer_id $umap_datalayer_id
        if {[dict exists $layer id]} {
            set current_layer_id [dict get $layer id]
        }

        set remaining_features {}
        foreach feature [dict get $layer features] {
            set properties [dict get $feature properties]
            if {[dict exists $properties name] && [dict get $properties name] eq $location_name} {
                set deleted_feature_id [dict get $feature id]
                set layer_id $current_layer_id
                continue
            }
            lappend remaining_features $feature
        }

        if {$deleted_feature_id ne ""} {
            set updated_layer [dict replace $layer features $remaining_features]
            break
        }
    }

    if {$deleted_feature_id eq ""} {
        error "Location nicht auf der uMap-Karte gefunden: $location_name"
    }

    umap_update_datalayer $layer_id $updated_layer
    $db eval {
        DELETE FROM locations WHERE name = $location_name
    }
    puts "Gelöscht: $location_name (uMap-ID: $deleted_feature_id)"
}

proc umap_update_feature {feature_id properties geometry} {
    global umap_api_url

    set feature_url "${umap_api_url}/features/$feature_id"
    set headers [umap_get_headers]

    set payload [dict create \
        type Feature \
        properties $properties \
        geometry $geometry \
    ]

    set json_payload [::json::write string $payload]

    set response [::http::geturl $feature_url \
        -headers $headers \
        -method PATCH \
        -query $json_payload \
        -type "application/json"]

    if {[::http::status $response] != "ok"} {
        error "Fehler beim Aktualisieren des Features: [::http::error $response]"
    }

    ::http::cleanup $response
    return 1
}

proc umap_create_feature {properties geometry} {
    global umap_api_url

    set features_url "${umap_api_url}/features"
    set headers [umap_get_headers]

    set payload [dict create \
        type Feature \
        properties $properties \
        geometry $geometry \
    ]

    set json_payload [::json::write string $payload]

    set response [::http::geturl $features_url \
        -headers $headers \
        -method POST \
        -query $json_payload \
        -type "application/json"]

    set status [::http::ncode $response]
    if {$status < 200 || $status >= 300} {
        set error_message [::http::error $response]
        ::http::cleanup $response
        error "Fehler beim Erstellen des Features (HTTP $status): $error_message"
    }

    set data [::http::data $response]
    set content_type ""
    foreach {header value} [::http::meta $response] {
        if {[string equal -nocase $header "Content-Type"]} {
            set content_type $value
            break
        }
    }
    ::http::cleanup $response

    if {![string match "application/json*" $content_type]} {
        error "uMap lieferte beim Erstellen kein JSON (Content-Type: $content_type)"
    }

    if {[catch {set feature [::json::json2dict $data]} parse_error]} {
        error "Ungültige JSON-Antwort beim Erstellen des uMap-Features: $parse_error"
    }

    return $feature
}

proc umap_delete_feature {feature_id} {
    global umap_api_url

    set feature_url "${umap_api_url}/features/$feature_id"
    set headers [umap_get_headers]

    set response [::http::geturl $feature_url \
        -headers $headers \
        -method DELETE]

    if {[::http::status $response] != "ok"} {
        error "Fehler beim Löschen des Features: [::http::error $response]"
    }

    ::http::cleanup $response
    return 1
}

# =============================================================================
# SYNCHRONISATIONS FUNKTIONEN
# =============================================================================

proc sync_to_umap {db} {
    puts "Synchronisiere SQLite to uMap..."

    set updated_count 0
    set created_count 0

    # uMap-Daten abrufen
    set umap_data [umap_get_map_data]
    set umap_features [dict get $umap_data features]

    $db eval {
        SELECT id, name, latitude, longitude, description, umap_id
        FROM locations
        WHERE latitude IS NOT NULL AND longitude IS NOT NULL
    } {
        set loc_id $id
        set lat $latitude
        set lon $longitude
        set desc $description

        set geometry [dict create \
            type Point \
            coordinates [list $lon $lat] \
        ]

        set properties [dict create \
            name $name \
            description $desc \
            _umap_options [dict create color "#ff0000"] \
        ]

        # Prüfen, ob Feature bereits in uMap existiert
        set feature_exists 0
        set feature_id 0

        foreach feature $umap_features {
            set props [dict get $feature properties]
            if {[dict get $props name] eq $name} {
                set feature_exists 1
                set feature_id [dict get $feature id]
                break
            }
        }

        if {$feature_exists} {
            # Feature aktualisieren
            umap_update_feature $feature_id $properties $geometry
            incr updated_count

            # uMap-ID in der Datenbank speichern
            $db eval {
                UPDATE locations SET umap_id = $feature_id, last_updated = CURRENT_TIMESTAMP
                WHERE id = $loc_id
            }

            puts "Aktualisiert: $name (uMap-ID: $feature_id)"
        } else {
            # Neues Feature erstellen
            set new_feature [umap_create_feature $properties $geometry]
            set new_feature_id [dict get $new_feature id]

            # uMap-ID in der Datenbank speichern
            $db eval {
                UPDATE locations SET umap_id = $new_feature_id, last_updated = CURRENT_TIMESTAMP
                WHERE id = $loc_id
            }

            incr created_count
            puts "✅ Erstellt: $name (uMap-ID: $new_feature_id)"
        }
    }

    puts "Synchronisation abgeschlossen: $created_count neu, $updated_count aktualisiert"
}

proc sync_from_umap {db} {
    puts "Synchronisiere uMap to SQLite..."

    # uMap-Daten abrufen
    set umap_data [umap_get_map_data]
    set umap_features [dict get $umap_data features]

    set updated_count 0
    set created_count 0
    set skipped_count 0

    foreach feature $umap_features {
        if {![dict exists $feature id] || ![dict exists $feature properties] || ![dict exists $feature geometry]} {
            incr skipped_count
            continue
        }

        set feature_id [dict get $feature id]
        set properties [dict get $feature properties]
        set geometry [dict get $feature geometry]

        if {![dict exists $properties name] || [string trim [dict get $properties name]] eq ""} {
            incr skipped_count
            continue
        }

        set name [dict get $properties name]
        set desc ""
        if {[dict exists $properties description]} {
            set desc [dict get $properties description]
        }

        if {![dict exists $geometry coordinates] || [llength [dict get $geometry coordinates]] < 2} {
            incr skipped_count
            continue
        }

        set coords [dict get $geometry coordinates]
        set lon [lindex $coords 0]
        set lat [lindex $coords 1]

        # Prüfen, ob Location bereits in der Datenbank existiert
        set existing [$db eval {
            SELECT id, umap_id FROM locations WHERE name = $name
        }]

        if {[llength $existing] > 0} {
            # Location aktualisieren
            $db eval {
                UPDATE locations
                SET latitude = $lat, longitude = $lon, 
                    description = $desc, umap_id = $feature_id,
                    last_updated = CURRENT_TIMESTAMP
                WHERE name = $name
            }
            incr updated_count
            puts "Aktualisiert: $name (Koordinaten: $lat, $lon)"
        } else {
            # Neue Location einfügen
            $db eval {
                INSERT INTO locations (name, latitude, longitude, description, umap_id)
                VALUES ($name, $lat, $lon, $desc, $feature_id)
            }
            incr created_count
            puts "Erstellt: $name (Koordinaten: $lat, $lon)"
        }
    }

    puts "Synchronisation abgeschlossen: $created_count neu, $updated_count aktualisiert, $skipped_count übersprungen"
}

proc export_to_geojson {db filename} {
    puts "Exportiere Daten nach GeoJSON: $filename..."

    set features [list]

    set locations [$db eval {
        SELECT name, latitude, longitude, description
        FROM locations
        WHERE latitude IS NOT NULL AND longitude IS NOT NULL
    }]

    foreach loc $locations {
        set name [dict get $loc name]
        set lat [dict get $loc latitude]
        set lon [dict get $loc longitude]
        set desc [dict get $loc description]

        lappend features [dict create \
            type Feature \
            properties [dict create name $name description $desc] \
            geometry [dict create \
                type Point \
                coordinates [list $lon $lat] \
            ] \
        ]
    }

    set geojson [dict create \
        type FeatureCollection \
        features $features \
    ]

    set json_output [::json::write string $geojson]

    set file [open $filename w]
    puts $file $json_output
    close $file

    puts "Export erfolgreich: $filename"
}

proc import_from_geojson {db filename} {
    puts "Importiere Daten von GeoJSON: $filename..."

    set file [open $filename r]
    set content [read $file]
    close $file

    set data [::json::json2dict $content]
    set features [dict get $data features]

    set imported_count 0

    foreach feature $features {
        set properties [dict get $feature properties]
        set geometry [dict get $feature geometry]

        set name [dict get $properties name]
        set desc [dict get $properties description]
        set coords [dict get $geometry coordinates]
        set lon [lindex $coords 0]
        set lat [lindex $coords 1]

        # Prüfen, ob Location bereits existiert
        set existing [$db eval {SELECT id FROM locations WHERE name = $name}]

        if {[llength $existing] == 0} {
            $db eval {
                INSERT INTO locations (name, latitude, longitude, description)
                VALUES ($name, $lat, $lon, $desc)
            }
            incr imported_count
            puts "Importiert: $name ($lat, $lon)"
        } else {
            puts "Übersprungen (bereits vorhanden): $name"
        }
    }

    puts "Import abgeschlossen: $imported_count neue Locations"
}

# =============================================================================
# BEISPIEL DATEN
# =============================================================================

proc add_sample_data {db} {
    puts "Füge Beispieldaten hinzu..."

    $db eval {
        INSERT OR IGNORE INTO locations (name, latitude, longitude, description)
        VALUES 
            ('Brandenburger Tor', 52.516275, 13.377689, 'Wahrzeichen von Berlin'),
            ('Eiffelturm', 48.858370, 2.294481, 'Wahrzeichen von Paris'),
            ('Kolosseum', 41.890251, 12.492373, 'Antikes Amphitheater in Rom')
    }

    puts "Beispieldaten hinzugefügt"
}

# =============================================================================
# HAUPTPROGRAMM
# =============================================================================

proc show_usage {} {
    puts "uMap  - SQLite Synchronisationstool"
    puts ""
    puts "Verfügbare Befehle:"
    puts "  init              - Datenbank initialisieren"
    puts "  sample            - Beispieldaten hinzufügen"
    puts "  to_umap           - Daten von SQLite zu uMap synchronisieren"
    puts "  from_umap         - Daten von uMap zu SQLite synchronisieren"
    puts "  delete <Name>     - Location auf uMap und in SQLite löschen"
    puts "  export <file>     - Daten als GeoJSON exportieren"
    puts "  import <file>     - Daten aus GeoJSON importieren"
    puts "  list              - Alle Locations anzeigen"
    puts "  help              - Diese Hilfe anzeigen"
    puts ""
}

proc list_locations {db} {
    puts "Aktuelle Locations in der Datenbank:"
    puts ""

    set location_count 0
    $db eval {
        SELECT id, name, latitude, longitude, description, umap_id, last_updated
        FROM locations
        ORDER BY name
    } {
        incr location_count

        puts "ID: $id | $name"
        puts "   Koordinaten: $latitude, $longitude"
        puts "   Beschreibung: $description"
        puts "   uMap-ID: [expr {$umap_id != "" ? $umap_id : "nicht synchronisiert"}]"
        puts "   Letzte Aktualisierung: $last_updated"
        puts ""
    }

    if {$location_count == 0} {
        puts "Keine Locations gefunden."
    }
}

# Main
if {[llength $argv] == 0} {
    show_usage
    exit 1
}

set command [lindex $argv 0]

set db [init_database]

switch $command {
    "init" {
        puts "Datenbank initialisiert: $db_file"
    }
    "sample" {
        add_sample_data $db
    }
    "to_umap" {
        sync_to_umap $db
    }
    "from_umap" {
        sync_from_umap $db
    }
    "delete" {
        if {[llength $argv] < 2} {
            puts "Fehler: Bitte gib den Namen der Location an"
            puts "Beispiel: $argv0 delete \"Eiffelturm\""
            exit 1
        }
        delete_location $db [join [lrange $argv 1 end] " "]
    }
    "export" {
        if {[llength $argv] < 2} {
            puts "Fehler: Bitte gib einen Dateinamen an"
            puts "Beispiel: $argv0 export output.geojson"
            exit 1
        }
        export_to_geojson $db [lindex $argv 1]
    }
    "import" {
        if {[llength $argv] < 2} {
            puts "Fehler: Bitte gib einen Dateinamen an"
            puts "Beispiel: $argv0 import data.geojson"
            exit 1
        }
        import_from_geojson $db [lindex $argv 1]
    }
    "list" {
        list_locations $db
    }
    "help" -
    default {
        show_usage
    }
}

$db close