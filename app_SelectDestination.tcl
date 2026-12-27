# app_SelectDestination.tcl
# RR - 13.09.2026 11:50 Version 1.01
# MyRoadTrip 2
#
# zusammenstellen des Roadtrips, d.h. Ziele auswählen und in eine Liste schreiben
# 13.09: Übergabe RTMCode als Parameter
#
# Parameters:

set RTMCode $argv


package require Tk
package require sqlite3

# ======================
# 1. DATENBANK SETUP
# ======================
set dbFile "db_mrt21.db"

# Datenbank öffnen 

sqlite3 db $dbFile
set detailColumns [db eval {PRAGMA table_info(tbl_RTDetail)}]
if {[lsearch -exact $detailColumns RTDLatitude] == -1} {
    db eval {ALTER TABLE tbl_RTDetail ADD COLUMN RTDLatitude TEXT}
}
if {[lsearch -exact $detailColumns RTDLongitude] == -1} {
    db eval {ALTER TABLE tbl_RTDetail ADD COLUMN RTDLongitude TEXT}
}
if {[lsearch -exact $detailColumns RTDName] == -1} {
    db eval {ALTER TABLE tbl_RTDetail ADD COLUMN RTDName TEXT}
}
if {[lsearch -exact $detailColumns RTDRemark] == -1} {
    db eval {ALTER TABLE tbl_RTDetail ADD COLUMN RTDRemark TEXT}
}
db eval {
    UPDATE tbl_RTDetail
    SET RTDName = (SELECT RTDName FROM tbl_RTDestinations WHERE tbl_RTDestinations.RTDCode = tbl_RTDetail.RTDCode),
        RTDRemark = (SELECT RTDRemark FROM tbl_RTDestinations WHERE tbl_RTDestinations.RTDCode = tbl_RTDetail.RTDCode)
    WHERE RTDName IS NULL OR RTDRemark IS NULL
}
# ======================
# 2. GUI ERSTELLEN
# ======================
wm title . "Road Trip Detail - app_RTDetail"
wm geometry . 1000x200

# ----------------------
# Menüleiste
# ----------------------
menu .menubar
. configure -menu .menubar

# Datei-Menü
menu .menubar.datei -tearoff 0
.menubar add cascade -label "Select Destination" -menu .menubar.datei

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

set RTMName [db onecolumn {SELECT RTMName FROM tbl_RTMaster WHERE RTMCode = $RTMCode}]
label .inputFrame.lblTrip -text "Road Trip: $RTMCode  - $RTMName" -font {Helvetica 12 bold} -anchor w
pack .inputFrame.lblTrip -side top -fill x -padx 5 -pady {0 8}

label .inputFrame.lblSearch -text "Search:"
entry .inputFrame.entSearch -width 20
pack .inputFrame.lblSearch .inputFrame.entSearch -side left -padx 5

button .inputFrame.btnSearch -text "Search" -command ProcSearch
pack .inputFrame.btnSearch  -side left -padx 5 -pady 5

button .inputFrame.btnSelect -text "Select" -command "ProcSelect $RTMCode"
pack .inputFrame.btnSelect  -side left -padx 5 -pady 5

button .inputFrame.btnShowDetails -text "Show Details" -command "ProcShowDetails $RTMCode"
pack .inputFrame.btnShowDetails  -side left -padx 5 -pady 5

frame .detailFrame -padx 10 -pady 5
pack .detailFrame -fill x -padx 10
label .detailFrame.lblSequence -text "Sequence:"
entry .detailFrame.entSequence -width 6
label .detailFrame.lblName -text "Destination:"
entry .detailFrame.entName -width 20
label .detailFrame.lblRemark -text "Remark:"
entry .detailFrame.entRemark -width 20
label .detailFrame.lblVisitDate -text "Visit date:"
entry .detailFrame.entVisitDate -width 12
label .detailFrame.lblRestDays -text "Rest days:"
entry .detailFrame.entRestDays -width 6
label .detailFrame.lblTravelDays -text "Travel days:"
entry .detailFrame.entTravelDays -width 6
label .detailFrame.lblRelaxDays -text "Relax days:"
entry .detailFrame.entRelaxDays -width 6
label .detailFrame.lblDistance -text "Distance:"
entry .detailFrame.entDistance -width 10
checkbutton .detailFrame.chkReserved -text "Reserved" -variable detailReserved
button .detailFrame.btnSave -text "Save details" -command ProcSaveDetail
button .detailFrame.btnDelete -text "Delete detail" -command "ProcDeleteDetail $RTMCode"
pack .detailFrame.lblSequence .detailFrame.entSequence \
    .detailFrame.lblName .detailFrame.entName \
    .detailFrame.lblRemark .detailFrame.entRemark \
    .detailFrame.lblVisitDate .detailFrame.entVisitDate \
    .detailFrame.lblRestDays .detailFrame.entRestDays \
    .detailFrame.lblTravelDays .detailFrame.entTravelDays \
    .detailFrame.lblRelaxDays .detailFrame.entRelaxDays \
    .detailFrame.lblDistance .detailFrame.entDistance \
    .detailFrame.chkReserved .detailFrame.btnSave .detailFrame.btnDelete \
    -side left -padx 3
