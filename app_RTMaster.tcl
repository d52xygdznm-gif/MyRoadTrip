# app_RTMaster.tcl
# RR - 14.09.2026 11:13 Version 1.02
# MyRoadTrip 2
#
# 1.01 - RTStart hinzugefügt, Änderungen ermöglicht 
# 1.02 - Destinations Button hinzugefügt, um die app_SelectDestination.tcl zu starten
#

package require Tk
package require sqlite3

set launcherDir [file dirname [file normalize [info script]]]

# ======================
# 1. DATENBANK SETUP
# ======================
set dbFile "db_mrt21.db"

# Datenbank öffnen 

sqlite3 db $dbFile
set editRTMCode ""


# ======================
# 2. GUI ERSTELLEN
# ======================
wm title . "Road Trip Master - app_RTMaster"
wm geometry . 1000x600

# ----------------------
# Menüleiste
# ----------------------
menu .menubar
. configure -menu .menubar

# Datei-Menü
menu .menubar.datei -tearoff 0
.menubar add cascade -label "Roadtrips" -menu .menubar.datei
.menubar.datei add command -label "New Road Trip" -command ProcNewRoadTrip
.menubar.datei add command -label "Show all Road Trips" -command ProcShowAll
.menubar.datei add separator
.menubar.datei add command -label "Exit" -command exit
.menubar.datei add command -label "About" -command {tk_messageBox -message "My Road Trip 2 from Rainer" -title "About"}

# Hilfe-Menü
menu .menubar.hilfe -tearoff 0
.menubar add cascade -label "Hilfe" -menu .menubar.hilfe


# ----------------------
# Eingabemaske (Frame)
# ----------------------
frame .inputFrame -padx 10 -pady 10
pack .inputFrame -fill x -pady 5

label .inputFrame.lblTripCode -text "TripCode:"
entry .inputFrame.entTripCode -width 20
pack .inputFrame.lblTripCode .inputFrame.entTripCode -side left -padx 5

label .inputFrame.lblTripName -text "TripName:"
entry .inputFrame.entTripName -width 20
pack .inputFrame.lblTripName .inputFrame.entTripName -side left -padx 5

label .inputFrame.lblTripStart -text "TripStart:"
entry .inputFrame.entTripStart -width 20
pack .inputFrame.lblTripStart .inputFrame.entTripStart -side left -padx 5

frame .inputFrame.row2 -padx 10 -pady 5
pack .inputFrame.row2 -fill x


button .inputFrame.btnSave -text "Save" -command ProcSave
button .inputFrame.btnDelete -text "Delete" -command ProcDelete
button .inputFrame.btnChange -text "Change" -command ProcChange
button .inputFrame.btnDestinations -text "Destinations" -command ProcDestinations
pack .inputFrame.btnSave .inputFrame.btnDelete .inputFrame.btnChange .inputFrame.btnDestinations -side left -padx 5 -pady 5

# ----------------------
# Ergebnis-Anzeige (Listbox mit Scrollbar)
# ----------------------
frame .listFrame
pack .listFrame -fill both -expand true -padx 10 -pady 5

listbox .listFrame.lstRTMaster -height 10 -width 70 -selectmode single
scrollbar .listFrame.scr -command {.listFrame.lstRTMaster yview}
.listFrame.lstRTMaster configure -yscrollcommand {.listFrame.scr set}

pack .listFrame.scr -side right -fill y
pack .listFrame.lstRTMaster -side left -fill both -expand true

# ======================
# 3. FUNKTIONEN
# ======================
proc IsValidDate {date} {
    if {![regexp {^(0[1-9]|[12][0-9]|3[01])\.(0[1-9]|1[0-2])\.[0-9]{4}$} $date]} {
        return 0
    }

    if {[catch {set timestamp [clock scan $date -format {%d.%m.%Y} -gmt 1]}]} {
        return 0
    }

    return [expr {[clock format $timestamp -format {%d.%m.%Y} -gmt 1] eq $date}]
}

proc ProcNewRoadTrip {} {
    global editRTMCode
    set editRTMCode ""
    .inputFrame.entTripCode delete 0 end
    .inputFrame.entTripName delete 0 end
    .inputFrame.entTripStart delete 0 end
}

