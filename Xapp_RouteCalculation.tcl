# Routenberechnung
package require sqlite3

set rtmCode 3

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
			RTDeDistance RTDeReserved RTDLatitude RTDLongitude]]

		set query {
			SELECT m.RTMCode,
				   d.RTDCode,
				   d.RTDeSequence,
				   d.RTDeVisitDate,
				   d.RTDeRestDays,
				   d.RTDeTravelDays,
				   d.RTDeRelaxDays,
				   d.RTDeDistance,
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
				$row(RTDeDistance) $row(RTDeReserved) \
				$row(RTDLatitude) $row(RTDLongitude)]
		}
		puts "RouteMatrix: $matrix"
		return $matrix
	}
}

::RouteCalculation::getRouteMatrix $rtmCode
