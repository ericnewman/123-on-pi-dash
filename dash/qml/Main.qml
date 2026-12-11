import QtQuick
import QtQuick.Window

// Layout comes from assets/gauges/manifest.json (authored at 1280×720) and is laid
// out in real pixels (not `scale`), so every texture is decoded at its display size.
Window {
    id: win
    visible: true
    color: "black"
    title: "123 On Pi"

    // Touch Display 2 is a portrait panel: draw landscape and turn it (touch follows the turn).
    // --rotate sets it; otherwise a portrait screen is turned 90°.
    readonly property int turn: rotateArg >= 0 ? rotateArg : (width < height ? 90 : 0)
    readonly property bool sideways: turn % 180 !== 0
    readonly property real cw: sideways ? height : width      // the landscape stage
    readonly property real ch: sideways ? width : height
    readonly property real s: Math.min(cw / 1280, ch / 720)
    // menu screens are laid out on an 800×480 grid (the original 7" display)
    readonly property real u: Math.min(cw / 800, ch / 480)
    property string page: "gauges"
    property string logsView: "charts"      // which view Drive Logs opens on
    readonly property var pages: [["gauges", "Gauges"], ["checks", "Checks"], ["curves", "Curves"], ["logs", "Drive Logs"], ["calibrate", "Calibrate"], ["settings", "Settings"], ["about", "About…"]]
    readonly property real ox: (cw - 1280 * s) / 2
    readonly property real oy: (ch - 720 * s) / 2
    // which gauge sits in each layout slot: the saved order if it's a reordering of the
    // layout's gauges, else the layout's own
    readonly property var gaugeIds: {
        const ids = manifest.layout.map(l => l.id), saved = settings.gaugeOrder
        return saved.length === ids.length && ids.every(i => saved.indexOf(i) >= 0) ? saved : ids
    }
    // a tapped gauge trades places with the big one (layout slot 0); the choice is saved
    function toBigSlot(i) {
        if (i === 0) return
        const ids = gaugeIds.slice()
        ids[0] = gaugeIds[i]; ids[i] = gaugeIds[0]
        settings.setGaugeOrder(ids)
    }

    // 0 = day, 1 = night (panel lights on); everything fades together
    property real n: telemetry.night ? 1 : 0
    Behavior on n { NumberAnimation { duration: 1200; easing.type: Easing.InOutQuad } }

    Item {
    id: stage
    width: win.cw; height: win.ch
    anchors.centerIn: parent
    rotation: win.turn

    Image {
        id: fascia
        anchors.fill: parent
        source: assetsUrl + "/" + manifest.fascia
        sourceSize: Qt.size(win.cw, win.ch)
        fillMode: Image.PreserveAspectCrop
        asynchronous: true       // hidden under the boot still until it and the gauges are all loaded
        visible: win.n < 1
    }
    Image {
        anchors.fill: parent
        source: assetsUrl + "/" + manifest.fascia_night
        sourceSize: Qt.size(win.cw, win.ch)
        fillMode: Image.PreserveAspectCrop
        opacity: win.n
        visible: opacity > 0
        asynchronous: true
    }

    // testing without wiring: N toggles night mode
    Shortcut { sequence: "N"; onActivated: telemetry.toggleNight() }

    Item {
    id: gaugePage
    anchors.fill: parent
    visible: win.page === "gauges"

    // The boot splash's last still (tools/splash.py) is the dash's first frame, drawn at once, so
    // the screen never shows leftover display memory while the dash loads (Eric saw old splash
    // cards). The leather and the gauges load out of sight and replace it together.
    Image {
        anchors.fill: parent
        source: assetsUrl + "/../brand/splash/gauges.png"
        sourceSize: Qt.size(win.cw, win.ch)
        visible: !(gauges.status === Loader.Ready && fascia.status === Image.Ready)
    }

    Loader {
        id: gauges
        anchors.fill: parent
        asynchronous: true
        sourceComponent: Item {
    Repeater {
        model: manifest.layout
        delegate: Item {
            id: slot
            required property var modelData
            required property int index
            readonly property string gid: win.gaugeIds[index]
            // in the big slot a small gauge uses its face with the tach's LCD layout (gauges_big)
            readonly property bool bigFace: index === 0 && !!manifest.gauges_big && !!manifest.gauges_big[gid]
            readonly property real d: modelData.diameter * win.s
            x: win.ox + modelData.cx * win.s - d / 2
            y: win.oy + modelData.cy * win.s - d / 2
            width: d; height: d

            // tap a small gauge to put it in the big slot
            TapHandler {
                enabled: slot.index !== 0 && !(!!demo && demo.active)
                onTapped: win.toBigSlot(slot.index)
            }

            Image {   // soft shadow the gauge casts onto the dash
                readonly property real rs: parent.d * manifest.recess.scale
                source: assetsUrl + "/" + manifest.recess.file
                width: rs; height: rs
                x: (parent.d - rs) / 2 + parent.d * manifest.recess.offset[0]
                y: (parent.d - rs) / 2 + parent.d * manifest.recess.offset[1]
                sourceSize: Qt.size(Math.ceil(rs), Math.ceil(rs))
                opacity: 1 - 0.6 * win.n
            }

            VintageGauge {
                anchors.fill: parent
                m: slot.bigFace ? manifest.gauges_big[slot.gid] : manifest.gauges[slot.gid]
                dir: assetsUrl + "/" + slot.gid + (slot.bigFace ? "_big" : "")
                badge: slot.index === 0 ? about.brandUrl + "/endogen-icon-dark-128.png" : ""
                valid: !telemetry.stale
                night: telemetry.night
                faces: settings.faces
                // only the branch taken is read, so each gauge depends on one property
                value: slot.gid === "tach" ? telemetry.rpm
                     : slot.gid === "advance" ? telemetry.advance
                     : slot.gid === "vacuum" ? telemetry.vacuum
                     : slot.gid === "volts" ? telemetry.volts
                     : slot.gid === "coil" ? telemetry.amps
                     : telemetry.tempC
            }
        }
    }
        }
    }

    // status panel: lamp (green = live, off = simulator or replay, amber = working on it, red = needs attention),
    // headline and up to two lines of detail
    Image {
        readonly property var lamp: manifest.lamp.place
        readonly property real d: lamp.diameter * win.s
        x: win.ox + lamp.cx * win.s - d / 2
        y: win.oy + lamp.cy * win.s - d / 2
        width: d; height: d
        sourceSize: Qt.size(Math.ceil(d), Math.ceil(d))
        // the demo lights it blue, so it can't be taken for a live reading
        readonly property string state: !!demo && demo.active ? "blue" : telemetry.lamp
        source: assetsUrl + "/" + manifest.lamp.states[state]
        // an unlit lamp's chrome, or the steady green, would glare in a dark cabin
        opacity: state === "off" ? 1 - 0.7 * win.n : state === "green" ? 1 - 0.65 * win.n : 1
    }
    // CHECK: a period warning lamp in the lower left. Dim until a live check finds a problem;
    // lit while it's present or until the Checks screen has shown it. A touch opens that screen.
    Image {
        readonly property var lamp: manifest.check_lamp.place
        readonly property real d: lamp.diameter * win.s
        x: win.ox + lamp.cx * win.s - d / 2
        y: win.oy + lamp.cy * win.s - d / 2
        width: d; height: d
        sourceSize: Qt.size(Math.ceil(d), Math.ceil(d))
        source: assetsUrl + "/" + manifest.check_lamp.states[!!warnings && warnings.lit ? "red" : "off"]
        opacity: !!warnings && warnings.lit ? 1 - 0.15 * win.n : 1 - 0.7 * win.n
        MouseArea { anchors { fill: parent; margins: -12 * win.u } onClicked: win.page = "checks" }
    }
    Column {
        readonly property var p: manifest.status_panel
        x: win.ox + (p.cx - p.width / 2) * win.s
        y: win.oy + p.headline_y * win.s
        width: p.width * win.s
        spacing: 4 * win.s
        opacity: 1 - 0.35 * win.n
        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            text: !!demo && demo.active ? "DEMO" : telemetry.linkHeadline
            color: !!demo && demo.active ? "#5a9cff"
                 : telemetry.lamp === "red" ? "#e0503c" : telemetry.lamp === "amber" ? "#e3a23c" : "#efe6d2"
            font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: parent.p.headline_px * win.s
                   letterSpacing: 2 * win.s }
        }
        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            text: !!demo && demo.active ? "Touch the screen to stop" : telemetry.linkDetail
            color: "#8d8676"
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            elide: Text.ElideRight
            font { family: "Barlow Semi Condensed"; pixelSize: parent.p.detail_px * win.s }
        }
    }
    }

    // the other screens are built only while showing, so the gauges run alone in the car
    Loader {
        anchors.fill: parent
        active: win.page !== "gauges"
        source: win.page === "curves" ? "CurvesPage.qml" : win.page === "logs" ? "LogsPage.qml"
              : win.page === "checks" ? "ChecksPage.qml"
              : win.page === "calibrate" ? "CalibratePage.qml"
              : win.page === "settings" ? "SettingsPage.qml"
              : win.page === "about" ? "AboutPage.qml" : ""
        opacity: 1 - 0.2 * win.n
    }

    // on every other screen, the title in the top left is a shortcut back to the gauges
    MouseArea {
        visible: win.page !== "gauges" && !menu.visible
        x: (win.cw - 800 * win.u) / 2; y: (win.ch - 480 * win.u) / 2
        width: 320 * win.u; height: 58 * win.u
        onClicked: win.page = "gauges"
    }

    // hamburger: top right on every screen
    Item {
        id: burger
        width: 32 * win.u; height: 32 * win.u
        anchors { top: parent.top; right: parent.right; margins: 4 * win.u }
        opacity: 1 - 0.4 * win.n
        Rectangle {
            anchors.fill: parent; radius: 7 * win.u
            color: menu.visible || tap.pressed ? "#33efe6d2" : "#66000000"
            border.color: "#3b3a36"
        }
        Column {
            anchors.centerIn: parent; spacing: 3.6 * win.u
            Repeater {
                model: 3
                Rectangle { width: 16 * win.u; height: 2.2 * win.u; radius: height / 2; color: "#efe6d2" }
            }
        }
        // the tap area reaches past the drawn button, so it stays easy to hit on a 5" panel
        MouseArea {
            id: tap
            anchors { fill: parent; margins: -10 * win.u }
            onClicked: menu.visible = !menu.visible
        }
    }

    // night mode by hand, for cars without the panel-light wire: a small moon in the top left corner
    Item {
        id: nightButton
        visible: win.page === "gauges"
        width: 32 * win.u; height: 32 * win.u
        anchors { top: parent.top; left: parent.left; margins: 4 * win.u }
        opacity: 1 - 0.4 * win.n
        Rectangle {
            anchors.fill: parent; radius: 7 * win.u
            color: nightTap.pressed ? "#33efe6d2" : "#66000000"
            border.color: telemetry.night ? "#e3a23c" : "#3b3a36"
        }
        Canvas {      // crescent: a disc with a second disc cut out of it
            anchors.centerIn: parent
            width: 18 * win.u; height: width
            property bool lit: telemetry.night
            onLitChanged: requestPaint()
            onPaint: {
                const c = getContext("2d"), r = width / 2
                c.reset()
                c.fillStyle = lit ? "#e3a23c" : "#efe6d2"
                c.beginPath(); c.arc(r, r, r * 0.92, 0, 2 * Math.PI); c.fill()
                c.globalCompositeOperation = "destination-out"
                c.beginPath(); c.arc(r * 1.45, r * 0.7, r * 0.8, 0, 2 * Math.PI); c.fill()
            }
        }
        MouseArea {
            id: nightTap
            anchors { fill: parent; margins: -8 * win.u }
            onClicked: settings.setNightMode(telemetry.night ? "day" : "night")
        }
    }

    // Demo (from About): the simulated engine drives everything; the screens take turns
    // until the screen is touched, then the gauges come back on the real source. The demo engine's
    // faults light the CHECK lamp; showing Checks puts it out until the next one.
    Timer {
        readonly property var pages: ["gauges", "curves", "gauges", "checks"]
        property int step: 0
        running: !!demo && demo.active; interval: 15000; repeat: true
        onRunningChanged: step = 0
        onTriggered: { step = (step + 1) % pages.length; win.page = pages[step] }
    }
    Connections {
        target: demo
        function onActiveChanged() { menu.visible = false; win.page = "gauges" }      // starts and ends on the gauges
    }

    MouseArea {      // tap anywhere else to close the menu
        anchors.fill: parent
        visible: menu.visible
        onClicked: menu.visible = false
    }
    Rectangle {
        id: menu
        visible: false
        anchors { top: burger.bottom; right: burger.right; topMargin: 6 * win.u }
        width: 220 * win.u
        height: col.height + 12 * win.u
        radius: 12 * win.u
        color: "#f2161513"
        border.color: "#3b3a36"
        Column {
            id: col
            y: 6 * win.u; width: parent.width
            Repeater {
                model: win.pages
                delegate: Item {
                    required property var modelData
                    width: col.width; height: 54 * win.u
                    readonly property bool current: win.page === modelData[0]
                    Rectangle { anchors { fill: parent; margins: 4 * win.u } radius: 8 * win.u
                                color: item.pressed ? "#26efe6d2" : "transparent" }
                    Rectangle { visible: parent.current; width: 4 * win.u; radius: 2 * win.u; color: "#f0922c"
                                anchors { left: parent.left; top: parent.top; bottom: parent.bottom; margins: 12 * win.u } }
                    Text {
                        anchors { left: parent.left; leftMargin: 26 * win.u; verticalCenter: parent.verticalCenter }
                        text: parent.modelData[1]
                        color: parent.current ? "#f0922c" : "#efe6d2"
                        font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 24 * win.u }
                    }
                    MouseArea {
                        id: item; anchors.fill: parent
                        onClicked: { win.page = parent.modelData[0]; menu.visible = false }
                    }
                }
            }
        }
    }

    Rectangle {      // while the demo shows a screen without the lamp: a banner; a touch anywhere stops it
        visible: !!demo && demo.active && win.page !== "gauges"
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 8 * win.u }
        width: demoText.implicitWidth + 28 * win.u; height: 32 * win.u; radius: height / 2
        color: "#cc000000"; border.color: "#f0922c"
        Text { id: demoText; anchors.centerIn: parent; text: "DEMO · touch the screen to stop"; color: "#f0922c"
               font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 15 * win.u; letterSpacing: 1 * win.u } }
    }
    MouseArea {
        anchors.fill: parent
        visible: !!demo && demo.active
        onPressed: demo.stop()
    }
    }
}
