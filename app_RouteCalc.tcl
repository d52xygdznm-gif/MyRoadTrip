# Routenberechnung
package require sqlite3
package require http
package require tls
package require json

http::register https 443 ::tls::socket
source [file join [file dirname [info script]] proc_library.tcl]

namespace eval ::RouteCalculation {
	variable db
	variable dbFile [file join [file dirname [info script]] db_mrt21.db]

	proc openDatabase {{fileName ""}} {
		variable db
		variable dbFile

		if {$fileName ne ""} {
			set dbFile $fileName
		}
		if {[info exists db]} {
			$db close
		}
		sqlite3 routeDb $dbFile
		set db routeDb
		return $db
	}

	proc closeDatabase {} {
		variable db
		if {[info exists db]} {
			$db close
			unset db
		}
	}

	# Gibt eine Matrix mit Kopfzeile und den Details der angegebenen Route zurück.
	proc getRouteMatrix {rtmCode} {
		variable db
		if {![info exists db]} {
			openDatabase
		}

		set matrix [list [list RTMCode RTDCode RTDeSequence \
			RTDeVisitDate RTDeRestDays RTDeTravelDays RTDeRelaxDays \
			RTDeDistance RTDeReserved Ziel_Latitude Ziel_Longitude]]

		set query {
			SELECT m.RTMCode,
				   d.RTDCode,
				   d.RTDeSequence,
				   d.RTDeVisitDate,
				   d.RTDeRestDays,
				   d.RTDeTravelDays,
				   d.RTDeRelaxDays,
				   d.RTDeDistance,
				   d.RTDeDuration,
				   d.RTDeReserved,
				   dest.RTDLatitude,
				   dest.RTDLongitude
			FROM tbl_RTMaster AS m
			JOIN tbl_RTDetail AS d ON d.RTMCode = m.RTMCode
			LEFT JOIN tbl_RTDestinations AS dest ON dest.RTDCode = d.RTDCode
			WHERE m.RTMCode = :rtmCode
			ORDER BY d.RTDeSequence
		}

		$db eval $query row {
			lappend matrix [list \
				$row(RTMCode) $row(RTDCode) $row(RTDeSequence) \
				$row(RTDeVisitDate) $row(RTDeRestDays) \
				$row(RTDeTravelDays) $row(RTDeRelaxDays) \
				$row(RTDeDistance) $row(RTDeDuration) $row(RTDeReserved) \
				$row(RTDLatitude) $row(RTDLongitude)]
		}
		return $matrix
	}

	proc updateDistance {rtmCode rtdCode distanceKm durationSeconds	} {
		variable db
		$db eval {
			UPDATE tbl_RTDetail
			SET RTDeDistance = $distanceKm, RTDeDuration = $durationSeconds
			WHERE RTMCode = $rtmCode
			  AND RTDCode = $rtdCode
		}
	}
}
#
# hier wird RTMCode gesetzt - für diese Route werden die Entfernungen berechnet
#
set matrix [::RouteCalculation::getRouteMatrix 3]
set api_key "eyJvcmciOiI1YjNjZTM1OTc4NTExMTAwMDFjZjYyNDgiLCJpZCI6ImUzMWNmOTk4NjA3YjRkNDY4M2JlZTkzMGYzYTE0NWFiIiwiaCI6Im11cm11cjY0In0="

for {set rowIndex 1} {$rowIndex < [expr {[llength $matrix] - 1}]} {incr rowIndex} {
	set currentRow [lindex $matrix $rowIndex]
	set nextRow [lindex $matrix [expr {$rowIndex + 1}]]

	lassign $currentRow RTMCode RTDCode RTDeSequence RTDeVisitDate RTDeRestDays \
		RTDeTravelDays RTDeRelaxDays RTDeDistance RTDeDuration RTDeReserved \
		Start_Latitude Start_Longitude
	lassign $nextRow {} RTDCodeZ {} {} {} {} {} {} {} {} Ziel_Latitude Ziel_Longitude
# puts "Start: $Start_Latitude, $Start_Longitude; Ziel: $Ziel_Latitude, $Ziel_Longitude"
	if {$Start_Latitude eq "" || $Start_Longitude eq "" || \
		$Ziel_Latitude eq "" || $Ziel_Longitude eq ""} {
		puts "Koordinaten fehlen fuer RTDCode $RTDCode oder das Folgeziel."
		continue
	}

	if {[catch {
		set routeInfo [get_route_info $api_key \
			$Start_Longitude $Start_Latitude \
			$Ziel_Longitude $Ziel_Latitude]
		set distance_km [format "%.0f" [dict get $routeInfo distance_km]]
		set duration_seconds [dict get $routeInfo duration_seconds]
		::RouteCalculation::updateDistance $RTMCode $RTDCodeZ $distance_km $duration_seconds
	} errorMessage]} {
		puts stderr "Fehler fuer RTDCode $RTDCode: $errorMessage"
		continue
	}
}
