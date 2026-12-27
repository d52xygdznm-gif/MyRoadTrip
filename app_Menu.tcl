# app_Menu.tcl
# RR, Copilot - 06.09.2026 18:00 Version 1
# MyRoadTrip 2
#

package require Tk

set launcherDir [file dirname [file normalize [info script]]]
set wishExecutable [auto_execok wish]
set menuBackground [image create photo -file [file join $launcherDir mrt2_Menu_background.png]]

proc launchApp {scriptName} {
	global launcherDir wishExecutable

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
	set launchResult [catch {exec $wishExecutable $scriptPath &} launchError]
	cd $currentDir

	if {$launchResult} {
		tk_messageBox -title "Launcher" -icon error -type ok \
			-message "Could not start $scriptName:\n$launchError"
	}
}

wm title . "MyRoadTrip 2 - Launcher"
wm geometry . 547x340
wm resizable . 0 0

menu .menubar
. configure -menu .menubar

menu .menubar.apps -tearoff 0
.menubar add cascade -label "Applications" -menu .menubar.apps
.menubar.apps add command -label "Road Trip Master" \
	-command {launchApp app_RTMaster.tcl}
.menubar.apps add command -label "Select Destination" \
	-command {launchApp app_SelectDestination.tcl}
.menubar.apps add separator
.menubar.apps add command -label "Exit" -command exit

canvas .content -highlightthickness 0 -background black
pack .content -fill both -expand true
.content create image 0 0 -anchor nw -image $menuBackground
.content create text 273 238 -text "MyRoadTrip 2" \
	-font {TkDefaultFont 20 bold} -fill white
.content create text 273 268 -text "Select an application from the menu." \
	-font {TkDefaultFont 11} -fill white
