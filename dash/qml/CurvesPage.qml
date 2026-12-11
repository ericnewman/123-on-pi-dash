import QtQuick

// Curves: the ignition curve on two oscilloscope screens with the live reading on them,
// the engine's published range, readouts and flags. Laid out on an 800×480 grid.
Item {
    id: page
    readonly property real u: win.u
    readonly property var p: curves ? curves.plot : ({})
    readonly property var l: curves ? curves.live : ({})
    Component.onCompleted: curves.active = true
    Component.onDestruction: if (curves) curves.active = false
    readonly property color cream: "#efe6d2"
    readonly property color muted: "#8d8676"

    function fmt(v, d) { return v === undefined || v === null ? "" : v.toFixed(d) }

    // 800×480 content, centered on wider screens
    Item {
        id: grid
        width: 800 * page.u; height: 480 * page.u
        anchors.centerIn: parent

        // header
        Column {
            x: 14 * page.u; y: 8 * page.u
            width: 340 * page.u
            Text { text: page.p.curveName; color: page.cream; elide: Text.ElideRight; width: parent.width
                   font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 24 * page.u } }
            Text { text: page.p.note; color: page.muted; elide: Text.ElideRight; width: parent.width
                   font { family: "Barlow Semi Condensed"; pixelSize: 13 * page.u } }
        }
        Column {
            anchors { right: curveButton.left; rightMargin: 12 * page.u; verticalCenter: assessButton.verticalCenter }
            width: 150 * page.u
            Text { text: "COMPARE WITH"; color: page.muted; horizontalAlignment: Text.AlignRight; width: parent.width
                   font { family: "Barlow Semi Condensed"; pixelSize: 11 * page.u; letterSpacing: 1.2 * page.u } }
            Text { text: page.p.engine; color: page.cream; horizontalAlignment: Text.AlignRight; width: parent.width
                   elide: Text.ElideLeft
                   font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 15 * page.u } }
        }
        Button {
            id: curveButton
            u: page.u
            anchors { right: assessButton.left; rightMargin: 8 * page.u; verticalCenter: assessButton.verticalCenter }
            text: "CURVE…"
            onClicked: chooser.open()
        }
        Button {
            id: assessButton
            u: page.u
            x: 800 * page.u - 46 * page.u - width - 6 * page.u; y: 2 * page.u
            text: "ASSESS"
            onClicked: { report.result = curves.assess(); report.visible = true }
        }

        // readouts
        Rectangle {
            id: readouts
            x: 10 * page.u; y: 68 * page.u; width: 780 * page.u; height: 58 * page.u
            radius: 10 * page.u; color: "#e6121110"; border.color: "#3b3a36"
            Row {
                anchors.fill: parent
                Repeater {
                    model: [["RPM", page.fmt(page.l.rpm, 0), "#ff9a3c", "8888"],
                            ["MEASURED °", page.fmt(page.l.advance, 1), "#ff9a3c", "88.8"],
                            ["ON CURVE °", page.fmt(page.l.onCurve, 1), "#3fd3f0", "88.8"],
                            ["DIFFERENCE °", page.l.difference === null || page.l.difference === undefined ? ""
                                : (page.l.difference > 0 ? "+" : page.l.difference < 0 ? "-" : "") + Math.abs(page.l.difference).toFixed(1),
                             "#efe6d2", "-88.8"],
                            ["PRESSURE kPa", page.fmt(page.l.map, 0), "#45e08a", "888"]]
                    Item {
                        required property var modelData
                        width: readouts.width / 5; height: readouts.height
                        Text { text: parent.modelData[0]; color: page.muted; anchors.horizontalCenter: parent.horizontalCenter
                               y: 5 * page.u
                               font { family: "Barlow Semi Condensed"; pixelSize: 12 * page.u; letterSpacing: 1.2 * page.u } }
                        Text { text: parent.modelData[3]; color: "#1effffff"; anchors.horizontalCenter: parent.horizontalCenter
                               y: 22 * page.u; font { family: "DSEG7 Classic"; bold: true; pixelSize: 26 * page.u } }
                        Text { text: parent.modelData[1]; color: parent.modelData[2]; anchors.right: parent.right
                               anchors.rightMargin: (parent.width - ghostWidth.width) / 2
                               y: 22 * page.u; font { family: "DSEG7 Classic"; bold: true; pixelSize: 26 * page.u } }
                        Text { id: ghostWidth; visible: false; text: parent.modelData[3]
                               font { family: "DSEG7 Classic"; bold: true; pixelSize: 26 * page.u } }
                    }
                }
            }
        }

        // flags
        Rectangle {
            id: flagStrip
            x: 10 * page.u; y: 132 * page.u; width: 780 * page.u; height: 30 * page.u
            radius: 8 * page.u; color: "#e6121110"
            border.color: page.l.flags && page.l.flags.length ? "#7a3a2e" : "#3b3a36"
            readonly property var flags: page.l.flags || []
            Text {
                anchors { left: parent.left; leftMargin: 12 * page.u; right: basisText.left; rightMargin: 10 * page.u
                          verticalCenter: parent.verticalCenter }
                elide: Text.ElideRight
                text: flagStrip.flags.length ? "⚠  " + flagStrip.flags[0].message
                      : "Nothing to flag. That doesn't confirm the timing: only a timing light can."
                color: flagStrip.flags.length ? "#f08a6e" : page.muted
                font { family: "Barlow Semi Condensed"; weight: flagStrip.flags.length ? Font.DemiBold : Font.Normal
                       pixelSize: 14 * page.u }
            }
            Text {
                id: basisText
                anchors { right: parent.right; rightMargin: 12 * page.u; verticalCenter: parent.verticalCenter }
                text: flagStrip.flags.length > 1 ? "+" + (flagStrip.flags.length - 1) + " more ›"
                      : flagStrip.flags.length ? flagStrip.flags[0].basis : page.p.basis
                color: page.muted; font { family: "Barlow Semi Condensed"; pixelSize: 12 * page.u }
            }
            MouseArea { anchors.fill: parent; enabled: flagStrip.flags.length > 0; onClicked: flagList.visible = true }
        }

        Scope {
            x: 10 * page.u; y: 168 * page.u; width: 780 * page.u; height: 196 * page.u
            u: page.u
            title: "ADVANCE vs RPM"
            legend: [["#f2cf3a", "RPM curve"], ["#3fd3f0", "RPM + vacuum now"], ["#efe6d2", "Published range"], ["#e0503c", "Outside range"]]
            xMin: 0; xMax: 7000; xMajor: 500; xLabelEvery: 2
            yMin: 0; yMax: 50; yMajor: 5; yLabelEvery: 2
            traces: [{ points: page.p.rpmCurve, color: "#f2cf3a" }]
            nodes: page.p.rpmNodes
            band: page.p.band
            published: page.p.published
            liveTrace: page.l.total || []
            trail: page.l.trail || []
            cursor: page.l.rpm !== null && page.l.rpm !== undefined && page.l.advance !== null && page.l.advance !== undefined
                    ? [page.l.rpm, page.l.advance] : null
            cursorX: page.fmt(page.l.rpm, 0) + " rpm"
            cursorY: page.fmt(page.l.advance, 1) + "°"
        }

        Scope {
            x: 10 * page.u; y: 370 * page.u; width: 780 * page.u; height: 104 * page.u
            u: page.u
            title: "VACUUM ADVANCE"
            legend: [["#45e08a", "From " + Math.round(page.p.vacuumStart).toLocaleString(Qt.locale("en_US"), "f", 0) + " rpm"]]
            xMin: 0; xMax: 120; xMajor: 10; xLabelEvery: 2; xUnit: "kPa"
            yMin: 0; yMax: page.p.vacuumTop; yMajor: 5; yLabelEvery: page.p.vacuumTop > 10 ? 2 : 1
            traces: [{ points: page.p.vacuumCurve, color: "#45e08a" }]
            nodes: page.p.vacuumNodes
            cursor: page.l.map !== null && page.l.map !== undefined && page.l.vacuumPart !== null && page.l.vacuumPart !== undefined
                    ? [page.l.map, page.l.vacuumPart] : null
            cursorX: page.fmt(page.l.map, 0) + " kPa"
            cursorY: page.fmt(page.l.vacuumPart, 1) + "°"
        }
    }

    // all flags
    Sheet {
        id: flagList
        u: page.u
        title: "Flags"
        Column {
            width: parent.width; spacing: 14 * page.u
            Repeater {
                model: page.l.flags || []
                Column {
                    required property var modelData
                    width: parent.width; spacing: 2 * page.u
                    Text { text: parent.modelData.message; color: "#f0b09e"; wrapMode: Text.WordWrap; width: parent.width
                           font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 18 * page.u } }
                    Text { text: parent.modelData.basis; color: page.muted
                           font { family: "Barlow Semi Condensed"; pixelSize: 14 * page.u } }
                }
            }
        }
    }

    // timing assessment
    Sheet {
        id: report
        u: page.u
        property var result: ({})
        title: "Timing assessment"
        subtitle: result.total === undefined ? "" : "Last " + Math.max(1, Math.round(result.seconds / 60)) + " min · "
                  + result.used + " of " + result.total + " readings judged · " + result.basis
        Column {
            width: parent.width; spacing: 10 * page.u
            Repeater {
                model: report.result.advice || []
                Text { required property var modelData; text: modelData; color: page.cream; wrapMode: Text.WordWrap; width: parent.width
                       font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 18 * page.u } }
            }
            Item { width: 1; height: 4 * page.u }
            Repeater {
                model: report.result.notes || []
                Text { required property var modelData; text: modelData; color: page.muted; wrapMode: Text.WordWrap; width: parent.width
                       font { family: "Barlow Semi Condensed"; pixelSize: 15 * page.u } }
            }
        }
    }

    CurvePicker { id: chooser; u: page.u; chosen: page.p.curveId || "" }
}
