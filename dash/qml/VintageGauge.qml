import QtQuick
import QtQuick.Effects
import "gauge.js" as G

// One photo-real gauge: pre-rendered textures + LCD text.
// Static layers (face, overlay) never change; only the needle angle and LCD text do.
// Every texture is decoded at its exact on-screen pixel size (sourceSize).
//
// Night mode crossfades to the backlit artwork; once a fade finishes, the inactive set
// is made invisible, so steady-state cost is the same as day (and lower: no needle
// shadow at night).
Item {
    id: g
    required property var m            // manifest entry for this gauge
    required property string dir       // URL of this gauge's image folder
    property real value: 0
    property bool valid: false
    property bool night: false
    // Settings → Gauge faces. With the default colors the original combined artwork is drawn;
    // otherwise the dial and printing layers are multiplied by the chosen colors.
    property var faces: ({})
    property url badge: ""             // printed below the pivot, under the needle (the big slot's Endogen icon)
    readonly property bool custom: !!faces.custom && !!m.layers

    readonly property real target: G.angle(m, valid ? value : m.rest)
    property real needleAngle: G.angle(m, m.rest)
    // data arrives ~7 Hz per field; a short ease bridges updates without lag
    Behavior on needleAngle { NumberAnimation { duration: 140; easing.type: Easing.OutQuad } }
    onTargetChanged: needleAngle = target

    // 0 = day, 1 = night
    property real n: night ? 1 : 0
    Behavior on n { NumberAnimation { duration: 1200; easing.type: Easing.InOutQuad } }

    width: 200; height: width

    // Day layers load before the first frame: loading them in the background started the
    // Pi 3 connecting ~7 s sooner but drew the gauges piece by piece (Eric: not worth it).
    component FullLayer: Image {
        anchors.fill: parent
        sourceSize: Qt.size(Math.ceil(g.width), Math.ceil(g.width))
        smooth: true
        visible: opacity > 0
    }

    FullLayer { source: g.dir + "/face.png"; visible: !g.custom && g.n < 1 }     // day face stays opaque under the fade
    FullLayer { source: g.dir + "/" + g.m.night.face; opacity: g.n; asynchronous: true; visible: !g.custom && opacity > 0 }

    // a layer multiplied by a color (white becomes the color, gray a darker shade of it)
    component Tinted: FullLayer {
        id: tinted
        property color tint
        layer.enabled: true
        layer.effect: MultiEffect { colorization: 1.0; colorizationColor: tinted.tint }
    }
    // Colored faces. Each stack is drawn once into a texture (layer.enabled), so the
    // effects cost nothing per frame; only the needle above them moves.
    Loader {
        anchors.fill: parent
        active: g.custom
        visible: g.n < 1
        sourceComponent: Item {
            layer.enabled: true
            Tinted { source: g.dir + "/" + g.m.layers.dial; tint: g.faces.dialColor }
            FullLayer { source: g.dir + "/" + g.m.layers.print }
            Tinted { source: g.dir + "/" + g.m.layers.ink; tint: g.faces.inkColor }
        }
    }
    Loader {
        anchors.fill: parent
        active: g.custom && g.n > 0
        opacity: g.n
        sourceComponent: Item {
            layer.enabled: true
            FullLayer { source: g.dir + "/" + g.m.layers.print_night }
            // the bulbs behind the face warm the number color, as they do the cream ink
            Tinted {
                source: g.dir + "/" + g.m.layers.ink_night
                readonly property var t: g.faces.nightTint || [1, 1, 1]
                readonly property color c: g.faces.inkColor || "white"
                tint: Qt.rgba(c.r * (0.35 + 0.65 * t[0]), c.g * (0.35 + 0.65 * t[1]), c.b * (0.35 + 0.65 * t[2]), 1)
            }
        }
    }

    // LCD digits: unlit ghost segments, a hair of shadow, then the value
    Item {
        id: lcd
        readonly property var spec: g.m.lcd
        readonly property color ink: Qt.rgba(spec.ink[0] / 255, spec.ink[1] / 255, spec.ink[2] / 255, 1)
        readonly property string shown: g.valid ? G.lcdText(spec, g.value) : G.lcdText(spec, null)
        readonly property real px: spec.font * g.width
        anchors.fill: parent

        Text {
            id: ghost
            text: lcd.spec.ghost
            font { family: "DSEG7 Classic"; pixelSize: lcd.px }
            color: lcd.ink; opacity: lcd.spec.ghost_alpha
            x: g.width * (0.5 + lcd.spec.right) - width
            y: g.width * (0.5 + lcd.spec.cy) - height / 2
        }
        Text {
            text: lcd.shown
            font: ghost.font
            color: "black"; opacity: 0.27
            x: g.width * (0.5 + lcd.spec.right) - width + g.width * 0.002
            y: ghost.y + g.width * 0.0025
        }
        Text {
            text: lcd.shown
            font: ghost.font
            color: lcd.ink
            x: g.width * (0.5 + lcd.spec.right) - width
            y: ghost.y
        }
    }

    component PivotLayer: Image {
        required property var meta
        property string file: meta.file
        property real dx: 0
        property real dy: 0
        source: g.dir + "/" + file
        width: meta.w * g.width
        height: meta.h * g.width
        x: g.width / 2 - width / 2 + dx
        y: g.width / 2 - meta.pivot_y * height + dy
        sourceSize: Qt.size(Math.ceil(width), Math.ceil(height))
        smooth: true
        visible: opacity > 0
        transform: Rotation { origin.x: width / 2; origin.y: meta.pivot_y * height; angle: g.needleAngle }
    }

    Image {   // like dial printing: midway between the hub and the LCD, 3 px lower on the big slot
        visible: g.badge != ""
        source: g.badge
        width: 0.13 * g.width; height: width
        x: (g.width - width) / 2
        y: g.width / 2 + 0.205 * g.width / 2 - height / 2 + 0.0045 * g.width
        sourceSize: Qt.size(Math.ceil(width), Math.ceil(height))
        smooth: true
        opacity: 1 - 0.5 * g.n
    }

    // shadow offset is in screen space, so it stays put while the needle turns;
    // no front light at night, so no shadow
    PivotLayer { meta: g.m.needle_shadow; dx: g.m.shadow_offset[0] * g.width; dy: g.m.shadow_offset[1] * g.width
                 opacity: 1 - g.n }
    PivotLayer { meta: g.m.needle; opacity: 1 - g.n }
    PivotLayer { meta: g.m.needle; file: g.m.night.needle; opacity: g.n; asynchronous: true }

    FullLayer { source: g.dir + "/overlay.png"; opacity: 1 - g.n }
    FullLayer { source: g.dir + "/" + g.m.night.overlay; opacity: g.n; asynchronous: true }
}
