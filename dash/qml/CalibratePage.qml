import QtQuick

// Calibrate: the owner's corrections to what the unit reports. Each row shows the live
// reading, a stepper for the figure measured with a tool, and SAVE / RESET.
Item {
    id: page
    readonly property real u: win.u
    readonly property color cream: "#efe6d2"
    readonly property color muted: "#8d8676"
    readonly property var cal: settings.calibration
    readonly property bool live: !telemetry.stale

    function signed(v, d) { return (v > 0 ? "+" : v < 0 ? "−" : "±") + Math.abs(v).toFixed(d) }

    component Label: Text {
        color: page.cream
        font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 19 * page.u }
    }
    component Hint: Text {
        color: page.muted; wrapMode: Text.WordWrap
        font { family: "Barlow Semi Condensed"; pixelSize: 13 * page.u }
    }
    component Digits: Row {
        property string value
        property string unit
        spacing: 4 * page.u
        Text { text: parent.value; color: "#ff9a3c"; font { family: "DSEG7 Classic"; bold: true; pixelSize: 24 * page.u } }
        Text { text: parent.unit; color: "#ff9a3c"; anchors.bottom: parent.bottom
               font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 18 * page.u } }
    }
    // − value + : the figure read off the timing light or multimeter
    component Stepper: Row {
        id: st
        property real value
        property real step
        property int decimals: 1
        property string unit
        spacing: 6 * page.u
        Button { u: page.u; width: 44 * page.u; text: "−"; onClicked: st.value = +(st.value - st.step).toFixed(st.decimals) }
        Rectangle {
            width: 88 * page.u; height: 44 * page.u; radius: 8 * page.u
            color: "#cc0e0d0c"; border.color: "#5a5650"
            Text { anchors.centerIn: parent; text: st.value.toFixed(st.decimals) + st.unit; color: page.cream
                   font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 22 * page.u } }
        }
        Button { u: page.u; width: 44 * page.u; text: "+"; onClicked: st.value = +(st.value + st.step).toFixed(st.decimals) }
    }

    Item {
        width: 800 * page.u; height: 480 * page.u
        anchors.centerIn: parent

        Text { x: 14 * page.u; y: 12 * page.u; text: "Calibrate"; color: page.cream
               font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 26 * page.u } }
        Text { x: 136 * page.u; y: 22 * page.u; color: page.muted
               text: "Gauges show what the unit reports; these corrections apply to the checks."
               font { family: "Barlow Semi Condensed"; pixelSize: 14 * page.u } }

        Column {
            x: 10 * page.u; y: 60 * page.u; width: 780 * page.u
            spacing: 8 * page.u

            // timing light
            Rectangle {
                width: parent.width; height: 112 * page.u
                radius: 10 * page.u; color: "#e6121110"; border.color: "#3b3a36"
                Column {
                    x: 16 * page.u; y: 10 * page.u; width: 270 * page.u; spacing: 2 * page.u
                    Label { text: "Timing light" }
                    Hint { width: parent.width
                           text: "Hold a steady speed, read the crank pulley with the light, and set what it reads." }
                    Row {
                        spacing: 10 * page.u
                        Hint { anchors.verticalCenter: parent.verticalCenter; text: "Offset now: " + page.signed(page.cal.strobe, 1) + "°" }
                        Button { u: page.u * 0.8; text: "RESET"; visible: page.cal.strobe !== 0; onClicked: settings.resetTiming() }
                    }
                }
                Column {
                    x: 300 * page.u; y: 14 * page.u; spacing: 2 * page.u
                    Hint { text: "UNIT REPORTS" }
                    Digits { value: page.live ? telemetry.advance.toFixed(1) : "--"; unit: "°" }
                }
                Column {
                    x: 420 * page.u; y: 14 * page.u; spacing: 6 * page.u
                    Hint { text: "LIGHT READS" }
                    Stepper { id: strobe; step: 0.5; unit: "°"; value: Math.round(telemetry.advance * 2) / 2 }
                }
                Row {
                    anchors { right: parent.right; rightMargin: 14 * page.u; bottom: parent.bottom; bottomMargin: 14 * page.u }
                    Button { u: page.u; width: 130 * page.u; text: "SAVE OFFSET"; selected: page.live
                             onClicked: if (page.live) settings.calibrateTiming(strobe.value, telemetry.advance) }
                }
            }

            // voltage
            Rectangle {
                width: parent.width; height: 112 * page.u
                radius: 10 * page.u; color: "#e6121110"; border.color: "#3b3a36"
                Column {
                    x: 16 * page.u; y: 10 * page.u; width: 270 * page.u; spacing: 2 * page.u
                    Label { text: "Voltage" }
                    Hint { width: parent.width
                           text: "Measure across the battery with a multimeter, engine running, and set what it reads." }
                    Row {
                        spacing: 10 * page.u
                        Hint { anchors.verticalCenter: parent.verticalCenter; text: "Trim now: " + page.signed(page.cal.volts, 1) + " V" }
                        Button { u: page.u * 0.8; text: "RESET"; visible: page.cal.volts !== 0; onClicked: settings.resetVolts() }
                    }
                }
                Column {
                    x: 300 * page.u; y: 14 * page.u; spacing: 2 * page.u
                    Hint { text: "UNIT REPORTS" }
                    Digits { value: page.live ? telemetry.rawVolts.toFixed(1) : "--"; unit: "V" }
                }
                Column {
                    x: 420 * page.u; y: 14 * page.u; spacing: 6 * page.u
                    Hint { text: "METER READS" }
                    Stepper { id: meter; step: 0.1; unit: " V"; value: +(telemetry.rawVolts).toFixed(1) }
                }
                Row {
                    anchors { right: parent.right; rightMargin: 14 * page.u; bottom: parent.bottom; bottomMargin: 14 * page.u }
                    Button { u: page.u; width: 130 * page.u; text: "SAVE TRIM"; selected: page.live
                             onClicked: if (page.live) settings.calibrateVolts(meter.value, telemetry.rawVolts) }
                }
            }

            // air pressure, and where the vacuum hose connects
            Rectangle {
                width: parent.width; height: 150 * page.u
                radius: 10 * page.u; color: "#e6121110"; border.color: "#3b3a36"
                Column {
                    x: 16 * page.u; y: 10 * page.u; width: 440 * page.u; spacing: 2 * page.u
                    Label { text: "Air pressure  " + page.cal.baro.toFixed(1) + " kPa" }
                    Hint { width: parent.width
                           text: page.cal.baroWhen ? "Measured " + page.cal.baroWhen + ", with the engine stopped. "
                                                     + "It's measured again at each start, before the engine turns."
                                                   : "Sea level, until it's measured with the key on and the engine stopped." }
                }
                Row {
                    anchors { right: parent.right; rightMargin: 14 * page.u; top: parent.top; topMargin: 22 * page.u }
                    spacing: 8 * page.u
                    Text { id: baroNote; anchors.verticalCenter: parent.verticalCenter; color: "#f08a6e"; text: ""
                           font { family: "Barlow Semi Condensed"; pixelSize: 13 * page.u } }
                    Button { u: page.u; text: "RESET"; visible: page.cal.baroWhen !== ""; onClicked: settings.resetBaro() }
                    Button { u: page.u; text: "MEASURE NOW"
                             onClicked: baroNote.text = curves.measureBaro() ? "" : "Key on, engine stopped" }
                }
                Column {
                    x: 16 * page.u; y: 84 * page.u; width: 560 * page.u; spacing: 2 * page.u
                    Label { text: "Ported vacuum  " + (page.cal.ported ? "on" : "off") }
                    Hint { width: parent.width
                           text: "Turn on if the unit's hose is on a carburetor take-off. It sees almost no vacuum at idle, "
                                 + "so the idle checks stop judging vacuum." }
                }
                Button {
                    anchors { right: parent.right; rightMargin: 14 * page.u; bottom: parent.bottom; bottomMargin: 14 * page.u }
                    u: page.u; width: 130 * page.u; text: page.cal.ported ? "TURN OFF" : "TURN ON"
                    onClicked: settings.setPortedVacuum(!page.cal.ported)
                }
            }
        }
    }
}