# ----------------------
# Ergebnis-Anzeige (Tabelle mit Scrollbars)
# ----------------------
frame .listFrame
pack .listFrame -fill both -expand true -padx 10 -pady 5

set tableColumns {detailRowId RTDeSequence RTDName RTType RTDWebpage RTDRemark RTDeVisitDate RTDeRestDays RTDeTravelDays RTDeRelaxDays RTDeDistance RTDeReserved RTDCode}
ttk::treeview .listFrame.lstRTDestinations -columns $tableColumns -displaycolumns [lrange $tableColumns 1 11] -show headings -selectmode browse

set tableHeadings {
    RTDeSequence "Seq."
    RTDName "Destination"
    RTType "Type"
    RTDWebpage "Webpage"
    RTDRemark "Remark"
    RTDeVisitDate "Visit date"
    RTDeRestDays "Rest days"
    RTDeTravelDays "Travel days"
    RTDeRelaxDays "Relax days"
    RTDeDistance "Distance"
    RTDeReserved "Reserved"
}
foreach {column heading} $tableHeadings {
    .listFrame.lstRTDestinations heading $column -text $heading
    .listFrame.lstRTDestinations column $column -width 100 -anchor w
}
.listFrame.lstRTDestinations column RTDeSequence -width 55 -anchor center
scrollbar .listFrame.scr -orient vertical -command {.listFrame.lstRTDestinations yview}
scrollbar .listFrame.scrX -orient horizontal -command {.listFrame.lstRTDestinations xview}
.listFrame.lstRTDestinations configure -yscrollcommand {.listFrame.scr set} -xscrollcommand {.listFrame.scrX set}
bind .listFrame.lstRTDestinations <<TreeviewSelect>> ProcLoadDetail

pack .listFrame.scr -side right -fill y
pack .listFrame.lstRTDestinations -side left -fill both -expand true
pack .listFrame.scrX -side bottom -fill x

# ======================
# 3. FUNKTIONEN
# ======================

# Search for destinations based on the search entry and populate the listbox
#
proc ProcSearch {} {
    .listFrame.lstRTDestinations delete [.listFrame.lstRTDestinations children {}]
    set searchValue [.inputFrame.entSearch get]
    set searchPattern "%$searchValue%"

    db eval {SELECT RTDCode, RTDName, RTType, RTDRemark, RTDWebpage, RTDLatitude, RTDLongitude FROM tbl_RTDestinations WHERE RTDName LIKE $searchPattern ORDER BY RTDName}\
    {.listFrame.lstRTDestinations insert {} end -values [list "" "" $RTDName $RTType $RTDWebpage $RTDRemark "" "" "" "" "" "" $RTDCode]}
}

# Select a destination from the list and add it to the road trip details
#
proc ProcSelect {RTMCode} {
    set selection [.listFrame.lstRTDestinations selection]

    if {[llength $selection] == 0} {
        tk_messageBox -message "Bitte waehlen Sie eine Reiseziele aus!" -title "Fehler" -type ok -icon error
        return
    }

    set item [lindex $selection 0]
    set values [.listFrame.lstRTDestinations item $item -values]
    set RTDCode [lindex $values 12]

  # In Datenbank einfügen

    if {[tk_messageBox -message "Soll das Ziel dem Trip wirklich hinzugefuegt werden?" -title "Bestaetigung" -type yesno -icon question] eq "yes"} {
        set sequence [expr {[db onecolumn {SELECT COUNT(*) FROM tbl_RTDetail WHERE RTMCode = $RTMCode}] + 1}]
        set visitDate [db onecolumn {SELECT RTMStart FROM tbl_RTMaster WHERE RTMCode = $RTMCode}]
        if {$sequence > 1} {
            set visitDate ""
        }
        db eval {
            INSERT INTO tbl_RTDetail (
                RTMCode, RTDCode, RTDName, RTDRemark, RTDeSequence, RTDeVisitDate, RTDeReserved,
                RTDLatitude, RTDLongitude
            )
            SELECT $RTMCode, RTDCode, RTDName, RTDRemark, $sequence, $visitDate, $RTDeReserved,
                   RTDLatitude, RTDLongitude
            FROM tbl_RTDestinations
            WHERE RTDCode = $RTDCode
        }
        tk_messageBox -message "Ziel wurde dem Trip hinzugefuegt!" -title "Erfolg" -type ok -icon info}
# Show Road Trip
    ProcShowDetails $RTMCode

    }

    # Show the details of the selected road trip
    #
