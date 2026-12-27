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
set db_file "db_mrt21.db"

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
# UMAP API FUNKTIONEN
# =============================================================================

proc umap_get_headers {} {
    global umap_auth_token umap_session_cookie umap_csrf_token
    set headers [list \
        "Authorization" "Bearer $umap_auth_token" \
        "Accept" "application/json"
    ]

    if {$umap_session_cookie ne ""} {
        set cookie_header $umap_session_cookie
        if {[string first "=" $cookie_header] == -1} {
            set cookie_header "sessionid=$cookie_header"
        }
        if {$umap_csrf_token ne "" && \
            [string first "csrftoken=" $cookie_header] == -1} {
            append cookie_header "; csrftoken=$umap_csrf_token"
        }
        lappend headers "Cookie" $cookie_header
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
        set response_body [::http::data $response]
        ::http::cleanup $response
        if {$status == 401 || $status == 403} {
            error "uMap verweigert das Ändern des Datenlayers (HTTP $status). Prüfe Session-Cookie, CSRF-Token und Bearbeitungsrechte. Serverantwort: $response_body"
        }
        error "Fehler beim Aktualisieren des uMap-Datenlayers (HTTP $status): $error_message"
    }

    ::http::cleanup $response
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


# =============================================================================
# SYNCHRONISATIONS FUNKTIONEN
# =============================================================================

proc sync_to_umap {db rtmCode} {
    global umap_datalayer_id

    puts "Synchronisiere SQLite to uMap..."

    set updated_count 0
    set created_count 0

    # uMap-Daten abrufen
    set umap_data [umap_get_map_data]
    set umap_features [dict get $umap_data features]
    set synced_features $umap_features

    $db eval {
        SELECT RTDeSequence AS id, RTDName AS name,
               RTDLatitude AS latitude, RTDLongitude AS longitude,
               RTDRemark AS description, RTDCode AS umap_id
        FROM tbl_RTDetail
        WHERE RTMCode = $rtmCode
          AND RTDLatitude IS NOT NULL AND RTDLongitude IS NOT NULL
    } {
        set geometry [dict create \
            type Point \
            coordinates [list $longitude $latitude] \
        ]

        set properties [dict create \
            name $name \
            description $description \
            _umap_options [dict create color "#ff0000"] \
        ]

        set feature_exists 0
        set feature_index 0
        set current_index 0

        foreach feature $umap_features {
            if {![dict exists $feature properties]} {
                incr current_index
                continue
            }
            set props [dict get $feature properties]
            if {![dict exists $props name]} {
                incr current_index
                continue
            }
            if {[dict get $props name] eq $name} {
                set feature_exists 1
                set feature_index $current_index
                break
            }
            incr current_index
        }

        if {$feature_exists} {
            set updated_feature [lindex $synced_features $feature_index]
            dict set updated_feature properties $properties
            dict set updated_feature geometry $geometry
            lset synced_features $feature_index $updated_feature
            incr updated_count
            puts "Aktualisiert: $name"
        } else {
            lappend synced_features [dict create \
                type Feature \
                properties $properties \
                geometry $geometry \
            ]
            incr created_count
            puts "Erstellt: $name"
        }
    }

    set layer [dict create type FeatureCollection features $synced_features]
    umap_update_datalayer $umap_datalayer_id $layer

    # Nach dem Layer-Update die von uMap vergebenen IDs übernehmen.
    set updated_map_data [umap_get_map_data]
    foreach feature [dict get $updated_map_data features] {
        if {![dict exists $feature id] || ![dict exists $feature properties]} {
            continue
        }
        set feature_properties [dict get $feature properties]
        if {![dict exists $feature_properties name]} {
            continue
        }
        set feature_id [dict get $feature id]
        set feature_name [dict get $feature_properties name]
        $db eval {
            UPDATE tbl_RTDetail SET RTDCode = $feature_id
            WHERE RTMCode = $rtmCode AND RTDName = $feature_name
        }
    }

    puts "Synchronisation abgeschlossen: $created_count neu, $updated_count aktualisiert"
}

proc sync_from_umap {db rtmCode} {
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
            SELECT RTDeSequence, RTDCode FROM tbl_RTDetail
            WHERE RTMCode = $rtmCode AND RTDName = $name
        }]

        if {[llength $existing] > 0} {
            # Routenziel aktualisieren
            $db eval {
                UPDATE tbl_RTDetail
                SET RTDLatitude = $lat, RTDLongitude = $lon,
                    RTDRemark = $desc, RTDCode = $feature_id
                WHERE RTMCode = $rtmCode AND RTDName = $name
            }
            incr updated_count
            puts "Aktualisiert: $name (Koordinaten: $lat, $lon)"
        } else {
            # Neues Routenziel einfügen
            $db eval {
                INSERT INTO tbl_RTDetail (
                    RTMCode, RTDName, RTDLatitude, RTDLongitude, RTDRemark, RTDCode
                ) VALUES ($rtmCode, $name, $lat, $lon, $desc, $feature_id)
            }
            incr created_count
            puts "Erstellt: $name (Koordinaten: $lat, $lon)"
        }
    }

    puts "Synchronisation abgeschlossen: $created_count neu, $updated_count aktualisiert, $skipped_count übersprungen"
}

