import QtQuick

// Drive Logs: recorded drives in ~/123 Logs, newest first, with charts of the one picked.
Item {
    id: page
    readonly property real u: win.u
    readonly property color cream: "#efe6d2"
    readonly property color muted: "#8d8676"
    property var log: ({})
    property string view: win.logsView      // charts, map or checks
    readonly property var sum: log.summary || ({})

    function n0(v) { return Math.round(v).toLocaleString(Qt.locale("en_US"), "f", 0) }
    // the summary in sentences, in the order an owner would check them
    function checks() {
        const out = [], s = page.sum
        if (!s.load_map) return out
        out.push(s.cranking_min_v == null
            ? ["Cranking", "Not in this log: it starts after the engine was running.", false]
            : ["Cranking", "Lowest " + s.cranking_min_v.toFixed(1) + " V while cranking. "
               + (s.cranking_min_v < 9.6 ? "Below about 9.6 V points to a weak battery or poor connections."
                                        : "Fine: a healthy battery stays above about 9.6 V."), s.cranking_min_v < 9.6])
        out.push(s.charging == null
            ? ["Charging", "No readings above 1,500 rpm.", false]
            : ["Charging", "Middle reading " + s.charging.median_v.toFixed(1) + " V above 1,500 rpm; "
               + Math.round(s.charging.low_fraction * 100) + "% under 13.0 V. "
               + (s.charging.median_v < 13.0 ? "Check the charging system." : "Charging looks normal."), s.charging.median_v < 13.0])
        if (s.idle != null) {
            const rs = s.idle.rpm[1] - s.idle.rpm[0], vs = s.idle.inhg[1] - s.idle.inhg[0]
            out.push(["Idle", n0(s.idle.rpm[0]) + "–" + n0(s.idle.rpm[1]) + " rpm, " + s.idle.inhg[0].toFixed(1) + "–"
                      + s.idle.inhg[1].toFixed(1) + " inHg (most of the idle time). "
                      + (rs > 150 || vs > 3 ? "Unsteady: set the mixture and carburetor balance, and check for an air leak."
                                            : s.idle.inhg[0] < 15 ? "Low vacuum: check for an air leak or late timing." : "Steady."),
                      rs > 150 || vs > 3 || s.idle.inhg[0] < 15])
        } else out.push(["Idle", "No idling in this log.", false])
        const h = s.hesitations
        out.push(["Hesitation", h.length === 0 ? "No stumbles when the throttle opened."
                  : h.length + (h.length === 1 ? " stumble" : " stumbles") + " as the throttle opened, at "
                    + h.map(x => n0(x[1]) + " rpm").join(", ") + ". Usually a weak mixture on acceleration (check the SU damper oil).",
                  h.length > 0])
        if (s.tuning_seen) out.push(["Tuning mode", "The unit reported tuning mode during this drive, so its advance may be shifted.", true])
        return out
    }

    function clock(s) {
        const m = Math.floor(s / 60), h = Math.floor(m / 60)
        const two = n => (n < 10 ? "0" : "") + n
        return (h ? h + ":" + two(m % 60) : m) + ":" + two(Math.floor(s % 60))
    }
    Component.onCompleted: {
        logs.refresh()
        if (logs.logs.length) log = logs.open(logs.logs[0].name)
    }

    Item {
        width: 800 * page.u; height: 480 * page.u
        anchors.centerIn: parent

        Text { x: 14 * page.u; y: 12 * page.u; text: "Drive Logs"; color: page.cream
               font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 26 * page.u } }
        Text { x: 150 * page.u; y: 22 * page.u; color: page.muted
               text: settings.record ? "Each drive is recorded while the 123\\TUNE+ is connected." : "Recording is off in Settings."
               font { family: "Barlow Semi Condensed"; pixelSize: 14 * page.u } }

        Text {
            visible: logs.logs.length === 0
            anchors.centerIn: parent; width: 520 * page.u
            horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
            text: "No drives recorded yet.\nThe dash records a drive while it's connected to the 123\\TUNE+. "
                  + "Logs open on the Mac too: copy them from ~/123 Logs on the Pi."
            color: page.muted; font { family: "Barlow Semi Condensed"; pixelSize: 18 * page.u }
        }

        // list
        Rectangle {
            visible: logs.logs.length > 0
            x: 10 * page.u; y: 66 * page.u; width: 240 * page.u; height: 404 * page.u
            radius: 10 * page.u; color: "#e6121110"; border.color: "#3b3a36"
            ListView {
                anchors { fill: parent; margins: 6 * page.u }
                clip: true
                model: logs.logs
                boundsBehavior: Flickable.StopAtBounds
                delegate: Rectangle {
                    required property var modelData
                    readonly property bool current: page.log.name === modelData.name
                    width: ListView.view.width; height: 56 * page.u; radius: 8 * page.u
                    color: current ? "#33f0922c" : row.pressed ? "#22efe6d2" : "transparent"
                    Column {
                        anchors { left: parent.left; leftMargin: 12 * page.u; verticalCenter: parent.verticalCenter }
                        Text { text: parent.parent.modelData.when; color: parent.parent.current ? "#f0922c" : page.cream
                               font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 19 * page.u } }
                        Text { text: parent.parent.modelData.kb + " KB"; color: page.muted
                               font { family: "Barlow Semi Condensed"; pixelSize: 13 * page.u } }
                    }
                    MouseArea { id: row; anchors.fill: parent; onClicked: page.log = logs.open(parent.modelData.name) }
                }
            }
        }

        // charts
        Rectangle {
            visible: logs.logs.length > 0
            x: 260 * page.u; y: 66 * page.u; width: 530 * page.u; height: 404 * page.u
            radius: 10 * page.u; color: "#e6121110"; border.color: "#3b3a36"

            Row {
                id: views
                anchors { right: parent.right; rightMargin: 10 * page.u; top: parent.top; topMargin: 8 * page.u }
                spacing: 6 * page.u
                Repeater {
                    model: [["charts", "CHARTS"], ["map", "LOAD MAP"], ["checks", "CHECKS"]]
                    Button { required property var modelData; u: page.u * 0.75; text: modelData[1]
                             selected: page.view === modelData[0]; onClicked: page.view = modelData[0] }
                }
            }
            Text {
                x: 14 * page.u; y: 16 * page.u; color: page.muted
                width: views.x - x - 10 * page.u; elide: Text.ElideRight       // never under the buttons
                text: page.log.error ? page.log.error
                      : page.log.frames === undefined ? "" : page.log.frames.toLocaleString(Qt.locale("en_US"), "f", 0)
                        + " frames · " + page.clock(page.log.seconds)
                font { family: "Barlow Semi Condensed"; pixelSize: 14 * page.u }
            }
            Column {
                visible: page.view === "charts"
                x: 14 * page.u; y: 50 * page.u; width: parent.width - 28 * page.u
                spacing: 4 * page.u
                Repeater {
                    model: page.log.charts || []
                    Item {
                        id: chart
                        required property var modelData
                        width: parent.width; height: 84 * page.u
                        readonly property var pts: modelData.points
                        readonly property real t1: pts.length ? pts[pts.length - 1][0] : 1
                        readonly property real lo: pts.length ? Math.min.apply(null, pts.map(p => p[1])) : 0
                        readonly property real hi: pts.length ? Math.max.apply(null, pts.map(p => p[1])) : 1
                        Text { text: chart.modelData.title; color: page.cream
                               font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 15 * page.u } }
                        Text { anchors.right: parent.right; color: page.muted
                               text: chart.pts.length ? chart.lo.toFixed(chart.hi - chart.lo < 10 ? 1 : 0) + "–"
                                     + chart.hi.toFixed(chart.hi - chart.lo < 10 ? 1 : 0) + " " + chart.modelData.unit : "No readings"
                               font { family: "Barlow Semi Condensed"; pixelSize: 13 * page.u } }
                        Canvas {
                            y: 20 * page.u; width: parent.width; height: parent.height - 20 * page.u
                            onPaint: {
                                const c = getContext("2d"), p = chart.pts, w = width, h = height
                                c.reset()
                                c.strokeStyle = "#2d2b28"; c.lineWidth = 1
                                c.beginPath(); for (let i = 0; i <= 2; i++) { const y = Math.round(i * (h - 1) / 2) + 0.5; c.moveTo(0, y); c.lineTo(w, y) } c.stroke()
                                if (p.length < 2) return
                                const span = Math.max(1e-6, chart.hi - chart.lo), pad = span * 0.08
                                const X = t => t / Math.max(1e-6, chart.t1) * w
                                const Y = v => h - (v - chart.lo + pad) / (span + 2 * pad) * h
                                c.beginPath(); c.moveTo(X(p[0][0]), Y(p[0][1]))
                                for (let i = 1; i < p.length; i++) c.lineTo(X(p[i][0]), Y(p[i][1]))
                                c.strokeStyle = "#ff9a3c"; c.lineWidth = 1.6 * page.u; c.lineJoin = "round"; c.stroke()
                            }
                        }
                    }
                }
            }

            // where the engine spent its time: rpm across, manifold pressure up (more load)
            Item {
                id: map
                visible: page.view === "map" && page.sum.load_map !== undefined
                x: 44 * page.u; y: 52 * page.u; width: parent.width - 58 * page.u; height: parent.height - 92 * page.u
                readonly property var cells: page.sum.load_map ? page.sum.load_map.cells : []
                readonly property int rows: cells.length
                readonly property int cols: rows ? cells[0].length : 1
                readonly property real total: cells.reduce((a, r) => a + r.reduce((b, c) => b + c, 0), 0)
                readonly property real most: Math.max.apply(null, [0.001].concat(cells.map(r => Math.max.apply(null, r))))
                Repeater {
                    model: map.rows * map.cols
                    Rectangle {
                        required property int index
                        readonly property int r: Math.floor(index / map.cols)
                        readonly property int c: index % map.cols
                        readonly property real sec: map.cells[r][c]
                        x: c * map.width / map.cols; y: map.height - (r + 1) * map.height / map.rows
                        width: map.width / map.cols - 1; height: map.height / map.rows - 1
                        color: sec > 0 ? Qt.rgba(0.94, 0.57, 0.17, 0.12 + 0.88 * Math.sqrt(sec / map.most)) : "#16ffffff"
                        Text { anchors.centerIn: parent; visible: map.total > 0 && parent.sec / map.total >= 0.01
                               text: Math.round(100 * parent.sec / map.total) + "%"
                               color: parent.sec / map.most > 0.4 ? "#1b1206" : page.cream
                               font { family: "Barlow Semi Condensed"; pixelSize: 11 * page.u } }
                    }
                }
                Repeater {      // rpm, every 1000
                    model: 8
                    Text { required property int index; text: index * 1000
                           x: index * map.width / 7 - width / 2; y: map.height + 3 * page.u; color: page.muted
                           font { family: "Barlow Semi Condensed"; pixelSize: 11 * page.u } }
                }
                Repeater {      // kPa, every 20
                    model: 6
                    Text { required property int index; text: index * 20
                           x: -width - 6 * page.u; y: map.height - index * 20 / 110 * map.height - height / 2; color: page.muted
                           font { family: "Barlow Semi Condensed"; pixelSize: 11 * page.u } }
                }
                Text {
                       anchors { left: parent.left; top: parent.bottom; topMargin: 18 * page.u }
                       color: page.muted
                       text: "Share of the drive at each speed (rpm) and manifold pressure (kPa). Higher pressure is more load; "
                             + "tune the curve where the time is."
                       width: parent.width; wrapMode: Text.WordWrap
                       font { family: "Barlow Semi Condensed"; pixelSize: 12 * page.u } }
            }

            Column {
                visible: page.view === "checks"
                x: 18 * page.u; y: 56 * page.u; width: parent.width - 36 * page.u
                spacing: 12 * page.u
                Repeater {
                    model: page.checks()
                    Column {
                        required property var modelData
                        width: parent.width; spacing: 2 * page.u
                        Text { text: (parent.modelData[2] ? "⚠  " : "") + parent.modelData[0]
                               color: parent.modelData[2] ? "#f08a6e" : page.cream
                               font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 17 * page.u } }
                        Text { text: parent.modelData[1]; color: "#c9c1b0"; width: parent.width; wrapMode: Text.WordWrap
                               font { family: "Barlow Semi Condensed"; pixelSize: 14 * page.u } }
                    }
                }
            }
        }
    }
}
