import QtQuick

// One oscilloscope screen, as on the Mac's Curves tab: graticule, the published range as a
// shaded band, curves with their table points, and the live reading as a cursor.
// Two canvases: `face` repaints only when the curve or engine changes; `signal` repaints with
// the live reading (four times a second), so the Pi redraws as little as it can.
Item {
    id: scope
    property real u: 1
    property string title
    property var legend: []             // [[color, label], ...]
    property real xMin: 0; property real xMax: 7000; property real xMajor: 500; property int xLabelEvery: 2
    property real yMin: 0; property real yMax: 50; property real yMajor: 5; property int yLabelEvery: 2
    property string xUnit: "rpm"; property string yUnit: "°"
    property var traces: []             // [{points, color}], static
    property var nodes: []              // table points, static
    property var band: []               // [[x, lo, hi], ...], static
    property var published: []          // published points, static
    property var liveTrace: []           // where the reading should land, live
    property color liveColor: "#3fd3f0"
    property var trail: []               // [[x, y, outOfRange], ...], live
    property var cursor: null            // [x, y], live
    property string cursorX; property string cursorY

    readonly property color cream: "#efe6d2"
    readonly property color orange: "#f0922c"

    onTracesChanged: face.requestPaint()
    onBandChanged: face.requestPaint()
    onPublishedChanged: face.requestPaint()
    onYMaxChanged: face.requestPaint()
    onLiveTraceChanged: signal.requestPaint()
    onTrailChanged: signal.requestPaint()
    onCursorChanged: signal.requestPaint()

    Rectangle {      // bezel
        anchors.fill: parent
        radius: 10 * scope.u
        gradient: Gradient { GradientStop { position: 0; color: "#2a2926" } GradientStop { position: 1; color: "#141311" } }
        border.color: "#4a4843"
    }

    Row {            // title and legend
        id: strip
        x: 12 * scope.u; y: 5 * scope.u; height: 18 * scope.u
        spacing: 14 * scope.u
        Text { text: scope.title; color: scope.cream; anchors.verticalCenter: parent.verticalCenter
               font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 14 * scope.u; letterSpacing: 1.5 * scope.u } }
        Repeater {
            model: scope.legend
            Row {
                required property var modelData
                spacing: 5 * scope.u; anchors.verticalCenter: parent.verticalCenter
                Rectangle { width: 14 * scope.u; height: 3 * scope.u; radius: 1.5 * scope.u; color: parent.modelData[0]
                            anchors.verticalCenter: parent.verticalCenter }
                Text { text: parent.modelData[1]; color: "#b9b2a2"
                       font { family: "Barlow Semi Condensed"; pixelSize: 13 * scope.u } }
            }
        }
    }
    Text {
        anchors { right: parent.right; rightMargin: 12 * scope.u; verticalCenter: strip.verticalCenter }
        text: scope.xMajor + " " + scope.xUnit + "/div · " + scope.yMajor + scope.yUnit + "/div"
        color: "#8d8676"; font { family: "Barlow Semi Condensed"; pixelSize: 12 * scope.u }
    }

    // the screen
    Item {
        id: screen
        x: 30 * scope.u; y: 27 * scope.u
        width: parent.width - x - 10 * scope.u
        height: parent.height - y - 20 * scope.u
        function px(v) { return (v - scope.xMin) / (scope.xMax - scope.xMin) * width }
        function py(v) { return height - (v - scope.yMin) / (scope.yMax - scope.yMin) * height }
        onWidthChanged: { face.requestPaint(); signal.requestPaint() }
        onHeightChanged: { face.requestPaint(); signal.requestPaint() }

        Rectangle { anchors.fill: parent; color: "#0c1814"; border.color: "#000000"; radius: 3 * scope.u }

        Canvas {
            id: face
            anchors.fill: parent
            onPaint: {
                const c = getContext("2d"), w = width, h = height, u = scope.u
                c.reset()
                // graticule: a line every division, the center lines brighter with fine ticks
                c.lineWidth = 1
                c.strokeStyle = "#1d3a30"
                c.beginPath()
                for (let x = scope.xMin; x <= scope.xMax + 0.01; x += scope.xMajor) { const p = Math.round(screen.px(x)) + 0.5; c.moveTo(p, 0); c.lineTo(p, h) }
                for (let y = scope.yMin; y <= scope.yMax + 0.01; y += scope.yMajor) { const p = Math.round(screen.py(y)) + 0.5; c.moveTo(0, p); c.lineTo(w, p) }
                c.stroke()
                c.strokeStyle = "#356b58"
                c.beginPath()
                const cx = Math.round(w / 2) + 0.5, cy = Math.round(h / 2) + 0.5
                c.moveTo(cx, 0); c.lineTo(cx, h); c.moveTo(0, cy); c.lineTo(w, cy)
                const tx = (screen.px(scope.xMin + scope.xMajor) - screen.px(scope.xMin)) / 5
                for (let x = 0; x <= w; x += tx) { c.moveTo(x, cy - 3 * u); c.lineTo(x, cy + 3 * u) }
                const ty = (screen.py(scope.yMin) - screen.py(scope.yMin + scope.yMajor)) / 5
                for (let y = 0; y <= h; y += ty) { c.moveTo(cx - 3 * u, y); c.lineTo(cx + 3 * u, y) }
                c.stroke()

                // published range
                const b = scope.band
                if (b.length > 1) {
                    c.beginPath()
                    c.moveTo(screen.px(b[0][0]), screen.py(b[0][2]))
                    for (let i = 1; i < b.length; i++) c.lineTo(screen.px(b[i][0]), screen.py(b[i][2]))
                    for (let i = b.length - 1; i >= 0; i--) c.lineTo(screen.px(b[i][0]), screen.py(b[i][1]))
                    c.closePath()
                    c.fillStyle = "rgba(239,230,210,0.11)"
                    c.fill()
                    c.setLineDash([3, 3])
                    c.strokeStyle = "rgba(239,230,210,0.45)"
                    c.lineWidth = 1
                    c.stroke()
                    c.setLineDash([])
                }
                // curves
                c.lineJoin = "round"
                for (const t of scope.traces) {
                    if (!t.points || t.points.length < 2) continue
                    c.beginPath()
                    c.moveTo(screen.px(t.points[0][0]), screen.py(t.points[0][1]))
                    for (let i = 1; i < t.points.length; i++) c.lineTo(screen.px(t.points[i][0]), screen.py(t.points[i][1]))
                    c.strokeStyle = t.color; c.lineWidth = 2.5 * u
                    c.stroke()
                }
                c.fillStyle = "#9a978f"
                for (const p of scope.nodes) {
                    if (p[0] < scope.xMin || p[0] > scope.xMax) continue
                    c.beginPath(); c.arc(screen.px(p[0]), screen.py(p[1]), 3 * u, 0, 2 * Math.PI); c.fill()
                }
                c.strokeStyle = "#efe6d2"; c.lineWidth = 1.5 * u
                for (const p of scope.published) {
                    c.beginPath(); c.arc(screen.px(p[0]), screen.py(p[1]), 4.5 * u, 0, 2 * Math.PI); c.stroke()
                }
            }
        }

        Canvas {
            id: signal
            anchors.fill: parent
            onPaint: {
                const c = getContext("2d"), u = scope.u
                c.reset()
                const t = scope.liveTrace
                if (t && t.length > 1) {
                    c.beginPath()
                    c.moveTo(screen.px(t[0][0]), screen.py(t[0][1]))
                    for (let i = 1; i < t.length; i++) c.lineTo(screen.px(t[i][0]), screen.py(t[i][1]))
                    c.strokeStyle = scope.liveColor; c.lineWidth = 2 * u; c.lineJoin = "round"
                    c.stroke()
                }
                const tr = scope.trail
                for (let i = 0; i < tr.length; i++) {
                    const a = 0.25 + 0.75 * (i + 1) / tr.length
                    c.fillStyle = tr[i][2] ? "rgba(224,80,60," + a + ")" : "rgba(239,230,210," + a + ")"
                    c.beginPath(); c.arc(screen.px(tr[i][0]), screen.py(tr[i][1]), 2.6 * u, 0, 2 * Math.PI); c.fill()
                }
                const k = scope.cursor
                if (k) {
                    const x = screen.px(Math.min(scope.xMax, Math.max(scope.xMin, k[0])))
                    const y = screen.py(Math.min(scope.yMax, Math.max(scope.yMin, k[1])))
                    c.setLineDash([4, 3]); c.strokeStyle = scope.orange; c.lineWidth = 1.2 * u
                    c.beginPath(); c.moveTo(x, 0); c.lineTo(x, height); c.moveTo(0, y); c.lineTo(width, y); c.stroke()
                    c.setLineDash([])
                    c.fillStyle = "rgba(255,190,90,0.35)"
                    c.beginPath(); c.arc(x, y, 9 * u, 0, 2 * Math.PI); c.fill()
                    c.fillStyle = "#fff4d8"
                    c.beginPath(); c.arc(x, y, 3.5 * u, 0, 2 * Math.PI); c.fill()
                }
            }
        }

        // cursor tags
        Rectangle {
            visible: scope.cursor !== null && scope.cursorX !== ""
            x: scope.cursor ? Math.max(0, Math.min(screen.width - width, screen.px(scope.cursor[0]) - width / 2)) : 0
            y: 3 * scope.u
            width: tagX.implicitWidth + 10 * scope.u; height: 18 * scope.u; radius: 3 * scope.u
            color: scope.orange
            Text { id: tagX; anchors.centerIn: parent; text: scope.cursorX; color: "#1b1206"
                   font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 13 * scope.u } }
        }
        Rectangle {
            visible: scope.cursor !== null && scope.cursorY !== ""
            x: screen.width - width - 3 * scope.u
            y: scope.cursor ? Math.max(0, Math.min(screen.height - height, screen.py(scope.cursor[1]) - height / 2)) : 0
            width: tagY.implicitWidth + 10 * scope.u; height: 18 * scope.u; radius: 3 * scope.u
            color: scope.orange
            Text { id: tagY; anchors.centerIn: parent; text: scope.cursorY; color: "#1b1206"
                   font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 13 * scope.u } }
        }

        // scale
        Repeater {
            model: Math.round((scope.xMax - scope.xMin) / (scope.xMajor * scope.xLabelEvery)) + 1
            Text {
                required property int index
                readonly property real v: scope.xMin + index * scope.xMajor * scope.xLabelEvery
                x: Math.max(0, Math.min(screen.width - width, screen.px(v) - width / 2)); y: screen.height + 3 * scope.u
                text: v; color: "#a39c8c"; font { family: "Barlow Semi Condensed"; pixelSize: 12 * scope.u }
            }
        }
        Repeater {
            model: Math.round((scope.yMax - scope.yMin) / (scope.yMajor * scope.yLabelEvery)) + 1
            Text {
                required property int index
                readonly property real v: scope.yMin + index * scope.yMajor * scope.yLabelEvery
                x: -width - 5 * scope.u; y: Math.max(-4 * scope.u, Math.min(screen.height - height + 4 * scope.u, screen.py(v) - height / 2))
                text: v; color: "#a39c8c"; font { family: "Barlow Semi Condensed"; pixelSize: 12 * scope.u }
            }
        }
    }
}