proc ProcShowDetails {RTMCode} {
    .listFrame.lstRTDestinations delete [.listFrame.lstRTDestinations children {}]

    db eval {SELECT tbl_RTDetail.rowid, tbl_RTDetail.RTDeSequence, tbl_RTDetail.RTDName, tbl_RTDestinations.RTType, tbl_RTDestinations.RTDWebpage, \
    tbl_RTDetail.RTDRemark, tbl_RTDetail.RTDeVisitDate, tbl_RTDetail.RTDeRestDays, tbl_RTDetail.RTDeTravelDays, \
    tbl_RTDetail.RTDeRelaxDays, tbl_RTDetail.RTDeDistance, tbl_RTDetail.RTDeReserved, tbl_RTDetail.RTDCode FROM tbl_RTDetail AS tbl_RTDetail \
    INNER JOIN tbl_RTDestinations AS tbl_RTDestinations ON tbl_RTDetail.RTDCode = tbl_RTDestinations.RTDCode \
    WHERE tbl_RTDetail.RTMCode = $RTMCode ORDER BY tbl_RTDetail.RTDeSequence}\
        {.listFrame.lstRTDestinations insert {} end -values [list $rowid $RTDeSequence $RTDName $RTType $RTDWebpage $RTDRemark \
        $RTDeVisitDate $RTDeRestDays $RTDeTravelDays $RTDeRelaxDays $RTDeDistance $RTDeReserved $RTDCode]}
}

proc ProcSaveDetail {} {
    global detailReserved
    set selection [.listFrame.lstRTDestinations selection]
    if {[llength $selection] == 0} {
        tk_messageBox -message "Bitte waehlen Sie einen Detail-Eintrag aus!" -title "Fehler" -type ok -icon error
        return
    }

    set values [.listFrame.lstRTDestinations item [lindex $selection 0] -values]
    set rowid [lindex $values 0]
    set sequence [.detailFrame.entSequence get]
    set name [.detailFrame.entName get]
    set remark [.detailFrame.entRemark get]
    set visitDate [.detailFrame.entVisitDate get]
    set restDays [.detailFrame.entRestDays get]
    set travelDays [.detailFrame.entTravelDays get]
    set relaxDays [.detailFrame.entRelaxDays get]
    set distance [.detailFrame.entDistance get]

    if {![regexp {^(0[1-9]|[12][0-9]|3[01])\.(0[1-9]|1[0-2])\.[0-9]{4}$} $visitDate] || \
        [catch {set timestamp [clock scan $visitDate -format {%d.%m.%Y} -gmt 1]}] || \
        [clock format $timestamp -format {%d.%m.%Y} -gmt 1] ne $visitDate} {
        tk_messageBox -message "Das Besuchsdatum muss im Format TT.MM.JJJJ gueltig sein!" -title "Fehler" -type ok -icon error
        return
    }

    foreach {field value} [list "Sequence" $sequence "Rest days" $restDays "Travel days" $travelDays "Relax days" $relaxDays "Distance" $distance] {
        if {$value ne "" && ![string is double -strict $value] || ($field eq "Sequence" && $value ne "" && ![string is integer -strict $value])} {
            tk_messageBox -message "$field muss eine Zahl sein!" -title "Fehler" -type ok -icon error
            return
        }
    }

    db eval {
        UPDATE tbl_RTDetail
        SET RTDName = $name, RTDRemark = $remark,
            RTDeSequence = $sequence, RTDeVisitDate = $visitDate,
            RTDeRestDays = $restDays, RTDeTravelDays = $travelDays,
            RTDeRelaxDays = $relaxDays, RTDeDistance = $distance,
            RTDeReserved = $detailReserved
        WHERE rowid = $rowid
    }
    ProcShowDetails $::RTMCode
}

proc ProcLoadDetail {} {
    global detailReserved
    set selection [.listFrame.lstRTDestinations selection]
    if {[llength $selection] == 0} {
        return
    }

    set values [.listFrame.lstRTDestinations item [lindex $selection 0] -values]
    if {[lindex $values 0] eq ""} {
        return
    }
    .detailFrame.entSequence delete 0 end
    .detailFrame.entSequence insert 0 [lindex $values 1]
    .detailFrame.entName delete 0 end
    .detailFrame.entName insert 0 [lindex $values 2]
    .detailFrame.entRemark delete 0 end
    .detailFrame.entRemark insert 0 [lindex $values 5]
    .detailFrame.entVisitDate delete 0 end
    .detailFrame.entVisitDate insert 0 [lindex $values 6]
    .detailFrame.entRestDays delete 0 end
    .detailFrame.entRestDays insert 0 [lindex $values 7]
    .detailFrame.entTravelDays delete 0 end
    .detailFrame.entTravelDays insert 0 [lindex $values 8]
    .detailFrame.entRelaxDays delete 0 end
    .detailFrame.entRelaxDays insert 0 [lindex $values 9]
    .detailFrame.entDistance delete 0 end
    .detailFrame.entDistance insert 0 [lindex $values 10]
    set detailReserved [lindex $values 11]
}

proc ProcDeleteDetail {RTMCode} {
    set selection [.listFrame.lstRTDestinations selection]
    if {[llength $selection] == 0} {
        return
    }
    set values [.listFrame.lstRTDestinations item [lindex $selection 0] -values]
    set rowid [lindex $values 0]
    if {[tk_messageBox -message "Soll der Detail-Eintrag geloescht werden?" -title "Bestaetigung" -type yesno -icon question] eq "yes"} {
        db eval {DELETE FROM tbl_RTDetail WHERE rowid = $rowid}
        ProcShowDetails $RTMCode
    }
}
    

