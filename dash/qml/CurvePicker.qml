import QtQuick

// Curve picker: the curves on file down the left; the one highlighted is drawn on the right,
// RPM advance against the bottom scale and vacuum advance against the top one, on the same
// degrees. USE THIS CURVE puts it on the Curves screen (and in the simulator); CANCEL doesn't.
Rectangle {
    id: picker
    property real u: 1
    property string chosen: ""
    property string group: ""
    // read only while open, so the Curves screen itself loads without touching the files
    readonly property var shown: visible ? curves.curveList.filter(c => c.group === picker.group) : []
    readonly property var item: list.currentIndex >= 0 && list.currentIndex < shown.length ? shown[list.currentIndex] : null
    readonly property var pv: item ? curves.preview(item.id) : ({})
    readonly property color cream: "#efe6d2"
    readonly property color muted: "#8d8676"

    Connections {
        target: curves
        function onCurvesChanged() {
            if (!picker.visible) return
            const now = curves.curveList.find(c => c.id === picker.chosen)
            if (now && now.id !== "default") picker.group = now.group
            else if (curves.curveGroups.indexOf(picker.group) < 0) picker.group = curves.curveGroups.indexOf("MG") >= 0 ? "MG" : curves.curveGroups[0]
            list.currentIndex = Math.max(0, picker.shown.findIndex(c => c.id === picker.chosen))
            Qt.callLater(() => tabs.positionViewAtIndex(curves.curveGroups.indexOf(picker.group), ListView.Center))
        }
    }

    function open() {
        visible = true              // first: the list and tabs are only built while open
        curves.refreshCurves()
        const now = curves.curveList.find(c => c.id === picker.chosen)
        // the current curve's maker; with the default curve, MG (this is an MGB dash) if it's there
        group = now && now.id !== "default" ? now.group
              : curves.curveGroups.indexOf("MG") >= 0 ? "MG" : curves.curveGroups[0]
        list.currentIndex = Math.max(0, shown.findIndex(c => c.id === picker.chosen))
        Qt.callLater(() => tabs.positionViewAtIndex(curves.curveGroups.indexOf(group), ListView.Center))
    }

    anchors.fill: parent
    visible: false
    color: "#cc000000"
    MouseArea { anchors.fill: parent }

    Rectangle {
        anchors { fill: parent; margins: 12 * picker.u }
        radius: 14 * picker.u; color: "#f5161513"; border.color: "#3b3a36"

        Text { x: 18 * picker.u; y: 14 * picker.u; text: "Choose a curve"; color: picker.cream
               font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 24 * picker.u } }
        Row {
            anchors { right: parent.right; rightMargin: 50 * picker.u; top: parent.top; topMargin: 10 * picker.u }   // clear of the menu button
            spacing: 8 * picker.u
            Button { u: picker.u; text: "CANCEL"; onClicked: picker.visible = false }
            Button { u: picker.u; text: "USE THIS CURVE"; selected: picker.item !== null && !picker.pv.error
                     onClicked: if (picker.item && !picker.pv.error && curves.useCurve(picker.item.id)) picker.visible = false }
        }

        // a tab per automaker; My curves first
        ListView {
            id: tabs
            x: 10 * picker.u; y: 58 * picker.u; width: parent.width - 20 * picker.u; height: 38 * picker.u
            orientation: ListView.Horizontal
            spacing: 6 * picker.u
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            model: picker.visible ? curves.curveGroups : []
            delegate: Button {
                required property string modelData
                u: picker.u * 0.82
                text: modelData
                selected: picker.group === modelData
                onClicked: { picker.group = modelData; list.currentIndex = 0 }
            }
        }

        // reading the curve files (the first time on a Pi 3 takes a moment)
        Column {
            visible: curves.loading && curves.loadTotal > 0
            x: 18 * picker.u; y: 112 * picker.u; width: 224 * picker.u; spacing: 6 * picker.u
            z: 2
            Text { text: "Loading curves… " + curves.loadDone + " of " + curves.loadTotal; color: picker.muted
                   font { family: "Barlow Semi Condensed"; pixelSize: 14 * picker.u } }
            Rectangle {
                width: parent.width; height: 6 * picker.u; radius: 3 * picker.u; color: "#3b3a36"
                Rectangle { width: parent.width * Math.min(1, curves.loadDone / Math.max(1, curves.loadTotal))
                            height: parent.height; radius: parent.radius; color: "#f0922c" }
            }
        }

        // list
        ListView {
            id: list
            x: 10 * picker.u; y: 104 * picker.u; width: 240 * picker.u; height: parent.height - 114 * picker.u
            clip: true
            model: picker.shown
            boundsBehavior: Flickable.StopAtBounds
            footer: Text {
                visible: picker.group === "My curves"
                width: list.width; topPadding: 12 * picker.u; leftPadding: 10 * picker.u; rightPadding: 6 * picker.u
                wrapMode: Text.WordWrap; color: picker.muted
                text: "Add .123 files exported from the 123\\TUNE+ app to " + curves.curvesFolder + "."
                font { family: "Barlow Semi Condensed"; pixelSize: 13 * picker.u }
            }
            delegate: Rectangle {
                required property var modelData
                required property int index
                readonly property bool current: ListView.isCurrentItem
                width: ListView.view.width; height: col.height + 14 * picker.u; radius: 8 * picker.u
                color: current ? "#33f0922c" : tap.pressed ? "#22efe6d2" : "transparent"
                Column {
                    id: col
                    anchors { left: parent.left; leftMargin: 12 * picker.u; right: parent.right; rightMargin: 8 * picker.u
                              verticalCenter: parent.verticalCenter }
                    Text { width: parent.width; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                           text: parent.parent.modelData.name
                           color: parent.parent.current ? "#f0922c" : picker.cream
                           font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 16 * picker.u } }
                    Text { width: parent.width; elide: Text.ElideRight; text: parent.parent.modelData.detail; color: picker.muted
                           font { family: "Barlow Semi Condensed"; pixelSize: 13 * picker.u } }
                }
                MouseArea { id: tap; anchors.fill: parent; onClicked: list.currentIndex = parent.index }
            }
        }

        // the selected curve in full, with where it came from
        Column {
            id: about
            x: 262 * picker.u; y: 104 * picker.u; width: parent.width - x - 22 * picker.u
            spacing: 2 * picker.u
            Text { width: parent.width; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                   text: picker.item ? picker.item.name : ""; color: picker.cream
                   font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 17 * picker.u } }
            Text { width: parent.width; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                   visible: text !== ""; text: picker.item ? picker.item.notes || "" : ""; color: picker.muted
                   font { family: "Barlow Semi Condensed"; pixelSize: 12 * picker.u } }
        }

        // the curves, superimposed
        Item {
            id: graph
            x: 290 * picker.u; y: about.y + about.height + 26 * picker.u
            width: parent.width - x - 22 * picker.u; height: parent.height - y - 46 * picker.u
            readonly property var adv: picker.pv.advance || []
            readonly property var vac: picker.pv.vacuum || []
            readonly property real yTop: Math.max(20, Math.ceil((Math.max.apply(null, [0].concat(adv.map(p => p[1]), vac.map(p => p[1]))) + 2) / 10) * 10)
            function rx(rpm) { return rpm / 7000 * width }
            function kx(kpa) { return kpa / 120 * width }
            function vy(deg) { return height - deg / yTop * height }
            onAdvChanged: plot.requestPaint()
            onWidthChanged: plot.requestPaint()

            Rectangle { anchors.fill: parent; color: "#0c1814"; radius: 3 * picker.u }
            Canvas {
                id: plot
                anchors.fill: parent
                onPaint: {
                    const c = getContext("2d"), u = picker.u, w = width, h = height
                    c.reset()
                    c.strokeStyle = "#1d3a30"; c.lineWidth = 1; c.beginPath()
                    for (let r = 0; r <= 7000; r += 500) { const x = Math.round(graph.rx(r)) + 0.5; c.moveTo(x, 0); c.lineTo(x, h) }
                    for (let d = 0; d <= graph.yTop; d += 5) { const y = Math.round(graph.vy(d)) + 0.5; c.moveTo(0, y); c.lineTo(w, y) }
                    c.stroke()
                    const s = picker.pv.vacuumStart
                    if (graph.vac.length && s > 0) {        // where vacuum advance starts
                        c.setLineDash([4, 4]); c.strokeStyle = "rgba(69,224,138,0.6)"; c.beginPath()
                        c.moveTo(graph.rx(s), 0); c.lineTo(graph.rx(s), h); c.stroke(); c.setLineDash([])
                    }
                    function line(pts, X, color) {
                        if (pts.length < 2) return
                        c.beginPath(); c.moveTo(X(pts[0][0]), graph.vy(pts[0][1]))
                        for (let i = 1; i < pts.length; i++) c.lineTo(X(pts[i][0]), graph.vy(pts[i][1]))
                        c.strokeStyle = color; c.lineWidth = 2.5 * u; c.lineJoin = "round"; c.stroke()
                        c.fillStyle = "#9a978f"
                        for (const p of pts.slice(1, -1)) { c.beginPath(); c.arc(X(p[0]), graph.vy(p[1]), 3 * u, 0, 2 * Math.PI); c.fill() }
                    }
                    line(graph.vac, graph.kx, "#45e08a")
                    line(graph.adv, graph.rx, "#f2cf3a")
                }
            }
            Text {
                visible: !!picker.pv.error; anchors.centerIn: parent; text: picker.pv.error || ""; color: "#f08a6e"
                font { family: "Barlow Semi Condensed"; pixelSize: 16 * picker.u }
            }
            // rpm, bottom
            Repeater {
                model: 8
                Text { required property int index; text: index * 1000; color: "#f2cf3a"
                       x: Math.max(0, Math.min(graph.width - width, graph.rx(index * 1000) - width / 2)); y: graph.height + 3 * picker.u
                       font { family: "Barlow Semi Condensed"; pixelSize: 12 * picker.u } }
            }
            // kPa, top
            Repeater {
                model: 7
                Text { required property int index; text: index * 20; color: "#45e08a"
                       x: Math.max(0, Math.min(graph.width - width, graph.kx(index * 20) - width / 2)); y: -height - 3 * picker.u
                       font { family: "Barlow Semi Condensed"; pixelSize: 12 * picker.u } }
            }
            // degrees, left
            Repeater {
                model: Math.floor(graph.yTop / 10) + 1
                Text { required property int index; text: index * 10 + "°"; color: "#a39c8c"
                       x: -width - 5 * picker.u; y: graph.vy(index * 10) - height / 2
                       font { family: "Barlow Semi Condensed"; pixelSize: 12 * picker.u } }
            }
        }
        Row {     // legend
            x: graph.x; y: graph.y + graph.height + 22 * picker.u; spacing: 16 * picker.u
            Repeater {
                model: [["#f2cf3a", "RPM advance (rpm, bottom)"], ["#45e08a", "Vacuum advance (kPa, top)"]]
                Row {
                    required property var modelData
                    spacing: 5 * picker.u
                    Rectangle { width: 16 * picker.u; height: 3 * picker.u; color: parent.modelData[0]; anchors.verticalCenter: parent.verticalCenter }
                    Text { text: parent.modelData[1]; color: "#b9b2a2"; font { family: "Barlow Semi Condensed"; pixelSize: 13 * picker.u } }
                }
            }
            Text { visible: picker.pv.maxRpm !== undefined; color: picker.muted
                   text: "Rev limit " + Math.round(picker.pv.maxRpm || 0).toLocaleString(Qt.locale("en_US"), "f", 0) + " rpm"
                   font { family: "Barlow Semi Condensed"; pixelSize: 13 * picker.u } }
        }
    }
}