proc export_to_geojson {db filename rtmCode} {
    puts "Exportiere Daten nach GeoJSON: $filename..."

    set features [list]

    set locations [$db eval {
        SELECT RTDName AS name, RTDLatitude AS latitude,
               RTDLongitude AS longitude, RTDRemark AS description
        FROM tbl_RTDetail
                WHERE RTMCode = $rtmCode
                    AND RTDLatitude IS NOT NULL AND RTDLongitude IS NOT NULL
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

proc import_from_geojson {db filename rtmCode} {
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

        # Prüfen, ob Routenziel bereits existiert
        set existing [$db eval {
            SELECT RTDeSequence FROM tbl_RTDetail
            WHERE RTMCode = $rtmCode AND RTDName = $name
        }]

        if {[llength $existing] == 0} {
            $db eval {
                INSERT INTO tbl_RTDetail (
                    RTMCode, RTDName, RTDLatitude, RTDLongitude, RTDRemark
                ) VALUES ($rtmCode, $name, $lat, $lon, $desc)
            }
            incr imported_count
            puts "Importiert: $name ($lat, $lon)"
        } else {
            puts "Übersprungen (bereits vorhanden): $name"
        }
    }

    puts "Import abgeschlossen: $imported_count neue Routenziele"
}



# =============================================================================
# HAUPTPROGRAMM
# =============================================================================

proc show_usage {} {
    puts "uMap  - SQLite Synchronisationstool"
    puts ""
    puts "Verfügbare Befehle:"
    puts "  to_umap <RTMCode>   - Routenziele von SQLite zu uMap synchronisieren"
    puts "  from_umap <RTMCode> - Daten von uMap in den Roadtrip synchronisieren"
    puts "  delete <Name>     - Location auf uMap und in SQLite löschen"
    puts "  export <RTMCode> <file> - Daten als GeoJSON exportieren"
    puts "  import <RTMCode> <file> - Daten aus GeoJSON importieren"
    puts "  list <RTMCode>    - Routenziele des Roadtrips anzeigen"
    puts "  help              - Diese Hilfe anzeigen"
    puts ""
}

proc list_locations {db rtmCode} {
    puts "Aktuelle Routenziele in der Datenbank:"
    puts ""

    set location_count 0
    $db eval {
         SELECT RTDeSequence AS id, RTDName AS name,
             RTDLatitude AS latitude, RTDLongitude AS longitude,
             RTDRemark AS description, RTDCode AS umap_id
         FROM tbl_RTDetail
         WHERE RTMCode = $rtmCode
         ORDER BY RTDeSequence
    } {
        incr location_count

        puts "ID: $id | $name"
        puts "   Koordinaten: $latitude, $longitude"
        puts "   Beschreibung: $description"
        puts "   uMap-ID: [expr {$umap_id != "" ? $umap_id : "nicht synchronisiert"}]"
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


if {$command ni {init help}} {
    if {[llength $argv] < 2 || ![string is integer -strict [lindex $argv 1]]} {
        puts "Fehler: RTMCode muss als ganze Zahl übergeben werden."
        show_usage
        $db close
        exit 1
    }
    set rtmCode [lindex $argv 1]
}

switch $command {


    "to_umap" {
        sync_to_umap $db $rtmCode
    }
    "from_umap" {
        sync_from_umap $db $rtmCode
    }


    "export" {
        if {[llength $argv] < 3} {
            puts "Fehler: Bitte gib einen Dateinamen an"
            puts "Beispiel: $argv0 export 1 output.geojson"
            exit 1
        }
        export_to_geojson $db [lindex $argv 2] $rtmCode
    }
    "import" {
        if {[llength $argv] < 3} {
            puts "Fehler: Bitte gib einen Dateinamen an"
            puts "Beispiel: $argv0 import 1 data.geojson"
            exit 1
        }
        import_from_geojson $db [lindex $argv 2] $rtmCode
    }
    "list" {
        list_locations $db $rtmCode
    }
    "help" -
    default {
        show_usage
    }
}

$db close