import QtQuick

// Checks: what the live checks found this run, each with the diagnosis and the remedy.
// Opened from the CHECK lamp on the gauges screen; showing it is what puts the lamp out.
Item {
    id: page
    readonly property real u: win.u
    readonly property color cream: "#efe6d2"
    readonly property color muted: "#8d8676"
    readonly property color red: "#f08a6e"
    readonly property var items: !!warnings ? warnings.items : []
    readonly property int now: items.filter(e => e.now).length

    Component.onCompleted: warnings.acknowledge()
    Connections { target: warnings; function onChanged() { warnings.acknowledge() } }

    component Label: Text {
        color: page.muted
        font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 11 * page.u; letterSpacing: 1.5 * page.u }
    }
    component Body: Text {
        color: "#c9c1b0"; wrapMode: Text.WordWrap; width: parent ? parent.width : 0
        font { family: "Barlow Semi Condensed"; pixelSize: 15 * page.u }
    }

    Item {
        width: 800 * page.u; height: 480 * page.u
        anchors.centerIn: parent

        Text { x: 14 * page.u; y: 12 * page.u; text: "Checks"; color: page.cream
               font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 26 * page.u } }

        // the lamp, as on the gauges, and where things stand
        Column {
            x: 10 * page.u; y: 66 * page.u; width: 240 * page.u
            spacing: 10 * page.u
            Image {
                anchors.horizontalCenter: parent.horizontalCenter
                width: 104 * page.u; height: width
                sourceSize: Qt.size(width, height)
                source: assetsUrl + "/" + manifest.check_lamp.states[page.now ? "red" : "off"]
            }
            Text {
                width: parent.width; horizontalAlignment: Text.AlignHCenter
                text: page.now ? page.now + (page.now === 1 ? " problem now" : " problems now")
                      : page.items.length ? "Nothing wrong now" : "No problems found"
                color: page.now ? page.red : page.cream
                font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 20 * page.u }
            }
            Text {
                width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                text: "The dash checks the readings four times a second while the 123\\TUNE+ is connected. "
                      + "This list starts again each time the dash starts."
                color: page.muted
                font { family: "Barlow Semi Condensed"; pixelSize: 13 * page.u }
            }
            Item { width: 1; height: 4 * page.u }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                u: page.u * 0.85; text: "PAST DRIVES"
                onClicked: { win.logsView = "checks"; win.page = "logs" }
            }
            Button {
                anchors.horizontalCenter: parent.horizontalCenter
                visible: page.items.some(function (e) { return !e.now })
                u: page.u * 0.85; text: "CLEAR EARLIER"
                onClicked: warnings.clearEarlier()
            }
        }

        Rectangle {
            x: 260 * page.u; y: 66 * page.u; width: 530 * page.u; height: 404 * page.u
            radius: 10 * page.u; color: "#e6121110"; border.color: "#3b3a36"

            Column {
                visible: page.items.length === 0
                anchors.centerIn: parent; width: parent.width - 80 * page.u
                spacing: 8 * page.u
                Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: "All clear"; color: page.cream
                       font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 22 * page.u } }
                Body { horizontalAlignment: Text.AlignHCenter; color: page.muted
                       text: "The lamp lights if the charging, the supply voltage, the unit's temperature, the idle, "
                             + "a stumble on acceleration or the timing looks wrong. The timing checks need your "
                             + "engine picked in Settings." }
            }

            Flickable {
                id: list
                anchors { fill: parent; margins: 16 * page.u }
                clip: true
                contentHeight: col.height
                boundsBehavior: Flickable.StopAtBounds
                Column {
                    id: col
                    width: list.width
                    spacing: 14 * page.u
                    Repeater {
                        model: page.items
                        Column {
                            id: card
                            required property var modelData
                            required property int index
                            width: col.width; spacing: 4 * page.u
                            Rectangle { visible: card.index > 0; width: parent.width; height: 1; color: "#2d2b28" }
                            Item {
                                width: parent.width; height: 26 * page.u
                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: card.modelData.title
                                    color: card.modelData.now ? page.red : page.cream
                                    font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 19 * page.u }
                                }
                                Rectangle {
                                    anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                                    width: tag.implicitWidth + 16 * page.u; height: 20 * page.u; radius: height / 2
                                    color: card.modelData.now ? "#e0503c" : "transparent"
                                    border.color: card.modelData.now ? "#e0503c" : "#4a4741"
                                    Text {
                                        id: tag; anchors.centerIn: parent
                                        text: card.modelData.now ? "NOW" : "EARLIER, " + card.modelData.last
                                        color: card.modelData.now ? "#1b0d0a" : page.muted
                                        font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 11 * page.u
                                               letterSpacing: 1 * page.u }
                                    }
                                }
                            }
                            Text {
                                text: "First at " + card.modelData.first
                                      + (card.modelData.count > 1 ? " · " + card.modelData.count + " times" : "")
                                color: page.muted
                                font { family: "Barlow Semi Condensed"; pixelSize: 12 * page.u }
                            }
                            Label { text: "DIAGNOSIS"; topPadding: 4 * page.u }
                            Body { text: card.modelData.diagnosis }
                            Label { text: "REMEDY"; topPadding: 4 * page.u }
                            Body { text: card.modelData.remedy; color: page.cream }
                            Text {
                                width: parent.width; wrapMode: Text.WordWrap; color: page.muted
                                text: "Basis: " + card.modelData.basis
                                font { family: "Barlow Semi Condensed"; italic: true; pixelSize: 12 * page.u }
                            }
                        }
                    }
                }
            }
        }
    }
}