proc ProcSelect {} {
    set selection [.listFrame.lstRTMaster curselection]

    if {[llength $selection] == 0} {
        tk_messageBox -message "Bitte waehlen Sie einen Road Trip aus!" -title "Fehler" -type ok -icon error
        return [list 0 0]
    }

    set index [lindex $selection 0]
    set RTMaster [.listFrame.lstRTMaster get $index]

    # ID aus dem Listeneintrag extrahieren (Format: "ID: Vorname Nachname...")

    set id [lindex [split $RTMaster] 1]
    set id [string trim $id ":"]
      return [list $id $index]
    }


proc ProcSave {} {
    global editRTMCode
    set RTMCode [.inputFrame.entTripCode get]
    set RTMName [.inputFrame.entTripName get]
    set RTMStart [.inputFrame.entTripStart get]

    if {$RTMCode eq "" || $RTMName eq "" || $RTMStart eq ""} {
        tk_messageBox -message "Alle Felder sind Pflichtfelder!" -title "Fehler" -type ok -icon error
        return
    }

    if {![IsValidDate $RTMStart]} {
        tk_messageBox -message "TripStart muss ein gueltiges Datum im Format TT.MM.JJJJ sein!" -title "Fehler" -type ok -icon error
        return
    }

    if {$editRTMCode ne ""} {
        db eval {
            UPDATE tbl_RTMaster
            SET RTMCode = $RTMCode, RTMName = $RTMName, RTMStart = $RTMStart
            WHERE RTMCode = $editRTMCode
        }
    } else {
        if {[db onecolumn {SELECT COUNT(*) FROM tbl_RTMaster WHERE RTMCode = $RTMCode}] > 0} {
            tk_messageBox -message "Dieser TripCode ist bereits vorhanden!" -title "Fehler" -type ok -icon error
            return
        }

        db eval {
            INSERT INTO tbl_RTMaster (RTMCode, RTMName, RTMStart)
            VALUES ($RTMCode, $RTMName, $RTMStart)
        }
    }

    tk_messageBox -message "Road Trip saved!" -title "Success" -type ok -icon info

    ProcNewRoadTrip
    ProcShowAll
}

proc ProcChange {} {
    global editRTMCode
    lassign [ProcSelect] id index

    if {$id == 0} {
        return
    }

    set editRTMCode $id

    db eval {
        SELECT RTMCode, RTMName, RTMStart
        FROM tbl_RTMaster
        WHERE RTMCode = $id
    } {
        .inputFrame.entTripCode delete 0 end
        .inputFrame.entTripCode insert 0 $RTMCode
        .inputFrame.entTripName delete 0 end
        .inputFrame.entTripName insert 0 $RTMName
        .inputFrame.entTripStart delete 0 end
        .inputFrame.entTripStart insert 0 $RTMStart
    }
}

proc ProcDelete {} {
    
    lassign [ProcSelect] id index

    if {$id == 0} {
        return
    }

    if {[tk_messageBox -message "Soll der Road Trip wirklich geloescht werden?" -title "Bestaetigung" -type yesno -icon question] eq "yes"} {
        db eval {DELETE FROM tbl_RTMaster WHERE RTMCode = $id}
        .listFrame.lstRTMaster delete $index
        tk_messageBox -message "Road Trip geloescht!" -title "Erfolg" -type ok -icon info
    }
}

proc launchApp {scriptName args} {
    global launcherDir
    set wishExecutable [auto_execok wish]
    set scriptPath [file join $launcherDir $scriptName]

    if {![file exists $scriptPath]} {
        tk_messageBox -title "Launcher" -icon error -type ok \
            -message "Script not found:\n$scriptPath"
        return
    }

    if {$wishExecutable eq ""} {
        tk_messageBox -title "Launcher" -icon error -type ok \
            -message "The Tcl/Tk wish executable was not found."
        return
    }

    set currentDir [pwd]
    cd $launcherDir
    set launchResult [catch {exec $wishExecutable $scriptPath {*}$args &} launchError]
    cd $currentDir

    if {$launchResult} {
        tk_messageBox -title "Launcher" -icon error -type ok \
            -message "Could not start $scriptName:\n$launchError"
    }
}

proc ProcDestinations {} {
    
    lassign [ProcSelect] id index

    if {$id == 0} {
        return
    }
    launchApp app_SelectDestination.tcl $id
    }

proc ProcShowAll {} {
    .listFrame.lstRTMaster delete 0 end

    db eval {SELECT RTMCode, RTMName, RTMStart FROM tbl_RTMaster ORDER BY RTMName, RTMCode} {
        .listFrame.lstRTMaster insert end "ID: $RTMCode | $RTMName | $RTMStart  "
    }
}

# ======================
# 4. START
# ======================
ProcShowAll