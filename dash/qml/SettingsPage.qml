import QtQuick

// Settings: what the Curves screen compares with, night mode, brightness, drive recording,
// the 123\TUNE+ the Pi connects to, and shutting the Pi down.
Item {
    id: page
    readonly property real u: win.u
    readonly property color cream: "#efe6d2"
    readonly property color muted: "#8d8676"

    component Label: Text {
        color: page.cream
        font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 19 * page.u }
    }
    component Hint: Text {
        color: page.muted; wrapMode: Text.WordWrap
        font { family: "Barlow Semi Condensed"; pixelSize: 13 * page.u }
    }

    Item {
        width: 800 * page.u; height: 480 * page.u
        anchors.centerIn: parent

        Text { x: 14 * page.u; y: 12 * page.u; text: "Settings"; color: page.cream
               font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 26 * page.u } }

        Rectangle {
            x: 10 * page.u; y: 66 * page.u; width: 780 * page.u; height: 370 * page.u
            radius: 10 * page.u; color: "#e6121110"; border.color: "#3b3a36"

            Flickable {
                id: list
                anchors { fill: parent; margins: 8 * page.u }
                clip: true
                contentHeight: rows.height
                boundsBehavior: Flickable.StopAtBounds
            Column {
                id: rows
                x: 10 * page.u; width: list.width - 20 * page.u

                // compare with
                Item {
                    width: parent.width; height: 62 * page.u
                    Column { anchors.verticalCenter: parent.verticalCenter
                        Label { text: "Compare with" }
                        Hint { text: "The engine whose published advance the Curves screen shows" } }
                    Button { u: page.u; anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                             width: 330 * page.u; text: settings.engineName + "  ›"; onClicked: picker.visible = true }
                }
                // gauge faces: dial and number colors; pairs that don't stand out are dimmed
                Item {
                    width: parent.width; height: 126 * page.u
                    Column {
                        y: 10 * page.u; spacing: 2 * page.u
                        Label { text: "Gauge faces" }
                        Hint { text: "Dial and number colors. Pairs that\nwouldn't stand out are dimmed." }
                        Button { u: page.u * 0.8; text: "CLASSIC"; visible: settings.faces.custom; onClicked: settings.resetFaces() }
                    }
                    Column {
                        anchors.right: parent.right; y: 6 * page.u; spacing: 8 * page.u
                        Repeater {
                            model: [["DIAL", settings.faces.dials, settings.faces.dial, d => settings.setDial(d)],
                                    ["NUMBERS", settings.faces.inks, settings.faces.ink, i => settings.setInk(i)]]
                            Row {
                                id: swRow
                                required property var modelData
                                spacing: 8 * page.u
                                Text { width: 70 * page.u; anchors.verticalCenter: parent.verticalCenter; text: parent.modelData[0]
                                       color: page.muted; font { family: "Barlow Semi Condensed"; pixelSize: 13 * page.u; letterSpacing: 1 * page.u } }
                                Repeater {
                                    model: swRow.modelData[1] || []
                                    Item {
                                        id: sw
                                        required property var modelData
                                        readonly property bool chosen: modelData.id === swRow.modelData[2]
                                        width: 46 * page.u; height: 50 * page.u
                                        opacity: modelData.ok || chosen ? 1 : 0.25
                                        Rectangle {
                                            anchors.horizontalCenter: parent.horizontalCenter
                                            width: 36 * page.u; height: width; radius: width / 2
                                            color: sw.modelData.color
                                            border.color: sw.chosen ? "#f0922c" : "#5a5650"; border.width: (sw.chosen ? 3 : 1) * page.u
                                        }
                                        Text { anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter }
                                               text: sw.modelData.name; color: sw.chosen ? "#f0922c" : page.muted
                                               font { family: "Barlow Semi Condensed"; pixelSize: 10 * page.u } }
                                        MouseArea { anchors.fill: parent; enabled: sw.modelData.ok
                                                    onClicked: swRow.modelData[3](sw.modelData.id) }
                                    }
                                }
                            }
                        }
                    }
                }
                // night
                Item {
                    width: parent.width; height: 62 * page.u
                    Column { anchors.verticalCenter: parent.verticalCenter
                        Label { text: "Night mode" }
                        Hint { text: "Auto follows the panel lights" } }
                    Row {
                        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                        spacing: 8 * page.u
                        Repeater {
                            model: [["auto", "AUTO"], ["day", "DAY"], ["night", "NIGHT"]]
                            Button { required property var modelData; u: page.u; width: 104 * page.u; text: modelData[1]
                                     selected: settings.nightMode === modelData[0]; onClicked: settings.setNightMode(modelData[0]) }
                        }
                    }
                }
                // brightness
                Item {
                    width: parent.width; height: 62 * page.u
                    Column { anchors.verticalCenter: parent.verticalCenter
                        Label { text: "Brightness" }
                        Hint { text: settings.hasBacklight ? "Of the official touch display" : "Set it on the screen itself" } }
                    Item {
                        id: slider
                        visible: settings.hasBacklight
                        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                        width: 330 * page.u; height: 44 * page.u
                        property real value: settings.brightness
                        Rectangle { anchors.verticalCenter: parent.verticalCenter; width: parent.width; height: 6 * page.u
                                    radius: 3 * page.u; color: "#3b3a36" }
                        Rectangle { anchors.verticalCenter: parent.verticalCenter; width: slider.value * parent.width
                                    height: 6 * page.u; radius: 3 * page.u; color: "#f0922c" }
                        Rectangle { x: slider.value * (parent.width - width); anchors.verticalCenter: parent.verticalCenter
                                    width: 30 * page.u; height: 30 * page.u; radius: 15 * page.u; color: page.cream }
                        MouseArea {
                            anchors.fill: parent
                            function set(mx) { slider.value = Math.max(0, Math.min(1, mx / width)); settings.setBrightness(slider.value) }
                            onPressed: m => set(m.x)
                            onPositionChanged: m => set(m.x)
                        }
                    }
                }
                // recording
                Item {
                    width: parent.width; height: 62 * page.u
                    Column { anchors.verticalCenter: parent.verticalCenter
                        Label { text: "Record drives" }
                        Hint { text: "To ~/123 Logs while the 123\\TUNE+ is connected" } }
                    Row {
                        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                        spacing: 8 * page.u
                        Button { u: page.u; width: 104 * page.u; text: "ON"; selected: settings.record; onClicked: settings.setRecord(true) }
                        Button { u: page.u; width: 104 * page.u; text: "OFF"; selected: !settings.record; onClicked: settings.setRecord(false) }
                    }
                }
                // unit
                Item {
                    width: parent.width; height: 62 * page.u
                    Column { anchors.verticalCenter: parent.verticalCenter; width: 380 * page.u
                        Label { text: "123\\TUNE+ unit" }
                        Hint { width: parent.width
                               text: settings.unit ? "Connects to " + settings.unit : "Connects to the first one it finds" } }
                    Button { u: page.u; anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                             width: 160 * page.u; text: "FORGET"; visible: settings.unit !== ""; onClicked: settings.forgetUnit() }
                }
                // read the curve installed in the distributor: one capture of its replies
                Item {
                    width: parent.width; height: Math.max(62 * page.u, capCol.height + 16 * page.u)
                    Column {
                        id: capCol
                        anchors.verticalCenter: parent.verticalCenter; width: 520 * page.u; spacing: 2 * page.u
                        Label { text: "Installed curve" }
                        Hint { width: parent.width
                               text: "Saves the unit's curve data once, to work out how to read it. Ignition on; "
                                     + "nothing is sent to the unit but the usual read requests, and your PIN is never kept." }
                        Hint { width: parent.width; visible: text !== ""; color: "#e3a23c"; text: settings.captureNote }
                    }
                    Button { u: page.u; anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                             width: 160 * page.u; text: "CAPTURE"; visible: settings.captureAvailable
                             onClicked: settings.captureCurve() }
                }
                // power
                Item {
                    width: parent.width; height: 62 * page.u
                    Column { anchors.verticalCenter: parent.verticalCenter
                        Label { text: "Shut down" }
                        Hint { text: "Wait for the green light to stop before removing power" } }
                    Button { u: page.u; anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                             width: 160 * page.u; text: "SHUT DOWN"; danger: true; onClicked: confirm.visible = true }
                }
            }
            }
        }

        Hint {
            x: 14 * page.u; y: 442 * page.u; width: 680 * page.u
            text: "© 2026 Endogen LLC. 123\\TUNE+ and 123ignition are trademarks of Albertronic B.V. "
                  + "123 On Pi isn't made by, endorsed by, or affiliated with Albertronic B.V."
        }
    }

    Sheet {
        id: picker
        u: page.u
        title: "Compare with"
        subtitle: "Published figures for each engine, vacuum disconnected. “Any” covers every engine listed for that car."
        ListView {
            width: parent.width; height: 330 * page.u
            clip: true
            // sections need named roles, which a plain list doesn't have
            model: ListModel {
                Component.onCompleted: { for (const e of settings.engines) append(e) }
            }
            boundsBehavior: Flickable.StopAtBounds
            section.property: "car"
            section.delegate: Text {
                required property string section
                text: section; color: "#f0922c"; topPadding: 10 * page.u; bottomPadding: 4 * page.u
                font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 15 * page.u; letterSpacing: 1 * page.u }
            }
            delegate: Rectangle {
                required property var model
                readonly property var modelData: model
                readonly property bool current: settings.engineId === modelData.id
                width: ListView.view.width; height: 48 * page.u; radius: 8 * page.u
                color: current ? "#33f0922c" : pick.pressed ? "#22efe6d2" : "transparent"
                Text { anchors { left: parent.left; leftMargin: 14 * page.u; verticalCenter: parent.verticalCenter }
                       text: parent.modelData.name; color: parent.current ? "#f0922c" : page.cream
                       font { family: "Barlow Semi Condensed"; pixelSize: 19 * page.u } }
                MouseArea { id: pick; anchors.fill: parent
                            onClicked: { settings.setEngine(parent.modelData.id); picker.visible = false } }
            }
        }
    }

    Sheet {
        id: confirm
        u: page.u
        title: "Shut down the Pi?"
        subtitle: "The dash stops and the Pi powers off. Turn the ignition off and on again, or reconnect power, to start it."
        actions: Button { u: page.u; text: "SHUT DOWN"; danger: true; onClicked: settings.shutDown() }
    }
}
