# app_Distance_procedure.tcl
# RR+Co - 10.09.2026 09:49 Version 1
# MyRoadTrip 2
#
# Procedure to calculate the distance and expected travel time between two geographic coordinates using the OpenRouteService API.
#

package require http
package require tls
package require json

http::register https 443 ::tls::socket

proc get_route_info {api_key start_lon start_lat end_lon end_lat} {
    set url "https://api.openrouteservice.org/v2/directions/driving-car"
    set query [http::formatQuery \
        api_key $api_key \
        start "$start_lon,$start_lat" \
        end "$end_lon,$end_lat" \
        instructions false \
        geometry false]
    set full_url "$url?$query"

    if {[catch {
        set response [http::geturl $full_url -timeout 10000]
    } error_message]} {
        return -code error "Netzwerkfehler: $error_message"
    }

    set status [http::status $response]
    set http_code [http::ncode $response]
    set body [http::data $response]
    http::cleanup $response

    if {$status ne "ok" || $http_code < 200 || $http_code >= 300} {
        return -code error "OpenRouteService HTTP-Fehler ($http_code): $body"
    }

    if {[catch {set json [::json::json2dict $body]} error_message]} {
        return -code error "Ungültige JSON-Antwort: $error_message"
    }

    set routes {}
    set features {}
    if {[dict exists $json routes]} {
        set routes [dict get $json routes]
    }
    if {[dict exists $json features]} {
        set features [dict get $json features]
    }

    if {[llength $routes] > 0 && \
        [dict exists [lindex $routes 0] summary distance] && \
        [dict exists [lindex $routes 0] summary duration]} {
        set summary [dict get [lindex $routes 0] summary]
        set distance_meters [dict get $summary distance]
        set duration_seconds [dict get $summary duration]
    } elseif {[llength $features] > 0 && \
        [dict exists [lindex $features 0] properties segments]} {
        set distance_meters 0.0
        set duration_seconds 0.0
        foreach segment [dict get [lindex $features 0] properties segments] {
            if {![dict exists $segment distance] || ![dict exists $segment duration]} {
                return -code error "Unerwartetes OpenRouteService-Segment: $body"
            }
            set distance_meters [expr {$distance_meters + [dict get $segment distance]}]
            set duration_seconds [expr {$duration_seconds + [dict get $segment duration]}]
        }
    } else {
        return -code error "Unerwartete OpenRouteService-Antwort: $body"
    }

    set distance_km [expr {$distance_meters / 1000.0}]
    set duration_minutes [expr {int(round($duration_seconds / 60.0))}]
    set hours [expr {$duration_minutes / 60}]
    set minutes [expr {$duration_minutes % 60}]
    set duration_text [format "%d Std. %02d Min." $hours $minutes]

    return [dict create \
        distance_km $distance_km \
        duration_seconds $duration_seconds \
        duration_minutes $duration_minutes \
        duration_text $duration_text]
}

set api_key "eyJvcmciOiI1YjNjZTM1OTc4NTExMTAwMDFjZjYyNDgiLCJpZCI6ImUzMWNmOTk4NjA3YjRkNDY4M2JlZTkzMGYzYTE0NWFiIiwiaCI6Im11cm11cjY0In0="

if {[catch {
    set route [get_route_info \
        $api_key \
        8.3910029 49.0267603 \
        10.975509 50.269985]
} error_message]} {
    puts stderr $error_message
    exit 1
}

puts [format "Straßenentfernung: %.1f km" [dict get $route distance_km]]
puts "Erwartete Fahrtdauer: [dict get $route duration_text]"
