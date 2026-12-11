import QtQuick

// A touch button sized for a gloved finger on a 7" screen.
Rectangle {
    id: b
    property real u: 1
    property string text
    property bool selected: false
    property bool danger: false
    signal clicked
    implicitWidth: label.implicitWidth + 32 * u
    height: 44 * u
    radius: 8 * u
    color: area.pressed ? "#3a2a18" : selected ? "#f0922c" : "#cc1b1a18"
    border.color: danger ? "#a0473a" : selected ? "#f0922c" : "#5a5650"
    Text {
        id: label
        anchors.centerIn: parent
        text: b.text
        color: b.selected ? "#1b1206" : b.danger ? "#f08a6e" : "#efe6d2"
        font { family: "Barlow Semi Condensed"; weight: Font.DemiBold; pixelSize: 17 * b.u; letterSpacing: 1 * b.u }
    }
    MouseArea { id: area; anchors.fill: parent; onClicked: b.clicked() }
}
